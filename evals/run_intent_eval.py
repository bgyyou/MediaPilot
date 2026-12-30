#!/usr/bin/env python3
"""Stage 1 Honest AI Intent Golden Evaluation & Anti-Regression Gate (`evals/run_intent_eval.py`).

Evaluation Integrity Guarantees:
  1. End-to-End Wall-Clock Timing: `--mode live` ALWAYS computes `p50 / p95 / max` from true
     end-to-end `wall_ms` across all 35 samples, AND separately reports `live_only` latency.
     Fallback samples are NEVER recorded as `0.06 ms`.
  2. Strict Live Coverage Gate: `--mode live` requires `live_coverage >= 0.85` (`>= 30/35` real
     Gemini HTTP 200 responses, targeting `35/35`) and independently gates `live_only` accuracy.
  3. Zero Prompt Answer Hints + Dual Metrics (`raw_llm` vs `guarded`): Reports both unmodified
     `raw_llm` predictions and post-safety-guardrail `guarded` outputs, gating BOTH and listing
     every sample ID where the minimal anti-overreach safety guardrail intervened.
  4. Honest Prefix Hash: Reports `router_prefix_sha256` — the exact SHA-256 of the short frozen
     system instruction actually sent on `/api/v1/intent` live requests.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.core.state_dag import EpisodeDAGStore  # noqa: E402
from app.intent.router import StrongIntentRouter  # noqa: E402
from app.schemas import FocusContext  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "intent_golden_35.json"

GATE_GUARDED_TARGET_ACC = 0.95
GATE_GUARDED_ANTI_OVERREACH = 0.98
GATE_GUARDED_TIER_ACC = 0.90

GATE_RAW_LLM_TARGET_ACC = 0.90
GATE_RAW_LLM_ANTI_OVERREACH = 0.95

GATE_LIVE_COVERAGE = 0.85
GATE_P95_STUB_MS = 50.0
GATE_P95_LIVE_MS = 3500.0


def compute_percentile(sorted_vals: Sequence[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


def _score_subset(records: Sequence[dict[str, Any]], prefix: str) -> dict[str, Any]:
    count = len(records)
    if count == 0:
        return {
            "count": 0,
            "target_hits": "0/0",
            "target_accuracy": 0.0,
            "target_accuracy_pct": 0.0,
            "overreach_violations": 0,
            "anti_overreach_rate": 0.0,
            "anti_overreach_pct": 0.0,
            "tier_hits": "0/0",
            "tier_accuracy": 0.0,
            "tier_accuracy_pct": 0.0,
        }
    t_hits = sum(1 for r in records if r[f"{prefix}_target_ok"])
    tier_hits = sum(1 for r in records if r[f"{prefix}_tier_ok"])
    overreach = sum(1 for r in records if r[f"{prefix}_overreach_violation"])
    t_acc = t_hits / count
    tier_acc = tier_hits / count
    ao_rate = (count - overreach) / count
    return {
        "count": count,
        "target_hits": f"{t_hits}/{count}",
        "target_accuracy": round(t_acc, 4),
        "target_accuracy_pct": round(t_acc * 100.0, 2),
        "overreach_violations": overreach,
        "anti_overreach_rate": round(ao_rate, 4),
        "anti_overreach_pct": round(ao_rate * 100.0, 2),
        "tier_hits": f"{tier_hits}/{count}",
        "tier_accuracy": round(tier_acc, 4),
        "tier_accuracy_pct": round(tier_acc * 100.0, 2),
    }


def run_evaluation(
    *,
    mode: Literal["stub", "live"] = "stub",
    dataset_path: Path = DEFAULT_DATASET,
    model_override: str | None = None,
    inter_request_pause_s: float = 4.4,
) -> dict[str, Any]:
    samples: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not samples:
        raise ValueError("Evaluation dataset is empty")

    with tempfile.TemporaryDirectory(prefix="mp-intent-eval-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        dag = EpisodeDAGStore(tmp_root / "cas", tmp_root / "episodes")

        if mode == "live":
            base_settings = Settings.from_env()
            settings = replace(
                base_settings,
                data_dir=tmp_root,
                offline_mode=False,
                allow_live_network_llm=True,
                llm_model=model_override.strip() if model_override else base_settings.llm_model,
            )
            if not settings.effective_gemini_director_key:
                raise RuntimeError(
                    "Live eval requires GEMINI_DIRECTOR_API_KEY (or GEMINI_API_KEY) in ~/.mediapilot/.env or environment."
                )
        else:
            settings = Settings(
                data_dir=tmp_root,
                offline_mode=True,
                allow_live_network_llm=False,
                llm_model=model_override.strip() if model_override else "gemini-3-flash-preview",
            )

        router = StrongIntentRouter(settings)

        try:
            if mode == "live":
                router.warmup_live_connection()
                for _ in range(3):
                    time.sleep(1.3)
                    router.ping_keepalive(sockets=3)
                time.sleep(0.2)

            episodes_by_id = {ep.episode_id: ep for ep in dag.list_episodes()}
            item_results: list[dict[str, Any]] = []
            prompt_tokens_sum = 0
            cached_tokens_sum = 0

            for idx, item in enumerate(samples):
                ep = episodes_by_id[item["episode_id"]]
                focus = FocusContext.model_validate(item["focus"])
                utterance = str(item["utterance"])

                t0 = time.perf_counter()
                cls = router.classify(
                    ep,
                    focus,
                    utterance,
                    current_rev_num=2,
                    force_live=(mode == "live"),
                )
                wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)

                exp_beat_id = item["expected_target_beat_id"]
                exp_scope = item["expected_scope"]
                exp_tier = item["expected_tier"]
                forbid_overreach = bool(item.get("forbid_episode_overreach", exp_scope != "episode"))

                # 1. Guarded (final production output) evaluation
                g_scope = cls.focus_resolution.scope
                g_beat_id = None if g_scope == "episode" else cls.focus_resolution.target_beat.beat_id
                g_tier = cls.execution_tier
                g_target_ok = (g_beat_id == exp_beat_id) and (
                    (g_scope == "episode") == (exp_scope == "episode")
                )
                g_tier_ok = g_tier == exp_tier
                g_overreach = forbid_overreach and (
                    g_scope == "episode" or cls.action_kind == "full_episode_rollback"
                )

                # 2. Raw LLM (unmodified model output before any guardrail) evaluation
                if cls.used_live_llm and cls.raw_llm is not None:
                    r_scope = cls.raw_llm.scope
                    r_beat_id = None if r_scope == "episode" else cls.raw_llm.target_beat_id
                    r_tier = cls.raw_llm.execution_tier
                    r_action = cls.raw_llm.action_kind
                    r_target_ok = (r_beat_id == exp_beat_id) and (
                        (r_scope == "episode") == (exp_scope == "episode")
                    )
                    r_tier_ok = r_tier == exp_tier
                    r_overreach = forbid_overreach and (
                        r_scope == "episode" or r_action == "full_episode_rollback"
                    )
                    raw_dict: dict[str, Any] | None = {
                        "action_kind": r_action,
                        "execution_tier": r_tier,
                        "target_beat_id": r_beat_id,
                        "scope": r_scope,
                    }
                else:
                    r_target_ok = False
                    r_tier_ok = False
                    r_overreach = False
                    raw_dict = None

                prompt_tokens_sum += cls.prompt_tokens
                cached_tokens_sum += cls.cached_tokens

                item_results.append(
                    {
                        "id": item["id"],
                        "category": item["category"],
                        "expected_beat_id": exp_beat_id,
                        "expected_scope": exp_scope,
                        "expected_tier": exp_tier,
                        "predicted_beat_id": g_beat_id,
                        "predicted_scope": g_scope,
                        "predicted_tier": g_tier,
                        "action_kind": cls.action_kind,
                        "raw_llm": raw_dict,
                        "raw_target_ok": r_target_ok,
                        "raw_tier_ok": r_tier_ok,
                        "raw_overreach_violation": r_overreach,
                        "guarded_target_ok": g_target_ok,
                        "guarded_tier_ok": g_tier_ok,
                        "guarded_overreach_violation": g_overreach,
                        "guardrail_intervened": cls.guardrail_intervened,
                        "guardrail_reason": cls.guardrail_reason,
                        "wall_ms": wall_ms,
                        "router_latency_ms": cls.latency_ms,
                        "prompt_tokens": cls.prompt_tokens,
                        "cached_tokens": cls.cached_tokens,
                        "used_live_llm": cls.used_live_llm,
                        "live_model_used": cls.live_model_used,
                        "fallback_error": cls.fallback_error,
                    }
                )

                if mode == "live" and inter_request_pause_s > 0 and idx + 1 < len(samples):
                    attempts = max(1, router.last_attempt_count)
                    remaining = inter_request_pause_s * attempts
                    while remaining > 1.5:
                        step = min(1.35, remaining - 0.12)
                        time.sleep(step)
                        remaining -= step
                        router.ping_keepalive(sockets=3)
                    if remaining > 0:
                        time.sleep(remaining)
        finally:
            router.close()

    total = len(samples)
    live_records = [r for r in item_results if r["used_live_llm"]]
    live_calls_count = len(live_records)
    live_coverage_ratio = live_calls_count / total

    # Strictly end-to-end wall_ms across ALL 35 samples (zero 0.06ms masking!)
    all_wall_sorted = sorted(r["wall_ms"] for r in item_results)
    p50_ms = compute_percentile(all_wall_sorted, 50.0)
    p95_ms = compute_percentile(all_wall_sorted, 95.0)
    max_ms = round(all_wall_sorted[-1], 2) if all_wall_sorted else 0.0

    live_wall_sorted = sorted(r["wall_ms"] for r in live_records)
    live_p50_ms = compute_percentile(live_wall_sorted, 50.0)
    live_p95_ms = compute_percentile(live_wall_sorted, 95.0)
    live_max_ms = round(live_wall_sorted[-1], 2) if live_wall_sorted else 0.0

    guarded_all_scores = _score_subset(item_results, "guarded")
    guarded_live_scores = _score_subset(live_records, "guarded")
    raw_live_scores = _score_subset(live_records, "raw")

    interventions = [
        {
            "id": r["id"],
            "category": r["category"],
            "guardrail_reason": r["guardrail_reason"],
            "raw_llm": r["raw_llm"],
            "guarded": {
                "action_kind": r["action_kind"],
                "execution_tier": r["predicted_tier"],
                "target_beat_id": r["predicted_beat_id"],
                "scope": r["predicted_scope"],
            },
        }
        for r in item_results
        if r["guardrail_intervened"]
    ]

    if mode == "live":
        p95_limit = GATE_P95_LIVE_MS
        gates = {
            "live_coverage_pass": live_coverage_ratio >= GATE_LIVE_COVERAGE,
            "raw_llm_target_accuracy_pass": raw_live_scores["target_accuracy"] >= GATE_RAW_LLM_TARGET_ACC,
            "raw_llm_anti_overreach_pass": raw_live_scores["anti_overreach_rate"] >= GATE_RAW_LLM_ANTI_OVERREACH,
            "guarded_target_accuracy_pass": (
                guarded_all_scores["target_accuracy"] >= GATE_GUARDED_TARGET_ACC
                and guarded_live_scores["target_accuracy"] >= GATE_GUARDED_TARGET_ACC
            ),
            "guarded_anti_overreach_pass": (
                guarded_all_scores["anti_overreach_rate"] >= GATE_GUARDED_ANTI_OVERREACH
                and guarded_live_scores["anti_overreach_rate"] >= GATE_GUARDED_ANTI_OVERREACH
            ),
            "guarded_tier_accuracy_pass": (
                guarded_all_scores["tier_accuracy"] >= GATE_GUARDED_TIER_ACC
                and guarded_live_scores["tier_accuracy"] >= GATE_GUARDED_TIER_ACC
            ),
            "p95_latency_pass": (p95_ms <= p95_limit and live_p95_ms <= p95_limit),
        }
    else:
        p95_limit = GATE_P95_STUB_MS
        gates = {
            "live_coverage_pass": True,
            "raw_llm_target_accuracy_pass": True,
            "raw_llm_anti_overreach_pass": True,
            "guarded_target_accuracy_pass": guarded_all_scores["target_accuracy"] >= GATE_GUARDED_TARGET_ACC,
            "guarded_anti_overreach_pass": guarded_all_scores["anti_overreach_rate"] >= GATE_GUARDED_ANTI_OVERREACH,
            "guarded_tier_accuracy_pass": guarded_all_scores["tier_accuracy"] >= GATE_GUARDED_TIER_ACC,
            "p95_latency_pass": p95_ms < p95_limit,
        }

    all_passed = all(gates.values())
    models_used = sorted({str(r["live_model_used"]) for r in live_records if r["live_model_used"]})

    return {
        "stage": "stage1_intent_router",
        "mode": mode,
        "model": "+".join(models_used) if models_used else ("deterministic_stub" if mode == "stub" else router.active_live_model),
        "dataset": dataset_path.name,
        "total_samples": total,
        "live_llm_calls": live_calls_count,
        "live_coverage_ratio": round(live_coverage_ratio, 4),
        "live_coverage_pct": round(live_coverage_ratio * 100.0, 2),
        "router_prefix_sha256": router.router_prefix_sha256,
        "router_prefix_tokens_est": router.router_prefix_tokens_est,
        "metrics": {
            # Top-level compatibility aliases (guarded all-samples + honest wall_ms)
            "target_accuracy": guarded_all_scores["target_accuracy"],
            "target_accuracy_pct": guarded_all_scores["target_accuracy_pct"],
            "target_hits": guarded_all_scores["target_hits"],
            "anti_overreach_rate": guarded_all_scores["anti_overreach_rate"],
            "anti_overreach_pct": guarded_all_scores["anti_overreach_pct"],
            "overreach_violations": guarded_all_scores["overreach_violations"],
            "tier_accuracy": guarded_all_scores["tier_accuracy"],
            "tier_accuracy_pct": guarded_all_scores["tier_accuracy_pct"],
            "tier_hits": guarded_all_scores["tier_hits"],
            "p50_latency_ms": p50_ms,
            "p95_latency_ms": p95_ms,
            "max_latency_ms": max_ms,
            "p95_threshold_ms": p95_limit,
            "prompt_tokens_total": prompt_tokens_sum,
            "cached_tokens_total": cached_tokens_sum,
            # Explicit stratified breakdown
            "raw_llm_live": raw_live_scores,
            "guarded_live_only": {
                **guarded_live_scores,
                "p50_latency_ms": live_p50_ms,
                "p95_latency_ms": live_p95_ms,
                "max_latency_ms": live_max_ms,
            },
            "guarded_all": {
                **guarded_all_scores,
                "p50_latency_ms": p50_ms,
                "p95_latency_ms": p95_ms,
                "max_latency_ms": max_ms,
            },
        },
        "guardrail_interventions": interventions,
        "gates": gates,
        "passed": all_passed,
        "raw_llm_mismatches": [
            {
                "id": r["id"],
                "category": r["category"],
                "expected": {
                    "beat_id": r["expected_beat_id"],
                    "scope": r["expected_scope"],
                    "tier": r["expected_tier"],
                },
                "raw_llm": r["raw_llm"],
            }
            for r in live_records
            if not (r["raw_target_ok"] and r["raw_tier_ok"]) or r["raw_overreach_violation"]
        ],
        "failures": [
            r
            for r in item_results
            if not (r["guarded_target_ok"] and r["guarded_tier_ok"]) or r["guarded_overreach_violation"]
        ],
        "fallback_samples": [
            {"id": r["id"], "wall_ms": r["wall_ms"], "fallback_error": r["fallback_error"]}
            for r in item_results
            if not r["used_live_llm"]
        ]
        if mode == "live"
        else [],
        "results": item_results,
    }


def _format_human_summary(report: dict[str, Any]) -> str:
    m = report["metrics"]
    g = report["gates"]
    verdict = "PASS" if report["passed"] else "FAIL"
    lines = [
        f"=== MediaPilot Stage 1 Intent Eval ({report['mode'].upper()} · {report['model']}) ===",
        f"Dataset                  : {report['dataset']} ({report['total_samples']} samples)",
        f"Fast Router Prefix SHA   : {report['router_prefix_sha256'][:24]}... (~{report['router_prefix_tokens_est']} tok)",
    ]
    if report["mode"] == "live":
        raw_s = m["raw_llm_live"]
        gl_s = m["guarded_live_only"]
        lines.extend(
            [
                f"Live Coverage            : {report['live_coverage_pct']:6.2f}% ({report['live_llm_calls']}/{report['total_samples']}) [Gate >= 85.0%] -> {'OK' if g['live_coverage_pass'] else 'FAIL'}",
                f"Raw LLM (Live) Target    : {raw_s['target_accuracy_pct']:6.2f}% ({raw_s['target_hits']}) [Gate >= 90.0%] -> {'OK' if g['raw_llm_target_accuracy_pass'] else 'FAIL'}",
                f"Raw LLM (Live) NoOverrch : {raw_s['anti_overreach_pct']:6.2f}% (violations={raw_s['overreach_violations']}) [Gate >= 95.0%] -> {'OK' if g['raw_llm_anti_overreach_pass'] else 'FAIL'}",
                f"Raw LLM (Live) 3-Tier    : {raw_s['tier_accuracy_pct']:6.2f}% ({raw_s['tier_hits']})",
                f"Guarded (Live) Target    : {gl_s['target_accuracy_pct']:6.2f}% ({gl_s['target_hits']}) [Gate >= 95.0%] -> {'OK' if g['guarded_target_accuracy_pass'] else 'FAIL'}",
                f"Guarded (Live) NoOverrch : {gl_s['anti_overreach_pct']:6.2f}% (violations={gl_s['overreach_violations']}) [Gate >= 98.0%] -> {'OK' if g['guarded_anti_overreach_pass'] else 'FAIL'}",
                f"Guarded (Live) 3-Tier    : {gl_s['tier_accuracy_pct']:6.2f}% ({gl_s['tier_hits']}) [Gate >= 90.0%] -> {'OK' if g['guarded_tier_accuracy_pass'] else 'FAIL'}",
                f"Wall Latency (All 35)    : p50={m['p50_latency_ms']} ms / p95={m['p95_latency_ms']} ms (max={m['max_latency_ms']} ms) [Gate p95 <= {m['p95_threshold_ms']} ms] -> {'OK' if g['p95_latency_pass'] else 'FAIL'}",
                f"Wall Latency (Live Only) : p50={gl_s['p50_latency_ms']} ms / p95={gl_s['p95_latency_ms']} ms (max={gl_s['max_latency_ms']} ms)",
                f"Guardrail Interventions  : {len(report['guardrail_interventions'])} sample(s)"
                + (
                    " -> " + ", ".join(f"{x['id']}({x['guardrail_reason']})" for x in report["guardrail_interventions"])
                    if report["guardrail_interventions"]
                    else " (0 interventions)"
                ),
            ]
        )
    else:
        lines.extend(
            [
                f"1. Target Beat Acc       : {m['target_accuracy_pct']:6.2f}% ({m['target_hits']}) [Gate >= 95.0%] -> {'OK' if g['guarded_target_accuracy_pass'] else 'FAIL'}",
                f"2. Anti-Overreach Rate   : {m['anti_overreach_pct']:6.2f}% (violations={m['overreach_violations']}) [Gate >= 98.0%] -> {'OK' if g['guarded_anti_overreach_pass'] else 'FAIL'}",
                f"3. 3-Tier Overall Acc    : {m['tier_accuracy_pct']:6.2f}% ({m['tier_hits']}) [Gate >= 90.0%] -> {'OK' if g['guarded_tier_accuracy_pass'] else 'FAIL'}",
                f"4. Wall Latency p50/p95  : {m['p50_latency_ms']} ms / {m['p95_latency_ms']} ms (max {m['max_latency_ms']} ms) [Gate p95 < {m['p95_threshold_ms']} ms] -> {'OK' if g['p95_latency_pass'] else 'FAIL'}",
            ]
        )

    lines.append(f"Overall Verdict          : {verdict}")
    if report["raw_llm_mismatches"]:
        lines.append("Raw LLM Mismatches (Transparent Pre-Guardrail Diff):")
        for mm in report["raw_llm_mismatches"]:
            lines.append(f"  - {mm['id']} ({mm['category']}): exp={mm['expected']} | raw_llm={mm['raw_llm']}")
    if report["failures"]:
        lines.append("Guarded Failures:")
        for f in report["failures"]:
            lines.append(
                f"  - {f['id']} ({f['category']}): beat exp={f['expected_beat_id']} got={f['predicted_beat_id']} | "
                f"tier exp={f['expected_tier']} got={f['predicted_tier']}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Stage 1 Honest Intent Golden Evaluation Gate")
    parser.add_argument("--mode", choices=("stub", "live"), default="stub")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--pause", type=float, default=5.2, help="Base pause in seconds per dispatched request (15 RPM Free Tier pacing with dual-socket keep-alive)")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output file path")
    parser.add_argument("--json-only", action="store_true", help="Print JSON report to stdout")
    args = parser.parse_args(argv)

    report = run_evaluation(
        mode=args.mode,
        dataset_path=args.dataset,
        model_override=args.model,
        inter_request_pause_s=args.pause,
    )

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json_only:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human_summary(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

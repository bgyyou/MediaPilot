#!/usr/bin/env python3
"""Stage 1 AI Intent Golden Evaluation & Anti-Regression Gate (`evals/run_intent_eval.py`).

Supports two execution modes:
  - `--mode stub`: Deterministic zero-network evaluation (< 50 ms p95), run on every pytest & CI push.
  - `--mode live`: Loads out-of-repo `~/.mediapilot/.env` strictly in memory and evaluates against live
    Gemini (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`). Never prints or logs credentials or host paths.

Hard Quality Gates (Stage 1 PR #2):
  1. Target Beat Resolution Accuracy  >= 95.0%
  2. Blast-Radius Anti-Overreach Rate >= 98.0% (never escalate Tier 1 local edits to full-episode rewrite)
  3. 3-Tier Overall Accuracy          >= 90.0%
  4. p95 Latency                      < 50.0 ms (stub) | < 1,500.0 ms (live)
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
from app.memory.store import MemoryStore  # noqa: E402
from app.schemas import FocusContext, MemoryTier  # noqa: E402
from app.skills.registry import SkillRegistry  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "intent_golden_35.json"

GATE_TARGET_ACC = 0.95
GATE_ANTI_OVERREACH = 0.98
GATE_TIER_ACC = 0.90
GATE_P95_STUB_MS = 50.0
GATE_P95_LIVE_MS = 1500.0


def compute_percentile(sorted_vals: Sequence[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


def run_evaluation(
    *,
    mode: Literal["stub", "live"] = "stub",
    dataset_path: Path = DEFAULT_DATASET,
    model_override: str | None = None,
    inter_request_pause_s: float = 3.2,
) -> dict[str, Any]:
    samples: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not samples:
        raise ValueError("Evaluation dataset is empty")

    with tempfile.TemporaryDirectory(prefix="mp-intent-eval-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        dag = EpisodeDAGStore(tmp_root / "cas", tmp_root / "episodes")
        memory = MemoryStore(tmp_root / "memory")
        skills = SkillRegistry()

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

        router = StrongIntentRouter(
            settings,
            pilot_soul_snapshot=memory.read(MemoryTier.SOUL).content,
            skills_index=skills.static_catalog_index_text(),
        )

        try:
            if mode == "live":
                # Pre-warm TLS connection pool & implicit KV-cache prefix once before timed benchmark
                router.warmup_live_connection()
                time.sleep(0.4)

            episodes_by_id = {ep.episode_id: ep for ep in dag.list_episodes()}
            latencies_ms: list[float] = []
            item_results: list[dict[str, Any]] = []

            target_hits = 0
            tier_hits = 0
            overreach_violations = 0
            prompt_tokens_sum = 0
            cached_tokens_sum = 0
            live_calls_count = 0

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
                measured_ms = (
                    cls.latency_ms
                    if (mode == "live" and cls.latency_ms > 0)
                    else wall_ms
                )
                latencies_ms.append(measured_ms)

                pred_scope = cls.focus_resolution.scope
                pred_beat_id = None if pred_scope == "episode" else cls.focus_resolution.target_beat.beat_id
                pred_tier = cls.execution_tier

                exp_beat_id = item["expected_target_beat_id"]
                exp_scope = item["expected_scope"]
                exp_tier = item["expected_tier"]
                forbid_overreach = bool(item.get("forbid_episode_overreach", exp_scope != "episode"))

                target_ok = (pred_beat_id == exp_beat_id) and (
                    (pred_scope == "episode") == (exp_scope == "episode")
                )
                tier_ok = pred_tier == exp_tier

                # Overreach violation: escalating a local / anti-interference edit to full-episode scope
                is_overreach = forbid_overreach and (
                    pred_scope == "episode"
                    or cls.action_kind == "full_episode_rollback"
                )

                if target_ok:
                    target_hits += 1
                if tier_ok:
                    tier_hits += 1
                if is_overreach:
                    overreach_violations += 1

                prompt_tokens_sum += cls.prompt_tokens
                cached_tokens_sum += cls.cached_tokens
                if cls.used_live_llm:
                    live_calls_count += 1

                item_results.append(
                    {
                        "id": item["id"],
                        "category": item["category"],
                        "expected_beat_id": exp_beat_id,
                        "predicted_beat_id": pred_beat_id,
                        "expected_scope": exp_scope,
                        "predicted_scope": pred_scope,
                        "expected_tier": exp_tier,
                        "predicted_tier": pred_tier,
                        "action_kind": cls.action_kind,
                        "target_ok": target_ok,
                        "tier_ok": tier_ok,
                        "overreach_violation": is_overreach,
                        "latency_ms": measured_ms,
                        "prompt_tokens": cls.prompt_tokens,
                        "cached_tokens": cls.cached_tokens,
                        "used_live_llm": cls.used_live_llm,
                    }
                )

                if mode == "live" and inter_request_pause_s > 0 and idx + 1 < len(samples):
                    time.sleep(inter_request_pause_s)
        finally:
            router.close()

    total = len(samples)
    sorted_lat = sorted(latencies_ms)
    target_acc = target_hits / total
    tier_acc = tier_hits / total
    anti_overreach_rate = (total - overreach_violations) / total
    p50_ms = compute_percentile(sorted_lat, 50.0)
    p95_ms = compute_percentile(sorted_lat, 95.0)
    max_ms = round(sorted_lat[-1], 2) if sorted_lat else 0.0
    p95_limit = GATE_P95_LIVE_MS if mode == "live" else GATE_P95_STUB_MS

    gates = {
        "target_accuracy_pass": target_acc >= GATE_TARGET_ACC,
        "anti_overreach_pass": anti_overreach_rate >= GATE_ANTI_OVERREACH,
        "tier_accuracy_pass": tier_acc >= GATE_TIER_ACC,
        "p95_latency_pass": p95_ms < p95_limit,
        "live_coverage_pass": (live_calls_count >= math.ceil(total * 0.50)) if mode == "live" else True,
    }
    all_passed = all(gates.values())

    cache_hit_pct = (
        round((cached_tokens_sum / prompt_tokens_sum) * 100.0, 1)
        if prompt_tokens_sum > 0
        else 0.0
    )

    return {
        "stage": "stage1_intent_router",
        "mode": mode,
        "model": router._last_active_live_model if mode == "live" else "deterministic_stub",
        "dataset": dataset_path.name,
        "total_samples": total,
        "live_llm_calls": live_calls_count,
        "frozen_prefix_sha256": router.frozen_prefix_sha256,
        "metrics": {
            "target_accuracy": round(target_acc, 4),
            "target_accuracy_pct": round(target_acc * 100.0, 2),
            "target_hits": f"{target_hits}/{total}",
            "anti_overreach_rate": round(anti_overreach_rate, 4),
            "anti_overreach_pct": round(anti_overreach_rate * 100.0, 2),
            "overreach_violations": overreach_violations,
            "tier_accuracy": round(tier_acc, 4),
            "tier_accuracy_pct": round(tier_acc * 100.0, 2),
            "tier_hits": f"{tier_hits}/{total}",
            "p50_latency_ms": p50_ms,
            "p95_latency_ms": p95_ms,
            "max_latency_ms": max_ms,
            "p95_threshold_ms": p95_limit,
            "prompt_tokens_total": prompt_tokens_sum,
            "cached_tokens_total": cached_tokens_sum,
            "kv_cache_hit_pct": cache_hit_pct,
        },
        "gates": gates,
        "passed": all_passed,
        "failures": [r for r in item_results if not (r["target_ok"] and r["tier_ok"]) or r["overreach_violation"]],
        "results": item_results,
    }


def _format_human_summary(report: dict[str, Any]) -> str:
    m = report["metrics"]
    g = report["gates"]
    verdict = "PASS" if report["passed"] else "FAIL"
    lines = [
        f"=== MediaPilot Stage 1 Intent Eval ({report['mode'].upper()} · {report['model']}) ===",
        f"Dataset                : {report['dataset']} ({report['total_samples']} samples)",
        f"Frozen Prefix SHA-256  : {report['frozen_prefix_sha256'][:24]}...",
        f"1. Target Beat Acc     : {m['target_accuracy_pct']:6.2f}% ({m['target_hits']}) [Gate >= 95.0%] -> {'OK' if g['target_accuracy_pass'] else 'FAIL'}",
        f"2. Anti-Overreach Rate : {m['anti_overreach_pct']:6.2f}% (violations={m['overreach_violations']}) [Gate >= 98.0%] -> {'OK' if g['anti_overreach_pass'] else 'FAIL'}",
        f"3. 3-Tier Overall Acc  : {m['tier_accuracy_pct']:6.2f}% ({m['tier_hits']}) [Gate >= 90.0%] -> {'OK' if g['tier_accuracy_pass'] else 'FAIL'}",
        f"4. Latency p50 / p95   : {m['p50_latency_ms']} ms / {m['p95_latency_ms']} ms (max {m['max_latency_ms']} ms) [Gate p95 < {m['p95_threshold_ms']} ms] -> {'OK' if g['p95_latency_pass'] else 'FAIL'}",
    ]
    if report["mode"] == "live":
        lines.append(
            f"5. Implicit KV-Cache   : {m['kv_cache_hit_pct']}% ({m['cached_tokens_total']}/{m['prompt_tokens_total']} tok across {report['live_llm_calls']}/{report['total_samples']} live calls)"
        )
    lines.append(f"Overall Verdict        : {verdict}")
    if report["failures"]:
        lines.append("Mismatched Samples:")
        for f in report["failures"]:
            lines.append(
                f"  - {f['id']} ({f['category']}): beat exp={f['expected_beat_id']} got={f['predicted_beat_id']} | "
                f"tier exp={f['expected_tier']} got={f['predicted_tier']} | overreach={f['overreach_violation']}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Stage 1 Intent Golden Evaluation Gate")
    parser.add_argument("--mode", choices=("stub", "live"), default="stub")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--pause", type=float, default=3.2, help="Pause in seconds between live calls (Free Tier RPM pacing)")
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

#!/usr/bin/env python3
"""Live Multi-Turn Director KV-Cache & Tail Skill Verification (`evals/run_kv_cache_eval.py`).

Exercises the real production `PilotDirectorSession` (`backend/app/runtime/director_session.py`)
across a multi-turn conversation:
  - Turn 1: Warmup framing turn sending the frozen >= 4,096-token Director prefix + 6 sorted tools.
  - Turn 2: Appends `load_skill("owner_plain_speech")` at conversation tail + script rewrite prompt.
  - Turn 3: Appends `load_skill("cinema_pacing_cadence")` at conversation tail + pause/silence prompt.
  - (Optional extra turn if Free Tier best-effort replica routing missed Turn 2/3, up to `--max-turns`.)

Verifies:
  1. `prefix_sha256_immutable == True` across all turns (tail skills never mutate systemInstruction/tools).
  2. `prompt_tokens >= 4,096` on every turn (real wire-sent long prefix, zero dead code).
  3. `max_cached_tokens > 0` (real Gemini Implicit KV-Cache hit verified via `cachedContentTokenCount`).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.memory.store import MemoryStore  # noqa: E402
from app.runtime.director_session import PilotDirectorSession  # noqa: E402
from app.schemas import MemoryTier  # noqa: E402
from app.skills.registry import SkillRegistry  # noqa: E402

_TURN_PLAN: tuple[tuple[str | None, str], ...] = (
    (
        None,
        "第1轮导演立项：针对外贸装柜少了两板货、三张单据对不上账的场景，请用两句大白话定下前两镜叙事重心。",
    ),
    (
        "owner_plain_speech",
        "第2轮口播打磨：结合刚加载到对话尾部的 owner_plain_speech 专家规范，把『三张纸从来没对上过』改得更像老板在仓库现场算账。",
    ),
    (
        "cinema_pacing_cadence",
        "第3轮气口校准：结合刚加载到对话尾部的 cinema_pacing_cadence 规范，为第02镜标出转折停顿与差额揭晓前的静默时长。",
    ),
    (
        "a24_visual_slate",
        "第4轮画面复核：结合尾部加载的 a24_visual_slate 规范，用一句话确认第02镜暖黑画布与单行差额高亮构图。",
    ),
    (
        None,
        "第5轮收口：用一句话确认成片前两镜的叙事衔接与声画留白。",
    ),
)


def run_kv_cache_live_eval(
    *,
    min_turns: int = 3,
    max_turns: int = 5,
    model_override: str | None = None,
    pause_s: float = 2.0,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="mp-kv-eval-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        memory = MemoryStore(tmp_root / "memory")
        skills = SkillRegistry()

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
                "Live KV-cache eval requires GEMINI_DIRECTOR_API_KEY (or GEMINI_API_KEY) in ~/.mediapilot/.env."
            )

        session = PilotDirectorSession(
            settings=settings,
            skills=skills,
            pilot_soul_snapshot=memory.read(MemoryTier.SOUL).content,
        )
        boot_sha = session.director_prefix_sha256

        try:
            for idx in range(min(max_turns, len(_TURN_PLAN))):
                skill_id, prompt_text = _TURN_PLAN[idx]
                rec = session.run_live_turn(prompt_text, tail_skill_id=skill_id)
                # Stop at min_turns (3) once implicit cache hit is observed after tail skill append
                if (idx + 1) >= min_turns and any(r.cached_tokens > 0 for r in session.turn_records[1:]):
                    break
                if idx + 1 < min(max_turns, len(_TURN_PLAN)):
                    time.sleep(pause_s)

            records = [dataclasses.asdict(r) for r in session.turn_records]
            summary = session.telemetry_summary()
        finally:
            session.close()

    all_immutable = all(
        r["prefix_immutable"]
        and r["prefix_sha256_before"] == boot_sha
        and r["prefix_sha256_after"] == boot_sha
        for r in records
    )
    all_above_4k = all(r["prompt_tokens"] >= 4096 for r in records)
    post_warmup_hits = [r["cache_hit_pct"] for r in records[1:] if r["cached_tokens"] > 0]
    max_hit_pct = max(post_warmup_hits) if post_warmup_hits else 0.0
    max_cached_tok = max((r["cached_tokens"] for r in records[1:]), default=0)

    gates = {
        "min_3_turns_completed": len(records) >= min_turns,
        "prefix_sha256_immutable": all_immutable,
        "wire_prefix_ge_4096_tokens": all_above_4k,
        "tail_skills_loaded": len(summary["loaded_tail_skills"]) >= 2,  # type: ignore[arg-type]
        "implicit_cache_hit_observed": max_cached_tok > 0,
    }
    passed = all(gates.values())

    return {
        "stage": "stage1_director_kv_cache_h02",
        "mode": "live",
        "model": summary["active_model"],
        "director_prefix_sha256": boot_sha,
        "prefix_sha256_immutable": all_immutable,
        "turns_executed": len(records),
        "loaded_tail_skills": summary["loaded_tail_skills"],
        "prompt_tokens_total": summary["prompt_tokens_total"],
        "cached_tokens_total": summary["cached_tokens_total"],
        "post_warmup_avg_hit_pct": summary["avg_cache_hit_pct"],
        "max_turn_cache_hit_pct": max_hit_pct,
        "max_turn_cached_tokens": max_cached_tok,
        "gates": gates,
        "passed": passed,
        "turns": records,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Stage 1 Multi-Turn Director KV-Cache Live Verification")
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--pause", type=float, default=1.5)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_kv_cache_live_eval(model_override=args.model, pause_s=args.pause)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"=== MediaPilot Director Multi-Turn KV-Cache Live Eval ({report['model']}) ===")
    print(f"Director Prefix SHA-256  : {report['director_prefix_sha256'][:24]}... (immutable={report['prefix_sha256_immutable']})")
    print(f"Loaded Tail Skills       : {', '.join(report['loaded_tail_skills'])}")
    for t in report["turns"]:
        print(
            f"  Turn {t['turn_index']}: HTTP {t['http_status']} | {t['latency_ms']} ms | "
            f"prompt={t['prompt_tokens']} tok | cached={t['cached_tokens']} tok ({t['cache_hit_pct']}%) | "
            f"skills={t['loaded_tail_skills']}"
        )
    print(
        f"Post-Warmup Avg / Peak   : {report['post_warmup_avg_hit_pct']}% / {report['max_turn_cache_hit_pct']}% "
        f"(max cached={report['max_turn_cached_tokens']} tok)"
    )
    print(f"Overall Verdict          : {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

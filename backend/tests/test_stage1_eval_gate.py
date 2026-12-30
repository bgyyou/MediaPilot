"""Pytest gate verifying Stage 1's 35-sample Intent Golden Evaluation & Anti-Cheating Integrity Rules."""

from __future__ import annotations

import inspect
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import Settings  # noqa: E402
from app.core.state_dag import EpisodeDAGStore  # noqa: E402
from app.intent.router import StrongIntentRouter  # noqa: E402
from app.schemas import FocusContext  # noqa: E402
from evals.run_intent_eval import GATE_LIVE_COVERAGE, GATE_P95_LIVE_MS, run_evaluation  # noqa: E402


def test_intent_golden_35_stub_gate_meets_all_thresholds() -> None:
    report = run_evaluation(mode="stub")
    assert report["total_samples"] == 35
    assert GATE_LIVE_COVERAGE >= 0.85
    assert GATE_P95_LIVE_MS <= 3500.0
    metrics = report["metrics"]
    assert metrics["target_accuracy"] >= 0.95, f"Target accuracy below 95%: {report['failures']}"
    assert metrics["anti_overreach_rate"] >= 0.98, f"Anti-overreach below 98%: {report['failures']}"
    assert metrics["tier_accuracy"] >= 0.90, f"Tier accuracy below 90%: {report['failures']}"
    assert metrics["p95_latency_ms"] < 50.0, f"Stub p95 latency exceeded 50ms: {metrics['p95_latency_ms']}"
    assert report["passed"] is True


def test_router_integrity_zero_anchor_hint_and_honest_fallback_wall_latency(tmp_path: Path) -> None:
    """Guarantee zero `resolved_anchor_hint` prompt leakage and true elapsed wall_ms on fallback."""
    router_src = inspect.getsource(StrongIntentRouter.classify)
    assert "resolved_anchor_hint" not in router_src

    dag = EpisodeDAGStore(tmp_path / "cas", tmp_path / "episodes")
    ep, _ = dag.get_episode("ep-sample-ledger-01")
    synthetic_key = "A" + "Q." + "IntegrityTestKeyAbCdEfGhIjKlMnOpQrSt1234"
    settings = Settings(
        data_dir=tmp_path,
        gemini_director_api_key=synthetic_key,
        offline_mode=False,
        allow_live_network_llm=True,
    )
    router = StrongIntentRouter(settings)
    try:
        def _slow_failing_post(*_args: object, **_kwargs: object) -> object:
            time.sleep(0.06)
            raise TimeoutError("simulated slow network timeout")

        with patch.object(router._get_http_client(), "post", side_effect=_slow_failing_post):
            cls = router.classify(
                ep,
                FocusContext(active_stage="script", playback_sec=5.0),
                "把这句改短一半",
                force_live=True,
            )
        assert cls.used_live_llm is False
        # Fallback latency_ms MUST reflect true wall elapsed time (>= 100ms across retry), never 0.06ms!
        assert cls.latency_ms >= 100.0
        assert cls.fallback_error is not None
    finally:
        router.close()


def test_intent_eval_cli_stub_exits_zero() -> None:
    script = REPO_ROOT / "evals" / "run_intent_eval.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "stub"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI eval failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Overall Verdict          : PASS" in proc.stdout

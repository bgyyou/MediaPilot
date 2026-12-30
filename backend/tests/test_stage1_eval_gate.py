"""Pytest gate running Stage 1's 35-sample Intent Golden Evaluation (`evals/run_intent_eval.py --mode stub`)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.run_intent_eval import run_evaluation  # noqa: E402


def test_intent_golden_35_stub_gate_meets_all_thresholds() -> None:
    report = run_evaluation(mode="stub")
    assert report["total_samples"] == 35
    metrics = report["metrics"]
    assert metrics["target_accuracy"] >= 0.95, f"Target accuracy below 95%: {report['failures']}"
    assert metrics["anti_overreach_rate"] >= 0.98, f"Anti-overreach below 98%: {report['failures']}"
    assert metrics["tier_accuracy"] >= 0.90, f"Tier accuracy below 90%: {report['failures']}"
    assert metrics["p95_latency_ms"] < 50.0, f"Stub p95 latency exceeded 50ms: {metrics['p95_latency_ms']}"
    assert report["passed"] is True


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
    assert "Overall Verdict        : PASS" in proc.stdout

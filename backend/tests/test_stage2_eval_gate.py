"""Pytest regression gate for Stage 2's 20-question RAG & Faithfulness Golden Benchmark."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.run_rag_eval import (  # noqa: E402
    DEFAULT_DATASET,
    GATE_AB_VAULT_WIN_RATE,
    GATE_CROSS_INDUSTRY_RECALL_TOP3,
    GATE_LEDGER_FAITHFULNESS,
    GATE_MAX_CONTAMINATION,
    GATE_PARENT_INTEGRITY,
    run_rag_evaluation,
)
from scripts.secret_guard import scan_file  # noqa: E402


def test_stage2_hard_gate_constants_never_lowered_and_dataset_sanitized() -> None:
    assert GATE_PARENT_INTEGRITY == 1.00
    assert GATE_MAX_CONTAMINATION == 0.00
    assert GATE_CROSS_INDUSTRY_RECALL_TOP3 >= 0.85
    assert GATE_LEDGER_FAITHFULNESS == 1.00
    assert GATE_AB_VAULT_WIN_RATE >= 0.75

    assert DEFAULT_DATASET.is_file()
    findings = scan_file(DEFAULT_DATASET, repo_root=REPO_ROOT)
    assert findings == [], f"Privacy/secret findings in golden dataset: {findings}"

    payload = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    assert len(payload["retrieval_golden_20"]) == 20
    assert len(payload["ab_lift_scenarios_10"]) == 10


def test_rag_golden_20_stub_gate_passes_all_thresholds() -> None:
    report, ab_report = run_rag_evaluation(mode="stub")
    assert ab_report is None
    m = report["metrics"]
    assert m["parent_untruncated_rate"] == 1.0, f"Parent truncation detected: {report}"
    assert m["contamination_rate"] == 0.0, f"Cross-pack or redline leak detected: {report}"
    assert m["cross_industry_top3_recall"] >= 0.85, f"Recall below 85%: {report['missed_recall_queries']}"
    assert m["ledger_faithfulness_rate"] == 1.0, f"Faithfulness violation: {report['faithfulness_cases']}"
    assert report["passed"] is True


def test_rag_eval_cli_stub_exits_zero() -> None:
    script = REPO_ROOT / "evals" / "run_rag_eval.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "stub"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"RAG stub CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Overall Verdict             : PASS" in proc.stdout

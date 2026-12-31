"""Pytest regression gate for Stage 3's 15-item Script Compliance/Rewrite & 4-Beat Voice Mastering Golden Benchmark."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.run_stage3_eval import (  # noqa: E402
    DEFAULT_DATASET,
    GATE_BLIND_REWRITE_WIN_RATE,
    GATE_LUFS_TARGET,
    GATE_LUFS_TOLERANCE,
    GATE_MAX_ASR_CER,
    GATE_REDLINE_RECALL,
    GATE_TRUE_PEAK_MAX_DBFS,
    GATE_UNCHANGED_CAS_HIT_RATE,
    run_stage3_evaluation,
)
from scripts.secret_guard import scan_file  # noqa: E402


def test_stage3_hard_gate_constants_never_lowered_and_dataset_sanitized() -> None:
    assert GATE_REDLINE_RECALL == 1.00
    assert GATE_BLIND_REWRITE_WIN_RATE >= 0.85
    assert GATE_LUFS_TARGET == -14.0
    assert GATE_LUFS_TOLERANCE <= 0.5
    assert GATE_TRUE_PEAK_MAX_DBFS <= -1.0
    assert GATE_MAX_ASR_CER <= 0.03
    assert GATE_UNCHANGED_CAS_HIT_RATE == 1.00

    assert DEFAULT_DATASET.is_file()
    findings = scan_file(DEFAULT_DATASET, repo_root=REPO_ROOT)
    assert findings == [], f"Privacy/secret findings in Stage 3 golden dataset: {findings}"

    runner_path = REPO_ROOT / "evals" / "run_stage3_eval.py"
    runner_findings = scan_file(runner_path, repo_root=REPO_ROOT)
    assert runner_findings == [], f"Privacy/secret findings in Stage 3 runner: {runner_findings}"

    runner_text = runner_path.read_text(encoding="utf-8")
    assert "hf-v3-cache" not in runner_text.lower(), "Public eval runner must contain zero hardcoded local cache paths"

    payload = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    assert len(payload["compliance_and_rewrite_15"]) == 15
    ab_count = sum(1 for item in payload["compliance_and_rewrite_15"] if item.get("blind_ab_eval"))
    assert ab_count == 10

    script_4 = payload["standard_4beat_script"]
    assert len(script_4["beats"]) == 4
    combined_spoken = " ".join(b["spoken_text"] for b in script_4["beats"])
    for term in ("AI Agent", "ROI", "SKU", "装柜对账", "PAUSE 0.4S", "SILENCE 0.9S"):
        assert term in combined_spoken, f"Missing required term/marker '{term}' in 4-beat golden script"


def test_stage3_golden_eval_stub_passes_all_five_gates() -> None:
    report = run_stage3_evaluation(mode="stub")
    assert report["passed"] is True, f"Stage 3 stub eval failed: {json.dumps(report['gates'], indent=2)}"
    m = report["metrics"]
    assert m["redline_recall_rate"] == 1.0
    assert m["false_positives_on_clean"] == 0
    assert m["blind_ab_win_rate"] >= 0.85
    assert m["blind_ab_slot_a_plain"] == 5 and m["blind_ab_slot_b_plain"] == 5
    assert m["rewrite_residual_jargon_cases"] == 0
    assert all(-14.5 <= v <= -13.5 for v in m["beats_lufs_values"])
    assert all(tp <= -1.0 for tp in m["beats_true_peak_dbfs"])
    assert m["asr_aggregate_cer"] < 0.03
    assert m["unchanged_beats_cas_hit_rate"] == 1.0
    assert m["hotfix_provider_calls_delta"] == 1
    assert m["timecode_ripple_exact"] is True


def test_stage3_eval_cli_stub_exits_zero() -> None:
    script = REPO_ROOT / "evals" / "run_stage3_eval.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "stub"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Stage 3 stub CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Overall Verdict             : PASS" in proc.stdout

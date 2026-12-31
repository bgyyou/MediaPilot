"""Pytest regression gate for Stage 4 Visual Factory, 30fps Capture, HyperFrames & Specialist Isolation Golden Suite."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evals.run_stage4_eval import (  # noqa: E402
    DEFAULT_DATASET,
    GATE_CODEC,
    GATE_FPS_TARGET,
    GATE_FPS_TOLERANCE,
    GATE_HEIGHT,
    GATE_MAX_BLACK_SEGMENTS,
    GATE_MIN_HYPERFRAMES_MOTION_DIFF,
    GATE_MIN_REDACTED_COUNT,
    GATE_PIX_FMT,
    GATE_SPECIALIST_MAX_BYTES,
    GATE_WIDTH,
    run_stage4_evaluation,
)
from scripts.secret_guard import scan_file  # noqa: E402


def test_stage4_hard_gate_constants_and_zero_leak_hygiene() -> None:
    assert GATE_WIDTH == 1080
    assert GATE_HEIGHT == 1920
    assert GATE_FPS_TARGET == 30.0
    assert GATE_FPS_TOLERANCE <= 0.5
    assert GATE_CODEC == "h264"
    assert GATE_PIX_FMT == "yuv420p"
    assert GATE_MAX_BLACK_SEGMENTS == 0
    assert GATE_MIN_HYPERFRAMES_MOTION_DIFF >= 0.30
    assert GATE_MIN_REDACTED_COUNT >= 3
    assert GATE_SPECIALIST_MAX_BYTES == 300

    assert DEFAULT_DATASET.is_file()
    assert scan_file(DEFAULT_DATASET, repo_root=REPO_ROOT) == []

    runner_path = REPO_ROOT / "evals" / "run_stage4_eval.py"
    assert scan_file(runner_path, repo_root=REPO_ROOT) == []

    # Never hardcode local D:/hf-v3-cache path in public evals or dataset
    assert "hf-v3-cache" not in runner_path.read_text(encoding="utf-8").lower()
    assert "hf-v3-cache" not in DEFAULT_DATASET.read_text(encoding="utf-8").lower()

    payload = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    assert len(payload["hyperframes_cinematic_beats"]) >= 2
    assert len(payload["five_channel_matrix"]) == 5
    assert len(payload["specialist_isolation_cases"]) == 2


def test_stage4_golden_eval_stub_passes_all_five_gates() -> None:
    report = run_stage4_evaluation(mode="stub")
    assert report["passed"] is True, f"Stage 4 stub eval failed: {json.dumps(report['gates'], indent=2)}"
    m = report["metrics"]
    assert m["capture_dim"] == "1080x1920"
    assert abs(float(m["capture_fps"]) - 30.0) <= 0.5
    assert m["capture_codec"] == "h264"
    assert m["capture_pix_fmt"] == "yuv420p"
    assert m["capture_black_segments"] == 0
    assert m["capture_redacted_count"] >= 3
    assert m["hyperframes_beats_rendered"] >= 2
    assert m["five_channels_verified"] == 5
    assert m["specialist_max_payload_bytes"] < 300


def test_stage4_eval_cli_stub_exits_zero() -> None:
    script = REPO_ROOT / "evals" / "run_stage4_eval.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--mode", "stub"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Stage 4 stub CLI failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "Overall Verdict             : PASS" in proc.stdout

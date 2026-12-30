"""Ensure backend package root is importable and unit tests default to deterministic offline mode."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture(autouse=True)
def _default_offline_unit_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent implicit unit tests from making live external LLM calls against host ~/.mediapilot/.env.

    Tests that explicitly verify `PiRpcRuntimeBridge` pass `Settings(..., runtime_bridge_mode="pi_rpc")`.
    """
    monkeypatch.setenv("MEDIAPILOT_OFFLINE", "1")

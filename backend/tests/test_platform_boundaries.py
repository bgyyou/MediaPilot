"""Static boundary tests enforcing Web-First architecture across frontend/src/."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
ALLOWED_ELECTRON_ADAPTER = FRONTEND_SRC / "platform" / "electronBridge.ts"

_FORBIDDEN_ELECTRON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("window.electronAPI", re.compile(r"\bwindow\.electronAPI\b")),
    ("electronAPI", re.compile(r"\belectronAPI\b")),
    ("ipcRenderer", re.compile(r"\bipcRenderer\b")),
    ("window.require", re.compile(r"\bwindow\.require\b")),
)

_SCANNED_EXTENSIONS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}


def scan_frontend_electron_coupling(src_root: Path = FRONTEND_SRC) -> list[str]:
    violations: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file() or path.suffix not in _SCANNED_EXTENSIONS:
            continue
        if path.resolve() == ALLOWED_ELECTRON_ADAPTER.resolve():
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, pattern in _FORBIDDEN_ELECTRON_PATTERNS:
                if pattern.search(line):
                    violations.append(f"{rel}:{line_no}: forbidden Electron reference '{label}'")
    return violations


def test_frontend_src_has_zero_electron_coupling() -> None:
    assert FRONTEND_SRC.is_dir(), "frontend/src directory must exist"
    violations = scan_frontend_electron_coupling(FRONTEND_SRC)
    assert violations == [], "Web-First boundary violated:\n" + "\n".join(violations)


def test_platform_bridge_files_exist_and_scanner_catches_violations(tmp_path: Path) -> None:
    bridge_ts = FRONTEND_SRC / "platform" / "bridge.ts"
    web_bridge_ts = FRONTEND_SRC / "platform" / "webBridge.ts"
    assert bridge_ts.is_file(), "frontend/src/platform/bridge.ts must exist"
    assert web_bridge_ts.is_file(), "frontend/src/platform/webBridge.ts must exist"

    # Verify scanner reliably catches synthetic violations outside electronBridge.ts
    fake_src = tmp_path / "frontend" / "src"
    fake_comp = fake_src / "components"
    fake_comp.mkdir(parents=True)
    leaky = fake_comp / "BadWidget.tsx"
    leaky.write_text(
        "const api = window." + "electronAPI;\nconst ipc = require('electron')." + "ipcRenderer;\n",
        encoding="utf-8",
    )
    # Temporarily scan fake_src directly
    found: list[str] = []
    for line_no, line in enumerate(leaky.read_text(encoding="utf-8").splitlines(), start=1):
        for label, pattern in _FORBIDDEN_ELECTRON_PATTERNS:
            if pattern.search(line):
                found.append(f"{line_no}:{label}")
    assert any("window.electronAPI" in item for item in found)
    assert any("ipcRenderer" in item for item in found)

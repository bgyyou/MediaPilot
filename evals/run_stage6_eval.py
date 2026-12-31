#!/usr/bin/env python3
"""Stage 6 Deterministic Evaluation Gate (`evals/run_stage6_eval.py`).

Offline-verifies every Stage 6 gate with zero network calls:
  Gate 1: Reference MP4 style-DNA extraction persists dual knowledge docs
          (`visual_rhythm_dna` + `viral_scripts`) and `{data_dir}/style_dna/{dna_id}.json`.
  Gate 2: Style clone `apply` rebuilds shot-count-matched beats from pack facts + topic title
          without copying the reference transcript, and re-applies to an existing episode.
  Gate 3: Optional `MEDIAPILOT_SESSION_TOKEN` guard returns 401 without the session header
          and 200 with it, while leaving `/healthz` open.
  Gate 4: Thin Electron shell stays strictly under 400 physical LOC (main.ts + preload.ts)
          with exact devDependencies and the 3 required IPC channels.
  Gate 5: `frontend/src/` has zero forbidden Electron references outside
          `frontend/src/platform/electronBridge.ts`, and `bridge.ts` wires the runtime switch.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings  # noqa: E402
from app.knowledge.parent_store import ParentStore  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import utc_now_iso  # noqa: E402

FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
DESKTOP_DIR = REPO_ROOT / "desktop"
ALLOWED_ELECTRON_ADAPTER = FRONTEND_SRC / "platform" / "electronBridge.ts"

_FORBIDDEN_ELECTRON_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("window.electronAPI", re.compile(r"\bwindow\.electronAPI\b")),
    ("electronAPI", re.compile(r"\belectronAPI\b")),
    ("ipcRenderer", re.compile(r"\bipcRenderer\b")),
    ("window.require", re.compile(r"\bwindow\.require\b")),
)
_SCANNED_EXTENSIONS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}


def _build_client(work_dir: Path) -> tuple[TestClient, Settings]:
    settings = Settings(
        data_dir=work_dir / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    app = create_app(data_dir=settings.data_dir, settings=settings)
    return TestClient(app), settings


def _extract_stub(client: TestClient, filename: str = "eval_reference.mp4") -> dict:
    response = client.post(
        "/api/v1/style-dna/extract",
        files={"file": (filename, b"stage6-eval-offline-payload", "video/mp4")},
        data={"pack_id": "fde_enterprise", "mode": "stub"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def run_eval(mode: str, out_dir: Path) -> dict:
    work_dir = out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    # ---- GATE 1: Style-DNA extract dual-ingest + persistence ----
    client, settings = _build_client(work_dir)
    profile = _extract_stub(client)
    parent_store = ParentStore(settings.knowledge_packs_dir)
    dna_doc = parent_store.get_document(
        profile["dna_doc_id"], pack_id="fde_enterprise", category="visual_rhythm_dna"
    )
    script_doc = parent_store.get_document(
        profile["script_doc_id"], pack_id="fde_enterprise", category="viral_scripts"
    )
    profile_file = settings.data_dir / "style_dna" / f"{profile['dna_id']}.json"
    repeat_profile = _extract_stub(client)

    live_probe: dict[str, object] = {"requested": mode == "live", "ran": False, "ok": True}
    if mode == "live" and shutil.which("ffmpeg") and shutil.which("ffprobe"):
        sample = work_dir / "eval_live_probe.mp4"
        gen = subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=2:size=128x128:rate=10",
                "-pix_fmt",
                "yuv420p",
                "-y",
                str(sample),
            ],
            capture_output=True,
            timeout=60,
            check=False,
        )
        if gen.returncode == 0 and sample.is_file():
            live_resp = client.post(
                "/api/v1/style-dna/extract",
                files={"file": ("eval_live_probe.mp4", sample.read_bytes(), "video/mp4")},
                data={"pack_id": "fde_enterprise", "mode": "auto"},
            )
            live_body = live_resp.json() if live_resp.status_code == 200 else {}
            live_probe.update(
                {
                    "ran": True,
                    "ok": live_resp.status_code == 200
                    and live_body.get("extraction_mode") == "ffmpeg_live",
                    "extraction_mode": live_body.get("extraction_mode"),
                }
            )

    g1_pass = (
        profile["extraction_mode"] == "deterministic_stub"
        and profile["dominant_color_temp"] == "warm"
        and abs(profile["subtitle_area_ratio"] - 0.14) < 1e-6
        and abs(profile["duration_sec"] - 36.0) < 1e-6
        and 4 <= profile["shot_count"] <= 6
        and len(dna_doc.structured_meta.get("shot_intervals", [])) == profile["shot_count"]
        and script_doc.full_text == profile["full_transcript"]
        and profile_file.is_file()
        and repeat_profile["dna_id"] == profile["dna_id"]
        and repeat_profile["shot_intervals"] == profile["shot_intervals"]
        and bool(live_probe["ok"])
    )

    # ---- GATE 2: Style clone apply (no transcript copy, shot count match) ----
    apply_resp = client.post(
        f"/api/v1/style-dna/{profile['dna_id']}/apply",
        json={"topic_title": "装箱单与出库回执差额复盘", "pack_id": "fde_enterprise"},
    )
    apply_body = apply_resp.json() if apply_resp.status_code == 200 else {}
    episode_detail = apply_body.get("episode_detail", {}) or {}
    episode = episode_detail.get("episode", {}) or {}
    beats = episode.get("beats", []) or []
    transcript_lines = [
        str(seg.get("text", "")).strip()
        for seg in profile["transcript_segments"]
        if str(seg.get("text", "")).strip()
    ]
    joined_beats = "\n".join(str(b.get("spoken_text", "")) for b in beats)
    no_copy = all(line not in joined_beats for line in transcript_lines) and all(
        str(b.get("spoken_text", "")).strip() not in profile["full_transcript"] for b in beats
    )

    update_resp = client.post(
        f"/api/v1/style-dna/{profile['dna_id']}/apply",
        json={
            "topic_title": "月底核单人工复核复盘",
            "pack_id": "fde_enterprise",
            "episode_id": episode.get("episode_id"),
        },
    )
    update_body = update_resp.json() if update_resp.status_code == 200 else {}
    updated_rev = (
        update_body.get("episode_detail", {}).get("current_revision", {}).get("rev_number", 0)
    )
    base_rev = episode_detail.get("current_revision", {}).get("rev_number", 0)
    missing_resp = client.post(
        "/api/v1/style-dna/dna_ffffffffff/apply", json={"topic_title": "不存在的配方"}
    )

    g2_pass = (
        apply_resp.status_code == 200
        and len(beats) == profile["shot_count"]
        and apply_body.get("applied_theme") == profile["recommended_theme"]
        and apply_body.get("applied_pace") == profile["recommended_pace"]
        and episode.get("visual_theme") == profile["recommended_theme"]
        and episode.get("pace_preset") == profile["recommended_pace"]
        and "装箱单与出库回执差额复盘" in joined_beats
        and no_copy
        and update_resp.status_code == 200
        and updated_rev == base_rev + 1
        and missing_resp.status_code == 404
    )

    # ---- GATE 3: Optional session-token middleware ----
    guard_work = out_dir / "work_guard"
    guard_work.mkdir(parents=True, exist_ok=True)
    guard_client, _ = _build_client(guard_work)
    previous_token = os.environ.pop("MEDIAPILOT_SESSION_TOKEN", None)
    try:
        open_status = guard_client.get("/api/v1/packs").status_code
        token = "stage6-eval-session-token"
        os.environ["MEDIAPILOT_SESSION_TOKEN"] = token
        unauthorized = guard_client.get("/api/v1/packs").status_code
        wrong = guard_client.get(
            "/api/v1/packs", headers={"X-MediaPilot-Session": "not-the-token"}
        ).status_code
        authorized = guard_client.get(
            "/api/v1/packs", headers={"X-MediaPilot-Session": token}
        ).status_code
        health_open = guard_client.get("/healthz").status_code
    finally:
        os.environ.pop("MEDIAPILOT_SESSION_TOKEN", None)
        if previous_token is not None:
            os.environ["MEDIAPILOT_SESSION_TOKEN"] = previous_token

    g3_pass = (
        open_status == 200
        and unauthorized == 401
        and wrong == 401
        and authorized == 200
        and health_open == 200
    )

    # ---- GATE 4: Thin Electron shell LOC budget ----
    main_ts = DESKTOP_DIR / "main.ts"
    preload_ts = DESKTOP_DIR / "preload.ts"
    package_json = DESKTOP_DIR / "package.json"
    tsconfig_json = DESKTOP_DIR / "tsconfig.json"
    main_loc = len(main_ts.read_text(encoding="utf-8").splitlines()) if main_ts.is_file() else 9999
    preload_loc = len(preload_ts.read_text(encoding="utf-8").splitlines()) if preload_ts.is_file() else 9999
    shell_loc = main_loc + preload_loc
    pkg = json.loads(package_json.read_text(encoding="utf-8")) if package_json.is_file() else {}
    ts_cfg = json.loads(tsconfig_json.read_text(encoding="utf-8")) if tsconfig_json.is_file() else {}
    main_src = main_ts.read_text(encoding="utf-8") if main_ts.is_file() else ""
    preload_src = preload_ts.read_text(encoding="utf-8") if preload_ts.is_file() else ""
    required_channels = (
        "mp:pick-directory",
        "mp:check-screen-permission",
        "mp:reveal-in-file-manager",
    )
    g4_pass = (
        main_ts.is_file()
        and preload_ts.is_file()
        and package_json.is_file()
        and tsconfig_json.is_file()
        and shell_loc < 400
        and set((pkg.get("devDependencies") or {}).keys()) == {"electron", "typescript", "@types/node"}
        and {"typecheck", "build", "start"} <= set((pkg.get("scripts") or {}).keys())
        and ts_cfg.get("compilerOptions", {}).get("target") == "ES2022"
        and ts_cfg.get("compilerOptions", {}).get("module") == "CommonJS"
        and ts_cfg.get("compilerOptions", {}).get("strict") is True
        and "randomBytes(24)" in main_src
        and "MEDIAPILOT_SESSION_TOKEN" in main_src
        and "X-MediaPilot-Session" in main_src
        and "contextIsolation: true" in main_src
        and "nodeIntegration: false" in main_src
        and all(ch in main_src and ch in preload_src for ch in required_channels)
        and "contextBridge.exposeInMainWorld('electronAPI'" in preload_src
    )

    # ---- GATE 5: Web-First frontend boundary ----
    violations: list[str] = []
    for path in sorted(FRONTEND_SRC.rglob("*")):
        if not path.is_file() or path.suffix not in _SCANNED_EXTENSIONS:
            continue
        if path.resolve() == ALLOWED_ELECTRON_ADAPTER.resolve():
            continue
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(REPO_ROOT).as_posix()
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, pattern in _FORBIDDEN_ELECTRON_PATTERNS:
                if pattern.search(line):
                    violations.append(f"{rel}:{line_no}: {label}")

    adapter_ok = ALLOWED_ELECTRON_ADAPTER.is_file() and (
        "isElectronRuntime" in ALLOWED_ELECTRON_ADAPTER.read_text(encoding="utf-8")
    )
    bridge_src = (
        (FRONTEND_SRC / "platform" / "bridge.ts").read_text(encoding="utf-8")
        if (FRONTEND_SRC / "platform" / "bridge.ts").is_file()
        else ""
    )
    g5_pass = adapter_ok and violations == [] and "isElectronRuntime() ? electronBridge : webBridge" in bridge_src

    gates = {
        "gate1_style_dna_extract_dual_ingest": g1_pass,
        "gate2_style_clone_apply_no_copy": g2_pass,
        "gate3_session_token_guard": g3_pass,
        "gate4_desktop_shell_loc_budget": g4_pass,
        "gate5_web_first_boundary": g5_pass,
    }
    report = {
        "mode": mode,
        "timestamp": utc_now_iso(),
        "all_passed": all(gates.values()),
        "passed_count": sum(1 for v in gates.values() if v),
        "total_gates": len(gates),
        "gates": gates,
        "style_dna": {
            "dna_id": profile["dna_id"],
            "shot_count": profile["shot_count"],
            "avg_shot_sec": profile["avg_shot_sec"],
            "duration_sec": profile["duration_sec"],
            "dominant_color_temp": profile["dominant_color_temp"],
            "subtitle_area_ratio": profile["subtitle_area_ratio"],
            "recommended_theme": profile["recommended_theme"],
            "recommended_pace": profile["recommended_pace"],
            "dna_doc_id": profile["dna_doc_id"],
            "script_doc_id": profile["script_doc_id"],
            "extraction_mode": profile["extraction_mode"],
            "live_probe": live_probe,
        },
        "style_clone": {
            "episode_id": episode.get("episode_id"),
            "beat_count": len(beats),
            "applied_theme": apply_body.get("applied_theme"),
            "applied_pace": apply_body.get("applied_pace"),
            "base_rev": base_rev,
            "updated_rev": updated_rev,
        },
        "session_guard": {
            "without_env": open_status,
            "missing_header": unauthorized,
            "wrong_header": wrong,
            "valid_header": authorized,
            "healthz": health_open,
        },
        "desktop_shell": {
            "main_ts_loc": main_loc,
            "preload_ts_loc": preload_loc,
            "total_loc": shell_loc,
            "loc_budget": 400,
            "dev_dependencies": sorted((pkg.get("devDependencies") or {}).keys()),
        },
        "web_boundary": {
            "violations": violations,
            "electron_bridge_adapter": str(
                ALLOWED_ELECTRON_ADAPTER.relative_to(REPO_ROOT).as_posix()
            ),
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"stage6_eval_{mode}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Stage 6 Evaluation Gate")
    parser.add_argument("--mode", choices=["stub", "live"], default="stub")
    parser.add_argument("--out-dir", type=str, default="")
    args = parser.parse_args()

    out_dir = (
        Path(args.out_dir).resolve()
        if args.out_dir
        else Path(tempfile.gettempdir()) / f"mp-stage6-eval-{args.mode}"
    )
    rep = run_eval(args.mode, out_dir)
    print(
        json.dumps(
            {
                "mode": rep["mode"],
                "passed": f"{rep['passed_count']}/{rep['total_gates']}",
                "gates": rep["gates"],
                "desktop_shell_total_loc": rep["desktop_shell"]["total_loc"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if rep["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

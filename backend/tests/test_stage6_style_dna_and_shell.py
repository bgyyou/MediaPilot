"""Stage 6 acceptance tests: style-DNA extraction/apply, session-token guard, thin Electron shell budget."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.knowledge.parent_store import ParentStore
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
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


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    app = create_app(data_dir=settings.data_dir, settings=settings)
    return TestClient(app), settings


def _upload_stub(client: TestClient, filename: str = "ref_warehouse.mp4", pack_id: str = "fde_enterprise") -> dict:
    response = client.post(
        "/api/v1/style-dna/extract",
        files={"file": (filename, b"stub-mp4-payload-for-offline-gate", "video/mp4")},
        data={"pack_id": pack_id, "mode": "stub"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_extract_persists_dual_knowledge_docs_and_profile_file(tmp_path: Path) -> None:
    client, settings = _make_client(tmp_path)
    profile = _upload_stub(client)

    assert profile["extraction_mode"] == "deterministic_stub"
    assert profile["dominant_color_temp"] == "warm"
    assert profile["subtitle_area_ratio"] == pytest.approx(0.14)
    assert profile["duration_sec"] == pytest.approx(36.0)
    assert 4 <= profile["shot_count"] <= 6
    assert len(profile["shot_intervals"]) == profile["shot_count"]
    assert profile["dna_id"].startswith("dna_")

    intervals = profile["shot_intervals"]
    assert intervals[0]["start_sec"] == pytest.approx(0.0)
    assert intervals[-1]["end_sec"] == pytest.approx(36.0)
    for idx, interval in enumerate(intervals, start=1):
        assert interval["index"] == idx
        assert interval["duration_sec"] == pytest.approx(
            interval["end_sec"] - interval["start_sec"], abs=0.02
        )
    assert sum(i["duration_sec"] for i in intervals) == pytest.approx(36.0, abs=0.05)

    # Dual knowledge vault persistence: category 5 (visual_rhythm_dna) + category 1 (viral_scripts)
    parent_store = ParentStore(settings.knowledge_packs_dir)
    dna_doc = parent_store.get_document(
        profile["dna_doc_id"], pack_id="fde_enterprise", category="visual_rhythm_dna"
    )
    script_doc = parent_store.get_document(
        profile["script_doc_id"], pack_id="fde_enterprise", category="viral_scripts"
    )
    assert dna_doc.doc_id == profile["dna_doc_id"]
    assert dna_doc.structured_meta["dna_id"] == profile["dna_id"]
    assert dna_doc.structured_meta["shot_count"] == profile["shot_count"]
    assert len(dna_doc.structured_meta["shot_intervals"]) == profile["shot_count"]
    assert script_doc.full_text == profile["full_transcript"]
    assert script_doc.structured_meta["dna_id"] == profile["dna_id"]

    # Persisted profile JSON under {data_dir}/style_dna/{dna_id}.json
    profile_path = settings.data_dir / "style_dna" / f"{profile['dna_id']}.json"
    assert profile_path.is_file()
    stored = json.loads(profile_path.read_text(encoding="utf-8"))
    assert stored["dna_id"] == profile["dna_id"]
    assert stored["dna_doc_id"] == profile["dna_doc_id"]

    # Deterministic repeat extraction of the same filename/pack
    again = _upload_stub(client)
    assert again["dna_id"] == profile["dna_id"]
    assert again["shot_intervals"] == profile["shot_intervals"]
    assert again["avg_shot_sec"] == profile["avg_shot_sec"]


def test_apply_rebuilds_beats_from_pack_facts_without_copying_reference_transcript(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    profile = _upload_stub(client)

    response = client.post(
        f"/api/v1/style-dna/{profile['dna_id']}/apply",
        json={"topic_title": "车间插单改数对不上装箱单", "pack_id": "fde_enterprise"},
    )
    assert response.status_code == 200, response.text
    applied = response.json()

    assert applied["dna_id"] == profile["dna_id"]
    assert applied["applied_theme"] == profile["recommended_theme"]
    assert applied["applied_pace"] == profile["recommended_pace"]

    detail = applied["episode_detail"]
    episode = detail["episode"]
    beats = episode["beats"]
    assert len(beats) == profile["shot_count"]
    assert episode["visual_theme"] == profile["recommended_theme"]
    assert episode["pace_preset"] == profile["recommended_pace"]
    assert detail["current_revision"]["rev_number"] >= 1
    assert len(detail["revisions"]) == detail["current_revision"]["rev_number"]

    # Beat count/durations follow the extracted shot intervals
    for beat, interval in zip(beats, profile["shot_intervals"], strict=True):
        assert beat["duration_sec"] == pytest.approx(interval["duration_sec"], abs=0.5)
        assert beat["pace_preset"] == profile["recommended_pace"]

    # Copy MUST be grounded in topic title + pack facts, never lifted from the reference transcript
    transcript_texts = [
        str(seg.get("text", "")).strip()
        for seg in profile["transcript_segments"]
        if str(seg.get("text", "")).strip()
    ]
    full_transcript = profile["full_transcript"]
    joined_beats = "\n".join(b["spoken_text"] for b in beats)
    assert "车间插单改数对不上装箱单" in joined_beats
    for ref_line in transcript_texts:
        assert ref_line not in joined_beats
    for beat in beats:
        spoken = beat["spoken_text"].strip()
        assert spoken
        assert spoken not in full_transcript

    # Unknown dna_id -> 404
    missing = client.post(
        "/api/v1/style-dna/dna_ffffffffff/apply",
        json={"topic_title": "不存在的风格配方"},
    )
    assert missing.status_code == 404

    # Existing episode update path creates a new revision
    updated = client.post(
        f"/api/v1/style-dna/{profile['dna_id']}/apply",
        json={
            "topic_title": "批发档口月底核单复盘",
            "pack_id": "fde_enterprise",
            "episode_id": episode["episode_id"],
        },
    )
    assert updated.status_code == 200, updated.text
    updated_detail = updated.json()["episode_detail"]
    assert updated_detail["episode"]["episode_id"] == episode["episode_id"]
    assert updated_detail["current_revision"]["rev_number"] == detail["current_revision"]["rev_number"] + 1
    assert updated_detail["episode"]["title"] == "批发档口月底核单复盘"


def test_session_token_middleware_enforces_401_and_200(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    monkeypatch.delenv("MEDIAPILOT_SESSION_TOKEN", raising=False)
    app = create_app(data_dir=settings.data_dir, settings=settings)
    client = TestClient(app)

    assert client.get("/api/v1/packs").status_code == 200
    assert client.get("/healthz").status_code == 200

    token = "stage6-test-session-token"
    monkeypatch.setenv("MEDIAPILOT_SESSION_TOKEN", token)

    assert client.get("/api/v1/packs").status_code == 401
    assert client.get("/api/v1/packs", headers={"X-MediaPilot-Session": "wrong-token"}).status_code == 401
    assert client.get("/api/v1/packs", headers={"X-MediaPilot-Session": token}).status_code == 200
    assert client.get("/healthz").status_code == 200


def test_desktop_shell_files_and_loc_budget() -> None:
    main_ts = DESKTOP_DIR / "main.ts"
    preload_ts = DESKTOP_DIR / "preload.ts"
    package_json = DESKTOP_DIR / "package.json"
    tsconfig = DESKTOP_DIR / "tsconfig.json"
    for path in (main_ts, preload_ts, package_json, tsconfig):
        assert path.is_file(), f"missing desktop shell file: {path}"

    main_loc = len(main_ts.read_text(encoding="utf-8").splitlines())
    preload_loc = len(preload_ts.read_text(encoding="utf-8").splitlines())
    assert main_loc + preload_loc < 400, f"desktop shell too large: {main_loc} + {preload_loc} LOC"

    pkg = json.loads(package_json.read_text(encoding="utf-8"))
    assert set(pkg["devDependencies"].keys()) == {"electron", "typescript", "@types/node"}
    assert {"typecheck", "build", "start"} <= set(pkg["scripts"].keys())
    assert pkg.get("dependencies") is None

    ts_cfg = json.loads(tsconfig.read_text(encoding="utf-8"))
    compiler = ts_cfg["compilerOptions"]
    assert compiler["target"] == "ES2022"
    assert compiler["module"] == "CommonJS"
    assert compiler["outDir"] == "dist"
    assert compiler["strict"] is True
    assert compiler["skipLibCheck"] is True

    main_src = main_ts.read_text(encoding="utf-8")
    assert "createServer" in main_src and "randomBytes(24)" in main_src
    assert "MEDIAPILOT_SESSION_TOKEN" in main_src
    assert "X-MediaPilot-Session" in main_src
    assert "contextIsolation: true" in main_src and "nodeIntegration: false" in main_src
    for channel in ("mp:pick-directory", "mp:check-screen-permission", "mp:reveal-in-file-manager"):
        assert channel in main_src
        assert channel in preload_ts.read_text(encoding="utf-8")

    preload_src = preload_ts.read_text(encoding="utf-8")
    assert "contextBridge.exposeInMainWorld('electronAPI'" in preload_src


def test_frontend_src_has_zero_electron_references_outside_bridge() -> None:
    assert ALLOWED_ELECTRON_ADAPTER.is_file(), "frontend/src/platform/electronBridge.ts must exist"
    adapter_src = ALLOWED_ELECTRON_ADAPTER.read_text(encoding="utf-8")
    assert "isElectronRuntime" in adapter_src
    assert "export const electronBridge" in adapter_src

    bridge_src = (FRONTEND_SRC / "platform" / "bridge.ts").read_text(encoding="utf-8")
    assert "isElectronRuntime() ? electronBridge : webBridge" in bridge_src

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
                    violations.append(f"{rel}:{line_no}: forbidden Electron reference '{label}'")
    assert violations == [], "Electron leakage outside electronBridge.ts:\n" + "\n".join(violations)


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed on host",
)
def test_live_ffmpeg_extraction_path_produces_ffmpeg_live_profile(tmp_path: Path) -> None:
    sample = tmp_path / "ref_live_smoke.mp4"
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=3:size=128x128:rate=10",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(sample),
        ],
        capture_output=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0 or not sample.is_file():
        pytest.skip("ffmpeg could not synthesize a smoke-test MP4 on this host")

    client, settings = _make_client(tmp_path)
    response = client.post(
        "/api/v1/style-dna/extract",
        files={"file": ("ref_live_smoke.mp4", sample.read_bytes(), "video/mp4")},
        data={"pack_id": "fde_enterprise", "mode": "auto"},
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["extraction_mode"] == "ffmpeg_live"
    assert profile["duration_sec"] == pytest.approx(3.0, abs=0.6)
    assert profile["shot_count"] >= 1
    assert len(profile["shot_intervals"]) == profile["shot_count"]
    assert 0.0 <= profile["subtitle_area_ratio"] <= 1.0
    assert profile["dominant_color_temp"] in {"warm", "neutral", "cool"}
    assert profile["full_transcript"].strip()
    assert (settings.data_dir / "style_dna" / f"{profile['dna_id']}.json").is_file()

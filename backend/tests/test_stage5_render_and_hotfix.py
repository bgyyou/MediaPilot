"""Stage 5 Commit 1 tests: segment-hashed cascade export, single-beat ripple hotfix & dual-sync rollback."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from app.audio.voice_engine import EpisodeSynthesizeAllRequest
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.main import create_app
from app.schemas import Beat, BeatVariant, EpisodeSnapshot, PauseCue


def _make_offline_client(tmp_path: Path) -> tuple[TestClient, str]:
    data_dir = tmp_path / "data"
    cache_dir = tmp_path / "cache"
    settings = replace(
        Settings(offline_mode=True, allow_live_network_llm=False, runtime_bridge_mode="stub"),
        data_dir=data_dir,
        cache_dir_override=cache_dir,
    )
    app = create_app(data_dir=data_dir, settings=settings)
    dag: EpisodeDAGStore = app.state.studio.dag
    voice_engine = app.state.studio.voice_engine

    ep_id = "ep-stage5-test-4beat"
    beats = [
        Beat(
            beat_id=f"beat-{idx:02d}",
            scene_index=idx,
            timecode=f"00:{(idx - 1) * 2:02d}:00",
            duration_sec=2.4,
            spoken_text=text,
            pause_cues=[PauseCue(kind="PAUSE", seconds=0.2, position="after")],
            visual_directive=directive,
            framing_label=f"第 {idx:02d} 镜测试",
            lufs_target=-14.0,
            active_variant_id=f"var-{idx}a",
            source_kind=source_kind,  # type: ignore[arg-type]
            voice_mood="平实算账",
            variants=[
                BeatVariant(
                    variant_id=f"var-{idx}a",
                    label="默认版",
                    composition="亮底简洁",
                    camera_note="定焦",
                    headline_overlay=headline,
                    sub_caption="阶段五单元测试",
                    visual_motif=motif,  # type: ignore[arg-type]
                )
            ],
            source_evidence="测试台账记录",
        )
        for idx, text, directive, source_kind, headline, motif in [
            (1, "每天手动录单三小时，眼睛看花还总漏行。", "亮色实景办公桌", "ai_image_still", "手动录单累", "ledger_diff"),
            (2, "换上智能审单助手，三分钟标红全部异常。", "白板效率对比", "hyperframes_motion", "三分钟平账", "split_invoice"),
            (3, "系统自动核对采购单，差额直接交主管确认。", "工作台核验操作", "hyperframes_motion", "异常自动标", "receipt_proof"),
            (4, "每月省出四十小时，老板稳稳算清真实利润。", "收口算账大字", "hyperframes_motion", "省出四十小时", "macro_stamp"),
        ]
    ]
    snap = EpisodeSnapshot(
        episode_id=ep_id,
        title="智能审单四镜测试片",
        slate_label="阶段五 · 测试样片",
        visual_theme="editorial_bright_magazine",
        bgm_preset="upbeat_funk_pluck",
        pace_preset="punchy_1.2x",
        beats=beats,
    )
    dag._write_initial_revision(snap, summary="Stage 5 unit test seed")
    voice_engine.synthesize_episode(
        ep_id,
        EpisodeSynthesizeAllRequest(voice_id="voice-founder-calm", provider_tier="stub_pcm"),
    )
    return TestClient(app), ep_id


def test_full_export_hotfix_cache_reuse_and_dual_sync_rollback(tmp_path: Path) -> None:
    client, ep_id = _make_offline_client(tmp_path)

    # 1. Full export (4 beats, stub mode)
    r_exp = client.post(
        f"/api/v1/episodes/{ep_id}/export",
        json={"mode": "stub"},
    )
    assert r_exp.status_code == 200, r_exp.text
    exp_body = r_exp.json()
    art1 = exp_body["export_artifact"]
    rev1_id = exp_body["episode_detail"]["current_revision"]["rev_id"]
    sha1 = art1["video_sha256"]

    assert art1["width"] == 1080
    assert art1["height"] == 1920
    assert abs(art1["fps"] - 30.0) <= 0.5
    assert art1["codec"] == "h264"
    assert art1["pix_fmt"] == "yuv420p"
    assert art1["black_frame_segments"] == 0
    assert -14.5 <= art1["lufs"] <= -13.5, f"LUFS out of gate: {art1['lufs']}"
    assert art1["true_peak_dbfs"] <= -1.0, f"True peak out of gate: {art1['true_peak_dbfs']}"
    assert art1["rerendered_beats"] == 4
    assert art1["reused_beats"] == 0
    assert len(art1["segments"]) == 4

    # Stream video via Byte-Range & fetch contact sheet
    r_vid = client.get(art1["video_url"], headers={"Range": "bytes=0-1023"})
    assert r_vid.status_code == 206
    assert len(r_vid.content) == 1024
    r_full = client.get(art1["video_url"])
    assert r_full.status_code == 200
    assert hashlib.sha256(r_full.content).hexdigest() == sha1
    r_sheet = client.get(art1["contact_sheet_url"])
    assert r_sheet.status_code == 200
    assert r_sheet.headers["content-type"] == "image/png"
    assert r_sheet.content[:8] == b"\x89PNG\r\n\x1a\n"

    # 2. Hotfix ONLY beat-03 (visual mode so we confirm fast <30s cross-platform ripple hotfix)
    r_hf = client.post(
        f"/api/v1/episodes/{ep_id}/hotfix",
        json={
            "beat_id": "beat-03",
            "mode": "visual",
            "instruction": "切换为亮色杂志大字报对比卡，突出异常自动标红。",
            "new_template_id": "bright_roi_kinetic_punch",
            "render_mode": "stub",
        },
    )
    assert r_hf.status_code == 200, r_hf.text
    hf_body = r_hf.json()
    art2 = hf_body["export_artifact"]
    assert hf_body["reused_beat_ids"] == ["beat-01", "beat-02", "beat-04"]
    assert hf_body["rerendered_beat_ids"] == ["beat-03"]
    assert art2["reused_beats"] == 3
    assert art2["rerendered_beats"] == 1
    # Unified cross-platform CI ceiling (Windows + Ubuntu): 30000ms; cached segments are
    # stitched with FFmpeg `-c:v copy` stream copy and per-segment PCM WAV reuse.
    assert hf_body["hotfix_elapsed_ms"] < 30000.0
    assert art2["video_sha256"] != sha1
    assert art2["black_frame_segments"] == 0
    assert -14.5 <= art2["lufs"] <= -13.5
    assert art2["true_peak_dbfs"] <= -1.0

    # Verify repeat export with zero changes hits 100% cache (4/4 reused)
    r_exp_cached = client.post(
        f"/api/v1/episodes/{ep_id}/export",
        json={"mode": "stub"},
    )
    assert r_exp_cached.status_code == 200
    assert r_exp_cached.json()["export_artifact"]["reused_beats"] == 4
    assert r_exp_cached.json()["export_artifact"]["rerendered_beats"] == 0

    # 3. Single-click Session<->CAS dual-sync rollback to rev1_id
    r_rb = client.post(
        f"/api/v1/episodes/{ep_id}/export/rollback",
        json={"target_revision_id": rev1_id},
    )
    assert r_rb.status_code == 200, r_rb.text
    rb_body = r_rb.json()
    assert rb_body["session_synced"] is True
    assert rb_body["restored_from_revision_id"] == rev1_id
    assert rb_body["video_sha256"] == sha1
    assert rb_body["video_url"] == art1["video_url"]

    # Downloaded rolled-back MP4 must be byte-for-byte identical to original export #1
    r_rb_vid = client.get(rb_body["video_url"])
    assert r_rb_vid.status_code == 200
    assert hashlib.sha256(r_rb_vid.content).hexdigest() == sha1


def test_export_blocks_redline_and_emoji_with_409(tmp_path: Path) -> None:
    client, ep_id = _make_offline_client(tmp_path)

    # Inject a risk_blacklist cliché + emoji into beat-02
    r_upd = client.post(
        f"/api/v1/episodes/{ep_id}/beats/beat-02",
        json={"spoken_text": "用了这套工具稳赚不赔🔥，老板躺着数钱。"},
    )
    assert r_upd.status_code == 200

    r_blocked = client.post(
        f"/api/v1/episodes/{ep_id}/export",
        json={"mode": "stub"},
    )
    assert r_blocked.status_code == 409, r_blocked.text
    detail = r_blocked.json()["detail"]
    assert detail["verdict"] == "block"
    codes = {item["code"] for item in detail["issues"]}
    assert "emoji_forbidden" in codes
    assert len(detail["issues"]) >= 2
    assert all(item.get("one_click_fix_label_zh") for item in detail["issues"])

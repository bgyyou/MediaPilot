"""Unit & integration tests for Stage 4 Commit 2: 5-Channel Visual Asset Factory, Kinematics, REST APIs & Pilot Bar."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.main import create_app
from app.visual.capture_worker import (
    compute_cubic_bezier_path,
    compute_inertial_scroll_impulses,
    compute_jittered_typing_schedule,
    ease_in_out_cubic,
)
from app.visual.factory import (
    VISUAL_CHANNEL_LABELS_ZH,
    VisualAssetFactory,
    VisualSourceSpec,
    probe_mp4_stream_metrics,
)
from app.visual.hyperframes_engine import (
    HYPERFRAMES_TEMPLATES_CATALOG,
    HyperFramesBeatSpec,
    build_hyperframes_composition_html,
)
from app.visual.user_footage import synthesize_sanitized_sample_footage_mp4


def test_human_kinematics_bezier_typing_scroll_and_easing_contracts() -> None:
    # 1. easeInOutCubic endpoints and monotonic midpoint
    assert ease_in_out_cubic(0.0) == 0.0
    assert abs(ease_in_out_cubic(0.5) - 0.5) < 1e-6
    assert ease_in_out_cubic(1.0) == 1.0
    prev = -0.1
    for step in range(21):
        cur = ease_in_out_cubic(step / 20.0)
        assert cur >= prev
        prev = cur

    # 2. Cubic Bezier cursor curve deviates smoothly from straight chord (±18-40px control arc)
    start = (100.0, 200.0)
    end = (400.0, 600.0)
    pts = compute_cubic_bezier_path(start, end, steps=20, arc_deviation_px=30.0)
    assert len(pts) == 20
    assert pts[-1] == end
    # Measure maximum perpendicular distance from straight chord start->end
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = (dx * dx + dy * dy) ** 0.5
    max_perp = max(
        abs(dy * px - dx * py + end[0] * start[1] - end[1] * start[0]) / length
        for px, py in pts
    )
    assert 8.0 <= max_perp <= 40.0

    # 3. Jittered typing: 55-120ms normal chars, +200-350ms pause at punctuation
    sched = compute_jittered_typing_schedule("402差额，核对。")
    for ch, delay_ms in sched:
        if ch in {"，", "。"}:
            assert 255 <= delay_ms <= 470
        else:
            assert 55 <= delay_ms <= 120

    # 4. Inertial scroll decay ratio (~0.75-0.85)
    impulses = compute_inertial_scroll_impulses(160.0, decay_ratio=0.78, steps=6)
    assert len(impulses) == 6
    for idx in range(len(impulses) - 1):
        assert impulses[idx + 1] < impulses[idx]


def test_three_hyperframes_cinematic_templates_adhere_to_design_v2() -> None:
    assert len(HYPERFRAMES_TEMPLATES_CATALOG) >= 3
    for idx, item in enumerate(HYPERFRAMES_TEMPLATES_CATALOG, start=1):
        tpl_id = item["template_id"]
        # 1. Default high-energy bright magazine theme (`#FAF6EE`, `#FFE548`, `#E53924`) + dynamic karaoke captions
        spec = HyperFramesBeatSpec(
            beat_id=f"beat-0{idx}",
            scene_index=idx,
            duration_sec=4.8,
            headline="少了整整两板货",
            sub_caption="装柜前预核对实录",
            spoken_text="工厂手写单、货代水单、群聊临时改数，三张纸从来没对上过。",
            source_evidence="402 号装箱单与码头出库回执",
            template_id=tpl_id,  # type: ignore[arg-type]
        )
        html_doc = build_hyperframes_composition_html(spec, has_local_backdrop=True)
        assert 'data-composition-id="main"' in html_doc
        assert 'data-width="1080"' in html_doc
        assert 'data-height="1920"' in html_doc
        assert 'window.__timelines["main"] = tl;' in html_doc
        assert "#FAF6EE" in html_doc
        assert "#FFE548" in html_doc
        assert "#E53924" in html_doc
        assert "KARAOKE_SCHED" in html_doc
        assert "./assets/backdrop.webp" in html_doc

        # 2. Switchable optional `dark_cinema` theme (`#0A0A09`, `#F2EFE9`, `#D9381E`)
        dark_spec = HyperFramesBeatSpec(
            beat_id=f"beat-0{idx}",
            scene_index=idx,
            duration_sec=4.8,
            headline="三张纸，三个数",
            sub_caption="装柜前预核对实录",
            spoken_text="工厂手写单、货代水单、群聊临时改数，三张纸从来没对上过。",
            source_evidence="402 号装箱单与码头出库回执",
            template_id=tpl_id,  # type: ignore[arg-type]
            theme_id="dark_cinema",
        )
        dark_html = build_hyperframes_composition_html(dark_spec, has_local_backdrop=True)
        assert "#0A0A09" in dark_html
        assert "#F2EFE9" in dark_html
        assert "#D9381E" in dark_html


def test_all_five_visual_channels_normalize_to_1080x1920_30fps_h264_cas(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        cache_dir_override=tmp_path / "scratch_cache",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    factory = VisualAssetFactory(settings=settings, dag_store=dag)
    ep, _ = dag.get_episode("ep-sample-ledger-01")
    beat = ep.beats[1]

    expected_labels = {
        "computer_use_capture": "真机录屏",
        "hyperframes_motion": "电影动效",
        "ai_image_still": "实景静帧",
        "ai_video_clip": "AI 镜头",
        "user_footage": "实拍上传",
    }
    assert VISUAL_CHANNEL_LABELS_ZH == expected_labels

    sample_upload = synthesize_sanitized_sample_footage_mp4(
        tmp_path / "landscape_24fps.mp4",
        duration_sec=2.6,
    ).read_bytes()

    for kind, zh_label in expected_labels.items():
        out = factory.build_visual_asset_to_cas(
            spec=VisualSourceSpec(
                source_kind=kind,  # type: ignore[arg-type]
                target_duration_sec=2.5,
                mode="stub",
            ),
            beat=beat,
            uploaded_footage_bytes=sample_upload if kind == "user_footage" else None,
            uploaded_filename="warehouse_raw.mp4",
        )
        assert out.source_label_zh == zh_label
        assert out.cache_hit is False
        assert out.width == 1080
        assert out.height == 1920
        assert abs(out.fps - 30.0) <= 0.5
        assert out.codec == "h264"
        assert out.pix_fmt == "yuv420p"

        mp4_file = factory.get_cas_video_path(out.cas_sha256)
        thumb_file = factory.get_cas_thumb_path(out.cas_sha256)
        assert mp4_file.is_file() and mp4_file.stat().st_size > 1024
        assert thumb_file.is_file() and thumb_file.stat().st_size > 256

        probed = probe_mp4_stream_metrics(mp4_file, inspect_black_and_motion=True)
        assert probed.width == 1080 and probed.height == 1920
        assert abs(probed.fps - 30.0) <= 0.5
        assert probed.codec_name == "h264"
        assert probed.pix_fmt == "yuv420p"
        assert probed.black_frame_segments == 0

        # Second identical request MUST hit 100% CAS cache
        cached = factory.build_visual_asset_to_cas(
            spec=VisualSourceSpec(
                source_kind=kind,  # type: ignore[arg-type]
                target_duration_sec=2.5,
                mode="stub",
            ),
            beat=beat,
            uploaded_footage_bytes=sample_upload if kind == "user_footage" else None,
            uploaded_filename="warehouse_raw.mp4",
        )
        assert cached.cache_hit is True
        assert cached.cas_sha256 == out.cas_sha256


def test_visual_rest_endpoints_byte_range_mp4_and_pilot_bar_paused_second_routing(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        cache_dir_override=tmp_path / "scratch_cache",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    client = TestClient(create_app(data_dir=settings.data_dir, settings=settings))
    ep_id = "ep-sample-ledger-01"

    # 1. List 5 channels & HyperFrames templates
    ch_res = client.get("/api/v1/visual/channels")
    assert ch_res.status_code == 200
    assert len(ch_res.json()) == 5

    tpl_res = client.get("/api/v1/visual/templates")
    assert tpl_res.status_code == 200
    assert len(tpl_res.json()) >= 3

    # 2. Render Beat 2 as `hyperframes_motion` and verify HTTP 206 Byte-Range streaming + thumbnail
    ren_res = client.post(
        f"/api/v1/visual/episodes/{ep_id}/beats/beat-02/render",
        json={
            "source_kind": "hyperframes_motion",
            "template_id": "ledger_comparison_split",
            "mode": "stub",
        },
    )
    assert ren_res.status_code == 200
    ren_body = ren_res.json()
    sha = ren_body["outcome"]["cas_sha256"]
    assert ren_body["outcome"]["width"] == 1080
    assert ren_body["outcome"]["height"] == 1920

    full_mp4 = client.get(f"/api/v1/visual/cas/{sha}")
    assert full_mp4.status_code == 200
    assert full_mp4.headers["content-type"].startswith("video/mp4")
    assert full_mp4.headers["accept-ranges"] == "bytes"

    partial_mp4 = client.get(
        f"/api/v1/visual/cas/{sha}",
        headers={"Range": "bytes=0-1023"},
    )
    assert partial_mp4.status_code == 206
    assert len(partial_mp4.content) == 1024
    assert partial_mp4.content == full_mp4.content[:1024]

    thumb_res = client.get(f"/api/v1/visual/cas/{sha}/thumb")
    assert thumb_res.status_code == 200
    assert thumb_res.headers["content-type"].startswith("image/webp")

    # 3. Upload `user_footage` MP4 -> normalized to 1080x1920@30fps H.264 on Beat 3
    raw_mp4_bytes = synthesize_sanitized_sample_footage_mp4(
        tmp_path / "user_clip.mp4",
        duration_sec=2.4,
    ).read_bytes()
    up_res = client.post(
        f"/api/v1/visual/episodes/{ep_id}/beats/beat-03/upload",
        json={
            "filename": "container_dock.mp4",
            "video_base64": base64.b64encode(raw_mp4_bytes).decode("ascii"),
        },
    )
    assert up_res.status_code == 200
    assert up_res.json()["outcome"]["source_kind"] == "user_footage"
    assert up_res.json()["outcome"]["source_label_zh"] == "实拍上传"

    # 4. Pilot Bar paused at 6.0s (inside Beat 2: 4.2s..9.3s, WITHOUT explicit focused_shot_id):
    #    - "给我两个画面方案" -> Tier 2 visual fork cards (exact 2 cards!)
    fork_intent = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "给我两个画面方案",
            "focus": {
                "active_stage": "visual",
                "focused_shot_id": None,
                "playback_sec": 6.0,
                "selected_text": None,
                "selected_range": None,
            },
        },
    )
    assert fork_intent.status_code == 200
    fork_body = fork_intent.json()
    assert fork_body["execution_tier"] == "tier2_fork"
    assert fork_body["resolved_target"]["beat_id"] == "beat-02"
    assert len(fork_body["fork_options"]) == 2
    assert fork_body["fork_options"][0]["source_kind"] == "hyperframes_motion"

    #    - "这里换真录屏" -> Tier 3 confirmation token -> confirm swaps ONLY beat-02 to real CAS MP4!
    cap_intent = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "这里换真录屏",
            "focus": {
                "active_stage": "visual",
                "focused_shot_id": None,
                "playback_sec": 6.0,
                "selected_text": None,
                "selected_range": None,
            },
        },
    )
    assert cap_intent.status_code == 200
    cap_body = cap_intent.json()
    assert cap_body["execution_tier"] == "tier3_confirm"
    assert cap_body["resolved_target"]["beat_id"] == "beat-02"
    token = cap_body["confirm_spec"]["confirm_token"]
    assert cap_body["confirm_spec"]["estimated_seconds"] >= 10

    cfm_res = client.post(
        "/api/v1/intent/confirm",
        json={"episode_id": ep_id, "confirm_token": token},
    )
    assert cfm_res.status_code == 200
    after_beats = {
        b["beat_id"]: b for b in cfm_res.json()["episode_detail"]["episode"]["beats"]
    }
    assert after_beats["beat-02"]["source_kind"] == "computer_use_capture"
    assert after_beats["beat-02"]["visual_sha256"] is not None
    assert after_beats["beat-02"]["visual_url"].startswith("/api/v1/visual/cas/")
    # Unrelated Beat 1 untouched!
    assert after_beats["beat-01"]["source_kind"] == "ai_image_still"

    #    - "换成账单对比动效" at paused 10.5s (Beat 3) -> Tier 3 confirmation (`render_hyperframes_motion`)
    hf_intent = client.post(
        "/api/v1/intent",
        json={
            "episode_id": ep_id,
            "utterance": "换成账单对比动效",
            "focus": {
                "active_stage": "visual",
                "focused_shot_id": None,
                "playback_sec": 10.5,
                "selected_text": None,
                "selected_range": None,
            },
        },
    )
    assert hf_intent.status_code == 200
    assert hf_intent.json()["execution_tier"] == "tier3_confirm"
    assert hf_intent.json()["resolved_target"]["beat_id"] == "beat-03"
    assert hf_intent.json()["confirm_spec"]["operation"] == "render_hyperframes_motion"

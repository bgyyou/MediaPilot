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
    build_karaoke_caption_schedule,
    extract_caption_emphasis_terms,
)
from app.visual.themes import ensure_bright_backdrop_plate, resolve_video_theme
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


def test_r25_selective_keyword_captions_zero_chunking_and_explicit_override() -> None:
    import re

    golden_sentences = [
        (
            "上个月发走的一条高柜，货都到港了，仓库对账才发现工厂手写单和码头水单少了整整两板货。",
            ("两板货",),
        ),
        (
            "以前每到月底，会计和跟单熬到半夜一点拿荧光笔逐行划单子，划漏一行这一柜就白干半个月。",
            ("半夜一点", "白干半个月"),
        ),
        (
            "做外贸做批发利润本来就薄，装柜先把三张单据差额核平，少算清一笔杂费这一柜就白跑。",
            ("三张单据", "白跑"),
        ),
    ]
    punct_re = re.compile(r"[，,。！？!?；;：:、\s]+")

    for text, must_contain_any in golden_sentences:
        sched = build_karaoke_caption_schedule(text, duration_sec=6.2)
        assert len(sched) >= 2
        reconstructed = "".join(cl["text"] for cl in sched)
        assert reconstructed == text

        all_em_terms: list[str] = []
        total_em_chars = 0
        total_clean_chars = 0
        for cl in sched:
            # Segments must exactly reconstruct the unbroken natural Chinese clause
            assert "".join(seg["text"] for seg in cl["segments"]) == cl["text"]
            assert 0 <= len(cl["emphasis"]) <= 2
            em_chars = sum(len(punct_re.sub("", e["text"])) for e in cl["emphasis"])
            clean_len = len(punct_re.sub("", cl["text"]))
            total_em_chars += em_chars
            total_clean_chars += clean_len
            all_em_terms.extend(e["text"] for e in cl["emphasis"])

        sentence_ratio = total_em_chars / float(total_clean_chars)
        assert 0.12 <= sentence_ratio <= 0.35, f"Unexpected emphasis ratio {sentence_ratio:.3f} for: {all_em_terms}"
        for expected in must_contain_any:
            assert any(expected in term for term in all_em_terms), (
                f"Expected '{expected}' inside extracted {all_em_terms}"
            )

    # Explicit emphasis_terms override takes precedence
    explicit_hits = extract_caption_emphasis_terms(
        "装柜前核对402号单据，差额48箱立即拦截。",
        explicit_terms=("402号", "48箱"),
    )
    assert [t for _, _, t, _ in explicit_hits] == ["402号", "48箱"]


def test_r25_bright_templates_are_grid_free_and_high_luma(tmp_path: Path) -> None:
    for theme_id in ("editorial_bright_magazine", "clean_white_infographic"):
        theme = resolve_video_theme(theme_id)
        assert theme.is_bright is True
        assert "repeating-linear-gradient" not in theme.backdrop_css
        assert "background-size" not in theme.backdrop_css

        for idx, item in enumerate(HYPERFRAMES_TEMPLATES_CATALOG, start=1):
            html_doc = build_hyperframes_composition_html(
                HyperFramesBeatSpec(
                    beat_id=f"beat-r25-{idx}",
                    scene_index=idx,
                    duration_sec=5.0,
                    headline="少了整整两板货！",
                    sub_caption="装柜前预核对",
                    spoken_text="上个月发走的一条高柜，仓库对账才发现少了整整两板货。",
                    source_evidence="402 号装箱单记录",
                    template_id=item["template_id"],  # type: ignore[arg-type]
                    theme_id=theme_id,  # type: ignore[arg-type]
                ),
                has_local_backdrop=True,
            )
            assert "kw-chip" not in html_doc
            assert "cap-sentence" in html_doc
            assert "cap-em" in html_doc
            assert "repeating-linear-gradient" not in html_doc
            assert "bgCtx.strokeStyle" not in html_doc

    # Generated bright editorial plates are strictly high-luminance and grid-free
    from PIL import Image, ImageStat

    for plate_id in (
        "bright_sunny_container_dock",
        "bright_whiteboard_analytics_grid",
        "bright_daylight_ledger_desk",
        "bright_factory_packaging_daylight",
    ):
        plate_path = ensure_bright_backdrop_plate(tmp_path, plate_id)  # type: ignore[arg-type]
        assert plate_path.is_file()
        assert "bright_plates_v3" in plate_path.parts
        with Image.open(plate_path) as im:
            luma = ImageStat.Stat(im.convert("L")).mean[0]
            assert luma >= 210.0, f"Plate {plate_id} luminance too low: {luma:.2f}"


def test_r25_demo_ledger_402_06_arithmetic_consistency() -> None:
    import re
    from app.visual.capture_worker import DEMO_LEDGER_HTML

    html_txt = DEMO_LEDGER_HTML.read_text(encoding="utf-8")
    row_block = re.search(
        r'id="discrepancy-row-402"[^>]*>(.*?)</div>',
        html_txt,
        re.DOTALL,
    )
    assert row_block is not None
    block_html = row_block.group(1)
    assert "148 箱" in block_html
    assert "100 箱" in block_html
    assert "差 48 箱" in block_html

    # Verify all box rows sum strictly to KPI totals: 620 - 572 = 48
    rows = re.findall(
        r'<span class="mono">#402-\d+</span>\s*<span>[^<]+</span>\s*'
        r'<span class="mono">(\d+)\s*箱</span>\s*'
        r'<span class="mono">(\d+)\s*箱</span>',
        html_txt,
    )
    assert len(rows) == 7
    factory_sum = sum(int(f) for f, _ in rows)
    port_sum = sum(int(p) for _, p in rows)
    assert factory_sum == 620
    assert port_sum == 572
    assert factory_sum - port_sum == 48

"""Unit tests for Stage 3 Commit 2: Redline Scanner, Boss Plain-Speech Rewriter, Script Workshop & Voice REST APIs."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.audio.voice_engine import synthesize_stub_speech_wav_bytes
from app.compliance.plain_rewriter import find_engineering_jargon_hits
from app.compliance.redline_scanner import RedlineScanner
from app.config import Settings
from app.knowledge.domain_pack import DomainPackManager
from app.knowledge.parent_store import ParentIngestRequest, ParentStore
from app.main import create_app


def test_redline_scanner_c_and_pure_python_parity_with_hk_insurance_and_custom_pack_rules(
    tmp_path: Path,
) -> None:
    store = ParentStore(tmp_path / "packs")
    _ = DomainPackManager(store)

    # Add a dynamic custom risk_blacklist rule to fde_enterprise
    store.put_document(
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            title="自定义私域暗号红线",
            full_text="严禁出现加助理企微领破解表格等违规导流词。",
            structured_meta={
                "severity": "block",
                "banned_patterns": ["加助理企微", "领破解表格"],
                "rejection_reason": "触发私域暗号与盗版工具风控",
            },
        )
    )

    scanner_auto = RedlineScanner(store, force_pure_python=False)
    scanner_pure = RedlineScanner(store, force_pure_python=True)

    # 1. Test universal CN ad-law + Douyin/WeChat redirect + dynamic pack rule
    sample_ent = "这套系统全网第一、100%有效，私信领资料或加我微信、加助理企微就能稳赚不赔、绝对保底！"
    res_auto = scanner_auto.scan_text(sample_ent, pack_id="fde_enterprise")
    res_pure = scanner_pure.scan_text(sample_ent, pack_id="fde_enterprise")

    assert res_pure.backend_used == "pure_python_ahocorasick"
    assert res_auto.clean is False
    assert [m.matched_text for m in res_auto.matches] == [m.matched_text for m in res_pure.matches]
    assert [m.start_char for m in res_auto.matches] == [m.start_char for m in res_pure.matches]

    matched_terms = {m.matched_text for m in res_auto.matches}
    assert {
        "全网第一",
        "100%有效",
        "私信领",
        "加我微信",
        "加助理企微",
        "稳赚不赔",
        "绝对保底",
    } <= matched_terms

    for m in res_auto.matches:
        assert sample_ent[m.start_char : m.end_char] == m.matched_text
        assert "「" in m.human_notice

    # Patched text must achieve 0 block-level hits on re-scan
    res_patched = scanner_auto.scan_text(res_auto.safe_patched_text, pack_id="fde_enterprise")
    assert res_patched.clean is True and res_patched.block_count == 0

    # 2. Test Pack 3 (hk_insurance) financial regulatory high-voltage redlines
    sample_hki = "这款香港储蓄分红险保本保收益、稳赚高息、稳赚七厘，现在投保还能签单返佣、送机票返保费！"
    res_hki = scanner_pure.scan_text(sample_hki, pack_id="hk_insurance")
    assert res_hki.clean is False
    hki_terms = {m.matched_text for m in res_hki.matches}
    assert {"保本保收益", "稳赚高息", "稳赚七厘", "签单返佣", "送机票返保费"} <= hki_terms
    assert scanner_pure.scan_text(res_hki.safe_patched_text, pack_id="hk_insurance").clean is True


def test_script_workshop_add_delete_reorder_pause_ripple_and_boss_plain_rewrite(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    client = TestClient(create_app(data_dir=settings.data_dir, settings=settings))
    ep_id = "ep-sample-ledger-01"

    # 1. Real-time compliance scan API + Boss plain-speech rewrite API
    bad_line = "我们通过多智能体协同编排底座实现了端到端全链路闭环赋能，颗粒度对齐100%零差错，私信领方案！"
    scan_resp = client.post(
        "/api/v1/scripts/compliance-scan",
        json={"pack_id": "fde_enterprise", "text": bad_line},
    )
    assert scan_resp.status_code == 200
    assert scan_resp.json()["clean"] is False
    assert scan_resp.json()["block_count"] >= 2

    rw_resp = client.post(
        "/api/v1/scripts/rewrite",
        json={
            "pack_id": "fde_enterprise",
            "full_text": bad_line,
            "instruction": "改成仓库老板大白话并消除违禁词",
            "mode": "stub",
        },
    )
    assert rw_resp.status_code == 200
    rw_body = rw_resp.json()
    assert rw_body["redlines_after"] == []
    assert find_engineering_jargon_hits(rw_body["rewritten_text"]) == []
    assert len(rw_body["jargon_terms_removed"]) >= 3

    # 2. Inline breath-pause adjustment (-> 1.2s) immediately ripples duration & subsequent timecodes
    before = client.get(f"/api/v1/episodes/{ep_id}").json()["episode"]["beats"]
    b1_dur_before = before[0]["duration_sec"]
    b1_pause_before = sum(float(p["seconds"]) for p in before[0]["pause_cues"])
    b2_tc_before = before[1]["timecode"]

    pause_res = client.post(
        f"/api/v1/episodes/{ep_id}/beats/beat-01",
        json={"pause_cues": [{"kind": "SILENCE", "seconds": 1.2, "position": "after"}]},
    )
    assert pause_res.status_code == 200
    after_pause = pause_res.json()["episode"]["beats"]
    assert round(after_pause[0]["duration_sec"] - b1_dur_before, 1) == round(1.2 - b1_pause_before, 1)
    assert after_pause[1]["timecode"] != b2_tc_before

    # 3. Add a new beat after beat-02 -> count 5 -> 6, scene_index 1..6
    added = client.post(
        f"/api/v1/episodes/{ep_id}/beats",
        json={
            "after_beat_id": "beat-02",
            "spoken_text": "财务把半年的港杂附加费水单拉出来一核，光漏收的改单费就差了三万多。",
            "pause_cues": [{"kind": "PAUSE", "seconds": 0.5, "position": "after"}],
            "voice_mood": "冷静复盘",
            "source_evidence": "半年港杂附加费抽查清单",
        },
    )
    assert added.status_code == 200
    beats_6 = added.json()["episode"]["beats"]
    assert len(beats_6) == 6
    new_beat_id = beats_6[2]["beat_id"]
    assert [b["scene_index"] for b in beats_6] == [1, 2, 3, 4, 5, 6]

    # 4. Reorder beats (swap beat-01 and beat-02)
    reordered_ids = [beats_6[1]["beat_id"], beats_6[0]["beat_id"]] + [b["beat_id"] for b in beats_6[2:]]
    reord_res = client.post(
        f"/api/v1/episodes/{ep_id}/beats-reorder",
        json={"beat_ids": reordered_ids},
    )
    assert reord_res.status_code == 200
    reord_beats = reord_res.json()["episode"]["beats"]
    assert [b["beat_id"] for b in reord_beats] == reordered_ids
    assert reord_beats[0]["timecode"] == "00:00:00"
    assert reord_beats[0]["scene_index"] == 1

    # 5. Delete the newly added beat -> count back to 5
    del_res = client.delete(f"/api/v1/episodes/{ep_id}/beats/{new_beat_id}")
    assert del_res.status_code == 200
    assert len(del_res.json()["episode"]["beats"]) == 5


def test_voice_capsule_rest_routes_and_http_byte_range_wav_streaming(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    client = TestClient(create_app(data_dir=settings.data_dir, settings=settings))
    ep_id = "ep-sample-swatch-02"

    # 1. GET /api/v1/voices returns 3 built-in voice profiles
    voices = client.get("/api/v1/voices")
    assert voices.status_code == 200
    assert len(voices.json()) >= 3

    # 2. POST /api/v1/voices/enroll adds a custom voice capsule stored privately under runtime_data/voices/
    dry_6s = synthesize_stub_speech_wav_bytes(
        "每次改版强制生成唯一流水编号，旧版当场作废，车间再也不会抓错老纸样。",
        sample_rate=24000,
    )
    enroll_res = client.post(
        "/api/v1/voices/enroll",
        json={
            "display_name": "版房老张 · 实录原声",
            "ref_text": "每次改版强制生成唯一流水编号，旧版当场作废，车间再也不会抓错老纸样。",
            "audio_base64": base64.b64encode(dry_6s).decode("ascii"),
            "gender": "male",
        },
    )
    assert enroll_res.status_code == 200
    custom_vid = enroll_res.json()["voice_id"]
    assert enroll_res.json()["is_cloned"] is True

    # 3. POST /api/v1/episodes/{id}/synthesize-all synthesizes all 3 beats of ep-sample-swatch-02
    all_res = client.post(
        f"/api/v1/episodes/{ep_id}/synthesize-all",
        json={"voice_id": custom_vid, "provider_tier": "stub_pcm"},
    )
    assert all_res.status_code == 200
    all_body = all_res.json()
    assert all_body["total_beats"] == 3
    assert all_body["synthesized_count"] == 3
    sha_b1 = all_body["outcomes"][0]["audio_sha256"]

    # 4. Re-synthesizing single unchanged beat hits 100% CAS cache
    single_cached = client.post(
        f"/api/v1/episodes/{ep_id}/beats/beat-01/synthesize",
        json={"voice_id": custom_vid, "provider_tier": "stub_pcm"},
    )
    assert single_cached.status_code == 200
    assert single_cached.json()["outcome"]["cache_hit"] is True
    assert single_cached.json()["outcome"]["audio_sha256"] == sha_b1

    # 5. GET /api/v1/audio/cas/{sha256} supports both full 200 WAV and HTTP 206 Byte-Range streaming
    full_wav = client.get(f"/api/v1/audio/cas/{sha_b1}")
    assert full_wav.status_code == 200
    assert full_wav.headers["content-type"].startswith("audio/wav")
    assert full_wav.headers["accept-ranges"] == "bytes"
    assert full_wav.content[:4] == b"RIFF"

    partial_wav = client.get(
        f"/api/v1/audio/cas/{sha_b1}",
        headers={"Range": "bytes=0-511"},
    )
    assert partial_wav.status_code == 206
    assert len(partial_wav.content) == 512
    assert partial_wav.content == full_wav.content[:512]
    assert partial_wav.headers["content-range"].startswith("bytes 0-511/")


def test_safe_replacement_suffix_overlap_deduplication_zero_double_words(
    tmp_path: Path,
) -> None:
    """Stage 4 Commit 1 Carryover Fix: `[一键改稳妥]` must never produce `参考台面核对表核对表`."""
    from app.compliance.plain_rewriter import deterministic_boss_plain_rewrite

    store = ParentStore(tmp_path / "packs")
    _ = DomainPackManager(store)
    scanner = RedlineScanner(store)

    # 1. Exact overlap: `私信领` -> `参考台面核对表` immediately before `核对表`
    line1 = "怕装柜漏箱的老板，私信领核对表，今晚就能把三张单拉平。"
    res1 = scanner.scan_text(line1, pack_id="fde_enterprise")
    assert res1.clean is False
    assert "参考台面核对表" in res1.safe_patched_text
    assert "核对表核对表" not in res1.safe_patched_text
    assert res1.safe_patched_text == "怕装柜漏箱的老板，参考台面核对表，今晚就能把三张单拉平。"
    assert scanner.scan_text(res1.safe_patched_text, pack_id="fde_enterprise").clean is True

    # 2. Compound overlaps across other builtin rules (`国家级标准`, `加我微信看公开案例`, `私信领表。`)
    line2 = "按国家级标准核验，加我微信看公开案例，或者私信领表。"
    res2 = scanner.scan_text(line2, pack_id="fde_enterprise")
    assert "工业生产标准标准" not in res2.safe_patched_text
    assert "工业生产标准" in res2.safe_patched_text
    assert "看主页公开案例看公开案例" not in res2.safe_patched_text
    assert "参考台面核对表表" not in res2.safe_patched_text
    assert scanner.scan_text(res2.safe_patched_text, pack_id="fde_enterprise").clean is True

    # 3. Guard against corrupting 2-char compound word when only 1 char matches (`薇信` -> `聊天记录` before `录屏`)
    line3 = "别在薇信录屏里改数量。"
    res3 = scanner.scan_text(line3, pack_id="fde_enterprise")
    assert "录屏" in res3.safe_patched_text

    # 4. Offline plain rewriter inherits zero-duplication patched output
    rewritten, _ = deterministic_boss_plain_rewrite(
        "这套系统100%零差错，私信领核对表！",
        scanner=scanner,
        pack_id="fde_enterprise",
    )
    assert "核对表核对表" not in rewritten
    assert "参考台面核对表" in rewritten

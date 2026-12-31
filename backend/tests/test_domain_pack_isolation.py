"""Domain Pack v2 cross-industry isolation regression tests (covers G1-G7 key assertions)."""

from __future__ import annotations

import json
from pathlib import Path

from app.compliance.plain_rewriter import (
    deterministic_boss_plain_rewrite,
    find_engineering_jargon_hits,
)
from app.compliance.redline_scanner import RedlineScanner
from app.config import Settings
from app.knowledge.domain_pack import (
    DOMAIN_PACK_ORDER,
    MIN_COLD_START_COUNTS,
    DomainPackBundle,
    DomainPackCreateRequest,
    DomainPackManager,
)
from app.knowledge.lightrag_index import KnowledgeQueryRequest, KnowledgeVaultIndex
from app.knowledge.parent_store import (
    ParentDocument,
    ParentStore,
    compute_full_text_sha256,
)
from app.knowledge.triage import ViralBatchTriageEngine
from app.render.critic import CRITIC_POINTER_MAX_BYTES, run_ruthless_critic_audit
from app.schemas import Beat, BeatVariant, EpisodeSnapshot, PauseCue
from app.visual.ai_media import build_pack_still_prompt
from app.visual.hyperframes_engine import (
    build_hyperframes_composition_html,
    build_pack_storyboard_specs,
)
from app.visual.themes import resolve_video_theme

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIGHT_THEMES = {"editorial_bright_magazine", "clean_white_infographic"}


def _seed_store(tmp_path: Path) -> tuple[ParentStore, DomainPackManager, Settings]:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
        runtime_bridge_mode="stub",
    )
    store = ParentStore(settings.knowledge_packs_dir)
    mgr = DomainPackManager(store)
    return store, mgr, settings


def test_g1_four_packs_v2_schema_cold_start_counts_and_script_window(tmp_path: Path) -> None:
    store, mgr, _settings = _seed_store(tmp_path)
    assert tuple(p.pack_id for p in mgr.list_packs()) == DOMAIN_PACK_ORDER
    for pid in DOMAIN_PACK_ORDER:
        manifest = mgr.get_pack(pid)
        assert manifest.status == "active"
        assert manifest.default_seed_topic.strip()
        assert manifest.voice_profile["jargon_policy"] in {
            "strip_engineering_jargon",
            "preserve_domain_terms",
        }
        assert float(manifest.voice_profile["speech_rate_cps"]) > 0
        assert manifest.default_theme_id in BRIGHT_THEMES
        assert len(manifest.real_scene_style["scene_templates"]) >= 3
        assert manifest.real_scene_style["prompt_prefix"]
        assert manifest.real_scene_style["negative_prompt_extra"]
        assert len(manifest.motion_copy_slots["step_labels"]) >= 3
        assert len(manifest.motion_copy_slots["doc_pills"]) >= 3
        assert manifest.triage_signals["positive_keywords"]
        assert manifest.triage_signals["veto_keywords"]
        assert manifest.forbidden_cross_pack_tokens

        counts = store.count_by_category(pid)
        for cat, minimum in MIN_COLD_START_COUNTS.items():
            assert counts[cat] >= minimum, f"{pid}.{cat} count {counts[cat]} < {minimum}"
        scripts = store.list_documents(pid, category="viral_scripts")
        for doc in scripts:
            assert 360 <= len(doc.full_text) <= 490, f"{doc.doc_id} len={len(doc.full_text)}"
            assert compute_full_text_sha256(doc.full_text) == doc.sha256
        for risk in store.list_documents(pid, category="risk_blacklist"):
            assert risk.structured_meta.get("banned_patterns")
            assert risk.structured_meta.get("safe_replacements")
            assert risk.structured_meta.get("severity") in {"block", "warn"}

    hk = mgr.get_pack("hk_insurance")
    assert hk.requires_disclaimer is True
    assert "过往分红实现率不代表未来表现" in hk.disclaimer_footer

    # Static de-hardcode guard: no pack-id equality branches in the 7 core engine files
    import re

    pattern = re.compile(r"(?:req\.)?pack_id\s*==\s*[\"']")
    for rel in (
        "backend/app/knowledge/topic_generator.py",
        "backend/app/knowledge/triage.py",
        "backend/app/compliance/redline_scanner.py",
        "backend/app/compliance/plain_rewriter.py",
        "backend/app/visual/hyperframes_engine.py",
        "backend/app/visual/ai_media.py",
        "backend/app/visual/factory.py",
        "backend/app/render/critic.py",
    ):
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert not pattern.search(text), f"hardcoded pack_id branch leaked in {rel}"


def test_g2_retrieval_zero_cross_pack_leakage_and_negative_exclusion(tmp_path: Path) -> None:
    store, _mgr, settings = _seed_store(tmp_path)
    vault = KnowledgeVaultIndex(settings, store)
    try:
        dataset = json.loads(
            (REPO_ROOT / "evals" / "datasets" / "domain_packs_isolation_golden.json").read_text(
                encoding="utf-8"
            )
        )
        for pid in DOMAIN_PACK_ORDER:
            for q in dataset["packs"][pid]["queries"]:
                res = vault.query(
                    KnowledgeQueryRequest(pack_id=pid, query=q["query"], top_k=3, mode="sqlite_fts5")
                )
                assert res.hits, f"no hits for {pid}:{q['query']}"
                for hit in res.hits:
                    assert hit.pack_id == pid
                    assert hit.category != "risk_blacklist"
                assert any(e in [h.doc_id for h in res.hits] for e in q["expected_doc_ids"])
    finally:
        vault.close()


def test_g3_g4_three_tier_redline_isolation_fn_zero_fp_zero(tmp_path: Path) -> None:
    store, mgr, _settings = _seed_store(tmp_path)
    scanner = RedlineScanner(store)
    dataset = json.loads(
        (REPO_ROOT / "evals" / "datasets" / "domain_packs_isolation_golden.json").read_text(
            encoding="utf-8"
        )
    )
    for pid in DOMAIN_PACK_ORDER:
        spec = dataset["packs"][pid]
        for sample in spec["banned_samples"]:
            res = scanner.scan_text(sample, pack_id=pid)
            blocks = [m for m in res.matches if m.severity == "block"]
            assert blocks, f"FN: {pid} missed {sample}"
            assert all(m.safe_replacement.strip() for m in blocks)
            assert res.safe_patched_text != sample

    # Tier isolation: HK financial terms NEVER leak into fde_enterprise / cross_border scanners
    hk_only = "这款产品保本高息，稳赚七厘，还能签单返佣。"
    assert scanner.scan_text(hk_only, pack_id="fde_enterprise").block_count == 0
    assert scanner.scan_text(hk_only, pack_id="cross_border").block_count == 0
    assert scanner.scan_text(hk_only, pack_id="hk_insurance").block_count >= 3

    # Tier isolation: cross-border anti-fraud terms only load for cross_border
    cb_only = "我们百分百防封店，刷单测评包过，包上首页爆单。"
    assert scanner.scan_text(cb_only, pack_id="fde_enterprise").block_count == 0
    assert scanner.scan_text(cb_only, pack_id="hk_insurance").block_count == 0
    assert scanner.scan_text(cb_only, pack_id="cross_border").block_count >= 3

    # FP == 0 across all 4 positive boundary sample sets for every pack scanner
    positives = [
        text
        for pid in DOMAIN_PACK_ORDER
        for text in dataset["packs"][pid]["positive_samples"]
    ]
    for pid in DOMAIN_PACK_ORDER:
        for text in positives:
            assert scanner.scan_text(text, pack_id=pid).block_count == 0, f"FP: {pid} on {text}"

    # HK exempt professional term allowed while real violation still blocked
    hk = scanner.scan_text("我们只讨论历史分红实现率披露口径，不承诺未来收益。", pack_id="hk_insurance")
    assert hk.block_count == 0
    assert scanner.scan_text("我们保证百分百实现分红。", pack_id="hk_insurance").block_count >= 1


def test_critic_enforces_hk_disclaimer_and_cross_pack_token_leak(tmp_path: Path) -> None:
    store, mgr, _settings = _seed_store(tmp_path)
    scanner = RedlineScanner(store)
    hk_manifest = mgr.get_pack("hk_insurance")

    base_beat = Beat(
        beat_id="hk-01",
        scene_index=1,
        timecode="00:00:00",
        duration_sec=4.8,
        spoken_text="我们按官方条款区分保证现金价值与非保证终期红利。",
        pause_cues=[PauseCue(kind="PAUSE", seconds=0.4, position="after")],
        visual_directive="明亮会客室桌面摊开条款文件。",
        framing_label="条款拆解",
        lufs_target=-14.0,
        active_variant_id="v-hk-1",
        variants=[
            BeatVariant(
                variant_id="v-hk-1",
                label="A",
                composition="双栏",
                camera_note="慢推",
                headline_overlay="保证与非保证",
                sub_caption="条款拆解",
                visual_motif="quiet_slate",
            )
        ],
        source_evidence="官方产品小册子",
    )
    ep_missing = EpisodeSnapshot(
        episode_id="ep-critic-hk-missing",
        title="HK missing disclaimer",
        slate_label="critic",
        visual_theme="clean_white_infographic",
        beats=[base_beat],
        disclaimer_footer="",
    )
    rep, ptr = run_ruthless_critic_audit(
        ep_missing,
        cas_dir=tmp_path / "cas",
        redline_scanner=scanner,
        pack_id="hk_insurance",
        pack_manifest=hk_manifest,
    )
    codes = {i.code for i in rep.issues if i.severity == "block"}
    assert rep.verdict == "block"
    assert {"missing_mandatory_disclaimer", "missing_disclaimer_footer"} <= codes
    assert len(ptr.encode("utf-8")) < CRITIC_POINTER_MAX_BYTES

    ep_disclaimer_ok = ep_missing.model_copy(
        update={
            "beats": [
                base_beat.model_copy(
                    update={"spoken_text": base_beat.spoken_text + "过往分红实现率不代表未来表现。"}
                )
            ],
            "disclaimer_footer": hk_manifest.disclaimer_footer,
        }
    )
    rep_ok, _ = run_ruthless_critic_audit(
        ep_disclaimer_ok,
        cas_dir=tmp_path / "cas",
        redline_scanner=scanner,
        pack_id="hk_insurance",
        pack_manifest=hk_manifest,
    )
    assert rep_ok.verdict == "pass"

    # Cross-pack token leak in spoken text + visual directive + HTML must block
    ent_manifest = mgr.get_pack("fde_enterprise")
    leak_beat = base_beat.model_copy(
        update={"spoken_text": "我们照着香港保单分红思路，把签单返佣也讲清楚。"}
    )
    ep_leak = EpisodeSnapshot(
        episode_id="ep-critic-leak",
        title="cross pack leak",
        slate_label="critic",
        beats=[leak_beat],
    )
    rep_leak, _ = run_ruthless_critic_audit(
        ep_leak,
        cas_dir=tmp_path / "cas",
        redline_scanner=scanner,
        pack_id="fde_enterprise",
        pack_manifest=ent_manifest,
    )
    assert rep_leak.verdict == "block"
    assert any(i.code == "cross_pack_leak" for i in rep_leak.issues)


def test_g5_rewrite_routing_storyboard_html_and_still_prompt_isolation(tmp_path: Path) -> None:
    store, mgr, _settings = _seed_store(tmp_path)
    scanner = RedlineScanner(store)

    ent = mgr.get_pack("fde_enterprise")
    ent_rewritten, removed = deterministic_boss_plain_rewrite(
        "我们通过多智能体协同编排底座和底层技术架构，全方位赋能业务增长，实现全链路闭环。",
        scanner=scanner,
        pack_id="fde_enterprise",
        instruction="改成老板大白话",
    )
    assert removed
    assert find_engineering_jargon_hits(ent_rewritten) == []

    pm = mgr.get_pack("fde_frontier_ai_pm")
    pm_sample = "先把脏数据归一化与状态机画清楚，再用黄金评测集和前缀缓存验证上下文工程，全方位赋能团队交付。"
    pm_rewritten, _ = deterministic_boss_plain_rewrite(pm_sample, scanner=scanner, pack_id="fde_frontier_ai_pm")
    for term in pm.allowed_domain_terms():
        if term in pm_sample:
            assert term in pm_rewritten, f"domain term stripped: {term}"
    assert "赋能" not in pm_rewritten

    for pid in DOMAIN_PACK_ORDER:
        manifest = mgr.get_pack(pid)
        slots = manifest.motion_copy_slots
        specs = build_pack_storyboard_specs(
            manifest,
            [
                slots["fallback_headline"],
                slots["fallback_sub_caption"],
                manifest.default_seed_topic,
            ],
        )
        theme = resolve_video_theme(manifest.default_theme_id)
        for spec in specs:
            assert spec.theme_id == manifest.default_theme_id
            html_doc = build_hyperframes_composition_html(
                spec, has_local_backdrop=True, pack_manifest=manifest
            )
            assert theme.canvas_bg in html_doc
            for tok in manifest.forbidden_cross_pack_tokens:
                assert tok.lower() not in html_doc.lower()
            if manifest.requires_disclaimer:
                assert manifest.disclaimer_footer in html_doc

        prompt, scene_key = build_pack_still_prompt(
            manifest,
            visual_directive="明亮商业办公场景，聚焦真实业务台账与条款文件。",
            framing_label="实景静帧",
            scene_index=1,
        )
        assert manifest.real_scene_style["prompt_prefix"] in prompt
        assert manifest.real_scene_style["negative_prompt_extra"] in prompt
        assert scene_key in manifest.real_scene_style["scene_templates"]
        for tok in manifest.forbidden_cross_pack_tokens:
            assert tok.lower() not in prompt.lower()

    # Cross-border capture demo page exists
    assert (
        REPO_ROOT / "backend" / "app" / "visual" / "demo_pages" / "cross_border_fba_ledger.html"
    ).is_file()


def test_triage_routes_new_packs_via_declarative_triage_signals(tmp_path: Path) -> None:
    store, mgr, _settings = _seed_store(tmp_path)
    triage = ViralBatchTriageEngine(store, mgr)
    batch = [
        {
            "id": "hk_item_001",
            "title": "香港储蓄分红险分红实现率怎么看",
            "caption": "香港保险储蓄分红保单要先看保证现金价值与非保证终期红利，再核对保司官网历史分红实现率披露口径，冷静期内可以按流程审阅条款，所有结论都以官方小册子为准。",
        },
        {
            "id": "cb_item_001",
            "title": "北美海外仓头程免箱期倒计时实操",
            "caption": "做北美独立站和海外仓的卖家，要把头程海运提单、免箱期截止日和尾程分区计费放进同一张看板，按 SKU 汇总退货损耗算清净利红线，避免旺季滞港费吃掉利润。",
        },
    ]
    report = triage.triage_batch(batch, persist=True)
    by_id = {d.raw_id: d.bucket for d in report.decisions}
    assert by_id["hk_item_001"] == "hk_insurance"
    assert by_id["cb_item_001"] == "cross_border"
    assert report.persisted_counts.get("hk_insurance") == 1
    assert report.persisted_counts.get("cross_border") == 1


def test_g7_synthetic_fifth_pack_zero_engine_change_pipeline(tmp_path: Path) -> None:
    store, mgr, settings = _seed_store(tmp_path)
    req = DomainPackCreateRequest(
        pack_id="synthetic_dental_clinic",
        display_name="合成测试 · 口腔诊所",
        short_label="口腔诊所",
        stage_tier=5,
        status="active",
        description="零改引擎合成第 5 包",
        target_audience="口腔诊所经营者",
        compliance_level="standard_b2b",
        default_seed_topic="口腔诊所复诊提醒怎么排期：前台不加班也能把复查预约排明白",
        voice_profile={
            "speaker_role": "口腔诊所运营顾问",
            "rewrite_mode": "clinic_ops",
            "jargon_policy": "preserve_domain_terms",
            "allowed_domain_terms": ["复诊提醒", "牙位记录", "消毒流程"],
            "speech_rate_cps": 4.3,
        },
        visual_profile={
            "default_theme_id": "clean_white_infographic",
            "allowed_theme_ids": ["clean_white_infographic"],
            "preferred_plate_ids": ["bright_daylight_ledger_desk"],
            "primary_visual_mix": ["hyperframes_motion", "ai_image_still"],
        },
        real_scene_style={
            "prompt_prefix": "Bright modern dental clinic reception desk, editorial photography",
            "negative_prompt_extra": "factory floor, shipping containers",
            "camera_lens": "35mm",
            "lighting_mood": "soft daylight",
            "scene_templates": {
                "a": "Dental clinic reception counter",
                "b": "Clinic consultation desk",
                "c": "Clean clinic office",
            },
            "capture_demo_urls": [],
        },
        motion_copy_slots={
            "kicker_badge": "口腔诊所复诊提醒",
            "evidence_label": "脱敏预约记录核对",
            "fallback_headline": "复诊提醒排明白",
            "fallback_sub_caption": "按治疗节点排预约",
            "old_card_label": "过去 · 手工翻本子",
            "new_card_label": "现在 · 自动排期",
            "step_labels": ["STEP 01 · 治疗节点", "STEP 02 · 复诊提醒", "VERDICT · 到店确认"],
            "doc_pills": ["文件 ① · 牙位记录", "文件 ② · 预约表", "文件 ③ · 到店确认"],
            "cta_footer": "按诊所真实排班核对",
            "disclaimer_footer": "",
        },
        redline_policy={
            "enable_tier0_universal": True,
            "require_disclaimer": False,
            "mandatory_disclaimers": [],
            "exempt_terms": ["复诊提醒"],
            "block_terms_extra": ["包治百病", "无痛永久美白"],
            "forbidden_cross_pack_tokens": ["装柜", "保单", "虚拟仓"],
        },
        triage_signals={
            "positive_keywords": ["口腔诊所", "复诊", "牙位"],
            "veto_keywords": ["装柜", "保单"],
        },
    )
    created = mgr.create_or_update_pack(req)
    docs = [
        ParentDocument(
            doc_id="kb_dental_viral_001",
            pack_id="synthetic_dental_clinic",
            category="viral_scripts",
            title="口腔诊所复诊提醒排期",
            full_text="把初诊牙位记录、治疗节点和复诊提醒排期放进同一张日历表，前台按名单确认后逐一联系，复诊提醒做得清清楚楚。",
        ),
        ParentDocument(
            doc_id="kb_dental_ledger_001",
            pack_id="synthetic_dental_clinic",
            category="delivery_ledger",
            title="口腔诊所交付边界",
            full_text="【交付范围】整理牙位记录与治疗节点，生成复诊提醒清单；不做医疗诊断或疗效承诺。",
            structured_meta={"hard_boundaries": ["不做医疗诊断或疗效承诺"]},
        ),
        ParentDocument(
            doc_id="kb_dental_risk_001",
            pack_id="synthetic_dental_clinic",
            category="risk_blacklist",
            title="口腔诊所红线",
            full_text="严禁出现包治百病、无痛永久美白等疗效夸大承诺。",
            structured_meta={
                "severity": "block",
                "banned_patterns": ["包治百病", "无痛永久美白"],
                "safe_replacements": {"包治百病": "由执业医师面诊后制定方案", "无痛永久美白": "按面诊评估结果沟通"},
            },
        ),
        ParentDocument(
            doc_id="kb_dental_dna_001",
            pack_id="synthetic_dental_clinic",
            category="visual_rhythm_dna",
            title="视觉配方",
            full_text="明亮诊室与复诊提醒日历卡片，平均镜长 4.8 秒。",
        ),
        ParentDocument(
            doc_id="kb_dental_quote_001",
            pack_id="synthetic_dental_clinic",
            category="boss_quotes",
            title="前台原话",
            full_text="以前周末翻本子找复查客人，现在按治疗节点列名单，省心多了。",
        ),
    ]
    imp = mgr.import_pack(DomainPackBundle(manifest=created, documents=docs), merge_strategy="upsert")
    assert imp["imported_count"] == 5

    vault = KnowledgeVaultIndex(settings, store)
    try:
        qres = vault.query(
            KnowledgeQueryRequest(
                pack_id="synthetic_dental_clinic",
                query="口腔诊所 复诊提醒 牙位记录 排期",
                top_k=3,
                mode="sqlite_fts5",
            )
        )
        assert qres.hits and all(h.pack_id == "synthetic_dental_clinic" for h in qres.hits)
    finally:
        vault.close()

    scanner = RedlineScanner(store)
    assert scanner.scan_text("我们诊所包治百病。", pack_id="synthetic_dental_clinic").block_count >= 1
    assert scanner.scan_text("保本高息，稳赚七厘。", pack_id="synthetic_dental_clinic").block_count == 0
    rewritten, _ = deterministic_boss_plain_rewrite(
        "诊所通过数字化平台全方位赋能复诊提醒，按牙位记录排期。",
        scanner=scanner,
        pack_id="synthetic_dental_clinic",
    )
    assert "复诊提醒" in rewritten and "牙位记录" in rewritten and "赋能" not in rewritten

    manifest = mgr.get_pack("synthetic_dental_clinic")
    specs = build_pack_storyboard_specs(manifest, [manifest.default_seed_topic])
    html_doc = build_hyperframes_composition_html(specs[0], has_local_backdrop=True, pack_manifest=manifest)
    assert resolve_video_theme("clean_white_infographic").canvas_bg in html_doc
    for tok in manifest.forbidden_cross_pack_tokens:
        assert tok not in html_doc

    ep = EpisodeSnapshot(
        episode_id="ep-syn-dental",
        title="合成口腔诊所",
        slate_label="G7",
        visual_theme="clean_white_infographic",
        beats=[
            Beat(
                beat_id="dental-beat-01",
                scene_index=1,
                timecode="00:00:00",
                duration_sec=4.5,
                spoken_text="按初诊牙位记录整理治疗节点，再由前台确认复诊提醒名单。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.2, position="after")],
                visual_directive="明亮口腔诊所前台与预约日历卡片。",
                framing_label="复诊提醒",
                lufs_target=-14.0,
                active_variant_id="v-d-1",
                variants=[
                    BeatVariant(
                        variant_id="v-d-1",
                        label="A",
                        composition="日历卡片",
                        camera_note="慢推",
                        headline_overlay="复诊提醒排明白",
                        sub_caption="按治疗节点排期",
                        visual_motif="ledger_diff",
                    )
                ],
                source_evidence="脱敏预约记录核对",
            )
        ],
    )
    rep, ptr = run_ruthless_critic_audit(
        ep,
        cas_dir=tmp_path / "cas_syn",
        redline_scanner=scanner,
        pack_id="synthetic_dental_clinic",
        pack_manifest=manifest,
    )
    assert rep.verdict == "pass"
    assert len(ptr.encode("utf-8")) < CRITIC_POINTER_MAX_BYTES

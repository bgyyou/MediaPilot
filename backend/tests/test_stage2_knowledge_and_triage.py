"""Stage 2 Commit 1 tests: Multi-Domain Pack manifests, 100% untruncated ParentStore, evolution flywheel weights, and batch triage gate."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.knowledge.domain_pack import (
    DOMAIN_PACK_ORDER,
    DomainPackBundle,
    DomainPackManager,
)
from app.knowledge.parent_store import (
    KNOWLEDGE_CATEGORIES,
    ParentFeedbackRequest,
    ParentIngestRequest,
    ParentStore,
    compute_full_text_sha256,
)
from app.knowledge.triage import ViralBatchTriageEngine, build_sanitized_triage_summary


def test_four_tier_domain_packs_seed_and_export_import_roundtrip(tmp_path: Path) -> None:
    packs_root = tmp_path / "runtime_data" / "knowledge" / "packs"
    store = ParentStore(packs_root)
    mgr = DomainPackManager(store)

    packs = mgr.list_packs()
    assert tuple(p.pack_id for p in packs) == DOMAIN_PACK_ORDER

    ent = mgr.get_pack("fde_enterprise")
    pm = mgr.get_pack("fde_frontier_ai_pm")
    hki = mgr.get_pack("hk_insurance")
    cb = mgr.get_pack("cross_border")

    assert ent.status == "active"
    assert pm.status == "active"
    assert hki.status == "template_ready"
    assert cb.status == "template_ready"
    assert hki.compliance_level == "strict_financial"
    assert cb.compliance_level == "cross_border_trade"

    # Both active packs have all 5 categories populated with >= 350-char viral_scripts
    for active_id in ("fde_enterprise", "fde_frontier_ai_pm"):
        counts = store.count_by_category(active_id)
        for cat in KNOWLEDGE_CATEGORIES:
            assert counts[cat] >= 2, f"{active_id}.{cat} missing seed documents"
        scripts = store.list_documents(active_id, category="viral_scripts")
        assert all(len(doc.full_text) >= 350 for doc in scripts)
        assert all(compute_full_text_sha256(doc.full_text) == doc.sha256 for doc in scripts)

    # Export `fde_enterprise` and import into a fresh isolated store
    bundle = mgr.export_pack("fde_enterprise")
    assert len(bundle.documents) == sum(ent.category_counts.values())

    fresh_store = ParentStore(tmp_path / "imported_vault" / "packs")
    fresh_mgr = DomainPackManager(fresh_store, auto_seed=False)
    import_res = fresh_mgr.import_pack(
        DomainPackBundle.model_validate(bundle.model_dump(mode="json")),
        merge_strategy="skip_existing",
    )
    assert import_res["imported_count"] == len(bundle.documents)
    assert import_res["deduplicated_count"] == 0

    # Re-importing with skip_existing deduplicates 100%
    repeat_res = fresh_mgr.import_pack(bundle, merge_strategy="skip_existing")
    assert repeat_res["imported_count"] == 0
    assert repeat_res["deduplicated_count"] == len(bundle.documents)


def test_parent_store_zero_truncation_sha256_dedup_evolution_and_env_override(tmp_path: Path) -> None:
    private_packs = tmp_path / "domain_packs"
    settings = Settings.from_env(
        environ={"MEDIAPILOT_KNOWLEDGE_DIR": str(private_packs)},
        user_env_path=tmp_path / "no_user.env",
        project_env_path=tmp_path / "no_proj.env",
    )
    assert settings.knowledge_packs_dir == private_packs.resolve()

    store = ParentStore(settings.knowledge_packs_dir)
    mgr = DomainPackManager(store)
    _ = mgr

    full_430_script = (
        "做五金模具出口的老板，月底核对船务账单为什么总要跟货代吵一架？"
        "因为前端业务员给客户报的是离岸含税包干价，可到了月底结算时，货代发过来的账单里夹着目的港拆箱附加费、码头超期滞箱费、报关临时改单费和铅封查验杂费，四张表格币种汇率、箱号缩写和计费单位全都不一样。"
        "上星期一家做了十二年汽车精密模具出口的宁波工厂老板，让财务把过去半年的二十四票海运散货底单全部拉出来逐行复盘，不查不知道，光是目的港免箱期超期两天没预警，加上被重复计收的单证文件费，半年下来白白多付了六万八千多块冤枉钱。"
        "我们驻场没让他们换掉老财务软件，直接帮单证员搭了一套海运杂费出货前预核对台账：每次封柜前把客户报价协议、货代草单、报关回执和免箱期截止日一股脑拖进桌面，"
        "三分钟自动拉齐柜号与协议费率标准，凡是单项差异超出五十块以上的异常收费行全部用朱砂红标出来摆在台面上，必须由财务主管本人核实签字后才准许打款。"
        "做外贸制造业，纯利润就是一分一厘从成本缝里抠出来的；把糊涂杂费稳稳挡在打款签字之前，每一柜省下来的都是实打实装进自己兜里的净利。"
    )
    assert len(full_430_script) >= 350

    saved, created = store.put_document(
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_custom_mold_freight",
            title="宁波模具海运杂费预核对实录",
            full_text=full_430_script,
            tags=["模具出口", "海运杂费"],
            outlier_multiplier=3.2,
        )
    )
    assert created is True
    assert saved.full_text == full_430_script
    assert len(saved.full_text) == len(full_430_script)

    # Physical path isolation check
    expected_file = private_packs / "fde_enterprise" / "viral_scripts" / "kb_custom_mold_freight.json"
    assert expected_file.is_file()

    # Exact SHA-256 duplicate is blocked from creating duplicate entries
    dup_doc, created_again = store.put_document(
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            title="重复标题但正文完全一致",
            full_text=full_430_script,
        )
    )
    assert created_again is False
    assert dup_doc.doc_id == "kb_custom_mold_freight"

    # Cross-pack physical isolation: document MUST NOT leak into `fde_frontier_ai_pm`
    pm_ids = {d.doc_id for d in store.list_documents("fde_frontier_ai_pm")}
    assert "kb_custom_mold_freight" not in pm_ids

    # Evolution flywheel feedback increases win_score on conversion and decreases on flop
    base_score = saved.win_score
    boosted = store.apply_feedback(
        "fde_enterprise",
        ParentFeedbackRequest(
            doc_id="kb_custom_mold_freight",
            action="mark_converted",
            conversion_notes="带来 3 家模具厂老板私信预约",
        ),
    )
    assert boosted.adopted_count == 1
    assert boosted.outcome_status == "converted"
    assert boosted.win_score > base_score

    penalized = store.apply_feedback(
        "fde_enterprise",
        ParentFeedbackRequest(
            doc_id="kb_custom_mold_freight",
            action="mark_flop",
        ),
    )
    assert penalized.rejected_count == 1
    assert penalized.outcome_status == "flop"
    assert penalized.win_score < boosted.win_score

    # Risk blacklist deterministic detection
    redlines = store.scan_risk_blacklist(
        "fde_enterprise",
        "这套方案全网第一，百分百保底回本，快加我微信领资料！",
    )
    matched_terms = {r.matched_pattern for r in redlines}
    assert "全网第一" in matched_terms
    assert "百分百保底" in matched_terms
    assert "加我微信" in matched_terms


def test_triage_gate_filters_noise_and_prevents_dev_jargon_polluting_boss_pack(tmp_path: Path) -> None:
    store = ParentStore(tmp_path / "packs")
    mgr = DomainPackManager(store)
    triage = ViralBatchTriageEngine(store, mgr)

    synthetic_batch = [
        # 1. Empty / missing subtitle water post -> filtered_noise
        {
            "id": "syn_001",
            "title": "#日常打卡 #创业者",
            "desc": "#日常打卡 #创业者 #热门音乐",
            "caption": "",
            "has_transcript": False,
        },
        # 2. Off-topic entertainment -> filtered_noise
        {
            "id": "syn_002",
            "category": "影视情感",
            "title": "这段电影台词看哭了多少成年人",
            "caption": "成年人的崩溃往往就在一瞬间，电影里男主角在雨夜街头回头的那一刻，所有委屈都涌上心头，愿你有人懂你的欲言又止。",
        },
        # 3. Grey-hat crawler/reverse engineering -> filtered_noise
        {
            "id": "syn_003",
            "category": "爬虫逆向 / 技术",
            "title": "某平台签名参数抓包逆向教程",
            "caption": "今天演示怎么用抓包解密工具分析接口签名并绕过风控校验批量拉取列表数据，附脚本配置说明。",
        },
        # 4. Programmer Agent/MCP/RAG framework deep-dive -> MUST go to fde_frontier_ai_pm, NEVER fde_enterprise!
        {
            "id": "syn_004",
            "category": "Agent 技术",
            "title": "手把手拆解 Multi-Agent 上下文窗口与 MCP 工具编排",
            "caption": (
                "很多工程师用 LangGraph 和 Claude Code 搭智能体时，经常把全部 MCP 工具 Schema 一股脑塞进上下文窗口，"
                "导致 Token消耗翻倍而且 Embedding 向量数据库检索召回的片段互相打架。正确姿势是做好 Harness 评测集构建与按需工具加载。"
            ),
            "tags": ["模型与Agent框架", "岗位定义与人才"],
            "model_mentions": ["Agent", "MCP", "RAG"],
        },
        # 5. Authentic boss ROI & factory landing case -> MUST go to fde_enterprise!
        {
            "id": "syn_005",
            "category": "FDE 与企业服务",
            "client_type": "年产值两亿卫浴五金制造工厂（企业老板）",
            "delivery_stage": "定制交付",
            "title": "卫浴厂老板算清一笔排产与报价损耗账",
            "caption": (
                "上个月去佛山一家年产值两亿的卫浴五金厂驻场，老板拉着我站在车间门口算账："
                "厂里三十多个跟单每天在采购、仓储和财务三套表格之间来回抄数据，光是非标定制件报错电镀损耗和漏催尾款，一年就少赚一百多万毛利。"
                "我们花三周把报价核验与发货对账拉齐成一张台面清单，差额自动标红交财务主管签字，当月就把积压对账单全清平了。"
            ),
            "tags": ["落地案例", "交付模式与流程"],
            "stats": {"digg": 1200, "collect": 860, "comment": 95, "share": 310, "fetched": True},
        },
        # 6. Exact duplicate of #5 -> deduplicated / filtered
        {
            "id": "syn_006",
            "category": "FDE 与企业服务",
            "title": "重复搬运的卫浴厂驻场算账视频",
            "caption": (
                "上个月去佛山一家年产值两亿的卫浴五金厂驻场，老板拉着我站在车间门口算账："
                "厂里三十多个跟单每天在采购、仓储和财务三套表格之间来回抄数据，光是非标定制件报错电镀损耗和漏催尾款，一年就少赚一百多万毛利。"
                "我们花三周把报价核验与发货对账拉齐成一张台面清单，差额自动标红交财务主管签字，当月就把积压对账单全清平了。"
            ),
        },
    ]

    report = triage.triage_batch(synthetic_batch, persist=True)
    assert report.total_input == 6
    assert report.persisted_counts.get("fde_enterprise") == 1
    assert report.persisted_counts.get("fde_frontier_ai_pm") == 1
    assert report.filtered_noise_count == 4

    by_id = {d.raw_id: d for d in report.decisions}
    assert by_id["syn_001"].bucket == "filtered_noise"
    assert by_id["syn_002"].bucket == "filtered_noise"
    assert by_id["syn_003"].bucket == "filtered_noise"
    assert by_id["syn_004"].bucket == "fde_frontier_ai_pm"
    assert by_id["syn_005"].bucket == "fde_enterprise"
    assert by_id["syn_006"].deduplicated is True

    # Verify programmer MCP/LangGraph script NEVER entered `fde_enterprise`
    ent_texts = "\n".join(d.full_text for d in store.list_documents("fde_enterprise"))
    assert "LangGraph" not in ent_texts
    assert "卫浴五金厂驻场" in ent_texts

    # Verify sanitized report summary contains zero raw IDs or author handles
    sanitized = build_sanitized_triage_summary(report, store)
    assert sanitized["packs"]["fde_enterprise"]["triaged_doc_count"] == 1
    assert sanitized["packs"]["fde_enterprise"]["all_sha256_untruncated"] is True
    assert "syn_005" not in str(sanitized["packs"])


def test_triage_zero_enterprise_score_rag_interview_skill_github_never_enters_boss_pack(tmp_path: Path) -> None:
    """Regression test for QA BLOCKER-1: items with enterprise_hits == 0 and frontier_pm >= 1
    (RAG interview, Skill tutorial, GitHub weekly, Pre-train/Post-train talk, VibeCoding)
    MUST route to `fde_frontier_ai_pm` and NEVER fall into `fde_enterprise`."""
    store = ParentStore(tmp_path / "packs_reg")
    mgr = DomainPackManager(store)
    triage = ViralBatchTriageEngine(store, mgr)

    edge_batch = [
        {
            "id": "reg_rag_interview",
            "title": "AI Agent面试：RAG调优六连问",
            "caption": "今天梳理一下面试官最爱追问的企业级 RAG 调优六连问：当 PDF 表格跨页切块丢失表头语义时，如何评估召回精度与重排延迟之间的工程折中方案。",
        },
        {
            "id": "reg_skill_tutorial",
            "title": "一天怒写两万行代码！这究竟是个什么神仙skill？",
            "caption": "大多数开发者还不清楚一个标准 skill 文件目录里应该放哪些触发描述和脚本约束，今天手把手演示如何把重复编码工作封装成可复用技能包。",
        },
        {
            "id": "reg_github_weekly",
            "title": "Github一周热点：超轻量的本地自动化助手",
            "caption": "本期开源周报盘点近期星标飙升的轻量级本地开发工具链，支持纯命令行快速接入自定义工作流编排与消息推送，部署配置不到十分钟。",
        },
        {
            "id": "reg_pretrain_talk",
            "title": "大模型研究员深度访谈：AI范式巨变",
            "caption": "从 Pre-train 预训练扩展定律走向 Post-train 强化推理范式，研发团队的人才结构与评测基准正在经历彻底重构，算法架构师该如何应对。",
        },
        {
            "id": "reg_meituan_2nd_round",
            "title": "大厂AI应用开发二面复盘",
            "caption": "二面面试重点非常集中，面试官不再泛泛追问概念定义，而是直接给一道线上长上下文延迟抖动的真实故障题，考察状态裁剪与评测归因思路。",
        },
    ]

    report = triage.triage_batch(edge_batch, persist=True)
    assert report.persisted_counts.get("fde_enterprise", 0) == 0, (
        f"Developer/interview/RAG/Skill items leaked into fde_enterprise: {report.decisions}"
    )
    assert report.persisted_counts.get("fde_frontier_ai_pm", 0) == 5
    for dec in report.decisions:
        assert dec.bucket == "fde_frontier_ai_pm"


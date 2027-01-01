"""Multi-Domain Pack Manifest v2, 4-Tier Vertical Seeds, and One-Click Import/Export (`backend/app/knowledge/domain_pack.py`).

Implements the owner-locked 4-Step Vertical Validation Ladder & 30-minute zero-engine-change
replication contract:
  - Pack 1: `fde_enterprise` (`企业落地 · 老板获客`) — owner plain-speech accounting pack.
  - Pack 2: `fde_frontier_ai_pm` (`FDE 前沿 · AI 产品经理`) — FDE/AI-PM methodology pack.
  - Pack 3: `hk_insurance` (`香港保险 · 强合规`) — strict financial compliance pack.
  - Pack 4: `cross_border` (`跨境出海 · 多市场`) — overseas warehouse & cross-border net-profit pack.

Canonical pack id order is locked to `DOMAIN_PACK_ORDER`. Every industry-specific behavior
(topic seed, voice profile, visual profile, real scene style, motion copy slots, redline policy,
triage signals) is declarative inside `packs/{pack_id}/pack.json` (DomainPackManifest v2).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.knowledge.parent_store import (
    KNOWLEDGE_CATEGORIES,
    ParentDocument,
    ParentIngestRequest,
    ParentStore,
)
from app.schemas import utc_now_iso

DEFAULT_PACK_ID = "fde_enterprise"
DOMAIN_PACK_ORDER: tuple[str, ...] = (
    "fde_enterprise",
    "fde_frontier_ai_pm",
    "hk_insurance",
    "cross_border",
)

ComplianceLevel = Literal[
    "standard_b2b",
    "tech_editorial",
    "strict_financial",
    "cross_border_trade",
]
PackStatus = Literal["active", "template_ready"]
VideoThemeIdLiteral = Literal[
    "editorial_bright_magazine",
    "clean_white_infographic",
    "dark_cinema",
]
VIDEO_THEME_IDS: tuple[str, ...] = (
    "editorial_bright_magazine",
    "clean_white_infographic",
    "dark_cinema",
)
MIN_COLD_START_COUNTS: dict[str, int] = {
    "viral_scripts": 5,
    "boss_quotes": 3,
    "delivery_ledger": 3,
    "risk_blacklist": 3,
    "visual_rhythm_dna": 2,
}

_PACK_ID_RE = re.compile(r"^[a-z0-9_]{2,64}$")


class DomainPackManifest(BaseModel):
    """DomainPackManifest v2 — declarative industry configuration (all v2 blocks have safe defaults)."""

    pack_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=120)
    short_label: str = Field(default="", max_length=80)
    stage_tier: int = Field(default=1, ge=1, le=10)
    status: PackStatus = "active"
    description: str = Field(default="", max_length=400)
    target_audience: str = Field(..., min_length=2, max_length=240)
    benchmark_accounts: list[str] = Field(default_factory=list)
    tone_rules: list[str] = Field(default_factory=list)
    compliance_level: ComplianceLevel = "standard_b2b"
    # --- v2 Declarative Industry Config Blocks (backward-compatible defaults) ---
    default_seed_topic: str = Field(default="", max_length=400)
    voice_profile: dict[str, Any] = Field(default_factory=dict)
    visual_profile: dict[str, Any] = Field(default_factory=dict)
    real_scene_style: dict[str, Any] = Field(default_factory=dict)
    motion_copy_slots: dict[str, Any] = Field(default_factory=dict)
    redline_policy: dict[str, Any] = Field(default_factory=dict)
    triage_signals: dict[str, Any] = Field(default_factory=dict)
    category_counts: dict[str, int] = Field(default_factory=dict)
    updated_at: str = Field(default_factory=utc_now_iso)

    # ---- Derived accessors consumed by engine modules (zero hardcoded pack branches) ----
    @property
    def default_theme_id(self) -> str:
        raw = str(self.visual_profile.get("default_theme_id") or "").strip()
        return raw if raw in VIDEO_THEME_IDS else "editorial_bright_magazine"

    @property
    def allowed_theme_ids(self) -> list[str]:
        raw = self.visual_profile.get("allowed_theme_ids")
        if isinstance(raw, list):
            valid = [str(t).strip() for t in raw if str(t).strip() in VIDEO_THEME_IDS]
            if valid:
                return valid
        return [self.default_theme_id]

    @property
    def preferred_plate_ids(self) -> list[str]:
        raw = self.visual_profile.get("preferred_plate_ids")
        if isinstance(raw, list):
            return [str(t).strip() for t in raw if str(t).strip()]
        return []

    @property
    def requires_disclaimer(self) -> bool:
        return bool(self.redline_policy.get("require_disclaimer", False))

    @property
    def mandatory_disclaimers(self) -> list[str]:
        raw = self.redline_policy.get("mandatory_disclaimers")
        if isinstance(raw, list):
            return [str(t).strip() for t in raw if str(t).strip()]
        single = str(self.redline_policy.get("disclaimer_footer") or "").strip()
        return [single] if single else []

    @property
    def disclaimer_footer(self) -> str:
        footer = str(self.motion_copy_slots.get("disclaimer_footer") or "").strip()
        if footer:
            return footer
        mand = self.mandatory_disclaimers
        return mand[0] if mand else ""

    @property
    def forbidden_cross_pack_tokens(self) -> list[str]:
        raw = (
            self.redline_policy.get("forbidden_cross_pack_tokens")
            or self.redline_policy.get("block_terms_extra")
            or []
        )
        return [str(t).strip() for t in raw if str(t).strip()]

    @property
    def exempt_terms(self) -> list[str]:
        raw = self.redline_policy.get("exempt_terms") or []
        return [str(t).strip() for t in raw if str(t).strip()]

    def speech_rate_cps(self, default: float = 4.2) -> float:
        raw = self.voice_profile.get(
            "speech_rate_cps", self.voice_profile.get("chars_per_sec", default)
        )
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return default
        return val if val > 0 else default

    # Backward compatible alias
    def chars_per_sec(self, default: float = 4.2) -> float:
        return self.speech_rate_cps(default)

    def jargon_policy(self) -> str:
        raw = str(self.voice_profile.get("jargon_policy") or "").strip()
        if raw in {"strip_engineering_jargon", "preserve_domain_terms"}:
            return raw
        return "strip_engineering_jargon"

    def rewrite_mode(self) -> str:
        return str(self.voice_profile.get("rewrite_mode") or "").strip()

    def bgm_preset(self) -> str:
        """Declarative per-vertical BGM preset id (falls back to the legacy brand-safe default)."""
        raw = str(self.voice_profile.get("bgm_preset") or "").strip()
        valid = {
            "upbeat_funk_pluck",
            "corporate_intel_pulse",
            "minimal_tech_pulse",
            "calm_financial_piano",
            "crisp_business_groove",
            "none",
        }
        return raw if raw in valid else "upbeat_funk_pluck"

    def capture_search_query(self) -> str:
        """Declarative on-screen capture typing query for this vertical's live demo ledger."""
        return str(self.visual_profile.get("capture_search_query") or "").strip()

    def capture_anomaly_ref(self) -> str:
        """Declarative anomaly-row reference the capture typing query MUST mention."""
        return str(self.visual_profile.get("capture_anomaly_ref") or "").strip()

    def validate_capture_search_query(self, query: str) -> list[str]:
        """Return contract violations for a capture typing query (empty list means valid).

        Generic rule (zero pack-id branches): the typed query must be non-empty and must
        reference the pack-declared anomaly row ref, so a foreign ledger id (e.g. another
        vertical's `402`) can never be typed into this vertical's live demo page.
        """
        q = (query or "").strip()
        issues: list[str] = []
        if not q:
            issues.append("capture_query_empty")
            return issues
        ref = self.capture_anomaly_ref()
        if ref and ref.lower() not in q.lower():
            issues.append(f"capture_query_missing_anomaly_ref:{ref}")
        return issues

    def capture_query_ok(self, query: str) -> bool:
        return not self.validate_capture_search_query(query)

    def allowed_domain_terms(self) -> list[str]:
        raw = self.voice_profile.get("allowed_domain_terms") or []
        return [str(t).strip() for t in raw if str(t).strip()]

    def redline_policy_for(self, key: str, default: Any = None) -> Any:
        return self.redline_policy.get(key, default)


class DomainPackCreateRequest(BaseModel):
    pack_id: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=120)
    short_label: str | None = Field(default=None, max_length=80)
    stage_tier: int = Field(default=5, ge=1, le=10)
    status: PackStatus = "active"
    description: str = Field(default="", max_length=400)
    target_audience: str = Field(..., min_length=2, max_length=240)
    benchmark_accounts: list[str] = Field(default_factory=list)
    tone_rules: list[str] = Field(default_factory=list)
    compliance_level: ComplianceLevel = "standard_b2b"
    default_seed_topic: str = Field(default="", max_length=400)
    voice_profile: dict[str, Any] = Field(default_factory=dict)
    visual_profile: dict[str, Any] = Field(default_factory=dict)
    real_scene_style: dict[str, Any] = Field(default_factory=dict)
    motion_copy_slots: dict[str, Any] = Field(default_factory=dict)
    redline_policy: dict[str, Any] = Field(default_factory=dict)
    triage_signals: dict[str, Any] = Field(default_factory=dict)


class DomainPackBundle(BaseModel):
    schema_version: str = "2.0"
    manifest: DomainPackManifest
    documents: list[ParentDocument] = Field(default_factory=list)
    exported_at: str = Field(default_factory=utc_now_iso)


class DomainPackImportRequest(BaseModel):
    bundle: DomainPackBundle
    merge_strategy: Literal["upsert", "skip_existing"] = "upsert"


def _seed_manifests() -> list[DomainPackManifest]:
    return [
        DomainPackManifest(
            pack_id="fde_enterprise",
            display_name="企业落地 · 老板获客",
            short_label="企业落地 · 老板获客",
            stage_tier=1,
            status="active",
            description="面向制造业、外贸货代、批发档口与连锁门店一把手的真实算账短视频弹药包，零程序员技术黑话。",
            target_audience="传统制造业厂长、外贸与跨境货代老板、批发档口经营者、多门店连锁创始人",
            benchmark_accounts=[
                "珠三角制造业驻场交付顾问（脱敏样板）",
                "外贸供应链单据核验实战号（脱敏样板）",
                "实体门店人效与现金流算账号（脱敏样板）",
            ],
            tone_rules=[
                "前 2.5 秒直接亮出单据缺口、漏收金额或熬夜对账痛点，禁用互联网宏大叙事开场",
                "只用老板站在仓库和车间门口脱口而出的大白话，严禁堆砌底层参数与架构名词",
                "所有耗时、回本周期与提效数字必须严格落在交付账本真实能力边界内，留人工终审签字环节",
                "转折处留 0.4 秒停顿，核心亏损或回本数字揭晓前留 0.9 秒静默",
            ],
            compliance_level="standard_b2b",
            default_seed_topic="装柜前三方单据差 48 箱：AI 3 分钟标红异常，别等月底盘账白干半个月",
            voice_profile={
                "speaker_role": "驻场企业落地交付顾问（老板算账口吻）",
                "rewrite_mode": "boss_plain_accounting",
                "jargon_policy": "strip_engineering_jargon",
                "allowed_domain_terms": ["单据核验", "报价工时", "应收对账", "损耗率", "毛利测算"],
                "speech_rate_cps": 4.4,
                "pause_pivot_ms": 400,
                "pause_reveal_ms": 900,
                "voice_profile_id": "boss_plain_cn",
                "bgm_mood": "upbeat_warm_pluck",
                "bgm_preset": "upbeat_funk_pluck",
            },
            visual_profile={
                "default_theme_id": "editorial_bright_magazine",
                "allowed_theme_ids": ["editorial_bright_magazine", "clean_white_infographic"],
                "preferred_plate_ids": [
                    "bright_daylight_ledger_desk",
                    "bright_factory_packaging_daylight",
                    "bright_sunny_container_dock",
                ],
                "primary_visual_mix": [
                    "hyperframes_motion",
                    "ai_image_still",
                    "hyperframes_motion",
                    "ai_image_still",
                ],
                "capture_search_query": "402 差额核验",
                "capture_anomaly_ref": "402",
            },
            real_scene_style={
                "prompt_prefix": "Bright sunlit Chinese manufacturing office and logistics ledger desk, clean commercial editorial photography, zero readable numbers or logos",
                "negative_prompt_extra": "neon casino, gold coins, cash stacks, luxury yacht, fantasy lighting",
                "camera_lens": "35mm editorial documentary lens",
                "lighting_mood": "soft natural daylight",
                "scene_templates": {
                    "opening_tension": "Bright sunlit factory office desk with stacked purchase orders and a clean tablet checklist",
                    "ledger_review": "Daylight warehouse packing bench with neatly arranged cartons and clipboard audit sheets",
                    "boss_verdict": "Warm bright small-business owner office at morning window with tidy ledger folder and ceramic tea cup",
                },
                "capture_demo_urls": [],
            },
            motion_copy_slots={
                "kicker_badge": "实体老板算账现场",
                "evidence_label": "单据实测核对",
                "fallback_headline": "三张单差 48 箱，月底盘账白干半个月",
                "fallback_sub_caption": "装柜前预核对，差额自动标红",
                "old_card_label": "过去 · 人工熬夜核单",
                "new_card_label": "现在 · 装柜前自动标红",
                "step_labels": ["STEP 01 · 单据拉齐", "STEP 02 · 差异标红", "VERDICT · 人工终审"],
                "doc_pills": ["单据 ① · 工厂装箱单", "单据 ② · 货代水单", "单据 ③ · 出库回执"],
                "step2_metric": "差额标红",
                "step2_suffix": "交主管拍板",
                "doc_unit": "箱",
                "doc_metrics": ["620", "572", "-48"],
                "cta_footer": "对照自家单据核验",
                "disclaimer_footer": "",
            },
            redline_policy={
                "enable_tier0_universal": True,
                "require_disclaimer": False,
                "mandatory_disclaimers": [],
                "exempt_terms": ["单据核验", "毛利测算"],
                "block_terms_extra": ["100%零失误", "无人值守打款", "3天回本", "免人工签字"],
                "forbidden_cross_pack_tokens": [
                    "保单分红",
                    "分红实现率",
                    "签单返佣",
                    "虚拟仓",
                    "头程海运",
                    "免箱期",
                    "多智能体编排",
                ],
            },
            triage_signals={
                "positive_keywords": ["工厂", "老板", "装柜", "报价", "对账", "档口", "车间", "供货", "毛利", "损耗"],
                "veto_keywords": ["MCP", "LangGraph", "Prompt工程", "知识图谱", "保单", "分红实现率", "海外仓"],
            },
        ),
        DomainPackManifest(
            pack_id="fde_frontier_ai_pm",
            display_name="FDE 前沿 · AI 产品经理",
            short_label="FDE 前沿 · AI 产品经理",
            stage_tier=2,
            status="active",
            description="面向驻场交付工程师（FDE）、企业 AI 产品经理与技术负责人的深度交付方法论与工作流拆解弹药包。",
            target_audience="驻场 FDE 工程师、B 端 AI 产品经理、企业数字化架构负责人、智能体交付团队主管",
            benchmark_accounts=[
                "一线驻场 FDE 交付复盘笔记（脱敏样板）",
                "B 端 AI 产品经理评测与状态机专栏（脱敏样板）",
            ],
            tone_rules=[
                "聚焦从演示样机到生产上线的脏数据鸿沟、黄金评测集与人机协同兜底机制",
                "用真实交付踩坑对比通用聊天框与嵌入式业务状态机的差异，拒绝空谈通用人工智能噱头",
                "严禁泄露任何客户私有数据库表名、真实接口地址或未脱敏生产日志",
            ],
            compliance_level="tech_editorial",
            default_seed_topic="为什么 90% 企业 Agent 死在 Demo 之后？拆解从聊天框到状态机的 3 道工程鸿沟",
            voice_profile={
                "speaker_role": "驻场 FDE / B 端 AI 产品经理深度复盘者",
                "rewrite_mode": "technical_review",
                "jargon_policy": "preserve_domain_terms",
                "allowed_domain_terms": [
                    "状态机",
                    "脏数据",
                    "黄金评测集",
                    "回归门禁",
                    "前缀缓存",
                    "上下文工程",
                    "爆炸半径",
                    "整篇 Parent",
                ],
                "speech_rate_cps": 4.5,
                "pause_pivot_ms": 400,
                "pause_reveal_ms": 750,
                "voice_profile_id": "fde_calm_review_cn",
                "bgm_mood": "minimal_tech_pulse",
                "bgm_preset": "minimal_tech_pulse",
            },
            visual_profile={
                "default_theme_id": "clean_white_infographic",
                "allowed_theme_ids": ["clean_white_infographic", "editorial_bright_magazine"],
                "preferred_plate_ids": [
                    "bright_whiteboard_analytics_grid",
                ],
                "primary_visual_mix": [
                    "hyperframes_motion",
                    "ai_image_still",
                    "computer_use_capture",
                    "ai_image_still",
                ],
                "capture_search_query": "PO-903 错额核验",
                "capture_anomaly_ref": "PO-903",
            },
            real_scene_style={
                "prompt_prefix": "Bright modern enterprise AI product studio, matte white walls, frosted glass partition, brushed aluminum desk surface, cool crisp editorial photography, zero readable numbers, zero logos",
                "negative_prompt_extra": "cardboard boxes, shipping cartons, parcels, gold coins, piles of cash, warehouse pallets, factory floor, insurance policy binder, text, watermark, logo, letters, numbers",
                "camera_lens": "50mm prime editorial",
                "lighting_mood": "cool clean daylight",
                "scene_templates": {
                    "opening_tension": "Bright minimalist matte-white engineering whiteboard wall with abstract pale-blue wireframe diagrams and pastel sticky notes, clean aluminum marker tray, blurred unreadable",
                    "eval_gate": "Clean sunlit product review desk with open laptop showing abstract blue evaluation dashboard charts, matte ceramic mug and aluminum desk lamp",
                    "delivery_verdict": "Modern bright tech studio meeting room with two product managers reviewing a thin clean printed binder on a bare white table",
                },
                "capture_demo_urls": [],
            },
            motion_copy_slots={
                "kicker_badge": "驻场 FDE 工程复盘",
                "evidence_label": "真实交付边界记录",
                "fallback_headline": "90% 企业 Agent 死在 Demo 之后",
                "fallback_sub_caption": "从聊天框到状态机的 3 道工程鸿沟",
                "old_card_label": "玩具原型 · 靠自由对话硬撑",
                "new_card_label": "生产架构 · 状态机加回归门禁",
                "step_labels": [
                    "STEP 01 · 脏数据归一化",
                    "STEP 02 · 黄金评测门禁",
                    "VERDICT · 交付兜底底线",
                ],
                "doc_pills": [
                    "文件 ① · 异构主数据清单",
                    "文件 ② · 黄金回归评测集",
                    "文件 ③ · 端到端 P95 延迟报告",
                ],
                "step2_metric": "回归门禁",
                "step2_suffix": "错一题就拦",
                "doc_unit": "",
                "doc_metrics": ["清单", "评测集", "门禁"],
                "cta_footer": "按真实交付边界做架构",
                "disclaimer_footer": "",
            },
            redline_policy={
                "enable_tier0_universal": True,
                "require_disclaimer": False,
                "mandatory_disclaimers": [],
                "exempt_terms": ["零幻觉", "回归评测", "P95 延迟"],
                "block_terms_extra": ["替代全员", "开除整个研发部", "百分百全网最强模型", "客户库表泄露"],
                "forbidden_cross_pack_tokens": [
                    "装柜",
                    "档口",
                    "保单分红",
                    "分红实现率",
                    "签单返佣",
                    "虚拟仓",
                    "头程海运",
                    "免箱期",
                ],
            },
            triage_signals={
                "positive_keywords": [
                    "Agent",
                    "FDE",
                    "RAG",
                    "MCP",
                    "Harness",
                    "评测集",
                    "状态机",
                    "上下文",
                    "提示词",
                    "AI 产品经理",
                ],
                "veto_keywords": ["装柜", "档口", "工厂报价", "保单", "分红实现率", "海外仓", "头程海运"],
            },
        ),
        DomainPackManifest(
            pack_id="hk_insurance",
            display_name="香港保险 · 强合规",
            short_label="香港保险 · 强合规",
            stage_tier=3,
            status="active",
            description="强金融监管合规冷启动包，覆盖持牌顾问条款客观拆解、储蓄分红实现率口径与高净值家庭保障结构分析。",
            target_audience="持牌财富管理顾问、家庭保障规划师、高净值跨境资产配置研究读者",
            benchmark_accounts=[
                "持牌精算条款客观拆解样板（脱敏样板）",
                "香港储蓄险分红实现率口径拆解号（脱敏样板）",
            ],
            tone_rules=[
                "客观拆解保单现金价值结构、保证与非保证分红口径差异，必须声明过往分红实现率不代表未来表现",
                "严禁任何保本高息、百分百达成或跨境违规返佣诱导话术",
                "先立条款口径边界，再拆结构，语速克制留白充分",
            ],
            compliance_level="strict_financial",
            default_seed_topic="拆解香港储蓄险分红实现率：保证收益与非保证演示之间，普通家庭最容易看错的 3 行小字",
            voice_profile={
                "speaker_role": "持牌跨境财富与精算条款拆解顾问",
                "rewrite_mode": "compliant_advisory",
                "jargon_policy": "preserve_domain_terms",
                "allowed_domain_terms": ["分红实现率", "保证现金价值", "非保证终期红利", "冷静期", "退保价值"],
                "speech_rate_cps": 3.6,
                "pause_pivot_ms": 450,
                "pause_reveal_ms": 850,
                "voice_profile_id": "steady_advisory_cn",
                "bgm_mood": "minimal_editorial_piano",
                "bgm_preset": "calm_financial_piano",
            },
            visual_profile={
                "default_theme_id": "dark_cinema",
                "allowed_theme_ids": ["dark_cinema", "clean_white_infographic"],
                "preferred_plate_ids": [
                    "dark_cinema_gradient",
                ],
                "primary_visual_mix": [
                    "hyperframes_motion",
                    "ai_image_still",
                    "hyperframes_motion",
                    "ai_image_still",
                ],
            },
            real_scene_style={
                "prompt_prefix": "Moody luxury Hong Kong Central private wealth advisory salon at dusk, dark charcoal walls, warm brass table lamp, deep espresso leather, understated cinematic editorial photography, zero readable numbers, zero logos",
                "negative_prompt_extra": "cardboard boxes, shipping cartons, parcels, gold coins, piles of cash, cash stacks, warehouse pallets, factory floor, neon casino, text, watermark, logo, letters, numbers",
                "camera_lens": "50mm prime editorial",
                "lighting_mood": "warm low-key tungsten and dusk harbour light",
                "scene_templates": {
                    "opening_tension": "Dark walnut advisory table in a dim luxury Hong Kong harbour-view salon at dusk, closed black leather policy binder and brass desk lamp, cinematic chiaroscuro",
                    "clause_review": "Two licensed advisors reviewing neutral printed binder pages under warm low-key brass lighting in a dark charcoal meeting room, blurred unreadable graphics, cinematic editorial",
                    "family_verdict": "Calm dark-charcoal study desk at night with neat black folder, ceramic tea cup and warm brass lamp glow, high-net-worth cinematic editorial tone",
                },
                "capture_demo_urls": [],
            },
            motion_copy_slots={
                "kicker_badge": "条款口径客观拆解",
                "evidence_label": "官方披露口径核对",
                "fallback_headline": "看清保证与非保证，再谈长期配置",
                "fallback_sub_caption": "先核条款结构，不盲信演示总数",
                "old_card_label": "常见误区 · 只看非保证总演示",
                "new_card_label": "合规核对 · 拆开保证与实现率",
                "step_labels": [
                    "STEP 01 · 保证现金价值",
                    "STEP 02 · 历史实现率披露",
                    "VERDICT · 理性配置边界",
                ],
                "doc_pills": [
                    "文件 ① · 保单利益演示表",
                    "文件 ② · 保司官方实现率披露",
                    "文件 ③ · 冷静期与退保条款",
                ],
                "step2_metric": "3 项核心条款",
                "step2_suffix": "按官方披露口径",
                "doc_unit": "",
                "doc_metrics": ["保证", "非保证", "≠"],
                "cta_footer": "按家庭现金流结构理性评估",
                "disclaimer_footer": "过往分红实现率不代表未来表现，非保证红利存在波动风险",
            },
            redline_policy={
                "enable_tier0_universal": True,
                "require_disclaimer": True,
                "mandatory_disclaimers": ["过往分红实现率不代表未来表现"],
                "exempt_terms": ["分红实现率", "演示收益口径", "历史分红实现率披露", "保证现金价值"],
                "block_terms_extra": [
                    "保本高息",
                    "保本保收益",
                    "稳赚七厘",
                    "稳赚八厘",
                    "保证百分百实现分红",
                    "签单返佣",
                    "私下返佣",
                ],
                "forbidden_cross_pack_tokens": [
                    "装柜",
                    "盐田晚班",
                    "货代码头水单",
                    "车间",
                    "档口",
                    "虚拟仓",
                    "头程海运",
                    "免箱期",
                    "多智能体编排",
                ],
            },
            triage_signals={
                "positive_keywords": [
                    "香港保险",
                    "储蓄分红",
                    "分红实现率",
                    "保证现金价值",
                    "冷静期",
                    "重疾条款",
                    "保单",
                    "退保",
                ],
                "veto_keywords": ["装柜", "刷单", "尾程物流", "MCP", "Prompt工程"],
            },
        ),
        DomainPackManifest(
            pack_id="cross_border",
            display_name="跨境出海 · 多市场",
            short_label="跨境出海 · 多市场",
            stage_tier=4,
            status="active",
            description="覆盖欧美与东南亚跨境独立站、海外仓履约、头程免箱期与尾程净利实操的跨境出海弹药包。",
            target_audience="跨境独立站卖家、海外仓与尾程物流负责人、出海品牌内容运营团队",
            benchmark_accounts=[
                "北美海外仓履约与退换货算账样板（脱敏样板）",
                "独立站 SKU 净利红线测算号（脱敏样板）",
            ],
            tone_rules=[
                "围绕头程海运免箱期、海外仓动销周转率与真实签收时效算净利账",
                "严格遵守目标市场广告披露与物流时效真实性规范，严禁虚构本地仓现货",
                "直给数据与实操清单，拒绝空泛出海口号",
            ],
            compliance_level="cross_border_trade",
            default_seed_topic="北美海外仓旺季滞港费暴涨：用头程免箱期 + 尾程超重看板 5 分钟算出真实 SKU 净利红线",
            voice_profile={
                "speaker_role": "北美海外仓与独立站一线运营操盘手",
                "rewrite_mode": "field_ops_direct",
                "jargon_policy": "preserve_domain_terms",
                "allowed_domain_terms": ["头程海运", "免箱期", "尾程分区", "动销周转", "滞港费", "退货二次上架"],
                "speech_rate_cps": 4.6,
                "pause_pivot_ms": 400,
                "pause_reveal_ms": 700,
                "voice_profile_id": "sharp_ops_cn",
                "bgm_mood": "crisp_modern_beat",
                "bgm_preset": "crisp_business_groove",
            },
            visual_profile={
                "default_theme_id": "clean_white_infographic",
                "allowed_theme_ids": ["clean_white_infographic", "editorial_bright_magazine"],
                "preferred_plate_ids": [
                    "bright_sunny_container_dock",
                    "bright_daylight_ledger_desk",
                    "bright_factory_packaging_daylight",
                ],
                "primary_visual_mix": [
                    "hyperframes_motion",
                    "computer_use_capture",
                    "ai_image_still",
                    "hyperframes_motion",
                ],
                "capture_search_query": "FBA-06 超重核验",
                "capture_anomaly_ref": "FBA-06",
            },
            real_scene_style={
                "prompt_prefix": "Bright sunlit North American overseas warehouse fulfillment bay and cross-border ops desk, clean commercial editorial photography, zero readable numbers or logos",
                "negative_prompt_extra": "insurance policy, private wealth lounge, factory CNC workshop, wholesale market stall, gold coins, piles of cash, text, watermark",
                "camera_lens": "35mm editorial documentary lens",
                "lighting_mood": "crisp morning daylight",
                "scene_templates": {
                    "opening_tension": "Sunlit overseas warehouse pallet bay with export cartons and a clean tablet inventory checklist",
                    "freight_review": "Bright cross-border operations desk with abstract shipping timeline dashboard on laptop, blurred unreadable details",
                    "netprofit_verdict": "Clean morning logistics office with neatly stacked folders and a small parcel sample on desk",
                },
                "capture_demo_urls": ["demo_pages/cross_border_fba_ledger.html"],
            },
            motion_copy_slots={
                "kicker_badge": "海外仓净利实操",
                "evidence_label": "真实履约成本核对",
                "fallback_headline": "滞港费吃掉净利：先算免箱期和尾程账",
                "fallback_sub_caption": "头程 + 仓储 + 尾程三段拆账",
                "old_card_label": "粗算 · 只看平台售价减采购价",
                "new_card_label": "实算 · 免箱期与超重尾程全计入",
                "step_labels": [
                    "STEP 01 · 头程免箱期",
                    "STEP 02 · 尾程分区计费",
                    "VERDICT · SKU 净利红线",
                ],
                "doc_pills": [
                    "文件 ① · 头程海运提单与免箱期",
                    "文件 ② · 海外仓入库签收单",
                    "文件 ③ · 尾程分区超重账单",
                ],
                "step2_metric": "净利红线",
                "step2_suffix": "三段成本摊开",
                "doc_unit": "",
                "doc_metrics": ["头程", "仓储", "尾程"],
                "cta_footer": "按真实成本核算净利红线",
                "disclaimer_footer": "",
            },
            redline_policy={
                "enable_tier0_universal": True,
                "require_disclaimer": False,
                "mandatory_disclaimers": [],
                "exempt_terms": ["免箱期", "尾程分区计费", "限时达时效说明"],
                "block_terms_extra": [
                    "虚拟仓冒充本土",
                    "刷单测评包过",
                    "百分百防封店",
                    "躺赚美金",
                ],
                "forbidden_cross_pack_tokens": [
                    "装柜",
                    "盐田晚班",
                    "货代码头水单",
                    "车间",
                    "档口",
                    "保单",
                    "分红实现率",
                    "签单返佣",
                    "多智能体编排",
                ],
            },
            triage_signals={
                "positive_keywords": [
                    "海外仓",
                    "独立站",
                    "头程海运",
                    "免箱期",
                    "尾程",
                    "跨境",
                    "SKU",
                    "FBA",
                    "滞港费",
                ],
                "veto_keywords": ["保单", "分红实现率", "车间", "档口", "MCP", "Prompt工程"],
            },
        ),
    ]


def _seed_documents() -> list[ParentIngestRequest]:
    """Build 100% sanitized, full-length (360-490 chars for viral_scripts) open-source seed items."""
    docs: list[ParentIngestRequest] = [
        # =====================================================================
        # PACK 1: fde_enterprise — 01 viral_scripts (8 complete 370-480 char scripts)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_001_freight_ledger",
            title="货代装柜对账熬到凌晨：三张单子少算一笔赔掉整柜毛利",
            full_text=(
                "做外贸和跨境海运的老板最怕什么？真不是船期晚两天，是月底财务抱着十几份装箱单、报关底单和货代水单逐行核对。"
                "珠三角一家做专线拼箱的货代团队，每周发走三十多条高柜，工厂手写装箱单、拖车行回执、目的港海外仓入库单各用各的表格，连箱规字段名都对不上，群里业务员还经常在封柜前半小时口头改两箱尾数。"
                "上个月光是一个材积泡比和港杂附加费漏填，一票货就少收了一万四千块；老板把过去半年的旧账翻出来一盘点，半年漏收的报关改单费、超期堆存费和短装差额加起来，足足能全款买辆商务车。"
                "我们驻场没让他们推翻老财务系统，直接搭了一套多单据预核对工作流：跟单员装柜前把杂乱水单、聊天改数截图和出库表格一股脑拖进台面，"
                "三分钟自动拉齐柜号、实装箱数、毛重材积和港杂明细，凡是单行箱数差额超过十箱的异常行全部用朱砂红标出来，交给财务主管签字拍板再放行。"
                "以前两个人熬到凌晨一点拿荧光笔划两天，现在封柜前喝杯功夫茶的工夫就把窟窿堵死了。老板算账最实在：工具本身不贵，贵的是辛苦赚来的毛利天天从表格缝里偷偷漏走。"
            ),
            tags=["外贸货代", "装柜对账", "单据核验", "利润防漏"],
            metrics={"views": 218000, "saves": 7400, "qualified_leads": 23, "conversion_grade": "A"},
            outlier_multiplier=4.2,
            outcome_status="converted",
            conversion_notes="吸引 6 家珠三角专线货代与外贸工厂预约单据核验演示",
            structured_meta={
                "industry": "跨境货代与外贸",
                "audience_role": "外贸与专线货代老板",
                "pain_point": "多方单据格式不一、聊天临时改数导致月底对账漏收港杂费与箱数差异",
                "hook_type": "反常识利润漏点算账",
                "turn_logic": "亏钱不是因为没订单，而是散落在手写单与聊天记录里的差额无人闭环",
                "proof_method": "三单合一三分钟自动拉齐柜号箱数，差额超 50 元标红由财务终审",
                "turn_timestamp_ratio": 0.36,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_002_hardware_quote",
            title="非标五金报价慢三天：三成急单死在翻老表格那三小时",
            full_text=(
                "你以为精密五金厂丢单是因为单价比同行贵了五毛钱？其实每天至少有三成优质询盘，死在报价员翻历史表格那三个小时里。"
                "一家做非标机加工零件的四十人老厂，以前全靠两位干了十五年的老师傅盯图纸，拿计算器一步步扒原材料余料损耗、电镀面积、CNC走刀工时、刀具折旧和热处理外协单价，一天顶多报出十二份单子。"
                "客户下午三点发来急件询价，你磨到隔天中午才回过去，人家早上八点早就把定金打给隔壁厂了；更肉疼的是赶上老师傅请假，年轻跟单手抖漏算一道阳极氧化表面处理工序，一单两万件干完，算上包装运费反而倒贴三千八。"
                "我们驻场帮厂里把过去两年一万多条真实成交工时单、外协表面处理价目表和铜铝钢材阶梯价理成显式报价规则库，做成桌面核价助手。"
                "现在销售把客户零件尺寸公差、材质和批量要求填进去，两分钟自动生成高、中、低三档含税毛利测算表，连电镀损耗下限和排产交期余量都标得明明白白，最后由厂长手机上扫一眼拍板发出。"
                "别跟制造业老板谈虚头巴脑的数字化口号，算账就看一件事：每个月只要少漏两笔高毛利加急单、少报废一单亏本价，这套流程第一周就把本钱挣回来了。"
            ),
            tags=["精密五金", "非标报价", "工时核算", "制造业落地"],
            metrics={"views": 196000, "saves": 6850, "qualified_leads": 21, "conversion_grade": "A"},
            outlier_multiplier=3.9,
            outcome_status="converted",
            conversion_notes="五金机加工与注塑厂老板私信咨询报价规则库梳理",
            structured_meta={
                "industry": "精密五金制造",
                "audience_role": "非标机加工与五金厂老板",
                "pain_point": "依赖老师傅手工翻老表核算非标工序成本，响应慢丢急单、新人漏算工序亏毛利",
                "hook_type": "丢单真因反常识拆解",
                "turn_logic": "不是报价高丢单，是三小时手工翻表错过黄金响应窗口且工序损耗算不准",
                "proof_method": "历史成交工时单与材料阶梯价入库，两分钟出三档含税毛利表交厂长终审",
                "turn_timestamp_ratio": 0.39,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_003_apparel_schedule",
            title="服装厂旺季插单改版：版房排产一撞车整条车缝线停工等料",
            full_text=(
                "做服装供应链的老板最肉疼的从来不是面料一米涨两块钱，而是旺季客户临时插单改版，版房排产一撞车，整条车缝线三十号熟手干坐着等裁片，光人工底薪一小时就烧掉上千块。"
                "一家年产值三千多万的女装加工厂，同时给十几个线上快反品牌供货，每周都有买手在群里临时喊话：领口收窄半公分、门襟换古铜色拉链、爆款连夜追单五百件。"
                "以前生产主管全靠墙上一块白板和两条腿满车间跑，哪批主面料还在染厂等缸差确认、哪个样衣师手头压着三张急版、哪条流水线周四下午两点能空出六个车位，台面上根本是一团浆糊。"
                "最要命的是群里传过来三份改过工艺的打样报价单，文件名清一色全叫最终确认版；车间大货裁床师傅一刀下去，做完质检才发现抓成了两周前的旧版纸样，十二箱成衣当场变断码尾货。"
                "我们驻场帮他们把打样单唯一编号留底和插单排产预警拉进同一张台面看板：每次改版强制生成新流水版号并作废旧码，面辅料齐套状态与车位冲突提前四十八小时亮红灯提醒，顺手算出每笔急单插队带来的换线损耗成本。"
                "加工厂赚钱靠的不是工人多熬两个通宵，靠的是开裁前先把版本留底和排产损耗账算得清清楚楚。"
            ),
            tags=["服装供应链", "打样留底", "插单排产", "车间防呆"],
            metrics={"views": 164000, "saves": 5300, "qualified_leads": 17, "conversion_grade": "A"},
            outlier_multiplier=3.3,
            outcome_status="viral",
            conversion_notes="服装与箱包代工厂对唯一版号留底与插单预警共鸣极强",
            structured_meta={
                "industry": "服装加工与纺织供应链",
                "audience_role": "服装厂与代工供应链老板",
                "pain_point": "旺季频繁插单改版、多份同名最终版单据导致拿错旧工艺、车缝线等料停工",
                "hook_type": "车间停工与错版尾货算账",
                "turn_logic": "吞噬利润的不是原料微涨，而是版本混乱与盲目插单造成的换线空转和错裁报废",
                "proof_method": "打样单唯一编号强制留底 + 提前 48 小时面辅料与工位冲突预警",
                "turn_timestamp_ratio": 0.41,
                "source_platform": "weixin_channels",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_004_wholesale_credit",
            title="批发档口年底账面赚五十万兜里剩十万：熟客口头赊账漏催太狠",
            full_text=(
                "做批发的档口老板年底盘账，为什么经常账面算下来毛利赚了五十多万，打开银行账户一看可用现金只剩十万出头？"
                "说穿了，一半压在仓库角落的断码尾货里，另一半全散在几十个熟客聊天框的口头赊账、临时借样和换货差价单里。"
                "早市六点开档忙起来像打仗一样，老拿货客隔着档口喊一句先发三十件米白针织衫、十条黑色西裤，月底跟上批货一起结；打包小哥顺手拿圆珠笔记在装货废纸壳上，下午补货拉包一忙乱，那块纸壳早不知被扫到哪个角落去了。"
                "等过了两个月淡季再去翻旧账，对方说上回有五件抽丝次品早让跑腿退回来了，你翻遍三部工作手机也找不出当时的实发签收底单，碍于多年老客面子只能咬牙抹零认栽，一年下来光这种糊涂账就能漏掉大半年的档口铺租。"
                "我们给档口接了一套极简语音记账与应收核对流程：老板发完包对着手机随口说一句某老板拿走哪款多少件、挂账四千二百块，"
                "十秒钟自动生成带时间戳与款号明细的电子发货确认单发给对方点确认留底，同步扣减档口可用库存；每周五下午四点，系统自动把超期十五天未结清的熟客欠款清单按金额排好推到老板手机上，由老板决定发谁对账。"
                "跟批发老板别聊什么宏大企业管理软件，帮他把忘催的熟客赊账一笔笔体面收回来，比什么大道理都管用。"
            ),
            tags=["批发档口", "赊账催收", "语音记账", "现金流管理"],
            metrics={"views": 245000, "saves": 8900, "qualified_leads": 28, "conversion_grade": "A"},
            outlier_multiplier=4.7,
            outcome_status="converted",
            conversion_notes="档口与建材五金批发老板高频询问语音记账对账流程",
            structured_meta={
                "industry": "服装与日用百货批发档口",
                "audience_role": "批发市场档口老板",
                "pain_point": "早市忙碌靠纸片和语音口头挂账，月底缺出库凭证导致坏账抹零与现金流枯竭",
                "hook_type": "账面赚钱兜里没钱反差钩子",
                "turn_logic": "利润没进兜不是生意不好，是口头调货与无凭证赊账变成了沉默坏账",
                "proof_method": "十秒语音转电子发货确认单并同步库存，超期 15 天应收清单每周自动汇总",
                "turn_timestamp_ratio": 0.37,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_005_coldchain_shrinkage",
            title="连锁生鲜冷链月底盘点：店长凌晨拿荧光笔划报损单还是漏算两成",
            full_text=(
                "开十家以上生鲜熟食或卤味餐饮连锁的老板，每个月最怕看月底财务递上来那张门店进销存与冷链报损汇总表。"
                "每天凌晨四点中央厨房发出的冷鲜肉和卤制半成品，经过冷链车分线配送、门店早班收货过秤、下午切配售卖、晚市八点后打折出清、再到临期报损销毁，中间足足隔着四道手写登记和三套不同表格。"
                "每到月底最后一天，店长下班后熬到半夜一点多，拿着荧光笔一行行核对配送出库单、收银机小票流水和后厨报损本；眼花划漏两行，到底是冷链车半路温控掉链子坏了货、后厨刀工多切了边角损耗、还是早班收货根本没复秤少送了三斤，早就死无对证。"
                "一家拥有十八家直营门店的区域熟食连锁，单店每个月账面不明损耗看着只有三千多块钱，没人当回事，可十八家店一年滚下来就是六十多万纯利润白白打了水漂。"
                "我们驻场把央厨出库电子秤、门店收货拍照回执与晚市收银报损台账拉进同一张日清差异看板：每天晚上闭店后五分钟，自动标红损耗率偏离同商圈均值超过百分之三的异常单品和具体门店，第二天早会区域督导直接拿着差异单去现场查原因。"
                "餐饮连锁拼到下半场就是一厘一毫抠损耗率，把月底熬夜糊涂账变成每晚五分钟日清账，省下来的每一分钱都是老板兜里的纯利。"
            ),
            tags=["连锁餐饮", "冷链报损", "门店盘点", "损耗管控"],
            metrics={"views": 152000, "saves": 4900, "qualified_leads": 15, "conversion_grade": "A"},
            outlier_multiplier=3.1,
            outcome_status="viral",
            conversion_notes="区域连锁餐饮与冻品经销商客户重点关注日清损耗异常标红",
            structured_meta={
                "industry": "连锁餐饮与生鲜冷链",
                "audience_role": "多门店餐饮与生鲜连锁老板",
                "pain_point": "央厨配送、门店称重、晚市报损四道手工账脱节，月底盘点耗时且不明损耗累计惊人",
                "hook_type": "单店小漏乘以门店数滚出六十万净利流失",
                "turn_logic": "月底熬夜盘点只能看见亏了多少钱，只有闭店日清异常标红才能止住次日损耗",
                "proof_method": "央厨出库与门店收货报损三表日清，闭店 5 分钟标红损耗偏离超 3% 的异常单品",
                "turn_timestamp_ratio": 0.40,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_006_clinic_retention",
            title="口腔与轻医美砸十万买客资：一半老客流失在晚上八点后的冷淡回复",
            full_text=(
                "开口腔门诊和轻医美皮肤管理机构的老板，每个月砸十几万投流买新客到店线索，为什么年底一算总账，老客复购率连两成都不到？"
                "真不是院里医生手艺不行，是你前台三位咨询师每天抱着六台工作手机，从早到晚重复回答洗牙后能不能喝冰水、光电项目术后冰敷几分钟、防晒间隔几天这些基础问题，忙到晚上八点下班后根本精疲力尽。"
                "反倒是那些已经做完高客单正畸或年度护理疗程、正好到了术后第七天反应期和第三十天复查窗口的优质老客，因为手工登记的跟进表格漏填了一行日期，静静躺在通讯录里冷冰冰搁置了大半年，人家觉得你收完钱就不管了，转头去了隔壁门诊。"
                "我们驻场没替机构裁掉任何一名真人顾问，只是把院方审定过的合规术后护理知识库，和第3天、第7天、第30天关键回访日历挂进日常工作台。"
                "每天早上九点整，系统自动把当天到期的老客名单、上次到院项目摘要、过敏备注以及一段温和不打扰的合规关怀草稿推到专属顾问屏幕上，由真人顾问核对语气后点一下确认发出，绝不搞冷冰冰的机器群发骚扰。"
                "院长拿计算器算完这笔账当场拍板：不增加一分钱外部买量预算，每家门店每个月只要靠准时关怀多唤回五位老客按期复诊续卡，多出来的净营收就顶得上半个月铺面房租。"
            ),
            tags=["口腔医美", "老客复购", "术后回访", "私域人效"],
            metrics={"views": 179000, "saves": 6100, "qualified_leads": 19, "conversion_grade": "A"},
            outlier_multiplier=3.5,
            outcome_status="converted",
            conversion_notes="连锁口腔与皮肤管理机构负责人认可真人拍板发送的合规唤醒模式",
            structured_meta={
                "industry": "口腔门诊与轻医美服务",
                "audience_role": "连锁口腔与轻医美机构创始人",
                "pain_point": "高价投流获客后依赖手工表格跟进，重复答疑挤占精力导致高价值老客复诊节点漏跟流失",
                "hook_type": "高获客成本与低复购率错配算账",
                "turn_logic": "不缺新客线索，缺的是把术后 3/7/30 天关键唤醒节点稳稳递到真人顾问手边",
                "proof_method": "合规护理库绑定术后唤醒日历，每日早九点推送待回访名单与草稿由真人顾问确认发送",
                "turn_timestamp_ratio": 0.38,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_007_mold_ecn_guard",
            title="汽配注塑厂客户改一个倒角尺寸：设变通知没进机台整批返工白干一周",
            full_text=(
                "做汽配注塑和精密模具配套的厂长，在车间里最怕听到哪句话？真不是客户财务压六十天账期，而是两万件塑料壳体刚打完打包准备装车发货了，巡检主管突然跑过来喊停，说机台上挂着的还是上个月没改之前的旧设变图纸！"
                "二级注塑配套厂平时同时对接好几家主机厂和一级总成商，客户的工程设变通知单有时候发企业邮箱、有时候丢在项目微信群里：卡扣倒角公差改了零点二毫米、玻纤改性粒子烘料温度上调了五度、保压时间加长半秒。"
                "项目跟单下午口头交代了白班车间主任，主任忙着抢修另一台漏油的注塑机，没顾上抽走三号机台铁夹板上的旧纸质工艺卡；夜班操作工接班照着老参数打了一整宿，两吨进口工程塑料粒子全打成尺寸超差废品，整整一个礼拜白干不说，还得赔客户产线停线违约金。"
                "我们驻场帮厂里落地了一道极简设变防呆闭环：任何客户新设变通知单入库，自动关联网格内所有在产工单与对应机台工艺卡唯一编号；"
                "只要现场旧纸质卡没在工位终端扫码确认作废、质检员没上传新公差首件实测签字单，这张工单在车间排产大屏上就一直亮着醒目的朱砂红锁死预警，谁也绕不过去。"
                "制造业保利润拼的不是口号喊多响，拼的是用确定性防呆流程，绝不让一次口头传达断档吃掉全厂一个月的辛苦血汗钱。"
            ),
            tags=["汽配注塑", "模具设变", "工艺防呆", "良率止损"],
            metrics={"views": 143000, "saves": 4700, "qualified_leads": 14, "conversion_grade": "A"},
            outlier_multiplier=2.9,
            outcome_status="viral",
            conversion_notes="汽配与电子注塑厂长高度认可机台工艺卡防呆比对切口",
            structured_meta={
                "industry": "汽配注塑与模具制造",
                "audience_role": "汽配与注塑加工厂老板及厂长",
                "pain_point": "客户工程设变通知散落邮件群聊未同步替换机台纸质工艺卡，导致夜班按旧参数批量报废",
                "hook_type": "装车前整批返工报废惊悚现场钩子",
                "turn_logic": "技术不难，难的是口头传达断档让两吨原料在夜班变成废品",
                "proof_method": "设变单自动关联在产工单与机台工艺卡编号，旧卡未作废及首件未签字前亮红灯预警",
                "turn_timestamp_ratio": 0.42,
                "source_platform": "weixin_channels",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="viral_scripts",
            doc_id="kb_ent_viral_008_luxury_multisite",
            title="六家二奢门店同卖一只包：群里问库存慢十分钟大单直接飞了",
            full_text=(
                "开多门店二手奢侈品箱包和名表回收的老板，最憋屈的丢单方式是什么？一位诚心买的熟客站在市中心旗舰店玻璃柜台前，挑中一只九五新热门款准备刷卡付全款了，"
                "接待销售在六个门店两百人大群里连发三条语音，问这只包现在到底锁在哪个分店库房、刚才有没有别的销售收过口头定金、同行调货底价能不能少八百；干等了十五分钟群里消息刷屏没人回准话，客户耐心耗光转身走进隔壁店了。"
                "更头疼的是回收鉴定师每天收进几十只非标成色孤品，四角磨损、五金氧化程度、肩带防尘袋保卡齐不齐，全靠鉴定师在聊天框里随手拍四张图配一段几十秒方言语音；"
                "一旦周末客流高峰同城两家分店同时把同一只孤品报给客户一货两卖，或者新人看错聊天记录报穿了回收底价，不是赔客户双倍定金就是白白亏掉几千块差价。"
                "我们驻场帮一家六门店二奢连锁把回收鉴定成色卡、微距实拍图和实时锁库状态收进同一张一物一码协同台账："
                "鉴定师收货入库拍四张标准部位细节图加一句语音描述，一分钟自动归档成唯一编码成色卡；任何分店销售手机扫一眼就能秒查现货所在柜台与销售底价权限，客户看中点一下锁单键自动保留三十分钟防撞单，超时未付自动释放。"
                "做高客单非标零售，比同行快十分钟报出准数、锁死孤品现货，就是实打实落进口袋的成交率。"
            ),
            tags=["二奢零售", "一物一码", "多店协同", "非标库存"],
            metrics={"views": 168000, "saves": 5600, "qualified_leads": 18, "conversion_grade": "A"},
            outlier_multiplier=3.4,
            outcome_status="converted",
            conversion_notes="二奢、古董腕表与高端二手车车商老板咨询一物一码锁单台账",
            structured_meta={
                "industry": "二手奢侈品与高客单非标零售",
                "audience_role": "多门店二奢与高客单非标零售老板",
                "pain_point": "非标一物一价散落群聊，跨店查现货和底价响应慢丢现场客、偶发一货两卖撞单",
                "hook_type": "客户柜台准备刷卡却因群里查库存慢十分钟丢单",
                "turn_logic": "高客单非标品缺的不是花哨电商商城，是一物一码成色底价透明与三十分钟防撞锁单",
                "proof_method": "鉴定四图加语音一分钟生成一物一码成色档案卡，跨店秒查柜台位置与 30 分钟锁单保护",
                "turn_timestamp_ratio": 0.39,
                "source_platform": "xiaohongshu",
            },
        ),
        # =====================================================================
        # PACK 1: fde_enterprise — 02 boss_quotes (5 authentic sanitized quotes)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="boss_quotes",
            doc_id="kb_ent_quote_001_no_buzzwords",
            title="外贸货代老板谈买软件：别讲架构先平三张单",
            full_text=(
                "你别跟我讲什么智能体底座、多少亿参数，我们做货代毛利就那么几个点。"
                "你就当场拿我上星期那票出问题的拼箱单试给我看：工厂手写单、报关草单、船公司水单放一块，"
                "能不能三分钟把少收的那笔港杂费和差掉的四十八箱给我标出来？能标出来我今天签合同，标不出来喝完茶交个朋友。"
            ),
            tags=["外贸老板原话", "拒绝黑话", "当场验单"],
            outlier_multiplier=2.8,
            structured_meta={
                "speaker_industry": "跨境货代与外贸",
                "raw_slang_terms": ["拼箱单", "报关草单", "船公司水单", "港杂费"],
                "pain_intensity": "high",
                "source_channel": "驻场需求访谈脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="boss_quotes",
            doc_id="kb_ent_quote_002_factory_excel",
            title="五金厂老板吐槽非标报价：老会计请假全厂不敢接急单",
            full_text=(
                "最怕每个月那两位核价老师傅同时家里有事请假，销售群里客户催着要五金非标件含税价，"
                "年轻跟单不敢乱报电镀损耗，报高了客户嫌贵直接拉黑，报低了车间干三天连电费都赚不回来，最后全堆在我手机上等我半夜拍脑袋。"
            ),
            tags=["五金厂长原话", "非标核价", "老师傅依赖"],
            outlier_multiplier=2.6,
            structured_meta={
                "speaker_industry": "精密五金加工",
                "raw_slang_terms": ["含税价", "电镀损耗", "非标件", "拍脑袋"],
                "pain_intensity": "high",
                "source_channel": "车间驻场访谈脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="boss_quotes",
            doc_id="kb_ent_quote_003_final_version_trap",
            title="服装厂老板骂错版尾货：满群都是最终版报价单",
            full_text=(
                "你翻开我们跟单群看看，最终版、最终确认版、打死不改版，三个文件一模一样的名字！"
                "车间裁床师傅哪分得清谁先谁后，一刀裁下去十二箱布料全按两周前旧领口做的，客户拒收那一刻我血压都上来了。"
            ),
            tags=["服装老板原话", "错版扯皮", "版本留底"],
            outlier_multiplier=3.0,
            structured_meta={
                "speaker_industry": "服装代工供应链",
                "raw_slang_terms": ["裁床师傅", "打死不改版", "旧领口", "拒收尾货"],
                "pain_intensity": "critical",
                "source_channel": "打样复盘脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="boss_quotes",
            doc_id="kb_ent_quote_004_stall_bad_debt",
            title="批发档口老板叹气：熟客抹零抹掉一年房租",
            full_text=(
                "档口生意看着热闹，早上六点开档打包小哥嗓子都喊哑了。可熟客一句先记账上月底结，纸片一丢就没影了。"
                "年底不好意思硬要，这家抹三百、那家少算五件退货，一年算下来档口一半铺租全抹给糊涂账了。"
            ),
            tags=["档口老板原话", "熟客赊账", "糊涂账"],
            outlier_multiplier=2.7,
            structured_meta={
                "speaker_industry": "服装百货批发档口",
                "raw_slang_terms": ["早上六点开档", "记账上", "抹零", "铺租"],
                "pain_intensity": "high",
                "source_channel": "市场走访脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="boss_quotes",
            doc_id="kb_ent_quote_005_human_signoff",
            title="连锁老板底线要求：机器只准标红不准替财务乱扣款",
            full_text=(
                "工具帮我省时间我欢迎，但有一条铁律：不管是供应商结算单还是门店报损单，"
                "系统只能帮我把对不上的数字标红摆在桌面上，最后签字打款必须是我财务主管本人点确认，绝对不能让机器自作主张乱改账！"
            ),
            tags=["老板风控底线", "人工终审", "财务安全"],
            outlier_multiplier=2.5,
            structured_meta={
                "speaker_industry": "连锁零售与供应链",
                "raw_slang_terms": ["供应商结算单", "门店报损单", "标红摆在桌面上", "签字打款"],
                "pain_intensity": "high",
                "source_channel": "交付验收脱敏记录",
            },
        ),
        # =====================================================================
        # PACK 1: fde_enterprise — 03 delivery_ledger (4 strict factual ledgers)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="delivery_ledger",
            doc_id="kb_ent_ledger_001_doc_reconcile",
            title="交付账本 SKU-01：多源装箱单与货代水单差异预核对工作流",
            full_text=(
                "【产品范围】面向外贸工厂、专线货代与多门店供应链，接入装箱单表格、报关草单 PDF、货代水单图片及聊天改数截图，"
                "自动对齐柜号、品名、箱数、毛重、材积与港杂费字段，生成一页式差异复核台账。\n"
                "【已验证真实交付指标】单票多单据初核时间从人工平均 40 分钟缩短至 3 分钟以内；"
                "单行箱数差额超过 10 箱或金额异常项自动高亮标红；历史驻场抽样漏检率显著下降，最终放行由人工财务或单证主管签字确认。\n"
                "【严禁夸大的能力硬边界】1. 严禁承诺『100% 零差错跳过人工终审复核』或『彻底裁掉财务单证团队』；"
                "2. 极端手写潦草或污损印章单据仍会转入人工待核队列；"
                "3. 不替代注册会计师法定审计与海关正式申报法律责任；4. 严禁承诺保底增加外贸订单量。"
            ),
            tags=["交付账本", "多单据核对", "外贸货代", "事实边界"],
            verified=True,
            outlier_multiplier=2.2,
            structured_meta={
                "sku_name": "多源单据差异预核对工作流",
                "deliverable_scope": "装箱单/报关单/水单/改数截图字段对齐与差异超 50 元异常标红复核台账",
                "real_case_metrics": {
                    "manual_minutes_before": 40,
                    "assisted_minutes_after": 3,
                    "alert_threshold_rmb": 50,
                    "requires_human_signoff": True,
                },
                "hard_boundaries": [
                    "不承诺100%零差错跳过人工终审复核",
                    "不承诺裁撤财务或单证岗位",
                    "不替代法定审计与海关申报责任",
                    "不承诺保底涨单或业绩翻倍",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="delivery_ledger",
            doc_id="kb_ent_ledger_002_mfg_quote_box",
            title="交付账本 SKU-02：非标制造业历史工时与阶梯报价测算助手",
            full_text=(
                "【产品范围】面向五金机加工、注塑模具与服装打样工厂，清洗企业自有过去 1 至 3 年历史成交工时单、材料损耗系数与表面处理阶梯价，"
                "辅助销售或核价员快速生成高、中、低三档含税毛利测算草表与版本唯一编号留底。\n"
                "【已验证真实交付指标】常规非标询盘初版测算耗时从 2 至 3 小时压缩至 2 至 5 分钟；"
                "每份打样与报价单强制分配唯一版本号留底，防止车间误用旧版工艺卡；最终对外报价须由厂长或核价主管复核拍板。\n"
                "【严禁夸大的能力硬边界】1. 严禁宣称『无需历史数据即可全自动精准看懂任意复杂三维图纸』；"
                "2. 全新特种工艺或未入库特殊材料必须触发人工老师傅核价；"
                "3. 严禁承诺『百分百中标』或『第一周保证净赚百万』。"
            ),
            tags=["交付账本", "非标报价", "版本留底", "制造业边界"],
            verified=True,
            outlier_multiplier=2.1,
            structured_meta={
                "sku_name": "非标制造业工时阶梯报价与版本留底助手",
                "deliverable_scope": "历史工时与材料损耗规则库匹配、三档含税毛利草表生成、打样报价唯一编号防呆",
                "real_case_metrics": {
                    "manual_hours_before": "2-3小时",
                    "assisted_minutes_after": "2-5分钟",
                    "quote_tiers": 3,
                    "requires_human_signoff": True,
                },
                "hard_boundaries": [
                    "不承诺无历史数据全自动解析任意复杂3D图纸",
                    "未入库新工艺必须由老师傅人工核定",
                    "不承诺百分百中标或保底盈利金额",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="delivery_ledger",
            doc_id="kb_ent_ledger_003_stall_receivables",
            title="交付账本 SKU-03：批发档口与多店库存一物一码及应收提醒台账",
            full_text=(
                "【产品范围】面向服装百货批发档口及高客单非标多门店（如二奢腕表），支持发货语音转电子确认单、跨店一物一码现货锁单（默认保留 30 分钟）及逾期应收账款周报汇总。\n"
                "【已验证真实交付指标】单笔语音登记生成发货确认单耗时约 10 至 15 秒；逾期超过 15 天未结挂账每周定时汇总提醒老板；跨店现货与成色档案秒级查询并防止一货两卖。\n"
                "【严禁夸大的能力硬边界】1. 严禁承诺『自动强制划扣客户资金』或『坏账率绝对归零』；"
                "2. 电子发货单仍需客户点击或回复确认方可作为双方对账凭据；3. 不提供任何违规催收或征信查询功能。"
            ),
            tags=["交付账本", "档口记账", "一物一码", "应收提醒"],
            verified=True,
            outlier_multiplier=2.0,
            structured_meta={
                "sku_name": "档口语音记账与多店一物一码协同台账",
                "deliverable_scope": "语音转电子发货单、30分钟跨店防撞锁单、超期15天应收账款自动汇总提醒",
                "real_case_metrics": {
                    "voice_entry_seconds": 15,
                    "lock_inventory_minutes": 30,
                    "overdue_alert_days": 15,
                    "requires_human_signoff": True,
                },
                "hard_boundaries": [
                    "不承诺坏账率绝对归零或自动扣款",
                    "不涉及任何金融放贷或违规催收",
                    "不承诺门店销量自动翻倍",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="delivery_ledger",
            doc_id="kb_ent_ledger_004_retention_calendar",
            title="交付账本 SKU-04：门店老客合规回访日历与日清损耗异常看板",
            full_text=(
                "【产品范围】面向连锁服务门店（口腔、轻医美、汽车维保）与生鲜餐饮连锁，提供术后/维保第 3/7/30 天合规关怀草稿推送（真人顾问确认发送），以及门店闭店进销存日清损耗偏离预警（偏离均值超 3% 标红）。\n"
                "【已验证真实交付指标】每日闭店后 5 分钟内生成异常损耗单品清单；每日早 9 点自动汇总当日待回访老客名单与历史项目摘要，减轻前台重复查表负担。\n"
                "【严禁夸大的能力硬边界】1. 严禁违规自动群发骚扰营销信息或绕过真人顾问审核；"
                "2. 不提供任何医疗诊断处方建议，仅限既定术后常规护理提醒；3. 严禁承诺固定复购率保底数字。"
            ),
            tags=["交付账本", "合规回访", "门店日清", "人机协同"],
            verified=True,
            outlier_multiplier=1.9,
            structured_meta={
                "sku_name": "连锁门店合规回访唤醒与日清损耗异常看板",
                "deliverable_scope": "3/7/30天老客关怀草稿推送真人确认、闭店5分钟损耗偏离超3%单品标红",
                "real_case_metrics": {
                    "followup_milestones_days": [3, 7, 30],
                    "daily_close_report_minutes": 5,
                    "shrinkage_alert_deviation_pct": 3.0,
                    "requires_human_signoff": True,
                },
                "hard_boundaries": [
                    "严禁未经真人确认自动群发骚扰客户",
                    "不提供医疗诊断或处方意见",
                    "不承诺固定复购率或保底营收增长额",
                ],
            },
        ),
        # =====================================================================
        # PACK 1: fde_enterprise — 04 risk_blacklist (5 strict redline rules)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            doc_id="kb_ent_risk_001_ad_law_absolutes",
            title="风控红线 01：《广告法》极限用语与绝对化排名禁令",
            full_text="严禁在口播台词、封面标题或字幕中使用全网第一、全国第一、行业顶尖、国家级、世界级、绝对领先、全网最低价、史无前例等《广告法》明令禁止的极限绝对化词句。",
            tags=["广告法红线", "极限词", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["全网第一", "全国第一", "全网最低", "行业顶尖", "国家级", "绝对领先", "世界第一"],
                "rejection_reason": "违反《广告法》绝对化极限用语规定，触发短视频平台限流或下架",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            doc_id="kb_ent_risk_002_guaranteed_profit",
            title="风控红线 02：虚假保底收益与零风险暴利承诺禁令",
            full_text="严禁承诺百分百有效、100%有效、百分百保底、稳赚不赔、零风险包回本、业绩翻十倍保证、躺赚等违背商业常识的收益保底话术；所有案例必须表述为真实抽样效率变化并保留边界条件。",
            tags=["虚假承诺", "保底收益", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["百分百保底", "100%有效", "百分百有效", "稳赚不赔", "零风险回本", "保证翻倍", "躺赚"],
                "rejection_reason": "违规收益保底承诺，违背交付账本事实忠实度与平台商业宣传规范",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            doc_id="kb_ent_risk_003_offplatform_redirect",
            title="风控红线 03：违规硬广站外导流与联系方式裸露",
            full_text="严禁在短视频正片口播与画面字幕中直接喊出加我微信、私信发微信号、扫码进微信群、打电话找我等硬导流词句，避免触发抖音、视频号与小红书站外引流处罚。",
            tags=["站外导流", "平台风控", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "douyin_xhs_weixin",
                "banned_patterns": ["加我微信", "加微信", "私信发微信号", "扫码进群", "威信同号", "V我领资料"],
                "rejection_reason": "触发短视频平台站外恶意导流风控重罚",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            doc_id="kb_ent_risk_004_unmanned_hallucination",
            title="风控红线 04：夸大无人化免审核与裁撤财务核心岗禁令",
            full_text="严禁宣称上系统后可彻底开除全部财务会计、100%全自动免人工签字打款、零幻觉永不出错；企业关键单据结算与外发报价必须保留真人终审权。",
            tags=["夸大无人化", "交付越界", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["开除所有会计", "裁掉整个财务部", "免人工签字直接打款", "100%零差错免复核", "永不出错"],
                "rejection_reason": "超出交付账本能力硬边界，易引发企业生产与财务合规事故",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="risk_blacklist",
            doc_id="kb_ent_risk_005_tech_jargon_leak",
            title="风控红线 05：老板获客主库禁用晦涩工程黑话劝退话术",
            full_text="在面向传统企业老板的获客脚本中，警示避免堆砌 Transformer 注意力矩阵、向量余弦相似度归一化、反向传播梯度下降等纯算法底层术语，应翻译为单据核验、规则防呆与工时算账人话。",
            tags=["反技术黑话", "老板人话度", "警告级"],
            structured_meta={
                "severity": "warn",
                "platform": "all",
                "banned_patterns": ["反向传播梯度", "注意力权重矩阵", "余弦相似度归一化", "LoRA秩分解参数"],
                "rejection_reason": "程序员算法科普黑话严重降低传统企业老板完播率与信任感",
            },
        ),
        # =====================================================================
        # PACK 1: fde_enterprise — 05 visual_rhythm_dna (3 editorial recipes)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="visual_rhythm_dna",
            doc_id="kb_ent_dna_001_three_sheet_ledger",
            title="视觉配方 01：暗房三单并排核账与朱砂红差额锚点（22秒5镜）",
            full_text=(
                "适用于外贸对账、批发应收与门店报损题材。全片 5 镜共 22 秒，平均镜长 4.4 秒："
                "第 1 镜（4.2s）暖黑静帧直接亮缺口数字；第 2 镜（5.0s）三栏 1px 发丝线并排对照脱敏单据，句尾留 0.9s 静默定格差额；"
                "第 3 镜（4.5s）深夜人工核单走纸纪实；第 4 镜（4.8s）拟人光标真机核对演示，在异常标红行自然停顿 750ms；"
                "第 5 镜（3.8s）大留白象牙白衬线收口金句。"
            ),
            tags=["视觉配方", "三单对照", "A24暗房", "算账节奏"],
            structured_meta={
                "avg_shot_sec": 4.4,
                "pause_distribution": [0.4, 0.9, 0.4, 0.9, 0.5],
                "hyperframes_blueprints": ["comparison-split", "transcript-scroll-artifact-reveal", "cursor-ui-demo"],
                "capture_template_id": "ledger_reconcile_bezier_v1",
                "caption_area_ratio": 0.14,
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="visual_rhythm_dna",
            doc_id="kb_ent_dna_002_workshop_before_after",
            title="视觉配方 02：车间错版痛点与唯一版号防呆快切（18秒4镜）",
            full_text=(
                "适用于五金非标报价、服装打样排产与汽配设变防呆题材。全片 4 镜共 18 秒，平均镜长 4.5 秒："
                "开场直接叠现三份同名最终版报价单冲突画面，第 2 镜切车间停工等料成本算账，"
                "第 3 镜展示唯一版号绑定与两分钟三档毛利表真机界面，末镜克制落款一单到底不扯皮。"
            ),
            tags=["视觉配方", "制造业防呆", "前后反差"],
            structured_meta={
                "avg_shot_sec": 4.5,
                "pause_distribution": [0.4, 0.8, 0.4, 0.5],
                "hyperframes_blueprints": ["beat-freeze-cut", "dataviz-countup", "cursor-ui-demo"],
                "capture_template_id": "quote_tiers_bezier_v1",
                "caption_area_ratio": 0.13,
            },
        ),
        ParentIngestRequest(
            pack_id="fde_enterprise",
            category="visual_rhythm_dna",
            doc_id="kb_ent_dna_003_calm_retention_slate",
            title="视觉配方 03：门店私域唤醒与日清账本平实叙事（20秒4镜）",
            full_text=(
                "适用于口腔医美老客回访、二奢一物一码锁单与连锁日清盘点。全片 4 镜共 20 秒，平均镜长 5.0 秒："
                "暖钨丝灯暗房静帧配合克制数字动效，突出真人顾问早上九点一键核对发送的自然工作节奏，全程零花哨转场。"
            ),
            tags=["视觉配方", "门店运营", "克制叙事"],
            structured_meta={
                "avg_shot_sec": 5.0,
                "pause_distribution": [0.4, 0.6, 0.8, 0.5],
                "hyperframes_blueprints": ["ai-chat-reveal", "comparison-split"],
                "capture_template_id": "clinic_calendar_bezier_v1",
                "caption_area_ratio": 0.12,
            },
        ),
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — 01 viral_scripts (5 complete 370-460 char scripts)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="viral_scripts",
            doc_id="kb_pm_viral_001_poc_dirty_data",
            title="为什么八成企业智能体死在演示之后：驻场 FDE 面对的脏数据鸿沟",
            full_text=(
                "为什么在老板演示会上跑得丝滑无比的企业级智能体，一进真实客户生产环境，往往撑不过两个礼拜就被一线业务员彻底弃用了？"
                "很多刚从互联网转型的 AI 产品经理以为瓶颈在基座模型推理不够聪明，天天追着换更大的新模型；其实驻场 FDE 背着包下到客户现场第一天就会发现，真正把项目卡死的拦路虎，是多系统并存下的脏数据鸿沟。"
                "你在实验室里喂给样机的全是字段对齐、编码统一、毫无涂改的标准干净表格；可一接进客户跑了十年的真实 ERP、仓储 WMS 和财务开票系统，同一家五金供应商在三个库里有三个不同简称，历史合同附件一半是歪斜盖着红章的手机拍照件，最关键的交期变更居然还躺在一线采购员的群聊截图里。"
                "如果产品架构还是偷懒套一层朴素向量切片检索加自由对话生成，遇到多源字段冲突时，模型就会极其自信地编造一个折中假数字，财务单证员被坑过一次错账，这辈子都不会再信任你的工具。"
                "真正能把尾款收上来的驻场 FDE 做法，是先把异构主数据归一化、跨表冲突检测和缺失字段追问做成确定性前置状态机，把不确定性死死关在最小笼子里，再调用模型做结构化抽取并交由人工一键复核签字。"
                "记住一句话：B 端企业交付拼的从来不是演示视频里的惊艳上限，而是面对满地脏数据时的安全兜底底线。"
            ),
            tags=["FDE方法论", "AI产品经理", "脏数据治理", "POC到生产"],
            metrics={"views": 134000, "saves": 6900, "qualified_leads": 16, "conversion_grade": "A"},
            outlier_multiplier=3.8,
            outcome_status="viral",
            structured_meta={
                "industry": "企业级 AI 交付与产品架构",
                "audience_role": "AI 产品经理与驻场 FDE 工程师",
                "pain_point": "POC 干净样机进入企业多系统异构脏数据环境后幻觉频发被业务弃用",
                "hook_type": "演示丝滑与上线两周弃用的残酷反差",
                "turn_logic": "瓶颈不在基座模型智商，而在缺乏前置脏数据归一化与冲突状态机约束",
                "proof_method": "先用确定性状态机收敛异构字段冲突与缺失追问，再接结构化抽取与人工确认节点",
                "turn_timestamp_ratio": 0.38,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="viral_scripts",
            doc_id="kb_pm_viral_002_harness_golden_eval",
            title="没有黄金评测集别改一行提示词：B 端 AI 产品经理的防退化铁律",
            full_text=(
                "判断一个 B 端 AI 产品团队到底专不专业，根本不用听他们在周会上汇报用了多前沿的多智能体图编排框架，你只需要当场问一句：每次你们改一行系统提示词或者切换备用模型前，仓库里有没有一套自动必跑的黄金回归评测集？"
                "太多交付团队到了客户现场还在靠肉眼抽查三条顺眼样例凭感觉调优——今天为了修好客户投诉的某一句否定反问句误判，工程师随手往系统提示词里塞进两段打补丁指令，看着这一条过了就匆匆发版；"
                "结果周五刚上线的新版本，把上个月好不容易调通的另外三类跨镜头时间码定位和防越权规则全搞退化了，整个团队周末全在打地鼠式地救火背锅。"
                "成熟的 AI 产品经理和驻场 FDE 进场第二周，一定会从现场真实翻车错题、否定陷阱和边界反例里，亲手沉淀出三十到五十道百分百脱敏的黄金考题，"
                "严格拆成离线确定性桩回归（接入每次代码提交持续集成秒级阻断）与真实模型实跑准入门禁：不仅禁止向提示词偷塞任何答案暗示，还要同时分层汇报护栏前原始模型命中率、安全护栏介入明细以及真实端到端墙钟 P95 延迟。"
                "只有把玄学调参变成硬邦邦的自动化防退化门禁，企业级智能体产品才算真正迈过了严肃软件工程的及格线。"
            ),
            tags=["AI产品经理", "黄金评测集", "Harness工程", "防退化门禁"],
            metrics={"views": 118000, "saves": 6400, "qualified_leads": 14, "conversion_grade": "A"},
            outlier_multiplier=3.6,
            outcome_status="converted",
            structured_meta={
                "industry": "AI 工程化与评测体系",
                "audience_role": "AI 产品经理与智能体研发负责人",
                "pain_point": "手工改提示词缺乏自动化回归评测导致打地鼠式退化与线上事故",
                "hook_type": "一句灵魂发问刺破伪专业团队",
                "turn_logic": "不靠复杂编排框架炫技，靠 30-50 道真实边缘反例黄金集锁死每次变更底线",
                "proof_method": "离线确定性桩 + 真实模型原始准确率/护栏介入率/端到端 P95 延迟双模式门禁",
                "turn_timestamp_ratio": 0.37,
                "source_platform": "x",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="viral_scripts",
            doc_id="kb_pm_viral_003_tacit_knowhow_extraction",
            title="驻场 FDE 最值钱的手艺：把老师傅脑子里的隐性经验拆成显式规则",
            full_text=(
                "为什么硅谷和国内真正在企业服务一线赚到钱的软件团队，都在高薪争抢能下现场的驻场 FDE？因为真正优秀的 FDE 干的绝不是传统软件外包驻场写杂活，而是商业价值最高的行业隐性知识显性化。"
                "你派一个只会在办公室画原型图的普通产品经理去五金工厂或跨境货代公司，问干了二十年的老核价员、老调度员平时是怎么审单排产的，老师傅往往摆摆手说：这哪有什么固定公式，全凭我二十年经验扫一眼单子就知道哪有坑，根本写不出你们要的需求规格说明书。"
                "普通团队听到这句话就彻底卡壳了，回去糊弄一个通用文档切片问答机器人交差，上线即吃灰；而顶尖的驻场 FDE 会搬把椅子坐在老师傅工位旁边，老老实实跟着盯完五十票真实异常单据的判责全过程，"
                "把那句看似玄学的『全凭直觉』，一层层剥茧抽丝拆解成可校验的显式判断树：梅雨季纸箱克重要加多少受潮损耗系数、哪几类急单插队必须先锁死电镀外协仓档期、单据差额超过哪个具体门槛必须冻结放行升级找财务总监。"
                "把这些散落在老师傅脑子和口头习惯里的行业暗知识，萃取成版本可控的领域弹药包、交付边界账本与自动化评测考题，再让大模型去干非结构化图文提取的脏活累活。"
                "记住，底层通用大模型半年就会迭代贬值一轮，唯独这套从泥土现场一票票扒出来的行业显式规则库，才是交付团队谁也抢不走的深水区护城河。"
            ),
            tags=["驻场FDE", "知识萃取", "岗位核心壁垒", "状态机设计"],
            metrics={"views": 149000, "saves": 7800, "qualified_leads": 19, "conversion_grade": "A"},
            outlier_multiplier=4.0,
            outcome_status="viral",
            structured_meta={
                "industry": "FDE 职业能力与企业知识工程",
                "audience_role": "转型 FDE 工程师与高级 AI 产品经理",
                "pain_point": "业务专家无法口述隐性经验，通用知识库问答无法解决复杂异常判责",
                "hook_type": "厘清驻场 FDE 与传统外包驻场的本质身价差距",
                "turn_logic": "模型推理会贬值，把老师傅『凭经验』拆解成显式判断树与规则资产才是核心壁垒",
                "proof_method": "跟单观察 50 票真实异常，提炼阈值判断树与版本化规则资产再结合非结构化解析",
                "turn_timestamp_ratio": 0.40,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="viral_scripts",
            doc_id="kb_pm_viral_004_kill_blank_chatbox",
            title="别拿空白聊天框糊弄 B 端用户：强意图焦点锚定比提示词教程管用十倍",
            full_text=(
                "如果你设计的 B 端 AI 生产力工具一打开屏幕，还是左边一堆复杂参数表单、右边挂一个冷冰冰的空白聊天框，甚至还指望客户公司的一线跟单员、剪辑师先去上半天提示词工程培训课才学会怎么跟软件说话，那这款产品从交互立项第一秒就已经输了。"
                "真实商业场景里的业务人员每天要审几百张单据、盯几十条作品成片，根本没人有闲工夫在对话框里敲三百字前因后果，去向机器解释自己眼睛正盯着第几页、手头划选了哪半句话、到底想改哪个局部而不破坏上下文。"
                "真正优秀的 AI 原生工作台交互必须彻底把主次倒过来：砍掉主界面八成自嗨的底层技术状态词，把百分之八十以上的纯净视野彻底还给正在打磨的业务作品本身，同时在底层实时捕获用户的隐式视觉焦点——当前处于哪一步工序、鼠标划选了哪九个字、播放时间轴精确停在第几秒。"
                "用户只需要在底部极简指令条随口敲四个大白话『改短一半』或者『这里换真录屏』，强意图路由器就结合视觉焦点自动消歧，并严格按爆炸半径分三档执行：低风险单句微调一秒静默直改配轻量一键撤销；多方向创意分叉浮出三张极简对比小卡一点即用；涉及高耗时录屏或重排整片才弹出一句带预计秒数的人话确认条。"
                "彻底消灭用户写长提示词的心智负担，同时保证撤销回退时对话记忆与业务快照一比一零撕裂，这才是新一代 AI 产品经理真正该交出的交互答卷。"
            ),
            tags=["AI原生交互", "强意图路由", "爆炸半径分级", "产品设计"],
            metrics={"views": 127000, "saves": 6700, "qualified_leads": 15, "conversion_grade": "A"},
            outlier_multiplier=3.7,
            outcome_status="converted",
            structured_meta={
                "industry": "AI 原生产品交互设计",
                "audience_role": "AI 产品经理与前端交互架构师",
                "pain_point": "空白对话框强迫业务用户写长提示词，脱离视觉焦点且缺乏误操作爆炸半径保护",
                "hook_type": "直接否定烂大街的侧边空白聊天框范式",
                "turn_logic": "让系统读取隐式视觉焦点并按爆炸半径三档分级执行，而不是培训用户写提示词",
                "proof_method": "隐式焦点锚定 + 低风险静默直改可撤销 / 中风险三卡分叉 / 高成本单句确认",
                "turn_timestamp_ratio": 0.39,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="viral_scripts",
            doc_id="kb_pm_viral_005_kv_cache_unit_economics",
            title="多轮智能体毛利被吞光：九成团队亲手破坏了自己的前缀缓存命中率",
            full_text=(
                "很多做企业级多轮智能体的创业团队，月底看云厂商账单时总算不清一笔糊涂账：明明选的是性价比极高的轻量模型，为什么连续对话五轮以后响应越来越慢，项目毛利还被输入费用啃得干干净净？排查下来，十有八九是研发团队亲手打碎了自己的前缀缓存命中率。"
                "主流大模型接口的隐式前缀缓存原本能替你省下百分之七十到九十的重复输入计费与首字延迟，但它的底层物理匹配有一条铁律：从系统提示词第一个字节到静态工具列表末尾，前缀字节序列必须保持绝对恒定。"
                "只要工程师图省事，在系统提示词开头拼进了精确到秒的当前服务器时间戳、把每轮动态变化的业务状态塞进头部、或者按当前意图动态增删重排注册的工具定义表，哪怕前缀只变动了十几个字符，后面上万字精心编写的行业规范与工具描述缓存就会瞬间全量失效重算。"
                "生产级智能体上下文工程必须死守四条架构军规：第一，会话启动时把静态核心宪法、人设快照与按字母序严格排序的工具表字节级冻结，并实时校验线级哈希值；第二，中途需要的垂直专家技能一律通过工具调用结果追加在对话最尾部；第三，凡是单次返回超过四千字节的大体积结构或源码一律自动卸载进内容寻址存储，对话历史里只留三百字节以内的轻量摘要指针；第四，对超过六轮以前的陈旧大工具输出做滑动裁剪。"
                "能不能算清并守住上下文缓存经济学，正是玩具级脚本玩家与生产级智能体架构师真正的分水岭。"
            ),
            tags=["上下文工程", "KV-Cache优化", "Agent成本账", "架构实践"],
            metrics={"views": 112000, "saves": 6200, "qualified_leads": 13, "conversion_grade": "A"},
            outlier_multiplier=3.5,
            outcome_status="viral",
            structured_meta={
                "industry": "智能体上下文工程与成本优化",
                "audience_role": "智能体架构师、FDE 与技术型 AI 产品经理",
                "pain_point": "动态拼接系统提示词导致多轮会话前缀缓存全部失效、延迟飙升且吞噬毛利",
                "hook_type": "揭秘多轮 Agent 毛利被悄悄吃光的架构元凶",
                "turn_logic": "省钱提速靠的不是换廉价弱模型，而是严守字节级冻结前缀与尾部按需技能加载",
                "proof_method": "静态排序工具表冻结前缀 + 尾部工具结果注入技能 + >4KB 产物卸载为轻量指针",
                "turn_timestamp_ratio": 0.41,
                "source_platform": "reddit",
            },
        ),
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — 02 boss_quotes (3 FDE/AI PM lead quotes)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="boss_quotes",
            doc_id="kb_pm_quote_001_eval_first",
            title="交付负责人复盘：没评测集调提示词就是蒙眼走钢丝",
            full_text="以前团队每周五上线新提示词都要提心吊胆盯周末工单，自从把三十五道真实翻车案例锁进必跑回归门禁，不合格直接拦在合并前，研发和产品终于不用互相甩锅了。",
            tags=["评测门禁", "研发协作", "AI PM原话"],
            outlier_multiplier=2.5,
            structured_meta={
                "speaker_industry": "企业级 AI 软件交付",
                "raw_slang_terms": ["回归门禁", "翻车案例", "拦在合并前"],
                "pain_intensity": "high",
                "source_channel": "技术复盘脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="boss_quotes",
            doc_id="kb_pm_quote_002_parent_no_chunk",
            title="知识库架构师忠告：千万别把高转化范文切成两百字碎渣",
            full_text="做营销和话术检索最蠢的做法就是按固定两百字硬切切片，钩子在第一片、转折在第三片，检出来一堆断头断尾的套话；必须用图谱定位同构痛点，再百分之百水合回整篇原文！",
            tags=["整篇Parent", "反碎片切片", "RAG实践"],
            outlier_multiplier=2.9,
            structured_meta={
                "speaker_industry": "RAG 与知识工程",
                "raw_slang_terms": ["固定切片", "断头断尾", "整篇原文水合"],
                "pain_intensity": "high",
                "source_channel": "架构评审脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="boss_quotes",
            doc_id="kb_pm_quote_003_sync_rollback",
            title="AI 工作台产品负责人谈撤销：画面退回去了记忆绝不能串台",
            full_text="创作类智能体最致命的体验撕裂，就是用户点撤销把稿子退回到第一版，结果下一句跟助手对话，助手脑子里还记着第三版的废稿瞎改——会话树和资产快照必须一比一绑定回退。",
            tags=["状态同步", "无损回退", "产品体验"],
            outlier_multiplier=2.4,
            structured_meta={
                "speaker_industry": "AI 原生创作工具",
                "raw_slang_terms": ["体验撕裂", "会话树", "资产快照一比一绑定"],
                "pain_intensity": "high",
                "source_channel": "产品设计脱敏记录",
            },
        ),
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — 03 delivery_ledger (3 FDE/AI PM ledgers)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="delivery_ledger",
            doc_id="kb_pm_ledger_001_eval_harness",
            title="方法论账本 PM-01：企业智能体双模式黄金评测集与防退化门禁",
            full_text=(
                "【交付范围】基于真实业务场景构建 20 至 50 道全脱敏黄金评测题，覆盖离线确定性桩模式（接入持续集成秒级回归）与真实模型实跑模式（统计原始命中率、安全护栏介入率与端到端 P95 延迟）。\n"
                "【真实指标边界】意图定位与防越权回归可量化追踪，随机位置交换盲评消除裁判位置偏好。\n"
                "【能力硬边界】严禁宣称评测集通过即代表线上『100% 完全准确』；严禁透传测试答案提示或将超时样本伪装成毫秒级成功。"
            ),
            tags=["评测账本", "双模式门禁", "诚信红线"],
            verified=True,
            structured_meta={
                "sku_name": "智能体双模式黄金评测与盲评门禁",
                "deliverable_scope": "脱敏黄金集、离线桩+真实模型双跑门禁、随机位置盲评A/B对比",
                "real_case_metrics": {"golden_set_size": "20-50题", "ab_position_randomized": True},
                "hard_boundaries": [
                    "不宣称线上绝对零幻觉",
                    "严禁透传答案提示或洗白超时样本",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="delivery_ledger",
            doc_id="kb_pm_ledger_002_parent_graph_rag",
            title="方法论账本 PM-02：整篇 Parent 存储与知识图谱隔离检索架构",
            full_text=(
                "【交付范围】采用整篇原文零切分 Parent 存储配合物理目录与检索工作空间双隔离，支持稠密多语种向量 MRL L2 归一化检索及无密钥/无 AVX 环境自动降级全文混合检索，Top-3 结果 100% 原文水合。\n"
                "【能力硬边界】严禁跨行业垂类包串库检索；严禁把禁用红线负样本混入正向范文向量空间；严禁宣称无需清洗即可灌入任意无字幕水贴。"
            ),
            tags=["整篇水合", "双隔离检索", "优雅降级"],
            verified=True,
            structured_meta={
                "sku_name": "整篇Parent与多包隔离双层检索引擎",
                "deliverable_scope": "100%整篇零切分落盘、Pack+Category工作空间双隔离、无Key自动降级SQLite FTS5",
                "real_case_metrics": {"parent_untruncated_pct": 100, "cross_pack_contamination_pct": 0},
                "hard_boundaries": [
                    "严禁跨Pack或正负样本串库",
                    "不承诺未经清洗的噪音水贴可直接提升生成质量",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="delivery_ledger",
            doc_id="kb_pm_ledger_003_context_cache",
            title="方法论账本 PM-03：冻结前缀隐式缓存与按爆炸半径分级工作台",
            full_text=(
                "【交付范围】会话初始化冻结不少于 4096 Token 的系统规范与排序工具表，专业技能仅在对话尾部按需加载，大产物自动卸载为轻量指针，实测多轮隐式缓存命中率可达 60% 至 86%。\n"
                "【能力硬边界】免费配额或跨副本路由存在偶发缓存未命中属正常分布式现象，严禁承诺每轮 100% 必命中缓存或零延迟。"
            ),
            tags=["KV-Cache", "尾部技能", "指针卸载"],
            verified=True,
            structured_meta={
                "sku_name": "冻结前缀上下文工程与四层强意图路由",
                "deliverable_scope": ">=4096 Token冻结前缀、尾部按需Skill、>4KB产物指针卸载、三档爆炸半径交互",
                "real_case_metrics": {"measured_implicit_cache_hit_pct": "61%-86%", "pointer_max_bytes": 300},
                "hard_boundaries": [
                    "不承诺分布式副本每轮100%绝对命中隐式缓存",
                    "不魔改底层开源Agent内核源码",
                ],
            },
        ),
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — 04 risk_blacklist (3 rules)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="risk_blacklist",
            doc_id="kb_pm_risk_001_fake_agi_sota",
            title="前沿内容红线 01：严禁伪造评测跑分与鼓吹零幻觉全自主通用智能",
            full_text="严禁在技术复盘与产品拆解中宣称绝对零幻觉、100%无需人类监督、秒杀全部人类专家或伪造未实跑的基准测试分数。",
            tags=["反虚假跑分", "技术诚信", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["绝对零幻觉", "100%无需人类监督", "秒杀所有人类专家", "百分百全网最强模型"],
                "rejection_reason": "违背 AI 工程诚信与真实能力边界",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="risk_blacklist",
            doc_id="kb_pm_risk_002_client_schema_leak",
            title="前沿内容红线 02：严禁暴露真实客户库表密钥与违规爬虫绕过教程",
            full_text="严禁在公开内容中出现真实客户内部域名、生产数据库表名、API 密钥前缀，以及任何绕过登录墙、破解验证码或黑灰产群控抓包教程。",
            tags=["客户保密", "合规采集", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["破解滑块验证码", "绕过登录风控墙", "免扫码批量抓包", "群控自动养号"],
                "rejection_reason": "触犯数据安全与平台合规采集底线",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="risk_blacklist",
            doc_id="kb_pm_risk_003_offplatform_funnel",
            title="前沿内容红线 03：严禁生硬站外私域引流口播",
            full_text="严禁在技术分享正片口播与字幕中插入加我微信领源码、私信发微信号进架构群等违规站外导流话术。",
            tags=["站外导流", "平台风控", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["加我微信", "私信发微信号", "扫码进微信群"],
                "rejection_reason": "触发内容平台站外导流限流规则",
            },
        ),
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — 05 visual_rhythm_dna (2 editorial recipes)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="visual_rhythm_dna",
            doc_id="kb_pm_dna_001_architecture_contrast",
            title="视觉配方 PM-01：演示态 vs 生产态双栏架构拆解（24秒5镜）",
            full_text="暖黑暗房画布配合 1px 建筑发丝分割线，左栏展示脆弱玩具原型链路，右栏展示带确定性状态机与回归评测门禁的生产链路，平均镜长 4.8 秒。",
            tags=["架构对比", "AI产品拆解", "极简排版"],
            structured_meta={
                "avg_shot_sec": 4.8,
                "pause_distribution": [0.4, 0.7, 0.5, 0.9, 0.5],
                "hyperframes_blueprints": ["comparison-split", "dataviz-countup"],
                "capture_template_id": "eval_gate_walkthrough_v1",
                "caption_area_ratio": 0.14,
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="visual_rhythm_dna",
            doc_id="kb_pm_dna_002_focus_interaction_demo",
            title="视觉配方 PM-02：隐式视觉焦点与三档爆炸半径交互实录（20秒4镜）",
            full_text="聚焦真实创作台拟人光标划词微调、分叉小卡点选与无损同步回退演示，平均镜长 5.0 秒，克制呈现产品设计细节。",
            tags=["交互实录", "真机演示", "暗房美学"],
            structured_meta={
                "avg_shot_sec": 5.0,
                "pause_distribution": [0.4, 0.5, 0.8, 0.5],
                "hyperframes_blueprints": ["cursor-ui-demo", "beat-freeze-cut"],
                "capture_template_id": "pilot_bar_focus_v1",
                "caption_area_ratio": 0.13,
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — Cold-start compliance skeleton templates
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="delivery_ledger",
            doc_id="kb_hki_ledger_001_actuarial_scope",
            title="冷启动边界模板 HKI-01：储蓄分红与重疾条款客观拆解边界",
            full_text=(
                "【允许范围】基于官方公开产品小册子与历史分红实现率披露报告，客观说明保证现金价值与非保证终期红利结构差异。\n"
                "【强合规硬边界】必须声明过往分红实现率不代表未来表现；严禁承诺非保证收益必定 100% 达成；严禁任何返佣回扣诱导或无牌跨境展业。"
            ),
            tags=["香港保险预设", "强合规边界", "冷启动模板"],
            verified=True,
            structured_meta={
                "sku_name": "保单条款结构与历史分红实现率客观研读",
                "deliverable_scope": "保证与非保证现金价值结构对比、官方历史分红实现率查询口径说明",
                "hard_boundaries": [
                    "严禁承诺非保证分红100%达成或保本高息",
                    "严禁返佣诱导与违规跨境招揽",
                    "必须提示历史分红实现率不代表未来表现",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="risk_blacklist",
            doc_id="kb_hki_risk_001_regulatory_redlines",
            title="金融强合规红线 HKI-R01：保本高息承诺与违规返佣招揽禁令",
            full_text="严禁出现保本高息、稳赚七厘、保证百分百实现分红、签单返佣、送机票返保费、加微信私下开户等违反金融监管与平台规定的词句。",
            tags=["金融监管", "保险红线", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["保本高息", "保证百分百实现分红", "签单返佣", "返还保费", "稳赚不赔", "加我微信"],
                "rejection_reason": "违反保险监管合规披露准则与返佣禁令",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="visual_rhythm_dna",
            doc_id="kb_hki_dna_001_calm_clause_table",
            title="视觉配方 HKI-D01：精算条款双栏对照与风险提示留白（预设）",
            full_text="暖黑底配象牙白衬线条款摘要与底部常驻合规免责声明细字，平均镜长 5.2 秒，语调克制审慎。",
            tags=["精算排版", "合规披露", "预设配方"],
            structured_meta={
                "avg_shot_sec": 5.2,
                "pause_distribution": [0.5, 0.8, 0.6, 0.6],
                "hyperframes_blueprints": ["comparison-split"],
                "capture_template_id": "clause_table_v1",
                "caption_area_ratio": 0.15,
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — Cold-start global commerce skeleton templates
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="delivery_ledger",
            doc_id="kb_cb_ledger_001_overseas_warehouse",
            title="冷启动边界模板 CB-01：海外仓尾程履约与退换货净利测算边界",
            full_text=(
                "【允许范围】围绕头程海运免箱期、海外仓库龄周转、尾程面单分区计费与本地退换货损耗做真实成本测算。\n"
                "【合规硬边界】严禁虚构海外本地仓现货发货时效；严禁在目标市场隐瞒商业推广属性或伪造消费者评价。"
            ),
            tags=["跨境出海预设", "海外仓算账", "冷启动模板"],
            verified=True,
            structured_meta={
                "sku_name": "跨境头程免箱期与海外仓尾程履约算账工作流",
                "deliverable_scope": "免箱期滞港预警、尾程分区运费核对、退货二次上架损耗台账",
                "hard_boundaries": [
                    "严禁虚构海外本地仓发货时效",
                    "严禁刷评或伪造海外买家背书",
                    "严禁保底爆单承诺",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="risk_blacklist",
            doc_id="kb_cb_risk_001_ftc_platform_redlines",
            title="跨境合规红线 CB-R01：虚假本地发货承诺与刷单保底禁令",
            full_text="严禁宣称虚拟仓改单冒充本土发货、百分百防封店黑科技、包上首页爆单、稳赚美金躺赚等违规黑灰产词句。",
            tags=["跨境合规", "反黑灰产", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["虚拟仓冒充本土", "百分百防封店", "包上首页爆单", "躺赚美金", "刷单测评包过"],
                "rejection_reason": "违反跨境电商平台履约真实性与海外广告监管法规",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="visual_rhythm_dna",
            doc_id="kb_cb_dna_001_fulfillment_timeline",
            title="视觉配方 CB-D01：跨时区海运到港与海外仓周转账本（预设）",
            full_text="双时区时间码与头程、仓储、尾程三段毛利拆解卡片，平均镜长 4.2 秒，干脆直接。",
            tags=["海外仓视觉", "跨境算账", "预设配方"],
            structured_meta={
                "avg_shot_sec": 4.2,
                "pause_distribution": [0.4, 0.7, 0.5, 0.5],
                "hyperframes_blueprints": ["dataviz-countup", "comparison-split"],
                "capture_template_id": "overseas_wms_v1",
                "caption_area_ratio": 0.14,
            },
        ),
    ]
    from app.knowledge.pack_seed_content import enrich_seed_documents, extra_seed_documents

    docs.extend(extra_seed_documents())
    docs = _normalize_viral_script_lengths(docs)
    docs = enrich_seed_documents(docs)
    return docs


_VIRAL_TAIL_SENTENCES: dict[str, tuple[str, ...]] = {
    "fde_enterprise": (
        "老板算账最实在，月底少漏一笔冤枉钱，比听十句漂亮口号都管用。",
        "把单据核验和人工终审两道关口守住，辛苦赚来的毛利才留得住。",
    ),
    "fde_frontier_ai_pm": (
        "把真实翻车案例沉淀成回归评测门禁，交付质量才不靠个人手感。",
        "先画清状态机边界再调模型，生产上线才不会被脏数据拖垮。",
    ),
    "hk_insurance": (
        "把条款口径和风险提示讲在前面，家庭长期配置才更从容。",
        "所有讨论都以官方条款和披露文件为准，过往分红实现率不代表未来表现。",
    ),
    "cross_border": (
        "把真实履约成本和时效如实摊开算清，跨境净利才守得住。",
        "按公开账单逐项核对成本，别让隐形费用吃掉辛苦跑出来的利润。",
    ),
}


def _normalize_viral_script_lengths(
    docs: list[ParentIngestRequest],
) -> list[ParentIngestRequest]:
    """Keep every viral_scripts transcript within the 360-490 char cold-start window."""
    for doc in docs:
        if doc.category != "viral_scripts":
            continue
        text = doc.full_text.replace("\r\n", "\n").strip()
        if len(text) > 490:
            parts = [p for p in re.split(r"(?<=[。！？])", text) if p.strip()]
            acc = ""
            for part in parts:
                if len(acc) + len(part) > 490:
                    break
                acc += part
            if len(acc) > 490 or len(acc) < 360:
                # Single oversized sentence: hard-trim at last clause boundary under 490 chars
                clauses = [c for c in re.split(r"(?<=[，；、])", text) if c.strip()]
                acc = ""
                for clause in clauses:
                    if len(acc) + len(clause) > 488:
                        break
                    acc += clause
                acc = acc.rstrip("，；、") + "。" if acc and not acc.endswith(("。", "！", "？")) else acc
            text = acc.strip() if len(acc.strip()) >= 360 else text[:488].rstrip("，；、") + "。"
        if len(text) < 360:
            tails = _VIRAL_TAIL_SENTENCES.get(doc.pack_id, ())
            for tail in tails:
                if len(text) >= 360:
                    break
                if tail not in text and len(text) + len(tail) <= 490:
                    text = text + tail
            while len(text) < 360 and len(text) < 490:
                filler = "把真实条款和成本口径逐项核对清楚，再做长期决策。"
                if filler in text:
                    break
                text = text + filler
        doc.full_text = text.strip()
    return docs


class DomainPackManager:
    """Manages multi-Domain Pack manifests (`pack.json`), 4-tier seeding, and JSON export/import."""

    def __init__(self, parent_store: ParentStore, *, auto_seed: bool = True) -> None:
        self.parent_store = parent_store
        self.packs_root: Path = parent_store.packs_root
        self.packs_root.mkdir(parents=True, exist_ok=True)
        if auto_seed:
            self.seed_defaults_if_missing()

    def _manifest_path(self, pack_id: str) -> Path:
        if not _PACK_ID_RE.match(pack_id):
            raise ValueError(f"Invalid pack_id '{pack_id}' (expected lowercase alphanumeric/underscore)")
        return self.packs_root / pack_id / "pack.json"

    def seed_defaults_if_missing(self) -> None:
        manifests = _seed_manifests()
        newly_seeded_packs: set[str] = set()
        for manifest in manifests:
            m_path = self._manifest_path(manifest.pack_id)
            if not m_path.is_file():
                m_path.parent.mkdir(parents=True, exist_ok=True)
                for cat in KNOWLEDGE_CATEGORIES:
                    (m_path.parent / cat).mkdir(parents=True, exist_ok=True)
                m_path.write_text(
                    json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                newly_seeded_packs.add(manifest.pack_id)

        if not newly_seeded_packs:
            return

        for doc_req in _seed_documents():
            if doc_req.pack_id in newly_seeded_packs:
                self.parent_store.put_document(doc_req, allow_overwrite=False)

        for pack_id in newly_seeded_packs:
            self.refresh_manifest_counts(pack_id)

    def refresh_manifest_counts(self, pack_id: str) -> DomainPackManifest:
        manifest = self.get_pack(pack_id)
        counts = self.parent_store.count_by_category(pack_id)
        updated = manifest.model_copy(
            update={
                "category_counts": counts,
                "updated_at": utc_now_iso(),
            }
        )
        self._manifest_path(pack_id).write_text(
            json.dumps(updated.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return updated

    def list_packs(self) -> list[DomainPackManifest]:
        found: list[DomainPackManifest] = []
        for child in sorted(self.packs_root.iterdir()):
            if not child.is_dir():
                continue
            m_path = child / "pack.json"
            if not m_path.is_file():
                continue
            manifest = DomainPackManifest.model_validate(
                json.loads(m_path.read_text(encoding="utf-8"))
            )
            live_counts = self.parent_store.count_by_category(manifest.pack_id)
            found.append(manifest.model_copy(update={"category_counts": live_counts}))

        found.sort(
            key=lambda m: (
                DOMAIN_PACK_ORDER.index(m.pack_id) if m.pack_id in DOMAIN_PACK_ORDER else 50 + m.stage_tier,
                m.pack_id,
            )
        )
        return found

    def get_pack(self, pack_id: str) -> DomainPackManifest:
        m_path = self._manifest_path(pack_id)
        if not m_path.is_file():
            raise KeyError(f"Domain Pack not found: {pack_id}")
        manifest = DomainPackManifest.model_validate(
            json.loads(m_path.read_text(encoding="utf-8"))
        )
        return manifest.model_copy(
            update={"category_counts": self.parent_store.count_by_category(pack_id)}
        )

    def create_or_update_pack(self, req: DomainPackCreateRequest) -> DomainPackManifest:
        clean_id = req.pack_id.strip()
        if not _PACK_ID_RE.match(clean_id):
            raise ValueError(
                f"Invalid pack_id '{clean_id}': use 2-64 lowercase letters, digits, or underscores"
            )
        m_path = self._manifest_path(clean_id)
        m_path.parent.mkdir(parents=True, exist_ok=True)
        for cat in KNOWLEDGE_CATEGORIES:
            (m_path.parent / cat).mkdir(parents=True, exist_ok=True)

        manifest = DomainPackManifest(
            pack_id=clean_id,
            display_name=req.display_name.strip(),
            short_label=(req.short_label or req.display_name).strip(),
            stage_tier=req.stage_tier,
            status=req.status,
            description=req.description.strip(),
            target_audience=req.target_audience.strip(),
            benchmark_accounts=[a.strip() for a in req.benchmark_accounts if a.strip()],
            tone_rules=[r.strip() for r in req.tone_rules if r.strip()],
            compliance_level=req.compliance_level,
            default_seed_topic=req.default_seed_topic.strip(),
            voice_profile=dict(req.voice_profile),
            visual_profile=dict(req.visual_profile),
            real_scene_style=dict(req.real_scene_style),
            motion_copy_slots=dict(req.motion_copy_slots),
            redline_policy=dict(req.redline_policy),
            triage_signals=dict(req.triage_signals),
            category_counts=self.parent_store.count_by_category(clean_id),
            updated_at=utc_now_iso(),
        )
        m_path.write_text(
            json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest

    def export_pack(self, pack_id: str) -> DomainPackBundle:
        manifest = self.get_pack(pack_id)
        docs = self.parent_store.list_documents(pack_id)
        return DomainPackBundle(
            schema_version="2.0",
            manifest=manifest,
            documents=docs,
            exported_at=utc_now_iso(),
        )

    def import_pack(
        self,
        bundle: DomainPackBundle,
        *,
        merge_strategy: Literal["upsert", "skip_existing"] = "upsert",
    ) -> dict[str, object]:
        manifest = bundle.manifest
        clean_id = manifest.pack_id.strip()
        if not _PACK_ID_RE.match(clean_id):
            raise ValueError(f"Invalid pack_id in bundle: '{clean_id}'")

        m_path = self._manifest_path(clean_id)
        m_path.parent.mkdir(parents=True, exist_ok=True)
        for cat in KNOWLEDGE_CATEGORIES:
            (m_path.parent / cat).mkdir(parents=True, exist_ok=True)

        m_path.write_text(
            json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        imported = 0
        deduplicated = 0
        allow_overwrite = merge_strategy == "upsert"
        for doc in bundle.documents:
            aligned_doc = doc.model_copy(update={"pack_id": clean_id})
            _, created = self.parent_store.put_document(
                aligned_doc,
                allow_overwrite=allow_overwrite,
            )
            if created:
                imported += 1
            else:
                deduplicated += 1

        refreshed = self.refresh_manifest_counts(clean_id)
        return {
            "pack_id": clean_id,
            "display_name": refreshed.display_name,
            "imported_count": imported,
            "deduplicated_count": deduplicated,
            "category_counts": refreshed.category_counts,
        }

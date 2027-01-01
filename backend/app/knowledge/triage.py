"""Viral Metadata Batch Cleaning & Multi-Pack Triage Gate (`backend/app/knowledge/triage.py`).

Supports batch ingestion of `all_meta.json`-style short-video metadata collections:
  1. Filters water posts lacking valid transcripts/substance, off-topic entertainment/lifestyle
     noise, grey-hat scraping/reverse-engineering posts, and SHA-256 duplicates into
     `filtered_noise` with explicit `filter_reason` tracking.
  2. Routes clean enterprise samples strictly into:
     - `fde_enterprise`: Boss plain speech, real enterprise operations, traditional industry
       landing, B2B customer acquisition & ROI accounting.
     - `fde_frontier_ai_pm`: FDE role/career methodology, Agent/RAG/MCP/Harness/Ontology
       architecture, AI Product Manager interviews & developer workflow deep-dives.
     Applies a hard developer-jargon veto so programmer technical popularization NEVER pollutes
     the owner-acquisition `fde_enterprise` vault!
  3. Preserves 100% untruncated original transcripts in ParentStore and produces a 100%
     PII-redacted statistical & structural summary helper for safe reporting.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, Literal, Sequence

from pydantic import BaseModel, Field

from app.knowledge.domain_pack import DomainPackManager
from app.knowledge.parent_store import (
    KnowledgeCategory,
    ParentDocument,
    ParentIngestRequest,
    ParentStore,
    compute_full_text_sha256,
)
from app.schemas import utc_now_iso

# Dynamic multi-pack buckets are driven by DomainPackManager manifests (`triage_signals`)
TriageBucket = str

_HASHTAG_AT_URL_RE = re.compile(r"(?:#[^\s#]+|@[^\s@]+|https?://\S+)")
_WHITESPACE_RE = re.compile(r"\s+")
_EMOJI_STRIP_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "\U0000FE0F"
    "]+"
)

_WATER_FILLER_PHRASES: tuple[str, ...] = (
    "点赞关注",
    "记得双击",
    "求关注",
    "创作灵感",
    "热门音乐",
    "卡点视频",
    "随手拍",
    "每日打卡",
)

_GREYHAT_NOISE_CATEGORIES: set[str] = {
    "爬虫逆向 / 技术",
    "开源工具 / OSINT",
}

_GREYHAT_NOISE_KEYWORDS: tuple[str, ...] = (
    "爬虫逆向",
    "逆向脱壳",
    "破解滑块",
    "绕过风控",
    "免登录抓包",
    "群控养号",
    "osint",
    "抓包解密",
    "x-bogus",
    "a_bogus",
)

_ENTERTAINMENT_NOISE_CATEGORIES: set[str] = {
    "影视情感",
    "励志 / 电竞",
    "认知 / 心理学",
}

_ENTERTAINMENT_NOISE_KEYWORDS: tuple[str, ...] = (
    "影视解说",
    "情感语录",
    "ai漫剧",
    "漫剧",
    "电竞比赛",
    "王者荣耀",
    "英雄联盟",
    "恋爱心理",
    "原生家庭",
    "穿搭分享",
    "美食探店",
    "搞笑段子",
    "星座运势",
    "情感挽回",
)

# Categories explicitly belonging to Pack 2 (`fde_frontier_ai_pm`)
_FRONTIER_PM_CATEGORIES: set[str] = {
    "Agent 技术",
    "RAG 与评测",
    "AI 工具与实践",
    "AI工具与实践",
    "AI 产品经理面试",
    "企业 AI 转型 / Ontology",
}

# Hard programmer / AI-PM technical terms — high density vetoes entry into `fde_enterprise`!
_DEV_TECH_VETO_TERMS: tuple[str, ...] = (
    "ontology",
    "harness",
    "mcp",
    "codex",
    "claude code",
    "claudecode",
    "cursor",
    "langchain",
    "langgraph",
    "llamaindex",
    "lightrag",
    "graphrag",
    "rag",
    "skill",
    "github",
    "github开源",
    "git仓库",
    "fine-tune",
    "pre-train",
    "post-train",
    "预训练",
    "后训练",
    "lora",
    "vllm",
    "ollama",
    "token消耗",
    "上下文窗口",
    "向量数据库",
    "embedding",
    "rerank",
    "prompt engineering",
    "prompt",
    "提示词工程",
    "产品经理面试",
    "面试官",
    "二面",
    "一面",
    "ai面试",
    "ai产品经理",
    "ai pm",
    "大厂ai",
    "multi-agent",
    "多智能体框架",
    "sdk",
    "写代码",
    "两万行代码",
    "代码生成",
    "web coding",
    "vibe coding",
    "vibecoding",
    "loopengineering",
    "hermes",
    "clawdbot",
    "openclaw",
    "anthropic",
    "浏览器自动化",
    "云服务器",
    "自动部署",
    "benchmark跑分",
    "评测集构建",
    "palantir",
)

_FRONTIER_PM_SOFT_TERMS: tuple[str, ...] = (
    "岗位定义",
    "职业转型",
    "面试真题",
    "面试",
    "产品经理",
    "agent框架",
    "知识图谱",
    "模型对比",
    "工作流编排",
    "评测",
    "架构师",
    "技术栈",
    "研发团队",
    "硅谷",
    "ai范式",
    "算力设备",
)

# Enterprise landing & boss ROI accounting signals (`fde_enterprise`)
_ENTERPRISE_BOSS_TERMS: tuple[str, ...] = (
    "老板",
    "一把手",
    "厂长",
    "董事长",
    "创始人",
    "总经理",
    "制造业",
    "工厂",
    "车间",
    "外贸",
    "货代",
    "装柜",
    "跨境",
    "门店",
    "连锁",
    "4s店",
    "档口",
    "批发",
    "供应链",
    "采购",
    "仓储",
    "库存",
    "排产",
    "打样",
    "报价",
    "对账",
    "财务",
    "报损",
    "毛利",
    "净利",
    "利润",
    "回本",
    "算账",
    "降本",
    "人效",
    "获客",
    "客资",
    "复购",
    "坏账",
    "赊账",
    "驻场",
    "定制交付",
    "传统企业",
    "中小企业",
    "年产值",
    "erp",
    "mes",
    "crm",
    "二奢",
    "医美",
    "电商公司",
    "教育集团",
)

_AI_OR_FDE_DOMAIN_ANCHORS: tuple[str, ...] = (
    "ai",
    "fde",
    "智能",
    "数字化",
    "自动化",
    "agent",
    "工作流",
    "大模型",
    "知识库",
    "系统",
    "定制交付",
    "驻场",
)


class FilteredNoiseRecord(BaseModel):
    raw_id: str
    filter_reason: str
    raw_category: str | None = None
    clean_char_count: int = 0
    sanitized_topic_hint: str = ""


class TriageDecision(BaseModel):
    raw_id: str
    bucket: TriageBucket
    target_category: KnowledgeCategory | None = None
    doc_id: str | None = None
    deduplicated: bool = False
    filter_reason: str | None = None
    enterprise_score: int = 0
    frontier_pm_score: int = 0
    dev_jargon_hits: int = 0
    clean_char_count: int = 0
    outlier_multiplier: float = 1.0


class BatchTriageReport(BaseModel):
    total_input: int
    persisted_counts: dict[str, int] = Field(default_factory=dict)
    deduplicated_counts: dict[str, int] = Field(default_factory=dict)
    filtered_noise_count: int = 0
    filter_reasons: dict[str, int] = Field(default_factory=dict)
    decisions: list[TriageDecision] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)


def _strip_markup_for_length_check(raw: str) -> str:
    no_tags = _HASHTAG_AT_URL_RE.sub(" ", raw)
    no_emoji = _EMOJI_STRIP_RE.sub("", no_tags)
    return _WHITESPACE_RE.sub(" ", no_emoji).strip()


def _sanitize_text_no_emoji(raw: str) -> str:
    """Remove Emoji characters while keeping 100% of spoken Chinese/English words & punctuation."""
    return _EMOJI_STRIP_RE.sub("", raw).replace("\r\n", "\n").strip()


def _extract_engagement_total(item: dict[str, Any]) -> float | None:
    stats = item.get("stats")
    if not isinstance(stats, dict):
        return None
    if stats.get("fetched") is False and not any(
        isinstance(stats.get(k), (int, float)) and stats.get(k, 0) > 0
        for k in ("digg", "collect", "comment", "share", "views")
    ):
        return None
    digg = float(stats.get("digg") or stats.get("likes") or 0)
    collect = float(stats.get("collect") or stats.get("saves") or 0)
    comment = float(stats.get("comment") or stats.get("comments") or 0)
    share = float(stats.get("share") or stats.get("shares") or 0)
    score = digg + 1.6 * collect + 2.0 * comment + 2.2 * share
    return score if score > 0 else None


def _compute_outlier_multipliers(items: Sequence[dict[str, Any]]) -> list[float]:
    scores = [_extract_engagement_total(it) for it in items]
    valid = [s for s in scores if s is not None and s > 0]
    if not valid:
        return [1.0 for _ in items]
    median_val = max(1.0, float(statistics.median(valid)))
    out: list[float] = []
    for s in scores:
        if s is None or s <= 0:
            out.append(1.0)
        else:
            out.append(round(min(15.0, max(0.3, s / median_val)), 2))
    return out


def _count_term_hits(text_low: str, terms: Sequence[str]) -> int:
    return sum(1 for t in terms if t.lower() in text_low)


class ViralBatchTriageEngine:
    """Deterministic Cleaning & Domain-Pack Triage Gate for `all_meta.json` viral datasets."""

    def __init__(
        self,
        parent_store: ParentStore,
        pack_manager: DomainPackManager | None = None,
        *,
        min_clean_chars: int = 55,
    ) -> None:
        self.parent_store = parent_store
        self.pack_manager = pack_manager or DomainPackManager(parent_store)
        self.min_clean_chars = min_clean_chars

    def classify_single(
        self,
        item: dict[str, Any],
        *,
        outlier_multiplier: float = 1.0,
    ) -> tuple[TriageDecision, ParentIngestRequest | None, FilteredNoiseRecord | None]:
        raw_id = str(item.get("id") or item.get("item_id") or hashlib.sha1(
            json.dumps(item, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:12]).strip()
        raw_cat = str(item.get("category") or "").strip() or None
        title_raw = _sanitize_text_no_emoji(str(item.get("title") or "").strip())
        desc_raw = _sanitize_text_no_emoji(str(item.get("desc") or "").strip())
        caption_raw = _sanitize_text_no_emoji(str(item.get("caption") or item.get("transcript_text") or "").strip())
        summary_raw = _sanitize_text_no_emoji(str(item.get("summary") or "").strip())
        fw_notes_raw = _sanitize_text_no_emoji(str(item.get("framework_notes") or "").strip())
        client_type_raw = _sanitize_text_no_emoji(str(item.get("client_type") or "").strip())
        delivery_stage_raw = _sanitize_text_no_emoji(str(item.get("delivery_stage") or "").strip())
        tags_raw = [
            _sanitize_text_no_emoji(str(t))
            for t in (item.get("tags") or [])
            if str(t).strip()
        ]
        model_mentions = [
            str(m).strip() for m in (item.get("model_mentions") or []) if str(m).strip()
        ]

        clean_caption = _strip_markup_for_length_check(caption_raw)
        clean_summary = _strip_markup_for_length_check(summary_raw)
        clean_desc = _strip_markup_for_length_check(desc_raw)
        clean_fw = _strip_markup_for_length_check(fw_notes_raw)

        # Choose the primary untruncated full_text:
        # 1. Always prefer the 100% verbatim caption/transcript when substantive (>= min_clean_chars)
        # 2. Otherwise use complete summary + framework_notes (if rich FDE case notes exist)
        # 3. Otherwise use complete desc if substantive prose (not mere hashtags)
        text_source = "none"
        full_text = ""
        effective_clean_len = 0

        if len(clean_caption) >= self.min_clean_chars:
            full_text = caption_raw
            effective_clean_len = len(clean_caption)
            text_source = "verbatim_caption"
        elif len(clean_summary) + len(clean_fw) >= max(70, self.min_clean_chars):
            parts = [p for p in (caption_raw if clean_caption else "", summary_raw, fw_notes_raw) if p]
            full_text = "\n".join(parts)
            effective_clean_len = len(clean_caption) + len(clean_summary) + len(clean_fw)
            text_source = "structured_case_summary"
        elif len(clean_desc) >= max(75, self.min_clean_chars + 15):
            full_text = desc_raw if not caption_raw else f"{desc_raw}\n{caption_raw}"
            effective_clean_len = len(clean_desc) + len(clean_caption)
            text_source = "verbatim_desc"

        topic_hint = (clean_caption or clean_summary or clean_desc or _strip_markup_for_length_check(title_raw))[:36]

        # ---- Gate 1: Grey-hat / Crawler / Scraping Compliance Filter ----
        combined_signal_text = " ".join(
            [
                raw_cat or "",
                title_raw,
                desc_raw,
                caption_raw,
                summary_raw,
                fw_notes_raw,
                " ".join(tags_raw),
            ]
        ).lower()

        # ---- Gate 0: Declarative multi-pack triage_signals scoring (all non-legacy packs) ----
        # Legacy packs (`fde_enterprise` / `fde_frontier_ai_pm`) keep their tuned two-class scorer below,
        # while any additional/future pack is routed purely by its manifest `triage_signals`.
        _legacy_pack_ids = {"fde_enterprise", "fde_frontier_ai_pm"}
        dynamic_pack_match: str | None = None
        dynamic_pack_score: float = 0.0
        try:
            _packs = self.pack_manager.list_packs()
        except Exception:
            _packs = []
        for _manifest in _packs:
            if _manifest.pack_id in _legacy_pack_ids:
                continue
            _sig = _manifest.triage_signals if isinstance(_manifest.triage_signals, dict) else {}
            _pos = [str(k) for k in (_sig.get("positive_keywords") or []) if str(k).strip()]
            _veto = [str(k) for k in (_sig.get("veto_keywords") or []) if str(k).strip()]
            if any(v.lower() in combined_signal_text for v in _veto):
                continue
            _score = 3.0 * _count_term_hits(combined_signal_text, _pos)
            if _score > dynamic_pack_score:
                dynamic_pack_score = _score
                dynamic_pack_match = _manifest.pack_id
        if dynamic_pack_score < 3.0:
            dynamic_pack_match = None

        if (raw_cat in _GREYHAT_NOISE_CATEGORIES) or any(
            kw in combined_signal_text for kw in _GREYHAT_NOISE_KEYWORDS
        ):
            reason = "off_topic_greyhat_or_scraping"
            return (
                TriageDecision(
                    raw_id=raw_id,
                    bucket="filtered_noise",
                    filter_reason=reason,
                    clean_char_count=effective_clean_len,
                ),
                None,
                FilteredNoiseRecord(
                    raw_id=raw_id,
                    filter_reason=reason,
                    raw_category=raw_cat,
                    clean_char_count=effective_clean_len,
                    sanitized_topic_hint=topic_hint,
                ),
            )

        # ---- Gate 2: Off-Topic Entertainment / Gaming / Emotional Chicken-Soup Filter ----
        ent_hits = _count_term_hits(combined_signal_text, _ENTERTAINMENT_NOISE_KEYWORDS)
        boss_hits_pre = _count_term_hits(combined_signal_text, _ENTERPRISE_BOSS_TERMS)
        dev_hits_pre = _count_term_hits(combined_signal_text, _DEV_TECH_VETO_TERMS)
        if ("ai漫剧" in combined_signal_text or "漫剧新赛道" in combined_signal_text) or (
            (raw_cat in _ENTERTAINMENT_NOISE_CATEGORIES or ent_hits >= 1)
            and (boss_hits_pre == 0 and dev_hits_pre == 0)
        ):
            reason = "off_topic_entertainment_or_lifestyle"
            return (
                TriageDecision(
                    raw_id=raw_id,
                    bucket="filtered_noise",
                    filter_reason=reason,
                    clean_char_count=effective_clean_len,
                ),
                None,
                FilteredNoiseRecord(
                    raw_id=raw_id,
                    filter_reason=reason,
                    raw_category=raw_cat,
                    clean_char_count=effective_clean_len,
                    sanitized_topic_hint=topic_hint,
                ),
            )

        # ---- Gate 3: Empty / Missing Subtitle / Hashtag Water-Post Filter ----
        if not full_text or effective_clean_len < self.min_clean_chars:
            raw_total = len((caption_raw + desc_raw + title_raw).strip())
            hashtag_count = (desc_raw + " " + title_raw).count("#")
            if item.get("has_transcript") is False or (not clean_caption and not clean_summary):
                reason = "missing_valid_transcript"
            elif hashtag_count >= 2 and effective_clean_len < self.min_clean_chars:
                reason = "water_post_hashtag_only"
            elif raw_total > 0:
                reason = "too_short_low_information"
            else:
                reason = "empty_payload"
            return (
                TriageDecision(
                    raw_id=raw_id,
                    bucket="filtered_noise",
                    filter_reason=reason,
                    clean_char_count=effective_clean_len,
                ),
                None,
                FilteredNoiseRecord(
                    raw_id=raw_id,
                    filter_reason=reason,
                    raw_category=raw_cat,
                    clean_char_count=effective_clean_len,
                    sanitized_topic_hint=topic_hint,
                ),
            )

        if (
            effective_clean_len < 90
            and sum(1 for w in _WATER_FILLER_PHRASES if w in combined_signal_text) >= 2
        ):
            reason = "water_post_promotional_filler"
            return (
                TriageDecision(
                    raw_id=raw_id,
                    bucket="filtered_noise",
                    filter_reason=reason,
                    clean_char_count=effective_clean_len,
                ),
                None,
                FilteredNoiseRecord(
                    raw_id=raw_id,
                    filter_reason=reason,
                    raw_category=raw_cat,
                    clean_char_count=effective_clean_len,
                    sanitized_topic_hint=topic_hint,
                ),
            )

        # ---- Gate 4: Strict Domain Pack Classification (`fde_enterprise` vs `fde_frontier_ai_pm`) ----
        dev_veto_hits = _count_term_hits(combined_signal_text, _DEV_TECH_VETO_TERMS)
        pm_soft_hits = _count_term_hits(combined_signal_text, _FRONTIER_PM_SOFT_TERMS)
        enterprise_hits = _count_term_hits(combined_signal_text, _ENTERPRISE_BOSS_TERMS)

        # Structural metadata boosts
        has_real_enterprise_client = bool(
            client_type_raw
            and client_type_raw not in {"未具名企业", "未注明", "待补", "未具名", "未披露", "转型 FDE 学员"}
            and any(
                k in client_type_raw
                for k in ("制造", "工厂", "老板", "门店", "4S", "电商", "纺织", "地产", "酒店", "奢侈品", "饮料", "教育", "产值", "中小")
            )
        )
        if has_real_enterprise_client:
            enterprise_hits += 3
        if delivery_stage_raw and any(
            s in delivery_stage_raw for s in ("定制交付", "诊断梳理", "上线运营")
        ):
            enterprise_hits += 1

        if raw_cat in _FRONTIER_PM_CATEGORIES:
            pm_soft_hits += 4
        if any(t in tags_raw for t in ("岗位定义与人才", "模型与Agent框架")):
            pm_soft_hits += 2
        if len(model_mentions) >= 2:
            dev_veto_hits += 1

        frontier_total = dev_veto_hits * 2 + pm_soft_hits
        has_domain_anchor = any(a in combined_signal_text for a in _AI_OR_FDE_DOMAIN_ANCHORS)

        # Require genuine AI / FDE / enterprise automation domain relevance to enter either legacy pack
        # (items matched by a declarative non-legacy pack's `triage_signals` bypass this legacy noise gate)
        if dynamic_pack_match is None and (
            (enterprise_hits == 0 and frontier_total == 0)
            or (not has_domain_anchor and raw_cat is None and enterprise_hits < 3 and frontier_total == 0)
        ) and raw_cat not in {"FDE 与企业服务", "FDE与企业服务", "AI 变现 / 创业", "AI 行业观察"}:
            reason = "unrelated_domain_topic"
            return (
                TriageDecision(
                    raw_id=raw_id,
                    bucket="filtered_noise",
                    filter_reason=reason,
                    enterprise_score=enterprise_hits,
                    frontier_pm_score=frontier_total,
                    dev_jargon_hits=dev_veto_hits,
                    clean_char_count=effective_clean_len,
                ),
                None,
                FilteredNoiseRecord(
                    raw_id=raw_id,
                    filter_reason=reason,
                    raw_category=raw_cat,
                    clean_char_count=effective_clean_len,
                    sanitized_topic_hint=topic_hint,
                ),
            )

        # Hard protection rule: NEVER allow `enterprise_hits == 0` items or `frontier_total > enterprise_hits`
        # developer/RAG/Skill/GitHub/interview/AI-PM posts to pollute `fde_enterprise`!
        if dynamic_pack_match is not None:
            target_pack = dynamic_pack_match
        elif (
            raw_cat in _FRONTIER_PM_CATEGORIES
            or dev_veto_hits >= 2
            or (dev_veto_hits >= 1 and enterprise_hits < 4)
            or frontier_total > enterprise_hits
            or (enterprise_hits == 0 and frontier_total >= 1)
        ):
            target_pack = "fde_frontier_ai_pm"
        elif enterprise_hits == 0:
            # Uncategorized general AI industry observation with zero enterprise/boss signals belongs in Pack 2
            target_pack = "fde_frontier_ai_pm"
        else:
            target_pack = "fde_enterprise"

        # Assign category inside target pack:
        # Full narrative scripts (>= 110 clean chars) -> `viral_scripts`; shorter punchy remarks -> `boss_quotes`
        target_cat: KnowledgeCategory = (
            "viral_scripts" if len(full_text) >= 110 else "boss_quotes"
        )

        clean_title = (
            _strip_markup_for_length_check(title_raw or desc_raw)[:72]
            or f"{target_pack} 入库样本 {raw_id[-6:]}"
        )
        digest = compute_full_text_sha256(full_text)
        doc_id = f"kb_triage_{target_pack[:6]}_{digest[:12]}"

        raw_stats = item.get("stats") if isinstance(item.get("stats"), dict) else {}
        metrics: dict[str, Any] = {}
        for src_k, dst_k in (
            ("digg", "likes"),
            ("collect", "saves"),
            ("comment", "comments"),
            ("share", "shares"),
            ("views", "views"),
        ):
            if isinstance(raw_stats.get(src_k), (int, float)):
                metrics[dst_k] = raw_stats[src_k]

        platform_raw = str(item.get("platform") or "douyin").strip().lower()
        if platform_raw not in {"douyin", "xiaohongshu", "weixin_channels", "x", "reddit"}:
            platform_raw = "douyin"

        structured_meta: dict[str, Any] = {
            "source_platform": platform_raw,
            "text_source": text_source,
            "word_count": len(full_text),
            "enterprise_score": enterprise_hits,
            "frontier_pm_score": frontier_total,
            "dev_jargon_hits": dev_veto_hits,
            "dynamic_pack_score": dynamic_pack_score,
        }
        if client_type_raw:
            structured_meta["industry"] = client_type_raw[:120]
        if delivery_stage_raw:
            structured_meta["delivery_stage"] = delivery_stage_raw[:120]
        if summary_raw and text_source == "verbatim_caption":
            structured_meta["case_summary"] = summary_raw
        if fw_notes_raw and text_source == "verbatim_caption":
            structured_meta["framework_notes"] = fw_notes_raw

        ingest_req = ParentIngestRequest(
            pack_id=target_pack,
            category=target_cat,
            doc_id=doc_id,
            title=clean_title,
            full_text=full_text,
            tags=tags_raw[:8] or ([raw_cat] if raw_cat else ["批量清洗入库"]),
            metrics=metrics,
            structured_meta=structured_meta,
            verified=True,
            outlier_multiplier=outlier_multiplier,
        )

        decision = TriageDecision(
            raw_id=raw_id,
            bucket=target_pack,
            target_category=target_cat,
            doc_id=doc_id,
            enterprise_score=enterprise_hits,
            frontier_pm_score=frontier_total,
            dev_jargon_hits=dev_veto_hits,
            clean_char_count=effective_clean_len,
            outlier_multiplier=outlier_multiplier,
        )
        return decision, ingest_req, None

    def triage_batch(
        self,
        items: Sequence[dict[str, Any]],
        *,
        persist: bool = True,
        write_filtered_noise_dir: Path | None = None,
    ) -> BatchTriageReport:
        """Clean, deduplicate, and route a batch of `all_meta.json` records into Domain Packs."""
        multipliers = _compute_outlier_multipliers(items)
        persisted_counts: Counter[str] = Counter()
        dedup_counts: Counter[str] = Counter()
        reason_counts: Counter[str] = Counter()
        decisions: list[TriageDecision] = []
        noise_records: list[FilteredNoiseRecord] = []
        seen_batch_hashes: set[tuple[str, str, str]] = set()

        for item, mult in zip(items, multipliers):
            decision, ingest_req, noise_rec = self.classify_single(
                item,
                outlier_multiplier=mult,
            )
            if decision.bucket == "filtered_noise" or ingest_req is None:
                reason = decision.filter_reason or "filtered_noise"
                reason_counts[reason] += 1
                decisions.append(decision)
                if noise_rec is not None:
                    noise_records.append(noise_rec)
                continue

            digest = compute_full_text_sha256(ingest_req.full_text)
            batch_key = (ingest_req.pack_id, ingest_req.category, digest)
            if batch_key in seen_batch_hashes:
                reason_counts["duplicate_sha256_in_batch"] += 1
                dedup_counts[decision.bucket] += 1
                dup_dec = decision.model_copy(
                    update={
                        "bucket": "filtered_noise",
                        "deduplicated": True,
                        "filter_reason": "duplicate_sha256_in_batch",
                    }
                )
                decisions.append(dup_dec)
                noise_records.append(
                    FilteredNoiseRecord(
                        raw_id=decision.raw_id,
                        filter_reason="duplicate_sha256_in_batch",
                        clean_char_count=decision.clean_char_count,
                        sanitized_topic_hint=ingest_req.title[:36],
                    )
                )
                continue
            seen_batch_hashes.add(batch_key)

            if persist:
                saved_doc, created = self.parent_store.put_document(
                    ingest_req,
                    allow_overwrite=False,
                )
                if created:
                    persisted_counts[decision.bucket] += 1
                    decisions.append(decision.model_copy(update={"doc_id": saved_doc.doc_id}))
                else:
                    dedup_counts[decision.bucket] += 1
                    decisions.append(
                        decision.model_copy(
                            update={"doc_id": saved_doc.doc_id, "deduplicated": True}
                        )
                    )
            else:
                persisted_counts[decision.bucket] += 1
                decisions.append(decision)

        if persist:
            for pack_id in ("fde_enterprise", "fde_frontier_ai_pm"):
                try:
                    self.pack_manager.refresh_manifest_counts(pack_id)
                except KeyError:
                    pass

            noise_dir = write_filtered_noise_dir or (self.parent_store.packs_root / "filtered_noise")
            noise_dir.mkdir(parents=True, exist_ok=True)
            manifest_payload = {
                "total_filtered": len(noise_records),
                "reason_distribution": dict(reason_counts),
                "updated_at": utc_now_iso(),
                "records": [r.model_dump(mode="json") for r in noise_records],
            }
            (noise_dir / "filtered_manifest.json").write_text(
                json.dumps(manifest_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        return BatchTriageReport(
            total_input=len(items),
            persisted_counts=dict(persisted_counts),
            deduplicated_counts=dict(dedup_counts),
            filtered_noise_count=sum(reason_counts.values()),
            filter_reasons=dict(reason_counts),
            decisions=decisions,
        )


def build_sanitized_triage_summary(
    report: BatchTriageReport,
    parent_store: ParentStore,
    *,
    sample_limit_per_pack: int = 3,
) -> dict[str, Any]:
    """Produce a 100% PII-redacted statistical & structural summary safe for audit reports.

    Strips all raw Douyin IDs, author handles, URLs, and verbatim private paragraphs,
    exposing only aggregate counts, rejection distributions, char-length verification,
    and structural topic abstractions.
    """
    pack_summaries: dict[str, Any] = {}
    for pack_id in ("fde_enterprise", "fde_frontier_ai_pm"):
        docs: list[ParentDocument] = [
            d
            for d in parent_store.list_documents(pack_id)
            if d.doc_id.startswith("kb_triage_")
        ]
        char_lens = [len(d.full_text) for d in docs]
        representatives = []
        for d in sorted(docs, key=lambda x: (-len(x.full_text), x.doc_id))[:sample_limit_per_pack]:
            industry = str(d.structured_meta.get("industry") or "通用企业场景")[:42]
            stage = str(d.structured_meta.get("delivery_stage") or "业务落地")[:32]
            representatives.append(
                {
                    "doc_hash_prefix": d.sha256[:12],
                    "category": d.category,
                    "char_count": len(d.full_text),
                    "untruncated_sha256_verified": compute_full_text_sha256(d.full_text) == d.sha256,
                    "industry_archetype": industry,
                    "delivery_stage": stage,
                    "tags": d.tags[:4],
                    "enterprise_score": d.structured_meta.get("enterprise_score", 0),
                    "frontier_pm_score": d.structured_meta.get("frontier_pm_score", 0),
                    "dev_jargon_hits": d.structured_meta.get("dev_jargon_hits", 0),
                }
            )
        pack_summaries[pack_id] = {
            "triaged_doc_count": len(docs),
            "min_chars": min(char_lens) if char_lens else 0,
            "median_chars": int(statistics.median(char_lens)) if char_lens else 0,
            "max_chars": max(char_lens) if char_lens else 0,
            "ge_300_chars_count": sum(1 for c in char_lens if c >= 300),
            "all_sha256_untruncated": all(
                compute_full_text_sha256(d.full_text) == d.sha256 for d in docs
            ),
            "sanitized_representatives": representatives,
        }

    return {
        "total_input": report.total_input,
        "persisted_counts": report.persisted_counts,
        "deduplicated_counts": report.deduplicated_counts,
        "filtered_noise_count": report.filtered_noise_count,
        "filter_reasons": report.filter_reasons,
        "packs": pack_summaries,
    }

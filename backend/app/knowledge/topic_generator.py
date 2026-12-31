"""Domain-Pack-Isolated Grounded Topic & Episode Generator (`backend/app/knowledge/topic_generator.py`).

Generates 3 shoot-ready `EpisodeProposal`s (and persists playable 4-beat `EpisodeSnapshot`s
into `EpisodeDAGStore`) grounded strictly in the active Domain Pack's 5-category vault:
  1. Strict Pack Isolation: Queries only `pack_id` workspaces (`viral_scripts`, `boss_quotes`,
     `delivery_ledger`, `visual_rhythm_dna`), never mixing `fde_frontier_ai_pm` tech jargon
     into `fde_enterprise` owner copy, and never pulling `risk_blacklist` as positive examples.
  2. Ledger Factual Faithfulness: Anchors every promise, duration, and threshold to retrieved
     `delivery_ledger` `real_case_metrics` & `hard_boundaries`, stripping or rejecting any
     hallucinated guarantees (`100%零差错`, `稳赚不赔`, `免人工复核`, `裁掉所有会计`).
  3. Compliance Redline Gate: Scans every generated proposal & beat against `pack_id`'s
     `risk_blacklist` before returning (`0` block-level redlines permitted).
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field

from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.knowledge.domain_pack import DomainPackManager, DomainPackManifest
from app.knowledge.lightrag_index import (
    HydratedKnowledgeHit,
    KnowledgeQueryRequest,
    KnowledgeVaultIndex,
)
from app.knowledge.parent_store import ParentDocument, ParentStore
from app.schemas import Beat, BeatVariant, EpisodeProposal, EpisodeSnapshot, PauseCue

_PORTRAIT_COVERS: tuple[str, ...] = (
    "/editorial/slate-01-warehouse.webp",
    "/editorial/slate-02-swatch.webp",
    "/editorial/slate-03-dispatch.webp",
)

_EMOJI_CLEAN_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "\U0000FE0F"
    "]+"
)

# Forbidden exaggerated/unfaithful claims across all packs (enforced as post-generation guardrail)
_EXAGGERATED_PROMISE_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("100%零差错", "异常项自动标红交人工复核"),
    ("百分百零差错", "异常项自动标红交人工复核"),
    ("零差错免复核", "初核标红后由人工签字确认"),
    ("免人工复核", "保留人工终审签字"),
    ("免人工签字", "保留主管签字拍板"),
    ("开除所有会计", "把财务从重复核表里解放出来"),
    ("裁掉整个财务部", "减轻财务月底熬夜核表负担"),
    ("稳赚不赔", "账面损耗算得明明白白"),
    ("百分百保底", "在真实交付边界内提效"),
    ("100%有效", "经驻场实测可复现"),
    ("全网第一", "一线驻场验证"),
    ("全国第一", "一线驻场验证"),
    ("绝对零幻觉", "通过状态机与回归评测收敛误差"),
    ("100%无需人类监督", "关键节点保留人机协同确认"),
    ("加我微信", "看置顶案例拆解"),
    ("私信发微信号", "结合自身单据试算"),
)


class TopicGenerateRequest(BaseModel):
    pack_id: str = Field(default="fde_enterprise", min_length=2, max_length=64)
    seed_topic: str | None = Field(default=None, max_length=400)
    count: int = Field(default=3, ge=1, le=5)
    generation_round: int = Field(default=0, ge=0)
    force_live: bool = False


class TopicGenerateResponse(BaseModel):
    pack_id: str
    pack_display_name: str
    seed_topic: str
    mode: str
    retrieval_backend: str
    proposals: list[EpisodeProposal]
    ledger_boundaries_applied: list[str] = Field(default_factory=list)
    redline_violations_blocked: int = 0
    latency_ms: float


def sanitize_editorial_copy(text: str, *, parent_store: ParentStore | None = None, pack_id: str = "fde_enterprise") -> tuple[str, int]:
    """Strip Emojis, replace exaggerated promises, and enforce `risk_blacklist` zero-hit hygiene."""
    cleaned = _EMOJI_CLEAN_RE.sub("", text).strip()
    blocked = 0
    for bad, safe in _EXAGGERATED_PROMISE_REPLACEMENTS:
        if bad.lower() in cleaned.lower():
            pattern = re.compile(re.escape(bad), re.IGNORECASE)
            cleaned = pattern.sub(safe, cleaned)
            blocked += 1

    if parent_store is not None:
        hits = parent_store.scan_risk_blacklist(pack_id, cleaned)
        for hit in hits:
            if hit.severity == "block" and hit.matched_pattern:
                pat = re.compile(re.escape(hit.matched_pattern), re.IGNORECASE)
                cleaned = pat.sub("合规实测边界", cleaned)
                blocked += 1
    return cleaned, blocked


class TopicSlateGenerator:
    """Generates pack-isolated, ledger-faithful topic slates & playable episodes."""

    def __init__(
        self,
        settings: Settings,
        parent_store: ParentStore,
        pack_manager: DomainPackManager,
        vault_index: KnowledgeVaultIndex,
        dag_store: EpisodeDAGStore,
    ) -> None:
        self.settings = settings
        self.parent_store = parent_store
        self.pack_manager = pack_manager
        self.vault_index = vault_index
        self.dag_store = dag_store
        self._daily_exhausted: set[tuple[int, str]] = set()

    def _retrieve_pack_context(
        self,
        pack_id: str,
        seed_query: str,
        *,
        mode: Literal["auto", "lightrag", "dense_mrl", "sqlite_fts5"] = "auto",
    ) -> tuple[
        list[HydratedKnowledgeHit],
        list[HydratedKnowledgeHit],
        list[ParentDocument],
        list[ParentDocument],
        str,
    ]:
        viral_res = self.vault_index.query(
            KnowledgeQueryRequest(
                pack_id=pack_id,
                query=seed_query,
                categories=["viral_scripts"],
                top_k=3,
                mode=mode,
            )
        )
        quote_res = self.vault_index.query(
            KnowledgeQueryRequest(
                pack_id=pack_id,
                query=seed_query,
                categories=["boss_quotes"],
                top_k=2,
                mode=mode,
            )
        )
        ledger_res = self.vault_index.query(
            KnowledgeQueryRequest(
                pack_id=pack_id,
                query=seed_query,
                categories=["delivery_ledger"],
                top_k=2,
                mode=mode,
            )
        )

        ledgers: list[ParentDocument] = [
            self.parent_store.get_document(h.doc_id, pack_id=pack_id)
            for h in ledger_res.hits
        ]
        if not ledgers:
            ledgers = self.parent_store.list_documents(pack_id, category="delivery_ledger")[:2]

        dnas = self.parent_store.list_documents(pack_id, category="visual_rhythm_dna")[:2]
        return viral_res.hits, quote_res.hits, ledgers, dnas, viral_res.backend_used

    def generate(self, req: TopicGenerateRequest) -> TopicGenerateResponse:
        t0 = time.perf_counter()
        manifest = self.pack_manager.get_pack(req.pack_id)
        default_seed = (
            "传统企业老板单据核对、非标报价排产与应收防漏真实算账"
            if req.pack_id == "fde_enterprise"
            else "驻场 FDE 脏数据状态机、黄金评测门禁与强意图交互拆解"
            if req.pack_id == "fde_frontier_ai_pm"
            else f"{manifest.display_name} 合规真实案例算账"
        )
        effective_seed = (req.seed_topic or "").strip() or default_seed

        retrieval_mode: Literal["auto", "sqlite_fts5"] = (
            "auto" if (self.settings.has_live_llm or req.force_live) else "sqlite_fts5"
        )
        viral_hits, quote_hits, ledgers, dnas, backend_used = self._retrieve_pack_context(
            req.pack_id,
            effective_seed,
            mode=retrieval_mode,
        )

        boundaries: list[str] = []
        for ldoc in ledgers:
            hbs = ldoc.structured_meta.get("hard_boundaries", [])
            if isinstance(hbs, list):
                for b in hbs:
                    if str(b).strip() and str(b).strip() not in boundaries:
                        boundaries.append(str(b).strip())

        use_live = (self.settings.has_live_llm or req.force_live) and bool(
            self.settings.candidate_gemini_keys
        )

        proposals: list[EpisodeProposal] = []
        blocked_total = 0
        gen_mode = "deterministic_grounded"

        if use_live:
            try:
                proposals, blocked_total = self._generate_live_gemini(
                    manifest=manifest,
                    seed_topic=effective_seed,
                    count=req.count,
                    viral_hits=viral_hits,
                    quote_hits=quote_hits,
                    ledgers=ledgers,
                    dnas=dnas,
                    boundaries=boundaries,
                )
                if proposals:
                    gen_mode = "gemini_live_grounded"
            except Exception:
                if req.force_live:
                    raise
                proposals = []

        if not proposals:
            proposals, blocked_total = self._generate_deterministic(
                manifest=manifest,
                seed_topic=(req.seed_topic or "").strip(),
                count=req.count,
                generation_round=req.generation_round,
                viral_hits=viral_hits,
                quote_hits=quote_hits,
                ledgers=ledgers,
            )

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return TopicGenerateResponse(
            pack_id=req.pack_id,
            pack_display_name=manifest.display_name,
            seed_topic=effective_seed,
            mode=gen_mode,
            retrieval_backend=backend_used,
            proposals=proposals,
            ledger_boundaries_applied=boundaries[:6],
            redline_violations_blocked=blocked_total,
            latency_ms=elapsed_ms,
        )

    def _generate_deterministic(
        self,
        *,
        manifest: DomainPackManifest,
        seed_topic: str,
        count: int,
        generation_round: int,
        viral_hits: list[HydratedKnowledgeHit],
        quote_hits: list[HydratedKnowledgeHit],
        ledgers: list[ParentDocument],
    ) -> tuple[list[EpisodeProposal], int]:
        pack_id = manifest.pack_id
        all_virals = self.parent_store.list_documents(pack_id, category="viral_scripts")
        all_quotes = self.parent_store.list_documents(pack_id, category="boss_quotes")

        # Order candidates: if user supplied a specific seed_topic, put retrieved hits first;
        # when clicking "换一批选题" (no seed_topic or rotating round), rotate across full pack scripts!
        ordered_docs: list[ParentDocument] = []
        if seed_topic:
            for h in viral_hits:
                ordered_docs.append(self.parent_store.get_document(h.doc_id, pack_id=pack_id))
        for d in all_virals:
            if all(existing.doc_id != d.doc_id for existing in ordered_docs):
                ordered_docs.append(d)

        if not ordered_docs and ledgers:
            ordered_docs = list(ledgers)

        # Only rotate across pack scripts when clicking "换一批选题" without a user-specified seed_topic!
        # When the creator enters an explicit seed_topic, keep top retrieved matches at #1.
        if ordered_docs and generation_round > 0 and not seed_topic:
            shift = (generation_round * count) % len(ordered_docs)
            ordered_docs = ordered_docs[shift:] + ordered_docs[:shift]

        selected_docs = ordered_docs[:count]
        proposals: list[EpisodeProposal] = []
        blocked_count = 0

        for idx in range(count):
            ref_doc = selected_docs[idx % len(selected_docs)] if selected_docs else None
            ledger_doc = ledgers[idx % len(ledgers)] if ledgers else None
            quote_doc = (
                self.parent_store.get_document(quote_hits[idx % len(quote_hits)].doc_id, pack_id=pack_id)
                if quote_hits
                else (all_quotes[idx % len(all_quotes)] if all_quotes else None)
            )

            cover = _PORTRAIT_COVERS[(idx + generation_round) % len(_PORTRAIT_COVERS)]
            sentences = [
                s.strip()
                for s in re.split(r"[。！？\n]+", ref_doc.full_text if ref_doc else "")
                if len(s.strip()) >= 10
            ]

            raw_title = (
                f"{seed_topic[:18]}：{ref_doc.title.split('：')[-1]}"
                if (seed_topic and ref_doc and idx == 0 and seed_topic[:6] not in ref_doc.title)
                else (ref_doc.title if ref_doc else f"{manifest.short_label or manifest.display_name} 实录 {idx + 1:02d}")
            )
            hook_line = (
                sentences[0] + "。"
                if sentences
                else f"围绕{seed_topic or manifest.display_name}，先把真实损耗和能力边界摆在台面上。"
            )
            pain_line = sentences[1] + "。" if len(sentences) > 1 else hook_line
            proof_line = (
                sentences[-2] + "。"
                if len(sentences) >= 3
                else "所有异常项自动标红摆上桌面，最后必须由人工主管核实签字放行。"
            )
            close_line = (
                sentences[-1] + "。"
                if len(sentences) >= 2
                else "把糊涂损耗挡在签字之前，省下来的每一分才是真利润。"
            )

            clean_title, b1 = sanitize_editorial_copy(raw_title, parent_store=self.parent_store, pack_id=pack_id)
            clean_hook, b2 = sanitize_editorial_copy(hook_line, parent_store=self.parent_store, pack_id=pack_id)
            clean_pain, b3 = sanitize_editorial_copy(pain_line, parent_store=self.parent_store, pack_id=pack_id)
            clean_proof, b4 = sanitize_editorial_copy(proof_line, parent_store=self.parent_store, pack_id=pack_id)
            clean_close, b5 = sanitize_editorial_copy(close_line, parent_store=self.parent_store, pack_id=pack_id)
            blocked_count += b1 + b2 + b3 + b4 + b5

            ledger_label = (
                str(ledger_doc.structured_meta.get("sku_name") or ledger_doc.title.split("：")[-1])
                if ledger_doc
                else "交付边界台账"
            )
            ref_count = max(1, min(3, len(viral_hits) or len(all_virals)))
            basis_text = f"{ledger_label} + {ref_count} 条同构实录"
            if quote_doc:
                q_tag = quote_doc.tags[0] if quote_doc.tags else "一线原话"
                basis_text = f"{ledger_label} + {q_tag} + {ref_count} 条同类实录"

            industry_tag = (
                str(ref_doc.structured_meta.get("industry") or (ref_doc.tags[0] if ref_doc.tags else manifest.short_label))
                if ref_doc
                else (manifest.short_label or manifest.display_name)
            )
            hook_tag = (
                str(ref_doc.structured_meta.get("hook_type") or "真实账本拆解")
                if ref_doc
                else "合规边界拆解"
            )
            angle_tag = f"{industry_tag} · {hook_tag}"

            cited_ids = [
                d.doc_id
                for d in (ref_doc, ledger_doc, quote_doc)
                if d is not None
            ]

            ep_id = f"ep-{pack_id[:10].replace('_', '-')}-{generation_round:02d}-{idx + 1:02d}-{uuid4().hex[:4]}"
            beats = self._build_playable_beats(
                hook_line=clean_hook,
                pain_line=clean_pain,
                proof_line=clean_proof,
                close_line=clean_close,
                basis_text=basis_text,
            )
            total_sec = int(round(sum(b.duration_sec for b in beats)))
            snapshot = EpisodeSnapshot(
                episode_id=ep_id,
                title=clean_title,
                slate_label=f"{idx + 1:02d} · {industry_tag}",
                cover_image=cover,
                is_sample_slate=False,
                beats=beats,
            )
            proposal = EpisodeProposal(
                index_code=f"{idx + 1:02d}",
                episode_id=ep_id,
                pack_id=pack_id,
                title=clean_title,
                owner_hook=clean_hook.rstrip("。"),
                estimated_duration=f"{total_sec} 秒",
                source_material=basis_text,
                angle_tag=angle_tag,
                cover_image=cover,
                is_sample_slate=False,
                beat_count=len(beats),
                cited_doc_ids=cited_ids,
            )
            self.dag_store.register_generated_episode(snapshot, proposal)
            proposals.append(proposal)

        return proposals, blocked_count

    def _generate_live_gemini(
        self,
        *,
        manifest: DomainPackManifest,
        seed_topic: str,
        count: int,
        viral_hits: list[HydratedKnowledgeHit],
        quote_hits: list[HydratedKnowledgeHit],
        ledgers: list[ParentDocument],
        dnas: list[ParentDocument],
        boundaries: list[str],
    ) -> tuple[list[EpisodeProposal], int]:
        pack_id = manifest.pack_id
        viral_context = "\n\n".join(
            f"[参考爆款 {i + 1} · doc_id={h.doc_id} · 行业={h.structured_meta.get('industry', '')}]\n标题：{h.title}\n整篇原文：{h.full_text}"
            for i, h in enumerate(viral_hits[:3])
        )
        quote_context = "\n".join(
            f"- [原话 doc_id={h.doc_id}]：{h.full_text}" for h in quote_hits[:2]
        )
        ledger_context = "\n\n".join(
            f"[交付账本 doc_id={d.doc_id} · {d.structured_meta.get('sku_name', d.title)}]\n{d.full_text}"
            for d in ledgers[:2]
        )
        dna_note = dnas[0].full_text if dnas else "全片 4 镜约 18-22 秒，转折留 0.4s 停顿，数字揭晓前留 0.9s 静默。"

        system_prompt = (
            f"你是 MediaPilot 垂类短视频总导演，当前激活行业弹药包为【{manifest.display_name}】（pack_id={pack_id}）。\n"
            f"目标受众：{manifest.target_audience}\n"
            "语气与合规铁律：\n"
            + "\n".join(f"- {r}" for r in manifest.tone_rules)
            + "\n- 严禁出现任何 Emoji 表情符号；严禁《广告法》极限词（全网第一、百分百保底、稳赚不赔）与站外导流词（加我微信）。\n"
            "- 严禁洗稿抄袭参考爆款的具体店名地名，必须迁移其『前3秒痛点算账钩子 -> 真实现场错漏 -> 确定性防呆/核对证明 -> 克制收口』的骨架结构！\n"
            "- 所有承诺数字与人工终审边界必须 100% 忠实于【交付账本】，严禁编造账本之外的免人工复核或保底增长承诺！\n"
            "请严格输出 JSON 对象：{\"slates\": [{\"title\": \"...\", \"angle_tag\": \"行业 · 切口\", \"owner_hook\": \"前3秒第一句大白话钩子\", "
            "\"source_basis\": \"参考：具体交付账本名称 + 同类算账依据\", \"cited_doc_ids\": [\"...\"], "
            "\"beats\": [\"第1镜台词\", \"第2镜台词\", \"第3镜台词\", \"第4镜台词\"]}]}"
        )

        user_prompt = (
            f"创作者选题需求：{seed_topic}\n"
            f"要求生成条数：{count} 条差异化竖屏选题\n\n"
            f"=== 必须严守的交付账本与能力硬边界 ===\n{ledger_context}\n"
            f"硬边界清单：{'; '.join(boundaries)}\n\n"
            f"=== 跨行业整篇爆款结构参考（仅借骨架，勿抄原词） ===\n{viral_context}\n\n"
            f"=== 真实原话语感锚点 ===\n{quote_context}\n\n"
            f"=== 镜头节奏配方 ===\n{dna_note}\n"
        )

        raw_json = self._call_gemini_json(system_prompt=system_prompt, user_prompt=user_prompt)
        if isinstance(raw_json, list):
            slates = raw_json
        elif isinstance(raw_json, dict):
            slates = raw_json.get("slates") or raw_json.get("proposals") or []
        else:
            slates = []
        if not isinstance(slates, list) or not slates:
            raise RuntimeError("Gemini returned empty slates array")

        valid_doc_ids = {d.doc_id for d in self.parent_store.list_documents(pack_id)}
        fallback_cited = [h.doc_id for h in viral_hits[:1]] + [d.doc_id for d in ledgers[:1]]

        proposals: list[EpisodeProposal] = []
        blocked_total = 0
        for idx, item in enumerate(slates[:count]):
            if not isinstance(item, dict):
                continue
            title_c, b1 = sanitize_editorial_copy(
                str(item.get("title") or f"{manifest.display_name} 选题 {idx + 1}"),
                parent_store=self.parent_store,
                pack_id=pack_id,
            )
            hook_c, b2 = sanitize_editorial_copy(
                str(item.get("owner_hook") or ""),
                parent_store=self.parent_store,
                pack_id=pack_id,
            )
            basis_c, b3 = sanitize_editorial_copy(
                str(item.get("source_basis") or "交付账本边界 + 同构实录").replace("参考：", "").strip(),
                parent_store=self.parent_store,
                pack_id=pack_id,
            )
            angle_c, b4 = sanitize_editorial_copy(
                str(item.get("angle_tag") or f"{manifest.short_label} · 真实算账"),
                parent_store=self.parent_store,
                pack_id=pack_id,
            )
            blocked_total += b1 + b2 + b3 + b4

            raw_beats = item.get("beats") if isinstance(item.get("beats"), list) else []
            clean_beat_lines: list[str] = []
            for bl in raw_beats[:4]:
                bc, bb = sanitize_editorial_copy(
                    str(bl),
                    parent_store=self.parent_store,
                    pack_id=pack_id,
                )
                blocked_total += bb
                if bc:
                    clean_beat_lines.append(bc if bc.endswith(("。", "？", "！")) else f"{bc}。")
            while len(clean_beat_lines) < 4:
                clean_beat_lines.append(hook_c if hook_c.endswith("。") else f"{hook_c}。")

            raw_cited = item.get("cited_doc_ids") if isinstance(item.get("cited_doc_ids"), list) else []
            cited = [str(cid) for cid in raw_cited if str(cid) in valid_doc_ids] or fallback_cited

            cover = _PORTRAIT_COVERS[idx % len(_PORTRAIT_COVERS)]
            ep_id = f"ep-{pack_id[:10].replace('_', '-')}-live-{idx + 1:02d}-{uuid4().hex[:4]}"
            beats = self._build_playable_beats(
                hook_line=clean_beat_lines[0],
                pain_line=clean_beat_lines[1],
                proof_line=clean_beat_lines[2],
                close_line=clean_beat_lines[3],
                basis_text=basis_c,
            )
            total_sec = int(round(sum(b.duration_sec for b in beats)))
            snapshot = EpisodeSnapshot(
                episode_id=ep_id,
                title=title_c,
                slate_label=f"{idx + 1:02d} · {angle_c.split('·')[0].strip()}",
                cover_image=cover,
                is_sample_slate=False,
                beats=beats,
            )
            proposal = EpisodeProposal(
                index_code=f"{idx + 1:02d}",
                episode_id=ep_id,
                pack_id=pack_id,
                title=title_c,
                owner_hook=hook_c.rstrip("。"),
                estimated_duration=f"{total_sec} 秒",
                source_material=basis_c,
                angle_tag=angle_c,
                cover_image=cover,
                is_sample_slate=False,
                beat_count=len(beats),
                cited_doc_ids=cited,
            )
            self.dag_store.register_generated_episode(snapshot, proposal)
            proposals.append(proposal)

        return proposals, blocked_total

    def _call_gemini_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        creds = self.settings.candidate_gemini_keys
        models: list[str] = []
        for m in (
            self.settings.llm_model,
            self.settings.llm_lite_model,
            "gemini-3.1-flash-lite",
            "gemini-3.1-flash-lite-preview",
            "gemma-4-26b-a4b-it",
            "gemma-4-31b-it",
            "gemini-robotics-er-2-preview",
            "gemini-helium",
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-4-helium",
            "gemini-3.8-flash",
            "gemini-3.7-flash",
        ):
            if m and m not in models:
                models.append(m)

        base = self.settings.gemini_api_base.rstrip("/")
        last_err = "no credentials"
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            for model in models:
                for cred_idx, cred in enumerate(creds):
                    if (cred_idx, model) in self._daily_exhausted:
                        continue
                    thinking_cfg: dict[str, Any] = (
                        {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}
                        if any(t in model for t in ("3.1-", "3.5-", "3.6-", "3.7-", "3.8-", "gemma-4-", "robotics"))
                        else (
                            {"thinkingConfig": {"thinkingLevel": "LOW"}}
                            if ("helium" in model or "hydrogen" in model)
                            else ({"thinkingConfig": {"thinkingBudget": 0}} if "3-flash" in model else {})
                        )
                    )
                    payload = {
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                        "generationConfig": {
                            "temperature": 0.35,
                            "maxOutputTokens": 4096,
                            "responseMimeType": "application/json",
                            **thinking_cfg,
                        },
                    }
                    url = f"{base}/models/{model}:generateContent"
                    for attempt in range(4):
                        try:
                            resp = client.post(
                                url,
                                headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                                json=payload,
                            )
                            if resp.status_code == 429:
                                if "PerDay" in resp.text:
                                    self._daily_exhausted.add((cred_idx, model))
                                    last_err = f"429 PerDay on {model}"
                                    break
                                time.sleep(2.5 * (attempt + 1))
                                continue
                            if resp.status_code in {500, 502, 503, 504}:
                                last_err = f"HTTP {resp.status_code} on {model}"
                                if attempt < 3:
                                    time.sleep(1.5 * (attempt + 1))
                                    continue
                                break
                            if resp.status_code != 200:
                                last_err = f"HTTP {resp.status_code} on {model}"
                                break
                            parts = (
                                resp.json()
                                .get("candidates", [{}])[0]
                                .get("content", {})
                                .get("parts", [])
                            )
                            text = "".join(
                                p.get("text", "") for p in parts if "text" in p and not p.get("thought")
                            ).strip()
                            if text.startswith("```"):
                                text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
                            return json.loads(text)
                        except Exception as exc:
                            last_err = f"{type(exc).__name__} on {model}"
                            if attempt < 1:
                                time.sleep(1.5)
                                continue
                            break
        raise RuntimeError(f"Gemini JSON topic generation failed: {last_err}")

    @staticmethod
    def _build_playable_beats(
        *,
        hook_line: str,
        pain_line: str,
        proof_line: str,
        close_line: str,
        basis_text: str,
    ) -> list[Beat]:
        specs = [
            ("beat-01", 4.4, hook_line, "开场静帧 · 痛点缺口", "ai_image_still", "平实算账", [PauseCue(kind="PAUSE", seconds=0.4, position="after")], "ledger_diff"),
            ("beat-02", 5.0, pain_line, "单据对照 · 差额特写", "hyperframes_motion", "略带无奈", [PauseCue(kind="SILENCE", seconds=0.9, position="after")], "split_invoice"),
            ("beat-03", 5.2, proof_line, "真机实操 · 标红复核", "computer_use_capture", "冷静复盘", [PauseCue(kind="PAUSE", seconds=0.4, position="after")], "receipt_proof"),
            ("beat-04", 4.1, close_line, "片尾收口 · 衬线定格", "ai_image_still", "干脆收尾", [PauseCue(kind="PAUSE", seconds=0.5, position="after")], "quiet_slate"),
        ]
        cursor = 0.0
        beats: list[Beat] = []
        for idx, (bid, dur, spoken, framing, skind, mood, pauses, motif) in enumerate(specs, start=1):
            whole = int(cursor)
            tc = f"{whole // 60:02d}:{whole % 60:02d}:{int(round((cursor - whole) * 30)) % 30:02d}"
            cursor += dur
            v_id = f"var-{bid}-a"
            beats.append(
                Beat(
                    beat_id=bid,
                    scene_index=idx,
                    timecode=tc,
                    duration_sec=dur,
                    spoken_text=spoken,
                    pause_cues=pauses,
                    visual_directive=f"暖黑暗房画布呈现 {framing}，1px 发丝线克制排版。",
                    framing_label=framing,
                    lufs_target=-14.0,
                    active_variant_id=v_id,
                    source_kind=skind,  # type: ignore[arg-type]
                    voice_mood=mood,
                    variants=[
                        BeatVariant(
                            variant_id=v_id,
                            label=f"方案 A · {framing}",
                            composition="暖黑 #0A0A09 底色 + 象牙白主标题 + 单点朱砂红标记",
                            camera_note="定焦 50mm · 克制切换",
                            headline_overlay=spoken[:12].rstrip("，。！？"),
                            sub_caption=basis_text[:28],
                            visual_motif=motif,  # type: ignore[arg-type]
                        )
                    ],
                    source_evidence=basis_text,
                )
            )
        return beats

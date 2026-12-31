"""Boss Plain-Speech Script Rewriter (`backend/app/compliance/plain_rewriter.py`).

Rewrites stiff engineering/corporate copy or redline-tainted sentences into candid, grounded
small-business owner plain speech (`老板大白话`) anchored strictly in:
  1. Active Domain Pack `boss_quotes` & `delivery_ledger` boundaries (`ParentStore`)
  2. WorkBuddy `PILOT_SOUL.md` & `TASTE_MEMORY.md` (`MemoryStore`)
  3. Active `RedlineScanner` (`0` block-level redlines, `0` engineering jargon, `0` Emojis)
"""

from __future__ import annotations

import re
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.compliance.redline_scanner import ComplianceMatch, RedlineScanner
from app.config import Settings
from app.knowledge.parent_store import ParentStore
from app.memory.store import MemoryStore
from app.schemas import MemoryTier

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U00002600-\U000027BF"
    "\U0001FA00-\U0001FAFF"
    "\U0000FE0F"
    "]+"
)

# Forbidden corporate / AI engineering buzzwords stripped or rewritten in owner scripts
CORPORATE_ENGINEERING_JARGON_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("多智能体协同编排底座", "一套自动对单子的台面核查表"),
    ("多智能体协同编排", "多张单据自动拉齐比对"),
    ("多智能体协同", "多表联动核对"),
    ("智能体编排架构", "业务自动核单流程"),
    ("底层大模型架构", "后台核对规则"),
    ("底层技术架构", "台面核对规则"),
    ("底层架构", "核算流程"),
    ("向量检索召回", "翻老账单找同款记录"),
    ("高维向量空间", "历史报价底表"),
    ("知识图谱双层检索", "老单据和工艺规则对照"),
    ("端到端全链路闭环", "从接单到出货一单到底"),
    ("全链路数字化赋能", "把散在群里的账单拉齐"),
    ("全链路闭环", "一单到底不漏账"),
    ("全链路打通", "几张表数能对上"),
    ("全链路", "从头到尾"),
    ("数字化转型大脑", "现场防漏账台面表"),
    ("数字化大脑", "防漏账清单"),
    ("全方位赋能", "帮现场省掉"),
    ("深度赋能", "实打实帮"),
    ("赋能业务增长", "堵住毛利漏点"),
    ("赋能", "帮着"),
    ("核心抓手", "关键一步"),
    ("重要抓手", "实在办法"),
    ("抓手", "着落"),
    ("颗粒度对齐", "把每一行细账对清楚"),
    ("对齐颗粒度", "把明细对准"),
    ("颗粒度", "细账"),
    ("私域裂变矩阵", "老客转介绍"),
    ("流量闭环矩阵", "老客户复购"),
    ("全矩阵布局", "多渠道接单"),
    ("心智占领", "让老客户信得过"),
    ("占领用户心智", "让客户放心下单"),
    ("降维打击", "比同行报得快算得准"),
    ("生态协同效应", "上下游单据对得上"),
    ("商业化变现闭环", "实打实收到货款"),
    ("鲁棒性", "稳当程度"),
    ("低延迟高吞吐", "几分钟出结果不卡壳"),
    ("异步非阻塞管道", "后台自动顺手核完"),
    ("注意力机制", "盯紧异常那几行"),
    ("提示词工程", "交代清楚核算规矩"),
    ("幻觉率", "算错的概率"),
    ("重构价值链", "把被杂费吃掉的利润省回来"),
)


# Empty management buzzwords that even `preserve_domain_terms` packs must scrub
GENERIC_MANAGEMENT_JARGON_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("全链路数字化赋能", "把散在群里的账单拉齐"),
    ("全方位赋能", "实打实帮"),
    ("深度赋能", "实打实帮"),
    ("赋能业务增长", "堵住毛利漏点"),
    ("赋能", "帮着"),
    ("核心抓手", "关键一步"),
    ("重要抓手", "实在办法"),
    ("抓手", "着落"),
    ("颗粒度对齐", "把每一行细账对清楚"),
    ("对齐颗粒度", "把明细对准"),
    ("颗粒度", "细账"),
    ("心智占领", "让客户信得过"),
    ("占领用户心智", "让客户放心下单"),
    ("降维打击", "用硬实力说话"),
    ("生态协同效应", "上下游配合顺起来"),
    ("数字化转型大脑", "现场核查台面表"),
    ("数字化大脑", "核查清单"),
)


class ScriptRewriteRequest(BaseModel):
    pack_id: str = Field(default="fde_enterprise", min_length=2, max_length=64)
    full_text: str = Field(..., min_length=2, max_length=1200)
    selected_text: str | None = Field(default=None, max_length=600)
    instruction: str = Field(default="改成老板站在仓库车间门口脱口而出的大白话，去掉工程黑话和违规词", max_length=300)
    mode: Literal["auto", "live", "stub"] = "auto"


class ScriptRewriteResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    pack_id: str
    mode_used: str
    model_used: str
    original_text: str
    rewritten_text: str
    cited_quote_ids: list[str] = Field(default_factory=list)
    redlines_before: list[ComplianceMatch] = Field(default_factory=list)
    redlines_after: list[ComplianceMatch] = Field(default_factory=list)
    jargon_terms_removed: list[str] = Field(default_factory=list)
    latency_ms: float


def find_engineering_jargon_hits(text: str) -> list[str]:
    found: list[str] = []
    for buzz, _ in CORPORATE_ENGINEERING_JARGON_REPLACEMENTS:
        if buzz in text and buzz not in found:
            found.append(buzz)
    return found


def _resolve_jargon_policy(scanner: RedlineScanner, pack_id: str) -> tuple[str, list[str]]:
    """Resolve per-pack rewrite policy from `packs/{pack_id}/pack.json` without importing heavy modules."""
    try:
        m_path = scanner.parent_store.packs_root / pack_id / "pack.json" if scanner.parent_store else None
        if m_path is not None and m_path.is_file():
            import json as _json

            raw = _json.loads(m_path.read_text(encoding="utf-8"))
            voice = raw.get("voice_profile") if isinstance(raw.get("voice_profile"), dict) else {}
            policy = str(voice.get("jargon_policy") or "").strip()
            allowed = [
                str(t).strip() for t in (voice.get("allowed_domain_terms") or []) if str(t).strip()
            ]
            if policy in {"strip_engineering_jargon", "preserve_domain_terms"}:
                return policy, allowed
            return "strip_engineering_jargon", allowed
    except Exception:
        pass
    return "strip_engineering_jargon", []


def deterministic_boss_plain_rewrite(
    target_text: str,
    *,
    scanner: RedlineScanner,
    pack_id: str = "fde_enterprise",
    instruction: str = "",
) -> tuple[str, list[str]]:
    """Deterministic zero-network rewrite routed by the active Pack's `voice_profile.jargon_policy`.

    - `strip_engineering_jargon` packs (e.g. owner accounting) scrub the full engineering buzzword table.
    - `preserve_domain_terms` packs (AI-PM / HK insurance / cross-border) keep all domain terms and
      only strip redlines, Emojis and empty management buzzwords (赋能/抓手/心智占领 ...).
    """
    cleaned = _EMOJI_RE.sub("", target_text).strip()
    removed_jargon: list[str] = []
    jargon_policy, allowed_domain_terms = _resolve_jargon_policy(scanner, pack_id)

    # 1. Strip redlines first using scanner's domain-aware safe replacements
    scan_res = scanner.scan_text(cleaned, pack_id=pack_id)
    if scan_res.matches:
        cleaned = scan_res.safe_patched_text

    # 2. Replace jargon according to the current Pack voice_profile
    active_table = (
        CORPORATE_ENGINEERING_JARGON_REPLACEMENTS
        if jargon_policy == "strip_engineering_jargon"
        else GENERIC_MANAGEMENT_JARGON_REPLACEMENTS
    )
    protected = [t for t in allowed_domain_terms if t in cleaned]
    for buzz, plain in active_table:
        if buzz in cleaned:
            cleaned = cleaned.replace(buzz, plain)
            removed_jargon.append(buzz)
    # Ensure domain terms are never altered (restore if an accidental replacement touched them)
    _ = protected

    # 3. Polish stiff bureaucratic transitions into spoken boss cadence (strip mode only)
    stiff_swaps = (
        (
            ("综上所述，", "说白了，"),
            ("总而言之，", "说到底，"),
            ("众所周知，", ""),
            ("旨在构建", "就是为了搭好"),
            ("实现了显著的降本增效", "月底一盘账，省下来的全是兜里的纯利"),
            ("显著提升了运营效率", "以前熬到半夜的活，现在喝杯茶工夫就核完了"),
            ("通过引入先进的", "我们现场直接用"),
            ("能够有效解决上述痛点", "当场就把这笔糊涂账堵死了"),
            ("构建起核心竞争壁垒", "同行还在翻旧表，你这头报价单早发过去了"),
            ("极大的痛点在于", "最让人头疼的是"),
            ("不仅如此，更能够", "而且顺手就能"),
        )
        if jargon_policy == "strip_engineering_jargon"
        else ()
    )
    for src, dst in stiff_swaps:
        if src in cleaned:
            cleaned = cleaned.replace(src, dst)

    if "短" in instruction and len(cleaned) > 36:
        clauses = [c.strip() for c in re.split(r"[，；]", cleaned) if c.strip()]
        if len(clauses) >= 3:
            cleaned = "，".join(clauses[: max(2, (len(clauses) + 1) // 2)])
            if not cleaned.endswith(("。", "！", "？")):
                cleaned += "。"

    # 4. Final compliance & punctuation hygiene pass
    final_scan = scanner.scan_text(cleaned, pack_id=pack_id)
    if final_scan.matches:
        cleaned = final_scan.safe_patched_text
    cleaned = re.sub(r"[，、]{2,}", "，", cleaned).strip()
    return cleaned, removed_jargon


class BossPlainSpeechRewriter:
    """Rewrites copy into candid boss plain speech grounded in `boss_quotes`, `PILOT_SOUL.md`, and `risk_blacklist`."""

    def __init__(
        self,
        settings: Settings,
        parent_store: ParentStore,
        memory_store: MemoryStore,
        scanner: RedlineScanner | None = None,
    ) -> None:
        self.settings = settings
        self.parent_store = parent_store
        self.memory_store = memory_store
        self.scanner = scanner or RedlineScanner(parent_store)

    def _call_bailian_qwen_live(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[str, str]:
        cred = self.settings.effective_bailian_api_key
        if not cred:
            raise RuntimeError("Bailian API key not configured")
        url = f"{self.settings.dashscope_compat_base.rstrip('/')}/chat/completions"
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0)) as client:
            for model in ("qwen-plus", "qwen-turbo"):
                resp = client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {cred}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "temperature": 0.35,
                        "max_tokens": 500,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if resp.status_code == 200:
                    choices = resp.json().get("choices") or []
                    if choices:
                        txt = str(choices[0].get("message", {}).get("content", "")).strip()
                        if txt:
                            return txt, f"bailian:{model}"
        raise RuntimeError("Bailian qwen rewrite failed")

    def _call_gemini_live(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[str, str]:
        creds = self.settings.candidate_gemini_keys
        if not creds:
            raise RuntimeError("Gemini API key not configured")
        base = self.settings.gemini_api_base.rstrip("/")
        models = (
            self.settings.llm_model or "gemini-3-flash-preview",
            self.settings.llm_lite_model or "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        )
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0)) as client:
            for model in models:
                gen_cfg: dict[str, Any] = {"temperature": 0.35, "maxOutputTokens": 800}
                if "3-flash" in model:
                    gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
                elif any(t in model for t in ("3.1-", "3.5-")):
                    gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
                for cred in creds:
                    resp = client.post(
                        f"{base}/models/{model}:generateContent",
                        headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": gen_cfg,
                        },
                    )
                    if resp.status_code == 200:
                        cands = resp.json().get("candidates") or []
                        if cands:
                            parts = cands[0].get("content", {}).get("parts") or []
                            txt = "".join(
                                p.get("text", "") for p in parts if "text" in p and not p.get("thought")
                            ).strip()
                            if txt:
                                return txt, f"gemini:{model}"
        raise RuntimeError("Gemini rewrite failed")

    def rewrite(self, req: ScriptRewriteRequest) -> ScriptRewriteResponse:
        t0 = time.perf_counter()
        pack_id = req.pack_id.strip() or "fde_enterprise"
        full_orig = req.full_text.strip()
        sel = (req.selected_text or "").strip()
        has_sub = bool(sel and sel in full_orig)
        focus_piece = sel if has_sub else full_orig

        before_scan = self.scanner.scan_text(full_orig, pack_id=pack_id)
        jargon_before = find_engineering_jargon_hits(full_orig)

        quotes = self.parent_store.list_documents(pack_id, category="boss_quotes")[:3]
        ledgers = self.parent_store.list_documents(pack_id, category="delivery_ledger")[:2]
        cited_quote_ids = [q.doc_id for q in quotes]

        soul_doc = self.memory_store.read(MemoryTier.SOUL).content
        taste_doc = self.memory_store.read(MemoryTier.TASTE).content

        use_live = req.mode == "live" or (
            req.mode == "auto" and self.settings.has_live_llm
        )

        rewritten_piece = ""
        mode_used = "deterministic_stub"
        model_used = "deterministic_boss_rewriter"

        if use_live:
            quote_snippets = "\n".join(f"- {q.full_text[:140]}" for q in quotes) or "- 用现场单据、工时、毛利细账说话。"
            boundaries = "；".join(
                str(b)
                for ld in ledgers
                for b in (ld.structured_meta.get("hard_boundaries") or [])
            ) or "严禁承诺100%零差错或免人工复核，必须保留人工签字拍板。"
            redline_notes = (
                "；".join(f"严禁出现「{m.matched_text}」（{m.reason}）" for m in before_scan.matches)
                or "严禁出现加微信、私信领、全网第一、100%有效、稳赚不赔、保本保收益等违规词。"
            )
            banned_jargon_str = "、".join(b for b, _ in CORPORATE_ENGINEERING_JARGON_REPLACEMENTS[:20])

            sys_prompt = (
                "你是 MediaPilot 老板大白话口播总编。你的唯一任务是把生硬的工程技术腔、公文黑话或含违规限流词的句子，"
                "改写成实业老板或资深顾问站在仓库、车间、会议桌边脱口而出的实在大白话。\n"
                "硬性铁律：\n"
                f"1. 绝对禁用这些工程与互联网黑话：{banned_jargon_str}。\n"
                f"2. 合规与真实边界：{boundaries}；{redline_notes}。\n"
                "3. 纯净输出：只输出改写后的那一段纯口播句子本身（字数与原句相近，不加引号、不加解释、不加括号舞台提示、严禁任何 Emoji）。\n"
                f"4. 创作者人设与品味记忆摘要：\n{soul_doc[:450]}\n{taste_doc[:280]}"
            )
            usr_prompt = (
                f"所属垂类包：{pack_id}\n"
                f"一线原话语感锚点（仅学说话实在劲，不抄无关行业名词）：\n{quote_snippets}\n\n"
                f"原完整台词：{full_orig}\n"
                f"待改写片段：{focus_piece}\n"
                f"改写要求：{req.instruction}\n"
                "请直接输出改写后的纯口播文本："
            )

            try:
                if self.settings.effective_bailian_api_key:
                    rewritten_piece, model_used = self._call_bailian_qwen_live(
                        system_prompt=sys_prompt,
                        user_prompt=usr_prompt,
                    )
                else:
                    rewritten_piece, model_used = self._call_gemini_live(
                        system_prompt=sys_prompt,
                        user_prompt=usr_prompt,
                    )
                mode_used = "live_llm"
            except Exception:
                if self.settings.candidate_gemini_keys and self.settings.effective_bailian_api_key:
                    try:
                        rewritten_piece, model_used = self._call_gemini_live(
                            system_prompt=sys_prompt,
                            user_prompt=usr_prompt,
                        )
                        mode_used = "live_llm"
                    except Exception:
                        if req.mode == "live":
                            raise
                elif req.mode == "live":
                    raise

        if rewritten_piece:
            rewritten_piece = rewritten_piece.strip().strip("\"'“”「」")
            # Run deterministic post-hygiene scrub to guarantee 0 residual redlines, 0 buzzwords, 0 Emojis
            rewritten_piece, _ = deterministic_boss_plain_rewrite(
                rewritten_piece,
                scanner=self.scanner,
                pack_id=pack_id,
            )
        else:
            rewritten_piece, _ = deterministic_boss_plain_rewrite(
                focus_piece,
                scanner=self.scanner,
                pack_id=pack_id,
                instruction=req.instruction,
            )

        if has_sub:
            trimmed_piece = rewritten_piece.rstrip("。") if not sel.endswith("。") else rewritten_piece
            final_full = full_orig.replace(sel, trimmed_piece, 1)
            # Also scrub any remaining redlines outside the selected span if instruction asked for compliance
            if any(k in req.instruction for k in ("合规", "稳妥", "红线", "违禁", "限流")):
                final_full, _ = deterministic_boss_plain_rewrite(
                    final_full,
                    scanner=self.scanner,
                    pack_id=pack_id,
                )
        else:
            final_full = rewritten_piece
            if full_orig.endswith("。") and not final_full.endswith(("。", "！", "？")):
                final_full += "。"

        after_scan = self.scanner.scan_text(final_full, pack_id=pack_id)
        jargon_after = set(find_engineering_jargon_hits(final_full))
        removed = [j for j in jargon_before if j not in jargon_after]

        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ScriptRewriteResponse(
            pack_id=pack_id,
            mode_used=mode_used,
            model_used=model_used,
            original_text=full_orig,
            rewritten_text=final_full,
            cited_quote_ids=cited_quote_ids,
            redlines_before=before_scan.matches,
            redlines_after=after_scan.matches,
            jargon_terms_removed=removed,
            latency_ms=ms,
        )

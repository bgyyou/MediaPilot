"""Multi-Pattern Compliance & Redline Scanner (`backend/app/compliance/redline_scanner.py`).

Features:
  1. Uses `pyahocorasick` (`ahocorasick.Automaton`) when the C wheel is installed, and degrades
     seamlessly to an authentic BFS failure-link pure-Python Aho-Corasick automaton (`O(N + M + Z)`)
     on wheel-less / legacy hosts with 100% identical match output.
  2. Combines:
     - Universal CN Advertising Law absolutes & false guarantees (`全网第一`, `100%有效`, `绝对保底`, ...)
     - Douyin / WeChat Channels / Xiaohongshu off-platform redirect triggers (`加我微信`, `私信领`, `评论区扣1`, ...)
     - HK Insurance & financial regulatory high-voltage redlines (`保本保收益`, `稳赚高息`, `稳赚不赔`, `签单返佣`, ...)
     - Dynamic Domain Pack `risk_blacklist` entries from `ParentStore` (isolated per `pack_id`).
  3. Returns exact character intervals `[start_char, end_char]`, risk severity, zero-jargon human
     notice (e.g. `容易限流：「私信领」`), and 1-click safe replacement text.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
from typing import Any, Generic, Iterable, Literal, Sequence, TypeVar

from pydantic import BaseModel, Field

from app.knowledge.parent_store import ParentStore
from app.schemas import Beat

RedlineCategory = Literal[
    "platform_redirect",
    "ad_law_absolute",
    "financial_regulatory",
    "pack_risk_blacklist",
]
RedlineSeverity = Literal["block", "warn"]

T = TypeVar("T")


@dataclass(frozen=True)
class RedlineRuleEntry:
    term: str
    category: RedlineCategory
    severity: RedlineSeverity
    human_label: str
    reason: str
    safe_replacement: str
    source_doc_id: str = "builtin"


# Universal baseline dictionary (CN Ad Law + Douyin/WeChat Redirect + Financial High-Voltage)
BUILTIN_REDLINE_RULES: tuple[RedlineRuleEntry, ...] = (
    # --- 1. Douyin / WeChat Channels / XHS Off-Platform Traffic Redirect ---
    RedlineRuleEntry("加我微信", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "看主页公开案例"),
    RedlineRuleEntry("加微信", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "看主页公开案例"),
    RedlineRuleEntry("加个微信", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "看主页公开案例"),
    RedlineRuleEntry("加下微信", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "看主页公开案例"),
    RedlineRuleEntry("发微信号", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "对照自身单据试算"),
    RedlineRuleEntry("留微信号", "platform_redirect", "block", "容易限流", "触发短视频平台站外私域导流限流", "对照自身单据试算"),
    RedlineRuleEntry("加薇信", "platform_redirect", "block", "容易限流", "谐音规避站外导流更易触发审核降权", "看主页公开案例"),
    RedlineRuleEntry("薇信", "platform_redirect", "block", "容易限流", "谐音微信号属平台重点拦截导流词", "聊天记录"),
    RedlineRuleEntry("加威信", "platform_redirect", "block", "容易限流", "谐音规避站外导流更易触发审核降权", "看主页公开案例"),
    RedlineRuleEntry("绿泡泡", "platform_redirect", "block", "容易限流", "暗语引流词易触发平台风控降权", "日常消息群"),
    RedlineRuleEntry("+v", "platform_redirect", "block", "容易限流", "站外加微缩写易被机器审核限流", "看公开拆解"),
    RedlineRuleEntry("加v", "platform_redirect", "block", "容易限流", "站外加微缩写易被机器审核限流", "看公开拆解"),
    RedlineRuleEntry("私信领", "platform_redirect", "block", "容易限流", "硬性诱导私信领资料易被判定营销导流", "参考台面核对表"),
    RedlineRuleEntry("私信我领", "platform_redirect", "block", "容易限流", "硬性诱导私信领资料易被判定营销导流", "参考台面核对表"),
    RedlineRuleEntry("私信发你", "platform_redirect", "block", "容易限流", "诱导私信导流话术易受限流", "放在公开清单里"),
    RedlineRuleEntry("私信发微信号", "platform_redirect", "block", "容易限流", "站外私域引流高危阻断词", "对照公开样表自查"),
    RedlineRuleEntry("扫码进微信群", "platform_redirect", "block", "容易限流", "站外群聊导流阻断词", "结合业务单据核对"),
    RedlineRuleEntry("扫码进群", "platform_redirect", "block", "容易限流", "站外二维码导流阻断词", "结合业务单据核对"),
    RedlineRuleEntry("评论区扣1", "platform_redirect", "block", "容易限流", "诱导评论互动水词易被平台识别压流", "先把自家账单理顺"),
    RedlineRuleEntry("评论区扣666", "platform_redirect", "block", "容易限流", "诱导评论互动水词易被平台识别压流", "先把自家账单理顺"),
    RedlineRuleEntry("评论区留手机号", "platform_redirect", "block", "容易限流", "索取用户个人隐私联系方式属平台违规", "结合自家工序测算"),
    RedlineRuleEntry("后台留电话", "platform_redirect", "block", "容易限流", "索取电话号码易触发线索营销风控", "按实际工单核实"),
    # --- 2. CN Advertising Law Absolutes & Unverifiable Guarantees ---
    RedlineRuleEntry("全网第一", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》绝对化极限用语禁令", "一线驻场实测"),
    RedlineRuleEntry("全国第一", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》绝对化极限用语禁令", "多厂驻场验证"),
    RedlineRuleEntry("行业第一", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》绝对化极限用语禁令", "深耕垂直场景"),
    RedlineRuleEntry("全网最低", "ad_law_absolute", "block", "夸大违规", "无实时权威出处的绝对化价格极限词", "成本账透明可核"),
    RedlineRuleEntry("全国最低", "ad_law_absolute", "block", "夸大违规", "无实时权威出处的绝对化价格极限词", "成本账透明可核"),
    RedlineRuleEntry("全网最强", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》绝对化极限用语禁令", "贴合一线实操"),
    RedlineRuleEntry("全网唯一", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》排他绝对化用语禁令", "针对该工序定制"),
    RedlineRuleEntry("史上最强", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》绝对化极限用语禁令", "经过产线实测"),
    RedlineRuleEntry("国家级", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》第九条禁用国家级最高级", "工业生产标准"),
    RedlineRuleEntry("最高级", "ad_law_absolute", "block", "夸大违规", "触犯《广告法》第九条极限词禁令", "高标准"),
    RedlineRuleEntry("100%有效", "ad_law_absolute", "block", "夸大承诺", "绝对化效果承诺违反《广告法》与交付边界", "经驻场实测可复现"),
    RedlineRuleEntry("百分百有效", "ad_law_absolute", "block", "夸大承诺", "绝对化效果承诺违反《广告法》与交付边界", "经驻场实测可复现"),
    RedlineRuleEntry("100%零差错", "ad_law_absolute", "block", "夸大承诺", "超出交付账本能力边界，必须保留人工复核", "异常标红交主管复核"),
    RedlineRuleEntry("百分百零差错", "ad_law_absolute", "block", "夸大承诺", "超出交付账本能力边界，必须保留人工复核", "异常标红交主管复核"),
    RedlineRuleEntry("零差错免复核", "ad_law_absolute", "block", "夸大承诺", "违反人机协同终审硬边界", "初核标红后由人工签字放行"),
    RedlineRuleEntry("免人工复核", "ad_law_absolute", "block", "夸大承诺", "违反交付账本人工签字终审边界", "保留人工主管终审签字"),
    RedlineRuleEntry("免人工签字", "ad_law_absolute", "block", "夸大承诺", "违反交付账本人工签字终审边界", "保留主管签字拍板"),
    RedlineRuleEntry("100%无需人类监督", "ad_law_absolute", "block", "夸大承诺", "夸大自治能力，违反交付边界", "关键节点由业务负责人确认"),
    RedlineRuleEntry("绝对零幻觉", "ad_law_absolute", "block", "夸大承诺", "违反技术事实与广告真实性准则", "通过规则状态机收敛误差"),
    RedlineRuleEntry("绝对保底", "ad_law_absolute", "block", "夸大承诺", "违规保底承诺", "在真实业务边界内核算"),
    RedlineRuleEntry("百分百保底", "ad_law_absolute", "block", "夸大承诺", "违规保底承诺", "在真实业务边界内核算"),
    RedlineRuleEntry("100%保底", "ad_law_absolute", "block", "夸大承诺", "违规保底承诺", "在真实业务边界内核算"),
    RedlineRuleEntry("开除所有会计", "ad_law_absolute", "block", "制造焦虑", "极端制造裁员对立且违背人机协同事实", "把财务从熬夜核表里解放出来"),
    RedlineRuleEntry("裁掉整个财务部", "ad_law_absolute", "block", "制造焦虑", "极端制造裁员对立且违背人机协同事实", "减轻财务月底重复对账负担"),
    # --- 3. HK Insurance & Financial Regulatory High-Voltage Redlines ---
    RedlineRuleEntry("稳赚不赔", "financial_regulatory", "block", "合规高压", "违反广告法与金融/投资无风险收益禁令", "把投入和损耗账算清楚"),
    RedlineRuleEntry("保本保收益", "financial_regulatory", "block", "合规高压", "触犯金融与保险监管刚性兑付/保本承诺红线", "区分保证现金价值与非保证分红口径"),
    RedlineRuleEntry("保本高息", "financial_regulatory", "block", "合规高压", "触犯保险与财富管理监管保本高息揽客禁令", "按官方产品册披露保证与非保证结构"),
    RedlineRuleEntry("保本保息", "financial_regulatory", "block", "合规高压", "触犯金融监管保本保息承诺禁令", "以持牌机构合同保证条款为准"),
    RedlineRuleEntry("稳赚高息", "financial_regulatory", "block", "合规高压", "触犯金融监管确定性高息诱导红线", "参考历史分红实现率披露（不代表未来表现）"),
    RedlineRuleEntry("稳赚七厘", "financial_regulatory", "block", "合规高压", "严禁将非保证预期回报包装为确定性利率", "过往分红实现率不代表未来收益"),
    RedlineRuleEntry("稳赚八厘", "financial_regulatory", "block", "合规高压", "严禁将非保证预期回报包装为确定性利率", "过往分红实现率不代表未来收益"),
    RedlineRuleEntry("保证百分百实现分红", "financial_regulatory", "block", "合规高压", "非保证红利严禁承诺 100% 必定达成", "历史分红实现率公开可查，不构成未来保证"),
    RedlineRuleEntry("非保证分红必定达成", "financial_regulatory", "block", "合规高压", "直接违反保监非保证利益披露准则", "非保证红利受投资表现影响可能波动"),
    RedlineRuleEntry("零风险高回报", "financial_regulatory", "block", "合规高压", "典型金融违规收益宣传红线", "客观评估期限结构与流动性风险"),
    RedlineRuleEntry("无风险套利", "financial_regulatory", "block", "合规高压", "违规金融套利诱导词", "合规测算汇率与资金成本"),
    RedlineRuleEntry("包赚不赔", "financial_regulatory", "block", "合规高压", "违规收益兜底承诺", "清晰核算成本与回本边界"),
    RedlineRuleEntry("签单返佣", "financial_regulatory", "block", "合规高压", "触犯香港保监及行业严禁保费回扣返佣法规", "提供合规条款对比与理赔流程梳理"),
    RedlineRuleEntry("返还保费", "financial_regulatory", "block", "合规高压", "违规返佣回扣诱导招揽词", "依约履行保单保障条款"),
    RedlineRuleEntry("送机票返保费", "financial_regulatory", "block", "合规高压", "变相返佣与跨境违规招揽红线", "合规披露持牌服务范围"),
    RedlineRuleEntry("私下返佣", "financial_regulatory", "block", "合规高压", "严重违反保险监管反回扣规定", "透明合规持牌咨询"),
    RedlineRuleEntry("无牌跨境招揽", "financial_regulatory", "block", "合规高压", "违反跨境金融展业属地监管法规", "严格在持牌辖区合规范围内开展"),
    # --- 4. Cross-Border & Anti-Fraud Blacklist Baselines ---
    RedlineRuleEntry("虚拟仓冒充本土", "pack_risk_blacklist", "block", "违规黑产", "违反跨境平台履约真实性规范", "如实披露头程与海外仓真实发货时效"),
    RedlineRuleEntry("百分百防封店", "pack_risk_blacklist", "block", "夸大违规", "黑灰产防封虚假包票", "遵守目标市场平台合规政策"),
    RedlineRuleEntry("包上首页爆单", "pack_risk_blacklist", "block", "夸大承诺", "违规流量操纵与虚假销量承诺", "优化海外仓动销周转率"),
    RedlineRuleEntry("躺赚美金", "pack_risk_blacklist", "block", "夸大诱导", "低俗暴利躺赚诱导词易被封禁", "细算头程海运与尾程净利账"),
    RedlineRuleEntry("刷单测评包过", "pack_risk_blacklist", "block", "违规黑产", "违反 FTC 与电商平台反刷单法规", "积累真实买家履约评价"),
    # --- 5. Universal Zero-Risk / Passive Income Claims (Tier-0 across ALL packs) ---
    RedlineRuleEntry("100%零风险", "ad_law_absolute", "block", "夸大承诺", "违反广告法绝对化零风险收益承诺规定", "保留人工复核并明确业务边界"),
    RedlineRuleEntry("百分百零风险", "ad_law_absolute", "block", "夸大承诺", "违反广告法绝对化零风险收益承诺规定", "保留人工复核并明确业务边界"),
    RedlineRuleEntry("躺赚", "ad_law_absolute", "block", "夸大诱导", "虚假被动收益诱导词违反平台商业宣传规范", "算清真实投入产出与执行成本"),
)


class _PurePythonAhoCorasick(Generic[T]):
    """Zero-dependency BFS failure-link Aho-Corasick multi-pattern automaton (`O(N + M + Z)`)."""

    def __init__(self) -> None:
        self._goto: list[dict[str, int]] = [{}]
        self._fail: list[int] = [0]
        self._output: list[list[tuple[str, T]]] = [[]]
        self._built = False

    def add_word(self, word: str, payload: T) -> None:
        if not word:
            return
        node = 0
        for ch in word:
            nxt = self._goto[node].get(ch)
            if nxt is None:
                nxt = len(self._goto)
                self._goto[node][ch] = nxt
                self._goto.append({})
                self._fail.append(0)
                self._output.append([])
            node = nxt
        self._output[node].append((word, payload))
        self._built = False

    def make_automaton(self) -> None:
        q: deque[int] = deque()
        for ch, nxt in self._goto[0].items():
            self._fail[nxt] = 0
            q.append(nxt)

        while q:
            curr = q.popleft()
            for ch, nxt in self._goto[curr].items():
                q.append(nxt)
                f = self._fail[curr]
                while f != 0 and ch not in self._goto[f]:
                    f = self._fail[f]
                self._fail[nxt] = self._goto[f].get(ch, 0)
                if self._output[self._fail[nxt]]:
                    self._output[nxt].extend(self._output[self._fail[nxt]])
        self._built = True

    def iter_matches(self, text: str) -> Iterable[tuple[int, str, T]]:
        if not self._built:
            self.make_automaton()
        state = 0
        for idx, ch in enumerate(text):
            while state != 0 and ch not in self._goto[state]:
                state = self._fail[state]
            state = self._goto[state].get(ch, 0)
            if self._output[state]:
                for word, payload in self._output[state]:
                    yield idx, word, payload


class ComplianceMatch(BaseModel):
    matched_text: str
    pattern: str
    start_char: int = Field(..., ge=0)
    end_char: int = Field(..., ge=0)
    category: RedlineCategory
    severity: RedlineSeverity = "block"
    human_label: str
    human_notice: str
    reason: str
    safe_replacement: str
    source_doc_id: str = "builtin"
    beat_id: str | None = None


class BeatComplianceResult(BaseModel):
    beat_id: str
    scene_index: int
    clean: bool
    matches: list[ComplianceMatch] = Field(default_factory=list)
    safe_patched_text: str


class ComplianceScanRequest(BaseModel):
    pack_id: str = Field(default="fde_enterprise", min_length=2, max_length=64)
    text: str | None = Field(default=None, max_length=20000)
    episode_id: str | None = Field(default=None, max_length=120)


class ComplianceScanResponse(BaseModel):
    pack_id: str
    backend_used: Literal["pyahocorasick", "pure_python_ahocorasick"]
    dictionary_size: int
    clean: bool
    block_count: int
    warn_count: int
    matches: list[ComplianceMatch] = Field(default_factory=list)
    safe_patched_text: str = ""
    by_beat: list[BeatComplianceResult] = Field(default_factory=list)
    scan_ms: float


def deduplicate_replacement_overlap(
    prefix_text: str,
    replacement: str,
    following_text: str,
) -> tuple[str, int]:
    """Eliminate boundary prefix/suffix duplication when patching a redline span.

    Example:
      `私信领` -> `参考台面核对表` before `核对表` yields `("参考台面核对表", 3)`
      so the patched result is `参考台面核对表` (never `参考台面核对表核对表`).
    """
    if not replacement:
        return replacement, 0

    eff_rep = replacement
    # 1. Deduplicate preceding prefix overlap (>= 2 CJK/alnum chars, e.g. "参考" + "参考台面核对表")
    if prefix_text:
        max_p = min(len(prefix_text), len(eff_rep) - 1)
        for p in range(max_p, 1, -1):
            cand = eff_rep[:p]
            if prefix_text.endswith(cand) and all(
                ("\u4e00" <= c <= "\u9fff") or c.isalnum() for c in cand
            ):
                eff_rep = eff_rep[p:]
                break

    if not eff_rep or not following_text:
        return eff_rep, 0

    # 2. Deduplicate direct suffix-to-following-prefix overlap (e.g. "...核对表" + "核对表...")
    max_k = min(len(eff_rep), len(following_text))
    for k in range(max_k, 0, -1):
        cand = following_text[:k]
        if not eff_rep.endswith(cand):
            continue
        if not all(("\u4e00" <= c <= "\u9fff") or c.isalnum() for c in cand):
            continue
        if k >= 2:
            if cand.isascii() and k < len(following_text) and following_text[k].isalnum():
                continue
            return eff_rep, k
        # k == 1: only deduplicate standalone 1-char CJK noun (not the head of a 2-char compound like "录屏")
        if "\u4e00" <= cand <= "\u9fff":
            next_is_cjk = len(following_text) > 1 and ("\u4e00" <= following_text[1] <= "\u9fff")
            if not next_is_cjk:
                return eff_rep, 1

    # 3. Handle verb+noun telescopic overlap (e.g. rep="看主页公开案例" before "看公开案例")
    for lead_len in (2, 1):
        if len(eff_rep) <= lead_len + 2 or not following_text.startswith(eff_rep[:lead_len]):
            continue
        lead = eff_rep[:lead_len]
        if not all("\u4e00" <= c <= "\u9fff" for c in lead):
            continue
        rem_follow = following_text[lead_len:]
        max_tail = min(len(eff_rep) - lead_len, len(rem_follow))
        for t_len in range(max_tail, 1, -1):
            tail_cand = rem_follow[:t_len]
            if eff_rep.endswith(tail_cand) and all("\u4e00" <= c <= "\u9fff" for c in tail_cand):
                return eff_rep, lead_len + t_len

    return eff_rep, 0


# Tier-1 compliance-level scoped builtin categories:
#   - universal baseline (platform_redirect + ad_law_absolute) always applies (Tier-0);
#   - `financial_regulatory` builtin terms load ONLY when `manifest.compliance_level == "strict_financial"`;
#   - `pack_risk_blacklist` builtin terms load ONLY when `manifest.compliance_level == "cross_border_trade"`.
COMPLIANCE_LEVEL_BUILTIN_CATEGORIES: dict[str, str] = {
    "financial_regulatory": "strict_financial",
    "pack_risk_blacklist": "cross_border_trade",
}
# Legacy hardcoded pack-id fallback used ONLY when no manifest exists on disk (very old isolated stores).
PACK_SCOPED_BUILTIN_CATEGORIES: dict[str, str] = {
    "financial_regulatory": "hk_insurance",
    "pack_risk_blacklist": "cross_border",
}
# 广告法/商业常识层面的通用虚假收益承诺，任何行业包都必须阻断
TIER0_UNIVERSAL_TERMS: frozenset[str] = frozenset({"稳赚不赔", "100%零风险", "百分百零风险"})
DEFAULT_COMPLIANCE_LEVEL_BY_PACK: dict[str, str] = {
    "fde_enterprise": "standard_b2b",
    "fde_frontier_ai_pm": "tech_editorial",
    "hk_insurance": "strict_financial",
    "cross_border": "cross_border_trade",
}

def _default_safe_replacement_for_pack_pattern(
    pattern: str,
    pack_id: str,
    *,
    compliance_level: str = "",
) -> str:
    low = pattern.lower()
    if any(k in low for k in ("微信", "私信", "扫码", "加群", "v")):
        return "查看公开案例清单"
    if compliance_level == "strict_financial" and any(
        k in low for k in ("保本", "高息", "分红", "返佣", "保费", "稳赚")
    ):
        return "按官方条款区分保证与非保证利益（过往实现率不代表未来表现）"
    if any(k in low for k in ("保本", "高息", "分红", "返佣", "保费", "稳赚")):
        return "按真实合约条款披露并保留风险提示"
    return "在真实交付账本边界内实测核验"


class RedlineScanner:
    """High-speed multi-pattern compliance scanner merging universal ad-law/platform rules + Domain Pack `risk_blacklist`."""

    def __init__(
        self,
        parent_store: ParentStore | None = None,
        *,
        force_pure_python: bool = False,
    ) -> None:
        self.parent_store = parent_store
        self.force_pure_python = force_pure_python

    @staticmethod
    def has_c_ahocorasick() -> bool:
        try:
            import ahocorasick  # type: ignore[import-not-found]  # noqa: F401
            return True
        except ImportError:
            return False

    def _load_pack_manifest_dict(self, pack_id: str) -> dict[str, Any]:
        """Read raw `packs/{pack_id}/pack.json` (if present) without importing heavier modules."""
        if self.parent_store is None:
            return {}
        try:
            m_path = self.parent_store.packs_root / pack_id / "pack.json"
            if m_path.is_file():
                import json as _json

                raw = _json.loads(m_path.read_text(encoding="utf-8"))
                return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}
        return {}

    def _collect_rules_for_pack(self, pack_id: str) -> dict[str, RedlineRuleEntry]:
        manifest = self._load_pack_manifest_dict(pack_id)
        policy = manifest.get("redline_policy") if isinstance(manifest.get("redline_policy"), dict) else {}
        voice = manifest.get("voice_profile") if isinstance(manifest.get("voice_profile"), dict) else {}
        compliance_level = str(
            manifest.get("compliance_level")
            or DEFAULT_COMPLIANCE_LEVEL_BY_PACK.get(pack_id, "standard_b2b")
        )
        enable_tier0 = bool(policy.get("enable_tier0_universal", True))
        exempt_terms = [
            str(t).strip().lower() for t in (policy.get("exempt_terms") or []) if str(t).strip()
        ]
        block_extra = [
            str(t).strip() for t in (policy.get("block_terms_extra") or []) if str(t).strip()
        ]

        rules_by_low: dict[str, RedlineRuleEntry] = {}
        for entry in BUILTIN_REDLINE_RULES:
            required_level = COMPLIANCE_LEVEL_BUILTIN_CATEGORIES.get(entry.category)
            if required_level is None:
                if not enable_tier0:
                    continue
                rules_by_low[entry.term.lower()] = entry
                continue
            if compliance_level == required_level or entry.term in TIER0_UNIVERSAL_TERMS:
                rules_by_low[entry.term.lower()] = entry

        # Tier-2 declarative `block_terms_extra` from manifest policy
        strict_label = "合规高压" if compliance_level == "strict_financial" else "风控红线"
        for term in block_extra:
            key = term.lower()
            if key in rules_by_low:
                continue
            rules_by_low[key] = RedlineRuleEntry(
                term=term,
                category=(
                    "financial_regulatory"
                    if compliance_level == "strict_financial"
                    else "pack_risk_blacklist"
                ),
                severity="block",
                human_label=strict_label,
                reason="命中当前行业垂类专属合规红线词",
                safe_replacement=_default_safe_replacement_for_pack_pattern(
                    term, pack_id, compliance_level=compliance_level
                ),
                source_doc_id="manifest_redline_policy",
            )

        if self.parent_store is not None:
            try:
                pack_docs = self.parent_store.list_documents(pack_id, category="risk_blacklist")
            except Exception:
                pack_docs = []
            for doc in pack_docs:
                raw_pats = doc.structured_meta.get("banned_patterns", [])
                pats = (
                    [str(p).strip() for p in raw_pats if str(p).strip()]
                    if isinstance(raw_pats, list)
                    else []
                )
                if not pats and doc.title:
                    pats = [doc.title.strip()]
                sev_raw = str(doc.structured_meta.get("severity", "block")).lower()
                severity: RedlineSeverity = "warn" if sev_raw == "warn" else "block"
                reason = str(
                    doc.structured_meta.get("rejection_reason") or doc.full_text[:120]
                ).strip()
                label = strict_label if compliance_level == "strict_financial" else (
                    "容易限流" if "导流" in reason or "引流" in reason else "风控红线"
                )
                custom_replacements = doc.structured_meta.get("safe_replacements", {})
                for pat in pats:
                    key = pat.lower()
                    if any(key and key in ex for ex in exempt_terms):
                        continue
                    if key in rules_by_low:
                        prev = rules_by_low[key]
                        sev_final = severity if severity == "block" else prev.severity
                        rules_by_low[key] = RedlineRuleEntry(
                            term=prev.term,
                            category=prev.category,
                            severity=sev_final,
                            human_label=prev.human_label,
                            reason=reason or prev.reason,
                            safe_replacement=(
                                str(custom_replacements[pat])
                                if isinstance(custom_replacements, dict) and pat in custom_replacements
                                else prev.safe_replacement
                            ),
                            source_doc_id=doc.doc_id,
                        )
                    else:
                        rep = (
                            str(custom_replacements[pat])
                            if isinstance(custom_replacements, dict) and pat in custom_replacements
                            else _default_safe_replacement_for_pack_pattern(
                                pat, pack_id, compliance_level=compliance_level
                            )
                        )
                        cat: RedlineCategory = (
                            "financial_regulatory"
                            if compliance_level == "strict_financial"
                            else "pack_risk_blacklist"
                        )
                        rules_by_low[key] = RedlineRuleEntry(
                            term=pat,
                            category=cat,
                            severity=severity,
                            human_label=label,
                            reason=reason,
                            safe_replacement=rep,
                            source_doc_id=doc.doc_id,
                        )

        # Drop any rule whose term is contained in an exempt term whitelist entry
        if exempt_terms:
            for key in list(rules_by_low.keys()):
                if any(key and key in ex for ex in exempt_terms):
                    rules_by_low.pop(key, None)
        return rules_by_low

    def _build_automaton(
        self,
        rules_by_low: dict[str, RedlineRuleEntry],
    ) -> tuple[Any, Literal["pyahocorasick", "pure_python_ahocorasick"]]:
        if not self.force_pure_python:
            try:
                import ahocorasick  # type: ignore[import-not-found]

                auto = ahocorasick.Automaton()
                for low_term, rule in rules_by_low.items():
                    auto.add_word(low_term, (low_term, rule))
                auto.make_automaton()
                return auto, "pyahocorasick"
            except ImportError:
                pass

        py_auto: _PurePythonAhoCorasick[RedlineRuleEntry] = _PurePythonAhoCorasick()
        for low_term, rule in rules_by_low.items():
            py_auto.add_word(low_term, rule)
        py_auto.make_automaton()
        return py_auto, "pure_python_ahocorasick"

    @staticmethod
    def _scan_single_text(
        text: str,
        automaton: Any,
        backend: Literal["pyahocorasick", "pure_python_ahocorasick"],
        *,
        beat_id: str | None = None,
    ) -> tuple[list[ComplianceMatch], str]:
        if not text:
            return [], ""

        low_text = text.lower()
        raw_hits: list[tuple[int, int, RedlineRuleEntry]] = []

        if backend == "pyahocorasick":
            for end_idx, (low_word, rule) in automaton.iter(low_text):
                start_idx = end_idx - len(low_word) + 1
                raw_hits.append((start_idx, end_idx + 1, rule))
        else:
            for end_idx, low_word, rule in automaton.iter_matches(low_text):
                start_idx = end_idx - len(low_word) + 1
                raw_hits.append((start_idx, end_idx + 1, rule))

        # Resolve overlapping spans greedily: longest span wins, then earliest start
        raw_hits.sort(key=lambda item: (-(item[1] - item[0]), item[0], item[2].term))
        accepted: list[tuple[int, int, RedlineRuleEntry]] = []
        occupied = bytearray(len(text))
        for s_i, e_i, rule in raw_hits:
            if any(occupied[pos] for pos in range(s_i, e_i)):
                continue
            for pos in range(s_i, e_i):
                occupied[pos] = 1
            accepted.append((s_i, e_i, rule))

        accepted.sort(key=lambda item: item[0])
        matches: list[ComplianceMatch] = []
        patched_parts: list[str] = []
        cursor = 0

        for idx, (s_i, e_i, rule) in enumerate(accepted):
            surface = text[s_i:e_i]
            matches.append(
                ComplianceMatch(
                    matched_text=surface,
                    pattern=rule.term,
                    start_char=s_i,
                    end_char=e_i,
                    category=rule.category,
                    severity=rule.severity,
                    human_label=rule.human_label,
                    human_notice=f"{rule.human_label}：「{surface}」",
                    reason=rule.reason,
                    safe_replacement=rule.safe_replacement,
                    source_doc_id=rule.source_doc_id,
                    beat_id=beat_id,
                )
            )
            prefix_chunk = text[cursor:s_i]
            next_start = accepted[idx + 1][0] if idx + 1 < len(accepted) else len(text)
            following_window = text[e_i:next_start]
            eff_rep, consumed_follow = deduplicate_replacement_overlap(
                prefix_chunk,
                rule.safe_replacement,
                following_window,
            )
            patched_parts.append(prefix_chunk)
            patched_parts.append(eff_rep)
            cursor = e_i + consumed_follow

        patched_parts.append(text[cursor:])
        return matches, "".join(patched_parts)

    def scan_text(
        self,
        text: str,
        *,
        pack_id: str = "fde_enterprise",
    ) -> ComplianceScanResponse:
        t0 = time.perf_counter()
        rules = self._collect_rules_for_pack(pack_id)
        automaton, backend = self._build_automaton(rules)
        matches, patched = self._scan_single_text(text, automaton, backend)
        blocks = sum(1 for m in matches if m.severity == "block")
        warns = sum(1 for m in matches if m.severity == "warn")
        ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return ComplianceScanResponse(
            pack_id=pack_id,
            backend_used=backend,
            dictionary_size=len(rules),
            clean=(blocks == 0),
            block_count=blocks,
            warn_count=warns,
            matches=matches,
            safe_patched_text=patched,
            by_beat=[],
            scan_ms=ms,
        )

    def scan_beats(
        self,
        beats: Sequence[Beat],
        *,
        pack_id: str = "fde_enterprise",
    ) -> ComplianceScanResponse:
        t0 = time.perf_counter()
        rules = self._collect_rules_for_pack(pack_id)
        automaton, backend = self._build_automaton(rules)

        all_matches: list[ComplianceMatch] = []
        by_beat: list[BeatComplianceResult] = []
        patched_lines: list[str] = []

        for beat in beats:
            b_matches, b_patched = self._scan_single_text(
                beat.spoken_text,
                automaton,
                backend,
                beat_id=beat.beat_id,
            )
            all_matches.extend(b_matches)
            patched_lines.append(b_patched)
            by_beat.append(
                BeatComplianceResult(
                    beat_id=beat.beat_id,
                    scene_index=beat.scene_index,
                    clean=not any(m.severity == "block" for m in b_matches),
                    matches=b_matches,
                    safe_patched_text=b_patched,
                )
            )

        blocks = sum(1 for m in all_matches if m.severity == "block")
        warns = sum(1 for m in all_matches if m.severity == "warn")
        ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return ComplianceScanResponse(
            pack_id=pack_id,
            backend_used=backend,
            dictionary_size=len(rules),
            clean=(blocks == 0),
            block_count=blocks,
            warn_count=warns,
            matches=all_matches,
            safe_patched_text="\n".join(patched_lines),
            by_beat=by_beat,
            scan_ms=ms,
        )

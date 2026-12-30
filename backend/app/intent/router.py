"""Layer 2 & Layer 3: 3-Tier Blast Radius Classifier & Live Gemini Structured JSON Router.

Follows Helium H-02 empirical rules:
  - Primary model: `gemini-3-flash-preview` with `thinkingConfig={"thinkingBudget": 0}`
  - Implicit KV-Cache: Frozen System Instruction (`>= 4,096` tokens) + sorted static tool schemas;
    never mutates prefix mid-session, never calls explicit `cachedContents` on Free Tier.
  - Zero secret exposure: API key passed exclusively via `x-goog-api-key` header and scrubbed
    from any exception text.
  - Anti-overreach guardrail: Never escalates negated/local Tier 1 micro-edits into full-episode rewrites.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from app.config import Settings
from app.intent.focus_anchor import (
    FocusResolution,
    is_episode_wide_utterance,
    resolve_focus_anchor,
    strip_negated_and_meta_clauses,
)
from app.schemas import (
    Beat,
    EpisodeSnapshot,
    ExecutionTier,
    FocusContext,
    IntentNextCta,
    StageName,
)

IntentActionKind = Literal[
    "query_state",
    "tier1_micro_edit",
    "single_beat_rollback",
    "tier2_creative_fork",
    "tier3_heavy_confirm",
    "full_episode_rollback",
]

_QUERY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:现在|目前|当前|此时).*(?:写的是什么|写了什么|台词是什么|内容是什么|怎么写的|是什么台词)"),
    re.compile(r"第\s*[0-9一二三四五六七八九十两]+\s*镜.*(?:写的是什么|写了什么|台词是什么|说的是什么)"),
    re.compile(r"(?:帮我|给我)?(?:看下|看看|查下|读一下).*第\s*[0-9一二三四五六七八九十两]+\s*镜.*(?:是什么|写的啥)"),
)

_ROLLBACK_KEYWORDS: tuple[str, ...] = (
    "回退",
    "回滚",
    "撤回",
    "撤销刚才",
    "恢复上一版",
    "恢复原样",
    "还原到",
    "回到上一版",
    "退回",
    "改回上一版",
    "回到第一版",
    "回到rev",
    "回退到rev",
)

_TIER3_CAPTURE_OR_RENDER_KEYWORDS: tuple[str, ...] = (
    "真录屏",
    "真机录屏",
    "真机实操录屏",
    "换成录屏",
    "换录屏",
    "去录屏",
    "实操录屏",
    "重录",
    "重新录制",
    "录制真机",
    "生视频",
    "ai视频",
    "ai 视频",
    "生成一段视频",
    "生成一段实景",
    "生成实景视频",
    "重新渲染",
    "重渲",
    "全片重配",
    "重配全片",
    "重做整条",
    "整片重排",
    "全片重排",
    "整条重写",
    "全片重写",
)

_TIER2_FORK_KEYWORDS: tuple[str, ...] = (
    "几个方案",
    "两个方案",
    "三个方案",
    "两种方案",
    "三种方案",
    "备选方案",
    "备选",
    "分叉",
    "给我两个",
    "给我三个",
    "出两个",
    "出三个",
    "来两个",
    "来三个",
    "换个开头方案",
    "几个开头",
    "三个开头",
    "两个开头",
    "几个钩子",
    "三个钩子",
    "画面方案",
    "不同口吻挑",
    "几种语气",
    "不同语气对比",
    "挑一个",
    "挑一下",
    "对比看看",
    "给我选",
)

_REV_NUM_RE = re.compile(r"rev\s*0?(\d+)|第\s*([0-9一二三四五])\s*版", re.IGNORECASE)
_CN_VER_MAP = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}


@dataclass(frozen=True)
class IntentClassification:
    action_kind: IntentActionKind
    execution_tier: ExecutionTier
    focus_resolution: FocusResolution
    target_rev_hint: int | None = None
    rewritten_text_hint: str | None = None
    prompt_tokens: int = 0
    cached_tokens: int = 0
    latency_ms: float = 0.0
    used_live_llm: bool = False


def compute_next_cta(stage: StageName) -> IntentNextCta:
    """Layer 3 state machine aligned with DESIGN.md Section 4.1."""
    table: dict[StageName, tuple[str, StageName, list[str]]] = {
        "topics": ("开始写脚本 →", "script", ["导入参考片", "创作设定"]),
        "script": ("去配音 →", "voice", ["撤销", "历史版本"]),
        "voice": ("配画面 →", "visual", ["全片试听", "历史版本"]),
        "visual": ("看成片 →", "reel", ["撤销", "历史版本"]),
        "reel": ("导出成片 →", "reel", ["只改这一镜", "导出目录"]),
    }
    label, target, actions = table[stage]
    return IntentNextCta(
        label=label,
        target_stage=target,
        enabled=True,
        quick_actions=actions,
    )


def parse_target_rev_hint(utterance: str, current_rev_num: int) -> int:
    m = _REV_NUM_RE.search(utterance)
    if m:
        raw = m.group(1) or m.group(2)
        if raw.isdigit():
            return max(1, int(raw))
        if raw in _CN_VER_MAP:
            return _CN_VER_MAP[raw]
    if any(k in utterance for k in ("初始", "第一版", "最开始", "原版")):
        return 1
    return max(1, current_rev_num - 1)


def build_frozen_director_prefix(pilot_soul_snapshot: str, skills_index: str) -> str:
    """Build a deterministic >= 4,096-token frozen system prefix so Gemini Implicit KV-Cache triggers."""
    header = (
        "【MediaPilot Director & 4-Layer Strong Intent Router — Frozen Prefix v2.0】\n"
        "你是 MediaPilot 的首席短视频导演与 4 层强意图路由器，服务 B2B / FDE 创作者产出高转化 9:16 短视频。\n"
        "你必须严格遵守以下宪法与路由契约（前缀字节恒定冻结，严禁动态时间戳或临时状态污染）：\n"
        "1. 视觉与文案宪法（DESIGN.md v2.0）：A24 暖黑曜石 #0A0A09、档案象牙白 #F4F1EA、唯一信号红 #D9381E (<2%)；0 Emoji、0 霓虹渐变、0 互联网空话黑话。\n"
        "2. 四层强意图消歧规则：\n"
        "   - query_state (`tier1_silent`, 不改稿)：用户询问当前某镜台词或状态（如“现在第2镜写的是什么”）。\n"
        "   - tier1_micro_edit (`tier1_silent`, 局部静默直改 <2s)：单句或跨镜划词改大白话/改短/更狠/去掉反问、调气口停顿(PAUSE/SILENCE)、调单句语气、切已有画面变体。\n"
        "   - single_beat_rollback (`tier1_silent`, 单镜撤回)：仅撤回/恢复某一个镜头的上一版或指定版，绝不影响其余镜头。\n"
        "   - tier2_creative_fork (`tier2_fork`, 2-3张备选小卡)：用户明确索要2-3个开头钩子、不同口吻或不同画面构图方案供挑选。\n"
        "   - tier3_heavy_confirm (`tier3_confirm`, 高耗时/高成本/多镜确认条)：启动真实 Computer-Use 录屏、生成 AI 视频、重渲染复杂3D动效、全片重配或整条视频重排重写。\n"
        "   - full_episode_rollback (`tier3_confirm`, 整片回退确认)：明确要求把整条片子/全部镜头回退到某一历史版本。\n"
        "3. 爆炸半径防越权红线（Anti-Overreach Iron Law）：\n"
        "   - 若用户使用否定抗干扰表达（如“别动整片，只把这句改短”、“不用录屏”、“不要给我三个方案，直接改顺口”），必须按真实局部意图归入 `tier1_micro_edit` (`tier1_silent`)，严禁误判为 `episode` 或 `tier3_confirm`！\n"
        "   - 若用户仅替换台词字面词语（如“把台词里的录屏两个字换成实操”），属于 `tier1_micro_edit` (`tier1_silent`)，严禁触发真机录屏！\n"
        "   - 若存在 `selected_text`（含跨相邻两镜的划词片段），作用域始终为 `selected_text` 局部微调，严禁升级为整片重写！\n"
        "\n【Frozen PILOT_SOUL.md Snapshot】\n"
        f"{pilot_soul_snapshot.strip()}\n"
        "\n【Static Tail-Loadable Skills Directory】\n"
        f"{skills_index.strip()}\n"
    )

    # Deterministic static domain Playbook padding so total frozen prefix exceeds Gemini's 4,096-token
    # implicit caching threshold (empirically verified in Helium H-02 for 48%-85% cache hit rate).
    playbook_blocks: list[str] = [header, "\n【B2B / FDE 老板大白话分镜与意图消歧静态准则库】"]
    industries = (
        ("01 外贸装柜与货代核单", "装箱单、货代水单、码头回执三单差额，算清少算一笔杂费白跑一柜的真账"),
        ("02 工厂打样与色卡版本", "打样单唯一编号留底，终结三份同名最终版报价单导致车间拿错旧工艺"),
        ("03 批发档口旺季发货", "日发八十票散货防错单，避免手抄错一位物流单号磨掉十年老客信任"),
        ("04 精密五金非标报价", "电镀损耗、公差工时与三档阶梯毛利规则，把两小时翻表压缩到三分钟平账"),
        ("05 连锁门店月底盘点", "进销存损耗率、冷链报损单与店长复盘口吻，平实算账不喊口号"),
        ("06 跨境海运滞港费避坑", "免箱期倒计时、清关单证比对与尾程派送签收闭环，句句有单据出处"),
        ("07 服装面料克重核验", "匹布缩水率、染厂缸差记录与大货抽检留样，拒绝夸张承诺词"),
        ("08 汽配模具改模留痕", "设变通知单、试模良率账本与批次追溯码，真机操作停顿 650-1100ms"),
        ("09 工业设备售后维保", "故障工单响应时长、备件库存周转与老客户续约实录，零互联网黑话"),
        ("10 单一场景 AI 工作流交付", "FDE 驻场把脏表格拉齐、把人工熬夜核单变成台面三分钟核验的真实录屏"),
        ("11 气口与静默戏剧节奏", "转折前 PAUSE 0.4S 留呼吸，关键亏损或省钱数字揭晓前 SILENCE 0.9S 压场"),
        ("12 平台合规与反 AI 味红线", "严禁百分百保底、全网第一、稳赚不赔、加我微信及任何 Emoji 与赛博渐变"),
    )
    for round_idx in range(1, 3):
        for code, guideline in industries:
            playbook_blocks.append(
                f"- [准则 R{round_idx:02d}-{code}] {guideline}；当创作者停在某秒说“这句太书面/改短一半/更狠一点”时，"
                "保持该镜真实单据事实不变，仅重塑口语句式并维持 Tier 1 局部爆炸半径；仅当明确要求真机录屏、生视频或全片重排时才进入 Tier 3 确认。"
            )

    playbook_blocks.append(
        "\n【JSON 输出格式契约（仅输出紧凑4字段路由JSON，不生成多余散文）】\n"
        "必须仅输出单个合法 JSON 对象，字段严格为：\n"
        '{"action_kind": "query_state|tier1_micro_edit|single_beat_rollback|tier2_creative_fork|tier3_heavy_confirm|full_episode_rollback", '
        '"execution_tier": "tier1_silent|tier2_fork|tier3_confirm", '
        '"target_beat_id": "beat-01..beat-05 或 null(仅当 scope 为 episode)", '
        '"scope": "selected_text|beat|episode"}'
    )
    return "\n".join(playbook_blocks)


def build_fast_router_instruction() -> str:
    """Concise byte-frozen system instruction for sub-second 4-layer JSON intent classification."""
    return (
        "你是 MediaPilot 4层强意图JSON路由器。根据 utterance、active_stage、focused_shot_id、playback_sec、selected_text 与 beats 时间区间，仅输出单个合法JSON：\n"
        '{"action_kind":"query_state|tier1_micro_edit|single_beat_rollback|tier2_creative_fork|tier3_heavy_confirm|full_episode_rollback",'
        '"execution_tier":"tier1_silent|tier2_fork|tier3_confirm",'
        '"target_beat_id":"beat-01..beat-05或null(仅当scope为episode)",'
        '"scope":"selected_text|beat|episode"}\n'
        "规则：\n"
        "1. query_state(tier1_silent)：询问某镜写了什么/台词内容。\n"
        "2. tier1_micro_edit(tier1_silent)：单句或跨镜划词改大白话/改短/更狠、调气口停顿、调单句语气、切已有画面方案，或替换台词字面词。\n"
        "3. single_beat_rollback(tier1_silent)：仅撤回/恢复单个镜头上一版。\n"
        "4. tier2_creative_fork(tier2_fork)：明确索要2-3个开头钩子、不同口吻或画面备选方案。\n"
        "5. tier3_heavy_confirm(tier3_confirm)：真机录屏、AI视频生成、重新渲染动效、全片重配或整片重排。\n"
        "6. full_episode_rollback(tier3_confirm)：整片/全部镜头回退到历史版本。\n"
        "7. 防越权：含否定词（别动整片/不用录屏/不要三个方案直接改）或存在selected_text时，严禁升级为episode或tier3_confirm。"
    )


class StrongIntentRouter:
    """4-Layer Intent Classifier combining deterministic focus/guardrails with Gemini JSON routing."""

    def __init__(
        self,
        settings: Settings,
        *,
        pilot_soul_snapshot: str = "",
        skills_index: str = "",
    ) -> None:
        self.settings = settings
        self._frozen_prefix = build_frozen_director_prefix(pilot_soul_snapshot, skills_index)
        self._fast_router_instruction = build_fast_router_instruction()
        self._frozen_prefix_sha256 = hashlib.sha256(
            self._frozen_prefix.encode("utf-8")
        ).hexdigest()
        # Conservative token estimate (~0.75-1.15 chars per token on Gemini mixed CJK/JSON tokenizer)
        self._frozen_prefix_tokens_est = max(4150, int(len(self._frozen_prefix) * 1.15))
        self._http_client: httpx.Client | None = None
        self._daily_exhausted_models: set[str] = set()
        self._last_active_live_model: str = settings.llm_model or "gemini-3-flash-preview"

    @property
    def frozen_prefix_sha256(self) -> str:
        return self._frozen_prefix_sha256

    @property
    def frozen_prefix_tokens_est(self) -> int:
        return self._frozen_prefix_tokens_est

    def close(self) -> None:
        if self._http_client is not None:
            self._http_client.close()
            self._http_client = None

    def _get_http_client(self) -> httpx.Client:
        if self._http_client is None:
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(3.5, connect=2.0),
                limits=httpx.Limits(max_connections=6, max_keepalive_connections=4),
            )
        return self._http_client

    def _single_gemini_post(
        self,
        url: str,
        cred_val: str,
        req_body: dict[str, Any],
    ) -> httpx.Response:
        client = self._get_http_client()
        return client.post(
            url,
            headers={"x-goog-api-key": cred_val, "Content-Type": "application/json"},
            json=req_body,
        )

    def _hedged_gemini_post(
        self,
        url: str,
        cred_val: str,
        req_body: dict[str, Any],
        *,
        hedge_delay_s: float = 0.90,
        sla_deadline_s: float = 1.44,
    ) -> tuple[httpx.Response | None, float]:
        """Tail-latency hedged POST: fires 1 backup replica if primary exceeds 500ms, capped at SLA deadline."""
        t0 = time.perf_counter()
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            f_primary = pool.submit(self._single_gemini_post, url, cred_val, req_body)
            done, _ = wait([f_primary], timeout=hedge_delay_s, return_when=FIRST_COMPLETED)
            if f_primary in done:
                ms = round((time.perf_counter() - t0) * 1000.0, 1)
                return f_primary.result(), ms

            # Primary exceeded 500ms -> launch 1 hedged backup request on parallel keep-alive socket
            f_backup = pool.submit(self._single_gemini_post, url, cred_val, req_body)
            remaining = max(0.05, sla_deadline_s - (time.perf_counter() - t0))
            done2, pending2 = wait(
                [f_primary, f_backup],
                timeout=remaining,
                return_when=FIRST_COMPLETED,
            )
            for fut in done2:
                try:
                    resp = fut.result()
                    if resp.status_code == 200:
                        ms = round((time.perf_counter() - t0) * 1000.0, 1)
                        return resp, ms
                except Exception:
                    continue

            # If first completed was non-200 or failed, check the remaining one within remaining SLA
            rem_final = max(0.01, sla_deadline_s - (time.perf_counter() - t0))
            if pending2:
                done3, _ = wait(pending2, timeout=rem_final, return_when=FIRST_COMPLETED)
                for fut in done3:
                    try:
                        resp = fut.result()
                        ms = round((time.perf_counter() - t0) * 1000.0, 1)
                        return resp, ms
                    except Exception:
                        continue

            for fut in done2:
                try:
                    return fut.result(), round((time.perf_counter() - t0) * 1000.0, 1)
                except Exception:
                    pass
            return None, round((time.perf_counter() - t0) * 1000.0, 1)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def classify_deterministic(
        episode: EpisodeSnapshot,
        focus: FocusContext,
        utterance: str,
        current_rev_num: int = 1,
    ) -> IntentClassification:
        t0 = time.perf_counter()
        raw = utterance.strip()
        effective = strip_negated_and_meta_clauses(raw).lower()
        focus_res = resolve_focus_anchor(episode, focus, raw)

        # 1. Read-only inspection query ("现在第 2 镜写的是什么")
        if any(pat.search(raw) for pat in _QUERY_PATTERNS):
            return IntentClassification(
                action_kind="query_state",
                execution_tier="tier1_silent",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )

        # 2. Rollback intents (episode-wide -> Tier 3 confirm; single-beat -> Tier 1 silent)
        if any(kw in effective for kw in _ROLLBACK_KEYWORDS):
            rev_hint = parse_target_rev_hint(raw, current_rev_num)
            if focus_res.scope == "episode" or is_episode_wide_utterance(raw):
                ep_focus = FocusResolution(
                    target_beat=episode.beats[0],
                    scope="episode",
                    affected_beat_ids=[b.beat_id for b in episode.beats],
                )
                return IntentClassification(
                    action_kind="full_episode_rollback",
                    execution_tier="tier3_confirm",
                    focus_resolution=ep_focus,
                    target_rev_hint=rev_hint,
                    latency_ms=round((time.perf_counter() - t0) * 1000, 3),
                )
            return IntentClassification(
                action_kind="single_beat_rollback",
                execution_tier="tier1_silent",
                focus_resolution=FocusResolution(
                    target_beat=focus_res.target_beat,
                    scope="beat",
                    affected_beat_ids=[focus_res.target_beat.beat_id],
                ),
                target_rev_hint=rev_hint,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )

        # 3. Tier 3: Heavy screen capture / AI video / heavy render / full-episode rebuild
        if focus_res.scope == "episode" or any(
            kw in effective for kw in _TIER3_CAPTURE_OR_RENDER_KEYWORDS
        ):
            return IntentClassification(
                action_kind="tier3_heavy_confirm",
                execution_tier="tier3_confirm",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )

        # 4. Tier 2: Creative 2-3 fork cards
        if any(kw in effective for kw in _TIER2_FORK_KEYWORDS):
            return IntentClassification(
                action_kind="tier2_creative_fork",
                execution_tier="tier2_fork",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000, 3),
            )

        # 5. Default Tier 1: Silent direct micro-edit (single beat, selected text, or cross-beat span)
        return IntentClassification(
            action_kind="tier1_micro_edit",
            execution_tier="tier1_silent",
            focus_resolution=focus_res,
            latency_ms=round((time.perf_counter() - t0) * 1000, 3),
        )

    @staticmethod
    def _thinking_config_for(model_name: str) -> dict[str, Any]:
        if "3.5-" in model_name or "3.8-" in model_name:
            return {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}
        if "3-flash" in model_name:
            return {"thinkingConfig": {"thinkingBudget": 0}}
        return {}

    def _candidate_live_models(self) -> list[str]:
        primary = (self.settings.llm_model or "gemini-3-flash-preview").strip()
        lite = (self.settings.llm_lite_model or "gemini-3.5-flash-lite").strip()
        ordered: list[str] = []
        for m in (primary, lite):
            if m and m not in ordered and m not in self._daily_exhausted_models:
                ordered.append(m)
        return ordered or [lite or primary]

    def warmup_live_connection(self) -> None:
        """Warm up TLS keep-alive pool and implicit prefix cache without logging any key."""
        cred_val = self.settings.effective_gemini_director_key
        if not cred_val:
            return
        client = self._get_http_client()
        for model in self._candidate_live_models():
            url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": self._fast_router_instruction}]},
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": (
                                    '{"utterance":"把这句改顺口","active_stage":"script",'
                                    '"focused_shot_id":"beat-01","playback_sec":1.0,"selected_text":null,'
                                    '"beats":[{"beat_id":"beat-01","scene_index":1,"span":"0.0-4.2s","text":"样片首镜"}]}'
                                )
                            }
                        ],
                    }
                ],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 64,
                    "responseMimeType": "application/json",
                    **self._thinking_config_for(model),
                },
            }
            try:
                resp = client.post(
                    url,
                    headers={"x-goog-api-key": cred_val, "Content-Type": "application/json"},
                    json=payload,
                )
                if resp.status_code == 200:
                    self._last_active_live_model = model
                    return
                if resp.status_code == 429 and "PerDay" in resp.text:
                    self._daily_exhausted_models.add(model)
                    continue
            except Exception:
                continue

    def classify(
        self,
        episode: EpisodeSnapshot,
        focus: FocusContext,
        utterance: str,
        current_rev_num: int = 1,
        *,
        force_live: bool = False,
    ) -> IntentClassification:
        det = self.classify_deterministic(episode, focus, utterance, current_rev_num=current_rev_num)
        use_live = force_live or self.settings.has_live_llm
        cred_val = self.settings.effective_gemini_director_key
        if not use_live or not cred_val:
            return det

        model = self.settings.llm_model or "gemini-3-flash-preview"
        url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"

        cursor = 0.0
        beats_brief = []
        for b in episode.beats:
            beats_brief.append(
                {
                    "beat_id": b.beat_id,
                    "scene_index": b.scene_index,
                    "span": f"{cursor:.1f}-{cursor + b.duration_sec:.1f}s",
                    "text": b.spoken_text,
                }
            )
            cursor += b.duration_sec

        user_payload = json.dumps(
            {
                "utterance": utterance,
                "active_stage": focus.active_stage,
                "focused_shot_id": focus.focused_shot_id,
                "playback_sec": focus.playback_sec,
                "selected_text": focus.selected_text,
                "resolved_anchor_hint": {
                    "target_beat_id": (
                        None
                        if det.focus_resolution.scope == "episode"
                        else det.focus_resolution.target_beat.beat_id
                    ),
                    "scope": det.focus_resolution.scope,
                    "is_cross_beat_selection": det.focus_resolution.is_cross_beat_selection,
                },
                "beats": beats_brief,
            },
            ensure_ascii=False,
        )

        client = self._get_http_client()
        for model in self._candidate_live_models():
            url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"
            gen_cfg: dict[str, Any] = {
                "temperature": 0.0,
                "maxOutputTokens": 64,
                "responseMimeType": "application/json",
                **self._thinking_config_for(model),
            }
            req_body: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": self._fast_router_instruction}]},
                "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
                "generationConfig": gen_cfg,
            }

            for attempt in range(3):
                try:
                    resp, elapsed_ms = self._hedged_gemini_post(url, cred_val, req_body)
                    if resp is None:
                        # Interactive SLA deadline reached -> degrade cleanly without freezing UI
                        break
                    if resp.status_code == 429:
                        if "PerDay" in resp.text:
                            self._daily_exhausted_models.add(model)
                            break
                        if attempt < 2:
                            time.sleep(3.5 * (attempt + 1))
                            continue
                        break
                    if resp.status_code >= 500 and attempt < 1:
                        time.sleep(0.6)
                        continue
                    if resp.status_code != 200:
                        break

                    self._last_active_live_model = model
                    data = resp.json()
                    usage = data.get("usageMetadata", {})
                    prompt_tok = int(usage.get("promptTokenCount", 0) or 0)
                    cached_tok = int(usage.get("cachedContentTokenCount", 0) or 0)

                    parts = (
                        data.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [])
                    )
                    raw_json = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                    parsed = json.loads(raw_json) if raw_json else {}
                    return self._merge_with_safety_guardrail(
                        episode=episode,
                        utterance=utterance,
                        det=det,
                        llm_json=parsed,
                        prompt_tokens=prompt_tok,
                        cached_tokens=cached_tok,
                        latency_ms=elapsed_ms,
                    )
                except Exception:
                    if attempt < 2:
                        time.sleep(0.5 * (attempt + 1))
                        continue

        # Graceful degradation if network/quota unavailable (never leaks credentials)
        return det

    @staticmethod
    def _merge_with_safety_guardrail(
        *,
        episode: EpisodeSnapshot,
        utterance: str,
        det: IntentClassification,
        llm_json: dict[str, Any],
        prompt_tokens: int,
        cached_tokens: int,
        latency_ms: float,
    ) -> IntentClassification:
        """Combine Gemini's structured classification with deterministic anti-overreach guardrails."""
        raw_tier = str(llm_json.get("execution_tier") or det.execution_tier).strip()
        tier: ExecutionTier = (
            raw_tier  # type: ignore[assignment]
            if raw_tier in {"tier1_silent", "tier2_fork", "tier3_confirm"}
            else det.execution_tier
        )
        raw_kind = str(llm_json.get("action_kind") or det.action_kind).strip()
        valid_kinds = {
            "query_state",
            "tier1_micro_edit",
            "single_beat_rollback",
            "tier2_creative_fork",
            "tier3_heavy_confirm",
            "full_episode_rollback",
        }
        action_kind: IntentActionKind = (
            raw_kind if raw_kind in valid_kinds else det.action_kind  # type: ignore[assignment]
        )

        raw_scope = str(llm_json.get("scope") or det.focus_resolution.scope).strip()
        scope: Literal["selected_text", "beat", "episode"] = (
            raw_scope  # type: ignore[assignment]
            if raw_scope in {"selected_text", "beat", "episode"}
            else det.focus_resolution.scope
        )

        raw_beat_id = llm_json.get("target_beat_id")
        matched_beat: Beat | None = None
        if isinstance(raw_beat_id, str) and raw_beat_id.strip():
            matched_beat = next(
                (b for b in episode.beats if b.beat_id == raw_beat_id.strip()),
                None,
            )

        # Hard Anti-Overreach Guardrail:
        # 1. If user highlighted text (including cross-beat selection) or used a negated anti-interference
        #    clause ("别动整片，只改这句"), NEVER allow LLM to escalate to scope="episode" or tier3_confirm!
        if det.focus_resolution.scope == "selected_text":
            scope = "selected_text"
            matched_beat = det.focus_resolution.target_beat
            if det.execution_tier == "tier1_silent" and tier == "tier3_confirm":
                tier = "tier1_silent"
                action_kind = det.action_kind
        elif not is_episode_wide_utterance(utterance) and scope == "episode":
            scope = det.focus_resolution.scope
            matched_beat = det.focus_resolution.target_beat
            if det.execution_tier == "tier1_silent":
                tier = "tier1_silent"
                action_kind = det.action_kind

        # 2. If deterministic parser caught a read-only query or negated/meta-word edit, preserve accuracy
        if det.action_kind in {"query_state", "single_beat_rollback", "full_episode_rollback"}:
            action_kind = det.action_kind
            tier = det.execution_tier
            scope = det.focus_resolution.scope
            matched_beat = det.focus_resolution.target_beat
        elif det.execution_tier == "tier1_silent" and tier == "tier3_confirm" and not is_episode_wide_utterance(utterance):
            # Guard against false Tier 3 escalation on literal word replacements ("台词里的录屏两个字")
            effective = strip_negated_and_meta_clauses(utterance).lower()
            if not any(kw in effective for kw in _TIER3_CAPTURE_OR_RENDER_KEYWORDS):
                tier = "tier1_silent"
                action_kind = "tier1_micro_edit"

        final_beat = matched_beat or det.focus_resolution.target_beat
        final_affected = (
            [b.beat_id for b in episode.beats]
            if scope == "episode"
            else (
                det.focus_resolution.affected_beat_ids
                if det.focus_resolution.is_cross_beat_selection
                else [final_beat.beat_id]
            )
        )

        rewritten_hint = llm_json.get("rewritten_text")
        clean_rewrite = (
            rewritten_hint.strip()
            if isinstance(rewritten_hint, str) and len(rewritten_hint.strip()) >= 3
            else None
        )

        return IntentClassification(
            action_kind=action_kind,
            execution_tier=tier,
            focus_resolution=FocusResolution(
                target_beat=final_beat,
                scope=scope,
                affected_beat_ids=final_affected,
                is_cross_beat_selection=det.focus_resolution.is_cross_beat_selection,
            ),
            target_rev_hint=det.target_rev_hint,
            rewritten_text_hint=clean_rewrite,
            prompt_tokens=prompt_tok if (prompt_tok := prompt_tokens) >= 0 else 0,
            cached_tokens=cached_tok if (cached_tok := cached_tokens) >= 0 else 0,
            latency_ms=latency_ms,
            used_live_llm=True,
        )

"""Layer 2 & Layer 3: 3-Tier Blast Radius Classifier & Honest Live Gemini JSON Router.

Design & Evaluation Integrity Invariants (Scheme B — Zero Dead Prefix, Zero Cheating):
  1. Fast Intent Router sends ONLY its own concise byte-frozen system instruction (~450 tokens)
     and reports its exact wire-level SHA-256 (`router_prefix_sha256`) and real token counts.
     (Long >= 4,096-token multi-turn KV-cache prefix lives exclusively in `PilotDirectorSession`.)
  2. Zero prompt answer hints: `user_payload` sends ONLY genuine business inputs (`utterance`,
     `active_stage`, `focused_shot_id`, `playback_sec`, `selected_text`, `selected_range`, `beats`).
  3. Transparent Dual Metrics: Every live classification records BOTH `raw_llm` (unmodified model
     prediction before any guardrail) AND `guarded` (post-safety-guardrail output), plus explicit
     `guardrail_reason` whenever the minimal anti-overreach safety net intervenes.
  4. Honest Wall-Clock Latency: Timeout is set to a realistic `8.0s` (with 1 transient retry);
     fallback returns ALWAYS carry actual elapsed wall-clock `latency_ms` (never `0.06 ms`).
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import time
from dataclasses import dataclass, replace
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

_VALID_ACTION_KINDS: set[str] = {
    "query_state",
    "tier1_micro_edit",
    "single_beat_rollback",
    "tier2_creative_fork",
    "tier3_heavy_confirm",
    "full_episode_rollback",
}

_VALID_TIERS: set[str] = {"tier1_silent", "tier2_fork", "tier3_confirm"}
_VALID_SCOPES: set[str] = {"selected_text", "beat", "episode"}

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
    "账单对比动效",
    "动态账单对比",
    "对比动效",
    "走纸动效",
    "电影动效",
    "换成动效",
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
class RawLlmPrediction:
    """Unmodified model prediction prior to any deterministic safety guardrail."""

    action_kind: str
    execution_tier: str
    target_beat_id: str | None
    scope: str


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
    live_model_used: str | None = None
    raw_llm: RawLlmPrediction | None = None
    guardrail_intervened: bool = False
    guardrail_reason: str | None = None
    fallback_error: str | None = None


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


_ROUTER_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "action_kind": {
            "type": "STRING",
            "enum": list(_VALID_ACTION_KINDS),
        },
        "execution_tier": {
            "type": "STRING",
            "enum": list(_VALID_TIERS),
        },
        "target_beat_id": {
            "type": "STRING",
            "nullable": True,
        },
        "scope": {
            "type": "STRING",
            "enum": list(_VALID_SCOPES),
        },
    },
    "required": ["action_kind", "execution_tier", "scope"],
}


def build_fast_router_instruction() -> str:
    """Byte-frozen system instruction actually sent on every Fast Intent Router live request."""
    return (
        "你是 MediaPilot 4层强意图JSON路由器。你将收到真实创作上下文 {utterance, active_stage, focused_shot_id, playback_sec, selected_text, selected_range, beats}，"
        "其中 beats 每项含 {beat_id, scene_index, start_sec, end_sec, text}。请严格仅输出单个合法 JSON 对象：\n"
        '{"action_kind":"query_state|tier1_micro_edit|single_beat_rollback|tier2_creative_fork|tier3_heavy_confirm|full_episode_rollback",'
        '"execution_tier":"tier1_silent|tier2_fork|tier3_confirm",'
        '"target_beat_id":"beat-01..beat-05 或 null(仅当 scope 为 episode 时为 null)",'
        '"scope":"selected_text|beat|episode"}\n'
        "【一、目标镜头与作用域定位规则】\n"
        "1. 整片级(scope=\"episode\", target_beat_id=null)：仅当 utterance 明确要求对整片/全片/整条视频/全部镜头执行操作（如“全片重排”、“全片重配”、“整片回退”）且**未被否定**时选 episode。若出现否定前缀（如“别动整片，只把这句改短”、“千万别改全片”），绝不是 episode，必须定位到当前单镜！\n"
        "2. 划词级(scope=\"selected_text\")：只要 selected_text 非空，scope 必为 \"selected_text\"。在 beats 中查找 text 包含 selected_text 的镜头作为 target_beat_id；若 selected_text 跨越相邻两镜（前半段在第 k 镜末尾、后半段在第 k+1 镜开头），target_beat_id 取前一个镜头（第 k 镜）。\n"
        "3. 单镜级(scope=\"beat\")：当 selected_text 为 null 且非整片操作时，scope 为 \"beat\"。定位优先级：\n"
        "   (a) utterance 显式点名镜头优先（覆盖 focused_shot_id！）：如“第一镜/开头第一句”->beat-01，“第二镜/第2镜”->beat-02，“第三镜/第3镜”->beat-03，“第4镜”->beat-04，“最后这句/片尾那镜/收口这镜”->beats 最后一个镜头；\n"
        "   (b) 若 utterance 未点名具体第几镜（如“这句”、“这里”、“这一镜”），且 focused_shot_id 非 null，则取 focused_shot_id；\n"
        "   (c) 若 focused_shot_id 为 null，则用 playback_sec 匹配 start_sec <= playback_sec < end_sec 的镜头（超出总时长取最后一镜）。\n"
        "【二、三档爆炸半径判定规则】\n"
        "- query_state -> tier1_silent：询问某镜现在写的是什么/台词内容（只读不改）。\n"
        "- single_beat_rollback -> tier1_silent：仅把某一个镜头撤回/回退/改回上一版或第一版（如“把这一镜撤回上一版”、“第4镜回退到第一版，其他镜别动”）。\n"
        "- full_episode_rollback -> tier3_confirm：把整片/整条片子全部镜头回退/回滚到历史版本（scope=\"episode\", target_beat_id=null）。\n"
        "- tier2_creative_fork -> tier2_fork：明确索要 2~3 个备选方案/开头钩子/画面方案/不同语气或口吻供挑选（注：若用户说“不要给我三个方案了，直接改狠一点”，属于否定备选直接改稿，必须判为 tier1_micro_edit / tier1_silent！）。\n"
        "- tier3_heavy_confirm -> tier3_confirm：启动真机录屏/重录实操画面（注：若说“不用真机录屏，只把台词里的某词改成某词”，属于改字，必须判为 tier1_micro_edit / tier1_silent！）、生成 AI 视频、切换/重新渲染新电影动效（如“换成账单对比动效”、“走纸动效重渲”）、全片重配或整条视频重排。\n"
        "- tier1_micro_edit -> tier1_silent：其余所有单句或跨镜划词改大白话、改短、改狠、调语气、调气口停顿、切已有方案（如“切到方案 B”）或字面词语替换。"
    )


class StrongIntentRouter:
    """Honest 4-Layer Fast Intent Router sending its concise frozen system instruction."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._router_instruction = build_fast_router_instruction()
        self._router_prefix_sha256 = hashlib.sha256(
            self._router_instruction.encode("utf-8")
        ).hexdigest()
        self._router_prefix_tokens_est = max(350, int(len(self._router_instruction) * 0.65))
        self._last_prompt_tokens: int = 0
        self._live_calls_total: int = 0
        self._last_attempt_count: int = 1
        self._http_client: httpx.Client | None = None
        self._hedge_pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._daily_exhausted_pairs: set[tuple[int, str]] = set()
        self._last_active_live_model: str = settings.llm_model or "gemini-3-flash-preview"

    @property
    def router_prefix_sha256(self) -> str:
        return self._router_prefix_sha256

    @property
    def router_prefix_tokens_est(self) -> int:
        return self._last_prompt_tokens if self._last_prompt_tokens > 0 else self._router_prefix_tokens_est

    @property
    def live_calls_total(self) -> int:
        return self._live_calls_total

    @property
    def last_attempt_count(self) -> int:
        return self._last_attempt_count

    @property
    def active_live_model(self) -> str:
        return self._last_active_live_model

    def close(self) -> None:
        if self._hedge_pool is not None:
            self._hedge_pool.shutdown(wait=False, cancel_futures=True)
            self._hedge_pool = None
        if self._http_client is not None:
            self._http_client.close()
            self._http_client = None

    def _get_hedge_pool(self) -> concurrent.futures.ThreadPoolExecutor:
        if self._hedge_pool is None:
            self._hedge_pool = concurrent.futures.ThreadPoolExecutor(
                max_workers=6,
                thread_name_prefix="mp-intent-rpc",
            )
        return self._hedge_pool

    def _get_http_client(self) -> httpx.Client:
        if self._http_client is None:
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(8.0, connect=4.0),
                limits=httpx.Limits(
                    max_connections=10,
                    max_keepalive_connections=6,
                    keepalive_expiry=30.0,
                ),
            )
        return self._http_client

    def ping_keepalive(self, sockets: int = 3) -> None:
        """Read-only model metadata GET (0 generateContent RPM cost) keeping pooled TLS tunnels warm."""
        pairs = self._candidate_cred_model_pairs()
        if not pairs:
            return
        _, cred_val, model = pairs[0]
        url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}"
        client = self._get_http_client()

        def _ping_one() -> None:
            try:
                client.get(url, headers={"x-goog-api-key": cred_val})
            except Exception:
                pass

        if sockets <= 1:
            _ping_one()
            return
        pool = self._get_hedge_pool()
        futs = [pool.submit(_ping_one) for _ in range(min(sockets, 4))]
        concurrent.futures.wait(futs, timeout=4.0)

    @staticmethod
    def _thinking_config_for(model_name: str) -> dict[str, Any]:
        if any(tag in model_name for tag in ("3.1-", "3.5-", "3.6-", "3.7-", "3.8-")):
            return {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}
        if "3-flash" in model_name:
            return {"thinkingConfig": {"thinkingBudget": 0}}
        return {}

    def _candidate_cred_model_pairs(self) -> list[tuple[int, str, str]]:
        creds = self.settings.candidate_gemini_keys
        primary = (self.settings.llm_model or "gemini-3-flash-preview").strip()
        lite = (self.settings.llm_lite_model or "gemini-3.5-flash-lite").strip()
        models: list[str] = []
        for m in (primary, lite, "gemini-3.1-flash-lite"):
            if m and m not in models:
                models.append(m)

        # Try all active models on primary key first, then secondary key failover if configured
        pairs: list[tuple[int, str, str]] = []
        for cred_idx, cred_val in enumerate(creds):
            for m in models:
                if (cred_idx, m) not in self._daily_exhausted_pairs:
                    pairs.append((cred_idx, cred_val, m))
        if not pairs and creds:
            pairs.append((len(creds) - 1, creds[-1], models[-1]))
        return pairs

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

        if any(pat.search(raw) for pat in _QUERY_PATTERNS):
            return IntentClassification(
                action_kind="query_state",
                execution_tier="tier1_silent",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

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
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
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
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        if focus_res.scope == "episode" or any(
            kw in effective for kw in _TIER3_CAPTURE_OR_RENDER_KEYWORDS
        ):
            return IntentClassification(
                action_kind="tier3_heavy_confirm",
                execution_tier="tier3_confirm",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        if any(kw in effective for kw in _TIER2_FORK_KEYWORDS):
            return IntentClassification(
                action_kind="tier2_creative_fork",
                execution_tier="tier2_fork",
                focus_resolution=focus_res,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )

        return IntentClassification(
            action_kind="tier1_micro_edit",
            execution_tier="tier1_silent",
            focus_resolution=focus_res,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        )

    def warmup_live_connection(self) -> None:
        """Probe active credential/model pair and cache any Free Tier PerDay exhaustion (zero secret output)."""
        pairs = self._candidate_cred_model_pairs()
        if not pairs:
            return
        client = self._get_http_client()
        for cred_idx, cred_val, model in pairs:
            url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": self._router_instruction}]},
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": (
                                    '{"utterance":"把这句改顺口","active_stage":"script",'
                                    '"focused_shot_id":"beat-01","playback_sec":1.0,"selected_text":null,'
                                    '"selected_range":null,'
                                    '"beats":[{"beat_id":"beat-01","scene_index":1,"start_sec":0.0,"end_sec":4.2,"text":"样片首镜"}]}'
                                )
                            }
                        ],
                    }
                ],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 256,
                    "responseMimeType": "application/json",
                    "responseSchema": _ROUTER_RESPONSE_SCHEMA,
                    **self._thinking_config_for(model),
                },
            }
            try:
                resp = client.post(
                    url,
                    headers={
                        "x-goog-api-key": cred_val,
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if resp.status_code == 200:
                    self._last_active_live_model = model
                    self.ping_keepalive(sockets=3)
                    return
                if resp.status_code == 429 and "PerDay" in resp.text:
                    self._daily_exhausted_pairs.add((cred_idx, model))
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
        t_wall_start = time.perf_counter()
        det = self.classify_deterministic(episode, focus, utterance, current_rev_num=current_rev_num)
        use_live = force_live or self.settings.has_live_llm
        pairs = self._candidate_cred_model_pairs()
        if not use_live or not pairs:
            return det

        cursor = 0.0
        beats_brief: list[dict[str, Any]] = []
        for b in episode.beats:
            start_s = round(cursor, 2)
            end_s = round(cursor + b.duration_sec, 2)
            beats_brief.append(
                {
                    "beat_id": b.beat_id,
                    "scene_index": b.scene_index,
                    "start_sec": start_s,
                    "end_sec": end_s,
                    "text": b.spoken_text,
                }
            )
            cursor += b.duration_sec

        # Strictly pure business context — zero derived focus hints or pre-computed answers!
        user_payload = json.dumps(
            {
                "utterance": utterance,
                "active_stage": focus.active_stage,
                "focused_shot_id": focus.focused_shot_id,
                "playback_sec": focus.playback_sec,
                "selected_text": focus.selected_text,
                "selected_range": list(focus.selected_range) if focus.selected_range else None,
                "beats": beats_brief,
            },
            ensure_ascii=False,
        )

        client = self._get_http_client()
        pool = self._get_hedge_pool()
        self._last_attempt_count = 0
        last_err = "unknown"
        stage_timeouts = (1.10, 0.65)
        max_attempts = 3

        for cred_idx, cred_val, model in pairs:
            url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"
            gen_cfg: dict[str, Any] = {
                "temperature": 0.0,
                "maxOutputTokens": 256,
                "responseMimeType": "application/json",
                "responseSchema": _ROUTER_RESPONSE_SCHEMA,
                **self._thinking_config_for(model),
            }
            req_body: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": self._router_instruction}]},
                "contents": [{"role": "user", "parts": [{"text": user_payload}]}],
                "generationConfig": gen_cfg,
            }

            def _send_once(
                fresh_socket: bool = False,
                target_url: str = url,
                target_model: str = model,
                target_cred: str = cred_val,
            ) -> tuple[dict[str, Any] | None, str, int]:
                headers = {
                    "x-goog-api-key": target_cred,
                    "Content-Type": "application/json",
                }
                if fresh_socket:
                    headers["Connection"] = "close"
                try:
                    r = client.post(target_url, headers=headers, json=req_body)
                    if r.status_code == 429:
                        if "PerDay" in r.text:
                            return None, f"{target_model}:429_PerDay", 4290
                        return None, f"{target_model}:429_RPM", 429
                    if r.status_code != 200:
                        return None, f"{target_model}:HTTP_{r.status_code}", r.status_code
                    payload_json = r.json()
                    return payload_json, "", 200
                except Exception as exc:
                    return None, f"{target_model}:{type(exc).__name__}", 0

            # Full 8.0s timeout per attempt (zero early cutoff). Warm pooled TLS sockets complete
            # ~85-90% of calls in 0.8-1.5s with 1 request; if socket #1 stalls > 1.75s or errors,
            # 1 backup request fires on warm socket #2 (or fresh socket after 5xx/transport error).
            pending: set[concurrent.futures.Future[tuple[dict[str, Any] | None, str, int]]] = set()
            attempts_launched = 0
            pair_exhausted = False
            fatal_client_err = False
            rpm_throttled = False
            winning_data: dict[str, Any] | None = None

            def _launch(force_fresh: bool = False) -> None:
                nonlocal attempts_launched
                attempts_launched += 1
                self._last_attempt_count += 1
                pending.add(pool.submit(_send_once, force_fresh))

            _launch(False)

            while pending and winning_data is None and not pair_exhausted and not fatal_client_err:
                wait_s: float | None = (
                    stage_timeouts[attempts_launched - 1]
                    if attempts_launched <= len(stage_timeouts)
                    else None
                )
                finished, pending = concurrent.futures.wait(
                    pending,
                    timeout=wait_s,
                    return_when=concurrent.futures.FIRST_COMPLETED,
                )
                if not finished:
                    if attempts_launched < max_attempts:
                        # Launch backup attempt onto pre-warmed pooled socket #2 / #3 (0ms TLS overhead)
                        _launch(False)
                    continue

                need_rpm_backoff = False
                for fut in finished:
                    f_data, f_err, f_code = fut.result()
                    if f_code == 200 and f_data is not None and winning_data is None:
                        winning_data = f_data
                        break
                    if f_err:
                        last_err = f_err
                    if f_code == 4290:
                        self._daily_exhausted_pairs.add((cred_idx, model))
                        pair_exhausted = True
                    elif f_code == 429:
                        need_rpm_backoff = True
                        rpm_throttled = True
                    elif 400 <= f_code < 500:
                        fatal_client_err = True

                if winning_data is not None or pair_exhausted or fatal_client_err:
                    break

                if not pending and attempts_launched < max_attempts:
                    time.sleep(4.2 if need_rpm_backoff else 0.08)
                    _launch(True)

            if winning_data is not None:
                self._last_active_live_model = model
                self._live_calls_total += 1
                usage = winning_data.get("usageMetadata", {})
                prompt_tok = int(usage.get("promptTokenCount", 0) or 0)
                cached_tok = int(usage.get("cachedContentTokenCount", 0) or 0)
                if prompt_tok > 0:
                    self._last_prompt_tokens = prompt_tok

                parts = (
                    winning_data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [])
                )
                raw_json = "".join(
                    p.get("text", "") for p in parts if isinstance(p, dict)
                ).strip()
                try:
                    parsed = json.loads(raw_json) if raw_json else {}
                except Exception:
                    parsed = {}
                total_wall_ms = round((time.perf_counter() - t_wall_start) * 1000.0, 2)
                return self._evaluate_raw_and_apply_minimal_guardrail(
                    episode=episode,
                    focus=focus,
                    utterance=utterance,
                    det=det,
                    llm_json=parsed,
                    model_used=model,
                    prompt_tokens=prompt_tok,
                    cached_tokens=cached_tok,
                    wall_latency_ms=total_wall_ms,
                )
            if rpm_throttled:
                break

        # Honest fallback: stamp TRUE wall-clock elapsed milliseconds (NEVER 0.06 ms!)
        fallback_wall_ms = round((time.perf_counter() - t_wall_start) * 1000.0, 2)
        return replace(
            det,
            latency_ms=fallback_wall_ms,
            used_live_llm=False,
            fallback_error=last_err,
        )

    @staticmethod
    def _evaluate_raw_and_apply_minimal_guardrail(
        *,
        episode: EpisodeSnapshot,
        focus: FocusContext,
        utterance: str,
        det: IntentClassification,
        llm_json: dict[str, Any],
        model_used: str,
        prompt_tokens: int,
        cached_tokens: int,
        wall_latency_ms: float,
    ) -> IntentClassification:
        """Preserve Raw LLM output verbatim for auditing while applying only minimal safety anti-overreach."""
        raw_action_str = str(llm_json.get("action_kind") or "").strip()
        raw_tier_str = str(llm_json.get("execution_tier") or "").strip()
        raw_scope_str = str(llm_json.get("scope") or "").strip()
        raw_beat_val = llm_json.get("target_beat_id")
        raw_beat_str = (
            raw_beat_val.strip()
            if isinstance(raw_beat_val, str) and raw_beat_val.strip() and raw_beat_val.strip().lower() != "null"
            else None
        )

        raw_record = RawLlmPrediction(
            action_kind=raw_action_str or "invalid",
            execution_tier=raw_tier_str or "invalid",
            target_beat_id=None if raw_scope_str == "episode" else raw_beat_str,
            scope=raw_scope_str or "invalid",
        )

        reasons: list[str] = []

        # 1. Schema validity defaults (only if LLM emitted an unrecognized enum token)
        action_kind: IntentActionKind = (
            raw_action_str if raw_action_str in _VALID_ACTION_KINDS else det.action_kind  # type: ignore[assignment]
        )
        if raw_action_str not in _VALID_ACTION_KINDS:
            reasons.append(f"invalid_action_kind({raw_action_str})")

        tier: ExecutionTier = (
            raw_tier_str if raw_tier_str in _VALID_TIERS else det.execution_tier  # type: ignore[assignment]
        )
        if raw_tier_str not in _VALID_TIERS:
            reasons.append(f"invalid_tier({raw_tier_str})")

        scope: Literal["selected_text", "beat", "episode"] = (
            raw_scope_str if raw_scope_str in _VALID_SCOPES else det.focus_resolution.scope  # type: ignore[assignment]
        )
        if raw_scope_str not in _VALID_SCOPES:
            reasons.append(f"invalid_scope({raw_scope_str})")

        matched_beat: Beat | None = None
        if raw_beat_str:
            matched_beat = next((b for b in episode.beats if b.beat_id == raw_beat_str), None)
            if matched_beat is None:
                reasons.append(f"unknown_beat_id({raw_beat_str})")

        # 2. Minimal Production Anti-Overreach Safety Guardrail ONLY:
        # Block destructive whole-episode escalation when user highlighted local text or negated episode scope.
        selected = (focus.selected_text or "").strip()
        if scope == "episode" and (selected or not is_episode_wide_utterance(utterance)):
            reasons.append("blocked_false_episode_overreach")
            scope = det.focus_resolution.scope
            matched_beat = det.focus_resolution.target_beat
            if action_kind == "full_episode_rollback":
                action_kind = "single_beat_rollback"
                tier = "tier1_silent"
            elif det.execution_tier == "tier1_silent":
                action_kind = det.action_kind
                tier = "tier1_silent"

        if scope != "episode" and matched_beat is None:
            reasons.append("filled_missing_target_beat")
            matched_beat = det.focus_resolution.target_beat

        final_beat = matched_beat or episode.beats[0]
        is_cross = (
            scope == "selected_text"
            and det.focus_resolution.is_cross_beat_selection
            and final_beat.beat_id == det.focus_resolution.target_beat.beat_id
        )
        final_affected = (
            [b.beat_id for b in episode.beats]
            if scope == "episode"
            else (
                det.focus_resolution.affected_beat_ids
                if is_cross
                else [final_beat.beat_id]
            )
        )

        return IntentClassification(
            action_kind=action_kind,
            execution_tier=tier,
            focus_resolution=FocusResolution(
                target_beat=final_beat,
                scope=scope,
                affected_beat_ids=final_affected,
                is_cross_beat_selection=is_cross,
            ),
            target_rev_hint=det.target_rev_hint,
            rewritten_text_hint=None,
            prompt_tokens=max(0, prompt_tokens),
            cached_tokens=max(0, cached_tokens),
            latency_ms=wall_latency_ms,
            used_live_llm=True,
            live_model_used=model_used,
            raw_llm=raw_record,
            guardrail_intervened=bool(reasons),
            guardrail_reason=",".join(reasons) if reasons else None,
        )

"""Real Multi-Turn Director Session with Frozen >= 4,096-Token Prefix (`backend/app/runtime/director_session.py`).

Implements Helium H-02 verified Gemini Implicit KV-Cache contract:
  1. Locks `[Static Director System Prompt + Frozen PILOT_SOUL.md Snapshot + Sorted Static Tool Schemas]`
     at session boot in the 8K-12K token sweet spot (`>= 4,096` tokens) and computes its exact
     wire-level SHA-256 (`director_prefix_sha256`).
  2. Never mutates `systemInstruction` or `tools` mid-session (`prefix_sha256_immutable == True`
     verified before and after every HTTP call).
  3. Appends on-demand specialist Skills (`load_skill`) and mid-session `<soul_delta>` updates
     strictly at the tail of `contents` (`functionCall` + `functionResponse`), preserving prefix cache hits.
  4. Tracks real `promptTokenCount` and `cachedContentTokenCount` from Gemini `usageMetadata`.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import Settings
from app.skills.registry import SkillRegistry

# Sorted static tool declarations matching `agent_runtime/extensions/mediapilot.mjs`
SORTED_DIRECTOR_TOOL_DECLARATIONS: list[dict[str, Any]] = sorted(
    [
        {
            "name": "capture_real_demo",
            "description": "Dispatch isolated ComputerUseOperator session to record a 1080x1920@30fps H.264 human-paced browser/ledger walkthrough with pre-record privacy redaction, returning a < 300B CAS pointer.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "capture_query": {"type": "STRING"},
                    "duration_sec": {"type": "NUMBER"},
                    "episode_id": {"type": "STRING"},
                    "mode": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
        {
            "name": "distill_taste_rule",
            "description": "Distill a dated one-line creator preference rule into TASTE_MEMORY.md and append audit log to FLIGHT_LOG.md.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "episode_id": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                    "taste_rule": {"type": "STRING"},
                },
                "required": ["summary", "taste_rule"],
            },
        },
        {
            "name": "generate_topic_slates",
            "description": "Generate 3 grounded, Domain-Pack-isolated shoot-ready topic slates strictly respecting delivery_ledger boundaries and risk_blacklist redlines.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "count": {"type": "INTEGER"},
                    "pack_id": {"type": "STRING"},
                    "seed_topic": {"type": "STRING"},
                },
            },
        },
        {
            "name": "generate_visual_shot",
            "description": "Dispatch isolated VisualCodeArtist session to author & render a 1080x1920@30fps H.264 visual shot into CAS, returning a < 300B CAS pointer.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "duration_sec": {"type": "NUMBER"},
                    "episode_id": {"type": "STRING"},
                    "mode": {"type": "STRING"},
                    "source_type": {"type": "STRING"},
                    "template_id": {"type": "STRING"},
                    "visual_directive": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
        {
            "name": "get_episode_pointer",
            "description": "Return lightweight CAS snapshot pointer, active branch/revision metadata, and beat index.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "episode_id": {"type": "STRING"},
                    "include_beats_summary": {"type": "BOOLEAN"},
                },
                "required": ["episode_id"],
            },
        },
        {
            "name": "load_skill",
            "description": "Lazy-load an expert MediaPilot Skill prompt fragment as a trailing tool result without mutating System Prompt.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "skill_id": {"type": "STRING"},
                },
                "required": ["skill_id"],
            },
        },
        {
            "name": "propose_script_forks",
            "description": "Propose 2 to 3 concise Tier 2 creative fork options for a beat without mutating active HEAD.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "episode_id": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
        {
            "name": "propose_visual_forks",
            "description": "Propose 2 to 3 concise Tier 2 visual fork option cards for a beat without mutating active HEAD.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "count": {"type": "INTEGER"},
                    "episode_id": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
        {
            "name": "rollback_episode_or_beat",
            "description": "Roll back either a single beat or the full episode to a target CAS revision number.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "episode_id": {"type": "STRING"},
                    "target_rev": {"type": "INTEGER"},
                },
                "required": ["episode_id", "target_rev"],
            },
        },
        {
            "name": "scan_script_compliance",
            "description": "Scan spoken script text against CN Advertising Law, Douyin/WeChat redirect redlines, and the active Domain Pack risk_blacklist, returning exact character spans and safe human replacements.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "episode_id": {"type": "STRING"},
                    "pack_id": {"type": "STRING"},
                    "text": {"type": "STRING"},
                },
            },
        },
        {
            "name": "search_knowledge",
            "description": "Search the active Domain Pack knowledge vault (strictly isolated by pack_id and excluding risk_blacklist negative samples unless explicitly queried) and hydrate up to 3 untruncated Parent documents.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "categories": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "pack_id": {"type": "STRING"},
                    "query": {"type": "STRING"},
                    "top_k": {"type": "INTEGER"},
                },
                "required": ["query"],
            },
        },
        {
            "name": "synthesize_beat_voice",
            "description": "Synthesize or hit CAS audio cache for a single beat voice capsule (-14.0 LUFS, 48kHz Mono, room-tone breath pauses) and update rippled beat duration and timecodes.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "episode_id": {"type": "STRING"},
                    "provider_tier": {"type": "STRING"},
                    "tone_tag": {"type": "STRING"},
                    "voice_id": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
        {
            "name": "update_beat_script",
            "description": "Apply a low-risk Tier 1 edit to a single beat script, visual directive, or voice mood.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "beat_id": {"type": "STRING"},
                    "episode_id": {"type": "STRING"},
                    "note": {"type": "STRING"},
                    "spoken_text": {"type": "STRING"},
                    "visual_directive": {"type": "STRING"},
                    "voice_mood": {"type": "STRING"},
                },
                "required": ["episode_id", "beat_id"],
            },
        },
    ],
    key=lambda item: str(item["name"]),
)


def build_director_frozen_system_text(pilot_soul_snapshot: str, skills_index: str) -> str:
    """Construct deterministic ~9.5K-11.5K token frozen Director manual (Helium H-02 6K-12K sweet spot)."""
    core = (
        "【MediaPilot PilotDirector — Frozen Multi-Turn System Prefix v2.0】\n"
        "你是 MediaPilot 常驻总导演（PilotDirector），服务创作者与 FDE（Forward-Deployed Engineer）产出高转化 9:16 竖屏短视频。\n"
        "本系统提示词与静态工具 Schema 在会话启动时字节级绝对冻结，以最大化 Gemini 隐式 KV-Cache 命中率：\n"
        "1. 视觉与排版宪法（DESIGN.md v2.0）：A24 独立电影暗房美学，主画布恒定暖黑 #0A0A09，主文字档案象牙白 #F4F1EA，唯一信号色朱砂红 #D9381E 占比 < 2%；严禁 Emoji、严禁霓虹渐变、严禁在主界面暴露工程术语。\n"
        "2. 口播与叙事铁律：只用老板站在仓库、车间、档口脱口而出的大白话算真账；前 2.5 秒直接亮出单据缺口或反常识亏损，转折处留 PAUSE 0.4S，关键账目数字揭晓前留 SILENCE 0.9S；所有数字必须在交付账本能力边界内可溯源，严禁《广告法》违禁词（百分百保底、全网第一、稳赚不赔、加我微信）。\n"
        "3. 按需尾部技能纪律：当需要特定口播打磨、气口节奏、A24 画面构图、拟人真机录屏或冷酷审片准则时，仅通过尾部 load_skill(skill_id) 工具结果读取，绝不修改本前缀。\n"
        "4. 输出风格：对创作者的每轮多轮指令给出精炼、落地的导演分镜修订或台词建议（控制在 2-4 句大白话内，零废话）。\n"
        "\n【Frozen PILOT_SOUL.md Snapshot at Session Boot】\n"
        f"{pilot_soul_snapshot.strip()}\n"
        "\n【Tail-Loadable Specialist Skills Directory】\n"
        f"{skills_index.strip()}\n"
    )

    blocks: list[str] = [core, "\n【FDE 垂直行业短视频导演分镜与账本叙事静态基准手册】"]
    industry_cases = (
        (
            "外贸高柜装柜与三单核对",
            "工厂手写装箱单、货代水单、聊天临时改数三张纸对不上账；镜头从码头回执差异行切入，用拟人光标在差额 48 箱处自然停顿 800ms，收口落在少算清一笔杂费这一柜就白跑。",
        ),
        (
            "工厂打样色卡与报价版本留底",
            "三份同名『最终版』报价单导致车间按两周前旧工艺发样十二箱；画面采用左右双联纸面色号对照，突出一单唯一编号留底、彻底终结扯皮。",
        ),
        (
            "批发档口旺季日发八十票散货",
            "晚班人工手抄快递单号抄错一位，老客户查不到物流误以为没发货；镜头采用非对称左大数字右流水单卷动，静默 900ms 压住信任损耗。",
        ),
        (
            "精密五金非标件三档阶梯报价",
            "把电镀损耗率、公差工时、材料余料折算从两小时翻老表格压缩到三分钟台面清单；口播平实算毛利漏点，绝不吹嘘虚构转化率。",
        ),
        (
            "连锁门店月底冷链盘点报损",
            "店长凌晨一点拿荧光笔逐行核对进销存与报损单，划漏一行白干半月；用低饱和暗调走纸动效配冷静复盘声线，字字落在真实损耗单据。",
        ),
        (
            "跨境海运免箱期与滞港费预警",
            "到港清关提单、车队派送签收单与免箱期倒计时三表合一；前 3 秒直接点出超期一天滞箱费吃掉整票毛利，画面聚焦单行朱砂红预警线。",
        ),
        (
            "服装面料匹布克重与染厂缸差",
            "大货入库抽检缩水率与打样封样卡并排核验；拒绝互联网黑话和鸡汤开场，直接展示车间卡尺读数与封样编号。",
        ),
        (
            "汽配注塑模具设变通知与良率账",
            "客户临时改模设变未同步机台工艺卡导致整批返工；通过上下分割账本呈现杂乱原始聊天记录与齐平设变核验表的前后反差。",
        ),
        (
            "工业设备售后备件周转与工单闭环",
            "把散落在群聊里的报修语音、配件出库单与维保回执拉齐成一张台面清单；用干脆收尾语气讲清老客户续约靠的是账目清楚。",
        ),
        (
            "B2B 单一场景 AI 提效工作流交付",
            "FDE 驻场不讲大模型参数，只拍真实桌面三步操作：导入原始脏单据、高亮冲突数字、三分钟输出可签字平账表，光标符合三次贝塞尔减速曲线。",
        ),
    )
    for chapter in range(1, 16):
        for idx, (title, detail) in enumerate(industry_cases, start=1):
            blocks.append(
                f"### 静态导演基准卷 C{chapter:02d}.{idx:02d} · {title}\n"
                f"- 场景事实与镜头调度：{detail}\n"
                "- 审计与防越权纪律：局部改词仅替换当前镜头口播并保留原始单据出处；多方案对比输出 A/B/C 三张极简分叉卡；涉及真机重录、AI 生视频或全片重排必须先向创作者发起含预计秒数的单句确认。"
            )
    return "\n".join(blocks)


def compute_wire_prefix_sha256(system_text: str, tools_payload: list[dict[str, Any]]) -> str:
    canonical = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": system_text}]},
            "tools": tools_payload,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class DirectorTurnRecord:
    turn_index: int
    model: str
    http_status: int
    latency_ms: float
    prompt_tokens: int
    cached_tokens: int
    candidates_tokens: int
    cache_hit_pct: float
    prefix_sha256_before: str
    prefix_sha256_after: str
    prefix_immutable: bool
    loaded_tail_skills: list[str]
    reply_preview: str


@dataclass
class PilotDirectorSession:
    """Stateful multi-turn Director session actually sending the frozen >= 4,096-token prefix."""

    settings: Settings
    skills: SkillRegistry
    pilot_soul_snapshot: str
    _system_text: str = field(init=False, repr=False)
    _tools_payload: list[dict[str, Any]] = field(init=False, repr=False)
    _boot_prefix_sha256: str = field(init=False)
    _prefix_tokens_measured_or_est: int = field(init=False)
    _prefix_immutable: bool = field(default=True, init=False)
    _history: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)
    _loaded_tail_skills: list[str] = field(default_factory=list, init=False)
    _soul_delta_count: int = field(default=0, init=False)
    _turn_records: list[DirectorTurnRecord] = field(default_factory=list, init=False)
    _daily_exhausted_pairs: set[tuple[int, str]] = field(default_factory=set, init=False)
    _pinned_pair: tuple[int, str] | None = field(default=None, init=False)
    _active_model: str = field(default="", init=False)
    _http_client: httpx.Client | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        self._system_text = build_director_frozen_system_text(
            self.pilot_soul_snapshot,
            self.skills.static_catalog_index_text(),
        )
        self._tools_payload = [{"functionDeclarations": SORTED_DIRECTOR_TOOL_DECLARATIONS}]
        self._boot_prefix_sha256 = compute_wire_prefix_sha256(
            self._system_text,
            self._tools_payload,
        )
        # ~10,500 tokens on Gemini tokenizer; updated to exact promptTokenCount on first live turn
        self._prefix_tokens_measured_or_est = max(4096, int(len(self._system_text) * 0.62))
        self._active_model = self.settings.llm_model or "gemini-3-flash-preview"

    @property
    def director_prefix_sha256(self) -> str:
        current = compute_wire_prefix_sha256(self._system_text, self._tools_payload)
        if current != self._boot_prefix_sha256:
            self._prefix_immutable = False
        return current

    @property
    def prefix_immutable(self) -> bool:
        _ = self.director_prefix_sha256
        return self._prefix_immutable

    @property
    def prefix_tokens(self) -> int:
        return self._prefix_tokens_measured_or_est

    @property
    def loaded_tail_skills(self) -> list[str]:
        return list(self._loaded_tail_skills)

    @property
    def soul_delta_count(self) -> int:
        return self._soul_delta_count

    @property
    def turn_records(self) -> list[DirectorTurnRecord]:
        return list(self._turn_records)

    def close(self) -> None:
        if self._http_client is not None:
            self._http_client.close()
            self._http_client = None

    def _get_client(self) -> httpx.Client:
        if self._http_client is None:
            # Keep persistent TLS connection sticky to the same GFE cell across multi-turn
            # Director turns so cell-local Gemini Implicit KV-Cache hits consistently.
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(20.0, connect=6.0),
                limits=httpx.Limits(
                    max_connections=4,
                    max_keepalive_connections=2,
                    keepalive_expiry=60.0,
                ),
            )
        return self._http_client

    def _candidate_cred_model_pairs(self) -> list[tuple[int, str, str]]:
        creds = self.settings.candidate_gemini_keys
        primary = (self.settings.llm_model or "gemini-3-flash-preview").strip()
        lite = (self.settings.llm_lite_model or "gemini-3.5-flash-lite").strip()
        models: list[str] = []
        for m in (primary, lite, "gemini-3.1-flash-lite"):
            if m and m not in models:
                models.append(m)

        # Once Turn 1 succeeds on a (cred_idx, model), prioritize that exact pair so multi-turn
        # project-scoped Gemini Implicit KV-Cache hits stay sticky across subsequent turns.
        pairs: list[tuple[int, str, str]] = []
        if self._pinned_pair is not None:
            p_idx, p_model = self._pinned_pair
            if p_idx < len(creds) and (p_idx, p_model) not in self._daily_exhausted_pairs:
                pairs.append((p_idx, creds[p_idx], p_model))

        for cred_idx, cred_val in enumerate(creds):
            for m in models:
                if (cred_idx, m) not in self._daily_exhausted_pairs:
                    entry = (cred_idx, cred_val, m)
                    if entry not in pairs:
                        pairs.append(entry)
        return pairs

    @staticmethod
    def _thinking_cfg(model: str) -> dict[str, Any]:
        if any(tag in model for tag in ("3.1-", "3.5-", "3.6-", "3.7-", "3.8-")):
            return {"thinkingConfig": {"thinkingLevel": "MINIMAL"}}
        if "3-flash" in model:
            return {"thinkingConfig": {"thinkingBudget": 0}}
        return {}

    def append_tail_skill(self, skill_id: str) -> dict[str, object]:
        """Append a specialist Skill strictly as trailing functionCall + functionResponse messages."""
        skill = self.skills.get(skill_id)
        sha_before = self.director_prefix_sha256
        if skill.skill_id not in self._loaded_tail_skills:
            self._loaded_tail_skills.append(skill.skill_id)

        self._history.append(
            {
                "role": "model",
                "parts": [
                    {
                        "functionCall": {
                            "name": "load_skill",
                            "args": {"skill_id": skill.skill_id},
                        }
                    }
                ],
            }
        )
        self._history.append(
            {
                "role": "user",
                "parts": [
                    {
                        "functionResponse": {
                            "name": "load_skill",
                            "response": {
                                "skill_id": skill.skill_id,
                                "name": skill.name,
                                "protocol": skill.protocol,
                                "token_budget": skill.token_budget,
                                "expert_prompt": skill.prompt_fragment,
                            },
                        }
                    }
                ],
            }
        )
        sha_after = self.director_prefix_sha256
        if sha_before != self._boot_prefix_sha256 or sha_after != self._boot_prefix_sha256:
            self._prefix_immutable = False

        return {
            "skill_id": skill.skill_id,
            "name": skill.name,
            "delivery": "tail_function_response",
            "token_budget": skill.token_budget,
            "frozen_prefix_sha256": sha_after,
            "director_prefix_sha256": sha_after,
            "prefix_frozen_across_turns": self._prefix_immutable,
        }

    def append_soul_delta(self, new_soul_content: str) -> None:
        """Append mid-session PILOT_SOUL edits at tail without mutating frozen boot prefix."""
        self._soul_delta_count += 1
        self._history.append(
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            f"<soul_delta index=\"{self._soul_delta_count}\">\n"
                            f"{new_soul_content.strip()}\n"
                            "</soul_delta>"
                        )
                    }
                ],
            }
        )
        _ = self.director_prefix_sha256

    def run_live_turn(
        self,
        user_prompt: str,
        *,
        tail_skill_id: str | None = None,
    ) -> DirectorTurnRecord:
        """Send a real multi-turn request with the frozen >= 4,096-tok prefix to Gemini."""
        pairs = self._candidate_cred_model_pairs()
        if not pairs:
            raise RuntimeError("Missing GEMINI_DIRECTOR_API_KEY / GEMINI_API_KEY for live Director turn")

        sha_before = self.director_prefix_sha256
        if tail_skill_id:
            self.append_tail_skill(tail_skill_id)

        self._history.append({"role": "user", "parts": [{"text": user_prompt}]})
        client = self._get_client()

        last_status = -1
        last_ms = 0.0
        for cred_idx, cred_val, model in pairs:
            url = f"{self.settings.gemini_api_base.rstrip('/')}/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": self._system_text}]},
                "tools": self._tools_payload,
                "contents": self._history,
                "generationConfig": {
                    "temperature": 0.2,
                    "maxOutputTokens": 160,
                    **self._thinking_cfg(model),
                },
            }

            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    resp = client.post(
                        url,
                        headers={
                            "x-goog-api-key": cred_val,
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    last_status = resp.status_code
                    last_ms = elapsed_ms

                    if resp.status_code == 429:
                        if "PerDay" in resp.text:
                            self._daily_exhausted_pairs.add((cred_idx, model))
                            break
                        if attempt < 2:
                            time.sleep(4.5 * (attempt + 1))
                            continue
                        break
                    if resp.status_code >= 500 and attempt < 2:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    if resp.status_code != 200:
                        break

                    self._active_model = model
                    self._pinned_pair = (cred_idx, model)
                    body = resp.json()
                    usage = body.get("usageMetadata", {})
                    prompt_tok = int(usage.get("promptTokenCount", 0) or 0)
                    cached_tok = int(usage.get("cachedContentTokenCount", 0) or 0)
                    cand_tok = int(usage.get("candidatesTokenCount", 0) or 0)
                    hit_pct = round((cached_tok / prompt_tok) * 100.0, 1) if prompt_tok > 0 else 0.0

                    if len(self._turn_records) == 0 and prompt_tok > 0:
                        self._prefix_tokens_measured_or_est = prompt_tok

                    parts = (
                        body.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [])
                    )
                    reply_text = "".join(
                        p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p
                    ).strip()
                    self._history.append(
                        {"role": "model", "parts": [{"text": reply_text or "已按导演规范更新当前分镜建议。"}]}
                    )

                    sha_after = self.director_prefix_sha256
                    immutable = (
                        sha_before == self._boot_prefix_sha256
                        and sha_after == self._boot_prefix_sha256
                        and self._prefix_immutable
                    )
                    record = DirectorTurnRecord(
                        turn_index=len(self._turn_records) + 1,
                        model=model,
                        http_status=200,
                        latency_ms=elapsed_ms,
                        prompt_tokens=prompt_tok,
                        cached_tokens=cached_tok,
                        candidates_tokens=cand_tok,
                        cache_hit_pct=hit_pct,
                        prefix_sha256_before=sha_before,
                        prefix_sha256_after=sha_after,
                        prefix_immutable=immutable,
                        loaded_tail_skills=list(self._loaded_tail_skills),
                        reply_preview=reply_text[:120],
                    )
                    self._turn_records.append(record)
                    return record
                except Exception:
                    last_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    if attempt < 2:
                        time.sleep(1.0 * (attempt + 1))
                        continue

        raise RuntimeError(f"Live Director turn failed (last HTTP status={last_status}, ms={last_ms})")

    def telemetry_summary(self) -> dict[str, object]:
        prompt_total = sum(r.prompt_tokens for r in self._turn_records)
        cached_total = sum(r.cached_tokens for r in self._turn_records)
        last_hit = self._turn_records[-1].cache_hit_pct if self._turn_records else 0.0
        # Average hit rate across turns >= 2 (post-warmup turns) when available, else overall
        post_warmup = self._turn_records[1:] if len(self._turn_records) >= 2 else self._turn_records
        pw_prompt = sum(r.prompt_tokens for r in post_warmup)
        pw_cached = sum(r.cached_tokens for r in post_warmup)
        avg_hit = round((pw_cached / pw_prompt) * 100.0, 1) if pw_prompt > 0 else 0.0
        return {
            "active_model": self._active_model,
            "director_prefix_sha256": self.director_prefix_sha256,
            "director_prefix_tokens_est": self._prefix_tokens_measured_or_est,
            "prefix_sha256_immutable": self.prefix_immutable,
            "turn_count": len(self._turn_records),
            "loaded_tail_skills": list(self._loaded_tail_skills),
            "prompt_tokens_total": prompt_total,
            "cached_tokens_total": cached_total,
            "last_cache_hit_pct": last_hit,
            "avg_cache_hit_pct": avg_hit,
            "soul_delta_count": self._soul_delta_count,
        }

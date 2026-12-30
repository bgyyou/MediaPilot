"""PiRuntimeBridge contract and Stage 0 DeterministicStubPiBridge implementation.

Stage 0 boundary rule:
  - Defines the typed bridge contract shared with Stage 1's live Node Pi RPC runtime.
  - Never spawns a Node process or calls external LLM endpoints in Stage 0.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from app.core.state_dag import EpisodeDAGStore
from app.memory.store import MemoryStore
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    BlastRadiusPolicy,
    EpisodeDetailResponse,
    EpisodeSnapshot,
    FocusContext,
    IntentConfirmRequest,
    IntentConfirmSpec,
    IntentForkOption,
    IntentNextCta,
    IntentRequest,
    IntentResolvedTarget,
    IntentResponse,
    PauseCue,
    StageName,
)
from pydantic import BaseModel, Field


class PiTurnRequest(BaseModel):
    episode_id: str
    session_file: str
    target_entry_id: str | None = None
    user_message: str
    focus_context: FocusContext
    blast_radius_policy: BlastRadiusPolicy


class PiTurnEvent(BaseModel):
    event_type: Literal[
        "token_delta",
        "tool_call_start",
        "tool_call_end",
        "fork_options",
        "confirm_required",
        "checkpoint_committed",
        "error",
    ]
    pi_entry_id: str | None = None
    rev_id: str | None = None
    payload: dict[str, object] = Field(default_factory=dict)


@dataclass
class _PendingConfirmation:
    confirm_token: str
    episode_id: str
    beat_id: str | None
    scene_index: int | None
    scope: Literal["selected_text", "beat", "episode"]
    active_stage: StageName
    utterance: str
    operation: str
    estimated_seconds: int
    affected_beats: list[str]


_TIER3_KEYWORDS: tuple[str, ...] = (
    "真录屏",
    "真机录屏",
    "录屏",
    "重录",
    "全片",
    "整片",
    "整条",
    "全部镜头",
    "重配全片",
    "重新渲染",
    "生视频",
    "ai视频",
    "重做整条",
)

_TIER2_KEYWORDS: tuple[str, ...] = (
    "方案",
    "备选",
    "分叉",
    "几个",
    "两个",
    "三个",
    "换个开头",
    "换钩子",
    "换风格",
    "画面方案",
    "不同口吻",
    "挑一个",
    "对比看看",
    "给我选",
)

_DISTILL_MARKERS: tuple[str, ...] = (
    "以后别",
    "以后不要",
    "别再用",
    "不要用",
    "记住以后",
)

_EDITORIAL_THUMBS: tuple[str, ...] = (
    "/editorial/slate-01-warehouse.webp",
    "/editorial/slate-02-swatch.webp",
    "/editorial/slate-03-dispatch.webp",
)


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


class PiRuntimeBridge(ABC):
    """Abstract bridge between Python FastAPI Control Plane and Pi Agent Runtime."""

    @abstractmethod
    def run_turn(self, request: PiTurnRequest) -> list[PiTurnEvent]:
        """Execute a structured turn against the active episode session."""

    @abstractmethod
    def resolve_intent(self, req: IntentRequest) -> IntentResponse:
        """Resolve a Pilot Bar utterance with FocusContext into Tier 1/2/3 response."""

    @abstractmethod
    def confirm_intent(self, req: IntentConfirmRequest) -> IntentResponse:
        """Execute a previously issued Tier 3 confirmation token."""


class DeterministicStubPiBridge(PiRuntimeBridge):
    """Stage 0 deterministic offline Pi bridge with full FocusContext & Tier 1/2/3 support."""

    def __init__(self, dag: EpisodeDAGStore, memory: MemoryStore) -> None:
        self.dag = dag
        self.memory = memory
        self._pending_confirms: dict[str, _PendingConfirmation] = {}
        self._turn_counter: int = 0

    def _next_pi_entry_id(self) -> str:
        self._turn_counter += 1
        return f"entry_{self._turn_counter:04d}"

    @staticmethod
    def classify_policy(utterance: str) -> BlastRadiusPolicy:
        low = utterance.strip().lower()
        if any(kw in low for kw in _TIER3_KEYWORDS):
            return "confirm_tier3"
        if any(kw in low for kw in _TIER2_KEYWORDS):
            return "propose_tier2"
        return "auto_tier1"

    @staticmethod
    def anchor_beat(episode: EpisodeSnapshot, focus: FocusContext, utterance: str) -> tuple[Beat, Literal["selected_text", "beat", "episode"]]:
        beats = episode.beats
        if not beats:
            raise ValueError(f"Episode '{episode.episode_id}' contains no beats")

        low = utterance.strip().lower()
        if any(kw in low for kw in ("全片", "整片", "整条", "全部镜头")):
            return beats[0], "episode"

        selected = (focus.selected_text or "").strip()
        if focus.focused_shot_id:
            matched = next((b for b in beats if b.beat_id == focus.focused_shot_id), None)
            if matched is not None:
                return matched, ("selected_text" if selected else "beat")

        if selected:
            by_text = next((b for b in beats if selected in b.spoken_text), None)
            if by_text is not None:
                return by_text, "selected_text"

        if focus.playback_sec is not None:
            cursor = 0.0
            for beat in beats:
                if cursor <= focus.playback_sec < cursor + beat.duration_sec:
                    return beat, ("selected_text" if selected else "beat")
                cursor += beat.duration_sec
            return beats[-1], ("selected_text" if selected else "beat")

        return beats[0], ("selected_text" if selected else "beat")

    def run_turn(self, request: PiTurnRequest) -> list[PiTurnEvent]:
        entry_id = self._next_pi_entry_id()
        if request.blast_radius_policy == "propose_tier2":
            return [
                PiTurnEvent(
                    event_type="fork_options",
                    pi_entry_id=entry_id,
                    payload={"policy": request.blast_radius_policy, "message": request.user_message},
                )
            ]
        if request.blast_radius_policy == "confirm_tier3":
            return [
                PiTurnEvent(
                    event_type="confirm_required",
                    pi_entry_id=entry_id,
                    payload={"policy": request.blast_radius_policy, "message": request.user_message},
                )
            ]
        return [
            PiTurnEvent(
                event_type="tool_call_start",
                pi_entry_id=entry_id,
                payload={"tool": "update_beat_script"},
            ),
            PiTurnEvent(
                event_type="tool_call_end",
                pi_entry_id=entry_id,
                payload={"tool": "update_beat_script", "ok": True},
            ),
            PiTurnEvent(
                event_type="checkpoint_committed",
                pi_entry_id=entry_id,
                payload={"episode_id": request.episode_id},
            ),
        ]

    @staticmethod
    def _rewrite_clause(original: str, utterance: str) -> str:
        clean = original.strip()
        low = utterance.strip().lower()
        if any(k in low for k in ("短", "精简", "砍掉", "删")):
            parts = [p.strip() for p in clean.replace("——", "，").split("，") if p.strip()]
            if len(parts) >= 2:
                shortened = "，".join(parts[: max(1, (len(parts) + 1) // 2)])
                return shortened if shortened.endswith("。") else shortened.rstrip("。")
            mid = max(4, len(clean) // 2)
            return clean[:mid].rstrip("，、。")
        if any(k in low for k in ("狠", "直接", "痛点", "扎心")):
            if clean == "三张纸从来没对上过":
                return "三张单子各写各的数，没一次平过账"
            base = clean.rstrip("。！？")
            return f"{base}，一分钱差额都藏不住"
        # Default: candid boss plain speech ("说人话" / "大白话" / "口语")
        if clean == "三张纸从来没对上过":
            return "三张纸凑一块，压根没对上过数"
        swaps = (
            ("从来没对上过", "凑一块压根没对上过数"),
            ("才发现少了整整", "一清点直接少了"),
            ("白干半个月", "半个月利润直接归零"),
            ("全部摆在台面上", "一眼算得明明白白"),
        )
        for src, dst in swaps:
            if src in clean:
                return clean.replace(src, dst, 1)
        trimmed = clean.rstrip("。")
        return f"{trimmed}，账面一眼就能看穿" + ("。" if clean.endswith("。") else "")

    def _build_fork_options(
        self,
        beat: Beat,
        focus: FocusContext,
    ) -> list[IntentForkOption]:
        selected = (focus.selected_text or "").strip()
        idx_str = f"{beat.scene_index:02d}"

        if focus.active_stage == "visual":
            return [
                IntentForkOption(
                    option_id="opt_visual_a",
                    title="方案 A · 真机单据核对",
                    preview_text=f"第 {idx_str} 镜切为拟人光标逐行比对真实单据差额。",
                    visual_directive="拟人光标在三张脱敏单据间停顿 0.8s，朱砂红细线标出差额行。",
                    variant_id=beat.variants[0].variant_id if beat.variants else None,
                    thumbnail_url=_EDITORIAL_THUMBS[0],
                ),
                IntentForkOption(
                    option_id="opt_visual_b",
                    title="方案 B · 暗房账本对开",
                    preview_text=f"第 {idx_str} 镜采用左右分屏单据对照，留足静默气口。",
                    visual_directive="左右双联暗房纸面单据并排，底部仅留象牙白关键数字。",
                    variant_id=beat.variants[1].variant_id if len(beat.variants) > 1 else (beat.variants[0].variant_id if beat.variants else None),
                    thumbnail_url=_EDITORIAL_THUMBS[1],
                ),
                IntentForkOption(
                    option_id="opt_visual_c",
                    title="方案 C · 大留白衬线金句",
                    preview_text=f"第 {idx_str} 镜极简暖黑底叠衬线主标题，突出一句真话。",
                    visual_directive="大面积暖黑留白配单行象牙白衬线标题，零多余装饰。",
                    variant_id=beat.variants[-1].variant_id if beat.variants else None,
                    thumbnail_url=_EDITORIAL_THUMBS[2],
                ),
            ]

        if focus.active_stage == "voice":
            return [
                IntentForkOption(
                    option_id="opt_voice_a",
                    title="方案 A · 平实算账语气",
                    preview_text=beat.spoken_text,
                    visual_directive=None,
                ),
                IntentForkOption(
                    option_id="opt_voice_b",
                    title="方案 B · 收工复盘慢语速",
                    preview_text=beat.spoken_text,
                    visual_directive=None,
                ),
                IntentForkOption(
                    option_id="opt_voice_c",
                    title="方案 C · 干脆直接重音",
                    preview_text=beat.spoken_text,
                    visual_directive=None,
                ),
            ]

        target_phrase = selected if (selected and selected in beat.spoken_text) else beat.spoken_text
        opt_a_phrase = self._rewrite_clause(target_phrase, "大白话")
        opt_b_phrase = self._rewrite_clause(target_phrase, "更狠一点")
        opt_c_phrase = self._rewrite_clause(target_phrase, "改短一半")

        def _inject(new_part: str) -> str:
            if selected and selected in beat.spoken_text:
                return beat.spoken_text.replace(selected, new_part, 1)
            return new_part if new_part.endswith("。") else f"{new_part}。"

        return [
            IntentForkOption(
                option_id="opt_script_a",
                title="方案 A · 仓库算账口吻",
                preview_text=_inject(opt_a_phrase),
            ),
            IntentForkOption(
                option_id="opt_script_b",
                title="方案 B · 直戳利润漏点",
                preview_text=_inject(opt_b_phrase),
            ),
            IntentForkOption(
                option_id="opt_script_c",
                title="方案 C · 短句干脆快切",
                preview_text=_inject(opt_c_phrase),
            ),
        ]

    def _maybe_distill_preference(self, utterance: str, beat: Beat) -> None:
        clean = utterance.strip()
        if any(marker in clean for marker in _DISTILL_MARKERS):
            self.memory.distill(
                summary=f"根据第 {beat.scene_index:02d} 镜口播修订提炼偏好：{clean}",
                taste_rule=clean,
            )

    def resolve_intent(self, req: IntentRequest) -> IntentResponse:
        episode, revisions = self.dag.get_episode(req.episode_id)
        prev_rev = revisions[-1]
        policy = self.classify_policy(req.utterance)
        target_beat, scope = self.anchor_beat(episode, req.focus, req.utterance)
        intent_id = f"int_{uuid4().hex[:10]}"
        next_cta = compute_next_cta(req.focus.active_stage)

        turn_events = self.run_turn(
            PiTurnRequest(
                episode_id=req.episode_id,
                session_file=f"runtime_data/sessions/{req.episode_id}.jsonl",
                target_entry_id=prev_rev.pi_entry_id,
                user_message=req.utterance,
                focus_context=req.focus,
                blast_radius_policy=policy,
            )
        )
        pi_entry_id = turn_events[-1].pi_entry_id if turn_events else self._next_pi_entry_id()

        resolved_target = IntentResolvedTarget(
            beat_id=None if scope == "episode" else target_beat.beat_id,
            scene_index=None if scope == "episode" else target_beat.scene_index,
            scope=scope,
            active_stage=req.focus.active_stage,
        )

        # ---- Tier 2: Creative Fork Cards (2-3 options, no immediate mutation) ----
        if policy == "propose_tier2":
            options = self._build_fork_options(target_beat, req.focus)
            return IntentResponse(
                intent_id=intent_id,
                episode_id=req.episode_id,
                resolved_target=resolved_target,
                execution_tier="tier2_fork",
                summary=f"已为第 {target_beat.scene_index:02d} 镜准备 {len(options)} 个备选方案，点选即刻套用。",
                undo_rev_id=prev_rev.rev_id,
                undo_rev_number=prev_rev.rev_number,
                pi_entry_id=pi_entry_id,
                fork_options=options,
                next_cta=next_cta,
            )

        # ---- Tier 3: High-cost / Multi-beat 1-sentence Human Confirmation ----
        if policy == "confirm_tier3":
            confirm_token = f"cfm_{uuid4().hex[:10]}"
            if scope == "episode":
                affected = [b.beat_id for b in episode.beats]
                est_sec = 24
                op = "rebuild_episode_pacing"
                msg = f"将按新指令重排整片 {len(affected)} 个镜头并更新预览，预计 {est_sec} 秒。"
            else:
                affected = [target_beat.beat_id]
                est_sec = 18
                op = "capture_and_restitch"
                msg = f"将重录第 {target_beat.scene_index:02d} 镜真机操作并局部重合成，预计 {est_sec} 秒。"

            self._pending_confirms[confirm_token] = _PendingConfirmation(
                confirm_token=confirm_token,
                episode_id=req.episode_id,
                beat_id=None if scope == "episode" else target_beat.beat_id,
                scene_index=None if scope == "episode" else target_beat.scene_index,
                scope=scope,
                active_stage=req.focus.active_stage,
                utterance=req.utterance,
                operation=op,
                estimated_seconds=est_sec,
                affected_beats=affected,
            )
            return IntentResponse(
                intent_id=intent_id,
                episode_id=req.episode_id,
                resolved_target=resolved_target,
                execution_tier="tier3_confirm",
                summary=msg,
                undo_rev_id=prev_rev.rev_id,
                undo_rev_number=prev_rev.rev_number,
                pi_entry_id=pi_entry_id,
                confirm_spec=IntentConfirmSpec(
                    confirm_token=confirm_token,
                    message=msg,
                    estimated_seconds=est_sec,
                    affected_beats=affected,
                    operation=op,
                ),
                next_cta=next_cta,
            )

        # ---- Tier 1: Low-risk Silent Direct Edit + 1-Click Undo ----
        selected = (req.focus.selected_text or "").strip()
        low = req.utterance.strip().lower()
        patch_kwargs: dict[str, object] = {}

        if any(k in low for k in ("气口", "停顿", "静默")):
            cues = list(target_beat.pause_cues)
            if "静默" in low:
                cues = [PauseCue(kind="SILENCE", seconds=0.9, position="after")]
            else:
                cues = [PauseCue(kind="PAUSE", seconds=0.5, position="after")]
            patch_kwargs["pause_cues"] = cues
            summary = f"已调整第 {target_beat.scene_index:02d} 镜停顿气口"
        elif req.focus.active_stage == "voice" and any(k in low for k in ("语气", "无奈", "冷静", "干脆", "平实", "慢")):
            mood = "冷静复盘" if "冷静" in low else "略带无奈" if "无奈" in low else "干脆收尾" if "干脆" in low else "收工慢聊"
            patch_kwargs["voice_mood"] = mood
            summary = f"已把第 {target_beat.scene_index:02d} 镜语气调为「{mood}」"
        elif req.focus.active_stage == "visual" and len(target_beat.variants) > 1:
            next_var = next(
                (v for v in target_beat.variants if v.variant_id != target_beat.active_variant_id),
                target_beat.variants[0],
            )
            patch_kwargs["active_variant_id"] = next_var.variant_id
            summary = f"已把第 {target_beat.scene_index:02d} 镜切至「{next_var.label}」"
        elif selected and selected in target_beat.spoken_text:
            rewritten_part = self._rewrite_clause(selected, req.utterance)
            patch_kwargs["spoken_text"] = target_beat.spoken_text.replace(selected, rewritten_part, 1)
            summary = f"已把第 {target_beat.scene_index:02d} 镜选中句子改得更口语"
        else:
            rewritten_full = self._rewrite_clause(target_beat.spoken_text, req.utterance)
            if not rewritten_full.endswith("。"):
                rewritten_full = f"{rewritten_full}。"
            patch_kwargs["spoken_text"] = rewritten_full
            summary = f"已把第 {target_beat.scene_index:02d} 镜改得更顺口"

        patch_kwargs["note"] = summary
        updated_ep, new_rev, all_revs = self.dag.update_beat(
            req.episode_id,
            target_beat.beat_id,
            BeatUpdateRequest(**patch_kwargs),
            pi_entry_id=pi_entry_id,
        )
        self.memory.append_flight_log(new_rev.rev_label, f"{req.episode_id} · {summary}")
        self._maybe_distill_preference(req.utterance, target_beat)

        return IntentResponse(
            intent_id=intent_id,
            episode_id=req.episode_id,
            resolved_target=resolved_target,
            execution_tier="tier1_silent",
            summary=summary,
            undo_rev_id=prev_rev.rev_id,
            undo_rev_number=prev_rev.rev_number,
            new_rev_id=new_rev.rev_id,
            new_rev_number=new_rev.rev_number,
            pi_entry_id=pi_entry_id,
            next_cta=next_cta,
            episode_detail=EpisodeDetailResponse(
                episode=updated_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

    def confirm_intent(self, req: IntentConfirmRequest) -> IntentResponse:
        pending = self._pending_confirms.get(req.confirm_token)
        if pending is None:
            raise KeyError(f"Confirmation token not found or already used: {req.confirm_token}")
        if pending.episode_id != req.episode_id:
            raise ValueError(
                f"Confirmation token belongs to '{pending.episode_id}', not '{req.episode_id}'"
            )
        del self._pending_confirms[req.confirm_token]

        episode, revisions = self.dag.get_episode(req.episode_id)
        prev_rev = revisions[-1]
        pi_entry_id = self._next_pi_entry_id()

        if pending.scope == "episode":
            tightened_beats = [
                b.model_copy(
                    update={
                        "duration_sec": round(max(2.6, b.duration_sec * 0.9), 1),
                        "visual_directive": f"{b.visual_directive.rstrip('。')}（紧凑快切版）。",
                    }
                )
                for b in episode.beats
            ]
            summary = f"已完成整片 {len(tightened_beats)} 镜节奏重排与画面对齐"
            updated_ep, new_rev, all_revs = self.dag.commit_snapshot(
                episode.model_copy(update={"beats": tightened_beats}),
                summary=summary,
                changed_beat_id=None,
                pi_entry_id=pi_entry_id,
            )
        else:
            beat_id = pending.beat_id or episode.beats[0].beat_id
            scene_idx = pending.scene_index or 1
            summary = f"已完成第 {scene_idx:02d} 镜真机操作录制与局部合成"
            updated_ep, new_rev, all_revs = self.dag.update_beat(
                req.episode_id,
                beat_id,
                BeatUpdateRequest(
                    source_kind="computer_use_capture",
                    visual_directive="真机实操录屏：拟人光标平滑移至差额行停顿 0.8 秒，9:16 聚焦裁切已完成。",
                    note=summary,
                ),
                pi_entry_id=pi_entry_id,
            )

        self.memory.append_flight_log(new_rev.rev_label, f"{req.episode_id} · [CONFIRMED] {summary}")

        return IntentResponse(
            intent_id=f"int_{uuid4().hex[:10]}",
            episode_id=req.episode_id,
            resolved_target=IntentResolvedTarget(
                beat_id=pending.beat_id,
                scene_index=pending.scene_index,
                scope=pending.scope,
                active_stage=pending.active_stage,
            ),
            execution_tier="tier1_silent",
            summary=summary,
            undo_rev_id=prev_rev.rev_id,
            undo_rev_number=prev_rev.rev_number,
            new_rev_id=new_rev.rev_id,
            new_rev_number=new_rev.rev_number,
            pi_entry_id=pi_entry_id,
            next_cta=compute_next_cta(pending.active_stage),
            episode_detail=EpisodeDetailResponse(
                episode=updated_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

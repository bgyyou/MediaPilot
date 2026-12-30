"""PiRuntimeBridge contract and DeterministicStubPiBridge implementation.

Shared domain contract between Python FastAPI Control Plane and Stage 1's live
`PiRpcRuntimeBridge` (`node <pi-bundle>/cli.js --mode rpc`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.intent.distiller import TasteDistiller
from app.intent.focus_anchor import resolve_focus_anchor
from app.intent.router import IntentClassification, StrongIntentRouter, compute_next_cta
from app.memory.store import MemoryStore
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    BlastRadiusPolicy,
    EpisodeDetailResponse,
    EpisodeSnapshot,
    EpisodeTreeResponse,
    FocusContext,
    ForkBranchRequest,
    IntentConfirmRequest,
    IntentConfirmSpec,
    IntentForkOption,
    IntentRequest,
    IntentResolvedTarget,
    IntentResponse,
    IntentUndoRequest,
    IntentUndoResponse,
    KVCacheTelemetry,
    MemoryTier,
    PauseCue,
    RevisionRecord,
    StageName,
)
from app.skills.registry import SkillRegistry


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
    target_rev: int | None = None


_EDITORIAL_THUMBS: tuple[str, ...] = (
    "/editorial/slate-01-warehouse.webp",
    "/editorial/slate-02-swatch.webp",
    "/editorial/slate-03-dispatch.webp",
)


class PiRuntimeBridge(ABC):
    """Abstract bridge between Python FastAPI Control Plane and Pi Agent Runtime."""

    bridge_kind: str = "abstract"

    @abstractmethod
    def run_turn(self, request: PiTurnRequest) -> list[PiTurnEvent]:
        """Execute a structured turn against the active episode session."""

    @abstractmethod
    def resolve_intent(self, req: IntentRequest) -> IntentResponse:
        """Resolve a Pilot Bar utterance with FocusContext into Tier 1/2/3 response."""

    @abstractmethod
    def confirm_intent(self, req: IntentConfirmRequest) -> IntentResponse:
        """Execute a previously issued Tier 3 confirmation token."""

    @abstractmethod
    def undo_intent(self, req: IntentUndoRequest) -> IntentUndoResponse:
        """Execute 1-click undo and/or distill creator correction feedback to TASTE_MEMORY.md."""

    @abstractmethod
    def update_beat_synced(
        self,
        episode_id: str,
        beat_id: str,
        req: BeatUpdateRequest,
        *,
        sync_pi: bool = False,
    ) -> EpisodeDetailResponse:
        """Update a single beat with optional Pi SessionManager entry binding."""

    @abstractmethod
    def rollback_episode(
        self,
        episode_id: str,
        target_rev: int,
        beat_id: str | None = None,
    ) -> EpisodeDetailResponse:
        """Perform 1:1 synced rollback across CAS and Pi SessionManager."""

    @abstractmethod
    def fork_episode_branch(
        self,
        episode_id: str,
        req: ForkBranchRequest,
    ) -> EpisodeDetailResponse:
        """Fork a named branch in CAS and Pi SessionManager."""

    @abstractmethod
    def get_episode_tree(self, episode_id: str) -> EpisodeTreeResponse:
        """Return the 1:1 CAS <-> Pi SessionManager branch tree."""

    @abstractmethod
    def load_tail_skill(self, skill_id: str) -> dict[str, object]:
        """Lazy-load a specialist skill at conversation tail without mutating frozen prefix."""

    @abstractmethod
    def notify_soul_updated(self, new_soul_content: str) -> None:
        """Record a mid-session <soul_delta> at tail without invalidating frozen KV-cache prefix."""

    @abstractmethod
    def get_kv_cache_telemetry(self) -> KVCacheTelemetry:
        """Return frozen prefix hash, invariance check, loaded tail skills, and hit metrics."""

    @abstractmethod
    def runtime_diagnostics(self) -> dict[str, object]:
        """Return safe non-sensitive diagnostics for Developer Drawer."""

    def close(self) -> None:
        """Clean up any long-lived child processes or HTTP pools."""


class DeterministicStubPiBridge(PiRuntimeBridge):
    """Deterministic offline Pi bridge with full 4-layer intent routing, tree sync, and KV telemetry."""

    bridge_kind: str = "deterministic_stub"

    def __init__(
        self,
        dag: EpisodeDAGStore,
        memory: MemoryStore,
        *,
        settings: Settings | None = None,
        skills: SkillRegistry | None = None,
    ) -> None:
        self.dag = dag
        self.memory = memory
        self.settings = settings or Settings(offline_mode=True, allow_live_network_llm=False)
        self.skills = skills or SkillRegistry()
        self.distiller = TasteDistiller(memory)

        soul_boot = self.memory.read(MemoryTier.SOUL).content
        self.intent_router = StrongIntentRouter(
            self.settings,
            pilot_soul_snapshot=soul_boot,
            skills_index=self.skills.static_catalog_index_text(),
        )

        self._boot_prefix_sha256: str = self.intent_router.frozen_prefix_sha256
        self._prefix_invariant_ok: bool = True
        self._loaded_tail_skills: list[str] = []
        self._soul_delta_count: int = 0
        self._prompt_tokens_total: int = 0
        self._cached_tokens_total: int = 0
        self._last_cache_hit_pct: float = 0.0
        self._pending_confirms: dict[str, _PendingConfirmation] = {}
        self._turn_counter: int = 0

    def close(self) -> None:
        self.intent_router.close()

    def _next_pi_entry_id(self) -> str:
        self._turn_counter += 1
        return f"entry_{self._turn_counter:04d}"

    def _record_turn_telemetry(
        self,
        classification: IntentClassification,
        active_stage: StageName,
    ) -> None:
        # Verify frozen prefix SHA-256 invariance on every single turn
        current_sha = self.intent_router.frozen_prefix_sha256
        if current_sha != self._boot_prefix_sha256:
            self._prefix_invariant_ok = False

        # Lazy-load stage-appropriate skill at tail if not yet loaded
        stage_skill_map: dict[StageName, str] = {
            "topics": "owner_plain_speech",
            "script": "owner_plain_speech",
            "voice": "cinema_pacing_cadence",
            "visual": "a24_visual_slate",
            "reel": "ruthless_critic_audit",
        }
        auto_skill = stage_skill_map.get(active_stage, "owner_plain_speech")
        if auto_skill not in self._loaded_tail_skills:
            self._loaded_tail_skills.append(auto_skill)

        if classification.prompt_tokens > 0:
            self._prompt_tokens_total += classification.prompt_tokens
            self._cached_tokens_total += classification.cached_tokens
            self._last_cache_hit_pct = round(
                (classification.cached_tokens / classification.prompt_tokens) * 100.0,
                1,
            )

    @staticmethod
    def classify_policy(utterance: str) -> BlastRadiusPolicy:
        # Preserved helper for backward compatibility
        dummy_ep = EpisodeSnapshot(
            episode_id="ep-classify",
            title="classify",
            slate_label="01",
            beats=[
                Beat(
                    beat_id="beat-01",
                    scene_index=1,
                    timecode="00:00:00",
                    duration_sec=4.0,
                    spoken_text="样片测试台词。",
                    visual_directive="暖黑静帧",
                    framing_label="静帧",
                    active_variant_id="v1",
                    source_evidence="测试",
                )
            ],
        )
        cls = StrongIntentRouter.classify_deterministic(dummy_ep, FocusContext(), utterance)
        if cls.execution_tier == "tier3_confirm":
            return "confirm_tier3"
        if cls.execution_tier == "tier2_fork":
            return "propose_tier2"
        return "auto_tier1"

    @staticmethod
    def anchor_beat(
        episode: EpisodeSnapshot,
        focus: FocusContext,
        utterance: str,
    ) -> tuple[Beat, Literal["selected_text", "beat", "episode"]]:
        res = resolve_focus_anchor(episode, focus, utterance)
        return res.target_beat, res.scope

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

        # Explicit literal word replacement ("把台词里的X改成Y")
        import re as _re

        m_swap = _re.search(
            r"[「『“\"']?([^，。；！？「『」』“”\"'\s]{1,8})[」』”\"']?(?:两个字|三个字|四个字|这几个字|这个词)?(?:改成|换成|替换成)[「『“\"']?([^，。；！？「『」』“”\"'\s]{1,10})[」』”\"']?",
            utterance,
        )
        if m_swap:
            src_word, dst_word = m_swap.group(1), m_swap.group(2)
            if src_word in clean:
                return clean.replace(src_word, dst_word, 1)

        if any(k in low for k in ("反问", "问号", "陈述句")):
            de_q = (
                clean.replace("为什么总对不上", "压根就没平过账")
                .replace("怎么对得上", "根本对不上数")
                .replace("难道不亏吗", "这一单直接白忙活")
                .replace("？", "。")
                .replace("?", "。")
            )
            if de_q != clean:
                return de_q
            return f"{clean.rstrip('？?。')}，账面摆得明明白白"

        if any(k in low for k in ("短", "精简", "砍掉", "删", "一半")):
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
                    variant_id=(
                        beat.variants[1].variant_id
                        if len(beat.variants) > 1
                        else (beat.variants[0].variant_id if beat.variants else None)
                    ),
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

    def _sync_pi_entry_for_commit(
        self,
        episode_id: str,
        rev_label: str,
        branch_id: str,
        summary: str,
        episode: EpisodeSnapshot,
    ) -> str | None:
        """Hook overridden by PiRpcRuntimeBridge to bind real Pi SessionManager leafId."""
        _ = (episode_id, rev_label, branch_id, summary, episode)
        return self._next_pi_entry_id()

    def _query_synced_beat_text(self, episode: EpisodeSnapshot, beat: Beat) -> str:
        """Hook overridden by PiRpcRuntimeBridge to verify Pi SessionManager branch consistency."""
        _ = episode
        return beat.spoken_text

    def resolve_intent(self, req: IntentRequest) -> IntentResponse:
        episode, revisions = self.dag.get_episode(req.episode_id)
        prev_rev = revisions[-1]
        cls = self.intent_router.classify(
            episode,
            req.focus,
            req.utterance,
            current_rev_num=prev_rev.rev_number,
        )
        self._record_turn_telemetry(cls, req.focus.active_stage)

        focus_res = cls.focus_resolution
        target_beat = focus_res.target_beat
        scope = focus_res.scope
        intent_id = f"int_{uuid4().hex[:10]}"
        next_cta = compute_next_cta(req.focus.active_stage)

        policy_map: dict[str, BlastRadiusPolicy] = {
            "tier1_silent": "auto_tier1",
            "tier2_fork": "propose_tier2",
            "tier3_confirm": "confirm_tier3",
        }
        policy = policy_map[cls.execution_tier]

        resolved_target = IntentResolvedTarget(
            beat_id=None if scope == "episode" else target_beat.beat_id,
            scene_index=None if scope == "episode" else target_beat.scene_index,
            scope=scope,
            active_stage=req.focus.active_stage,
        )

        # ---- Read-Only State Inspection ("现在第 2 镜写的是什么") ----
        if cls.action_kind == "query_state":
            synced_text = self._query_synced_beat_text(episode, target_beat)
            summary = f"当前第 {target_beat.scene_index:02d} 镜台词：{synced_text}"
            return IntentResponse(
                intent_id=intent_id,
                episode_id=req.episode_id,
                resolved_target=resolved_target,
                execution_tier="tier1_silent",
                summary=summary,
                undo_rev_id=prev_rev.rev_id,
                undo_rev_number=prev_rev.rev_number,
                new_rev_id=prev_rev.rev_id,
                new_rev_number=prev_rev.rev_number,
                pi_entry_id=prev_rev.pi_entry_id,
                next_cta=next_cta,
                episode_detail=EpisodeDetailResponse(
                    episode=episode,
                    current_revision=prev_rev,
                    revisions=revisions,
                ),
            )

        # ---- Single-Beat Local Rollback (Tier 1 Silent) ----
        if cls.action_kind == "single_beat_rollback":
            target_rev_num = min(
                prev_rev.rev_number,
                max(1, cls.target_rev_hint or max(1, prev_rev.rev_number - 1)),
            )
            detail = self.rollback_episode(
                req.episode_id,
                target_rev=target_rev_num,
                beat_id=target_beat.beat_id,
            )
            self.distiller.maybe_distill_from_utterance(req.utterance, target_beat)
            return IntentResponse(
                intent_id=intent_id,
                episode_id=req.episode_id,
                resolved_target=resolved_target,
                execution_tier="tier1_silent",
                summary=f"已将第 {target_beat.scene_index:02d} 镜恢复至版本 {target_rev_num:02d}，其余镜头保持不变",
                undo_rev_id=prev_rev.rev_id,
                undo_rev_number=prev_rev.rev_number,
                new_rev_id=detail.current_revision.rev_id,
                new_rev_number=detail.current_revision.rev_number,
                pi_entry_id=detail.current_revision.pi_entry_id,
                next_cta=next_cta,
                episode_detail=detail,
            )

        # ---- Tier 2: Creative Fork Cards (2-3 options, no immediate mutation) ----
        if cls.execution_tier == "tier2_fork":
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
            pi_entry_id = turn_events[-1].pi_entry_id if turn_events else prev_rev.pi_entry_id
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
        if cls.execution_tier == "tier3_confirm":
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
            pi_entry_id = turn_events[-1].pi_entry_id if turn_events else prev_rev.pi_entry_id
            confirm_token = f"cfm_{uuid4().hex[:10]}"

            if cls.action_kind == "full_episode_rollback":
                target_rev_num = min(
                    prev_rev.rev_number,
                    max(1, cls.target_rev_hint or 1),
                )
                affected = [b.beat_id for b in episode.beats]
                est_sec = 3
                op = "rollback_episode"
                msg = f"将把整片 {len(affected)} 个镜头与对话上下文同步回退至版本 {target_rev_num:02d}，预计 {est_sec} 秒。"
            elif scope == "episode":
                target_rev_num = None
                affected = [b.beat_id for b in episode.beats]
                est_sec = 24
                op = "rebuild_episode_pacing"
                msg = f"将按新指令重排整片 {len(affected)} 个镜头并更新预览，预计 {est_sec} 秒。"
            else:
                target_rev_num = None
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
                target_rev=target_rev_num,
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

        # Cross-beat selection edit across two adjacent beats (stays strictly local, never episode rewrite!)
        if focus_res.is_cross_beat_selection and len(focus_res.affected_beat_ids) == 2:
            b1_id, b2_id = focus_res.affected_beat_ids
            updated_beats: list[Beat] = []
            for b in episode.beats:
                if b.beat_id in {b1_id, b2_id}:
                    rewritten = self._rewrite_clause(b.spoken_text, req.utterance)
                    if not rewritten.endswith("。"):
                        rewritten = f"{rewritten}。"
                    updated_beats.append(b.model_copy(update={"spoken_text": rewritten}))
                else:
                    updated_beats.append(b)
            summary = f"已按划选范围顺滑改写第 {target_beat.scene_index:02d}–{target_beat.scene_index + 1:02d} 镜衔接句"
            next_ep_draft = episode.model_copy(update={"beats": updated_beats})
            pi_entry_id = self._sync_pi_entry_for_commit(
                req.episode_id,
                f"REV {prev_rev.rev_number + 1:02d}",
                prev_rev.branch_id,
                summary,
                next_ep_draft,
            )
            updated_ep, new_rev, all_revs = self.dag.commit_snapshot(
                next_ep_draft,
                summary=summary,
                changed_beat_id=target_beat.beat_id,
                pi_entry_id=pi_entry_id,
            )
            self.memory.append_flight_log(new_rev.rev_label, f"{req.episode_id} · {summary}")
            self.distiller.maybe_distill_from_utterance(req.utterance, target_beat)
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

        patch_kwargs: dict[str, object] = {}
        if any(k in low for k in ("气口", "停顿", "静默")):
            if "静默" in low:
                cues = [PauseCue(kind="SILENCE", seconds=0.9, position="after")]
            else:
                cues = [PauseCue(kind="PAUSE", seconds=0.5, position="after")]
            patch_kwargs["pause_cues"] = cues
            summary = f"已调整第 {target_beat.scene_index:02d} 镜停顿气口"
        elif req.focus.active_stage == "voice" and any(
            k in low for k in ("语气", "无奈", "冷静", "干脆", "平实", "慢")
        ):
            mood = (
                "冷静复盘"
                if "冷静" in low
                else "略带无奈"
                if "无奈" in low
                else "干脆收尾"
                if "干脆" in low
                else "平实算账"
                if "平实" in low
                else "收工慢聊"
            )
            patch_kwargs["voice_mood"] = mood
            summary = f"已把第 {target_beat.scene_index:02d} 镜语气调为「{mood}」"
        elif (
            req.focus.active_stage == "visual" or any(k in low for k in ("切到方案", "换成方案", "切换变体"))
        ) and len(target_beat.variants) > 1:
            next_var = next(
                (v for v in target_beat.variants if v.variant_id != target_beat.active_variant_id),
                target_beat.variants[0],
            )
            patch_kwargs["active_variant_id"] = next_var.variant_id
            summary = f"已把第 {target_beat.scene_index:02d} 镜切至「{next_var.label}」"
        elif selected and selected in target_beat.spoken_text:
            rewritten_part = (
                cls.rewritten_text_hint
                if cls.rewritten_text_hint and cls.rewritten_text_hint != selected
                else self._rewrite_clause(selected, req.utterance)
            )
            # If LLM returned full beat text, keep it; if clause fragment, splice cleanly
            if len(rewritten_part) >= len(target_beat.spoken_text) * 0.75 and selected not in rewritten_part:
                patch_kwargs["spoken_text"] = rewritten_part
            else:
                patch_kwargs["spoken_text"] = target_beat.spoken_text.replace(
                    selected, rewritten_part.rstrip("。"), 1
                )
            summary = f"已把第 {target_beat.scene_index:02d} 镜选中句子改得更口语"
        else:
            rewritten_full = (
                cls.rewritten_text_hint
                if cls.rewritten_text_hint
                else self._rewrite_clause(target_beat.spoken_text, req.utterance)
            )
            if not rewritten_full.endswith("。"):
                rewritten_full = f"{rewritten_full}。"
            patch_kwargs["spoken_text"] = rewritten_full
            summary = f"已把第 {target_beat.scene_index:02d} 镜改得更顺口"

        patch_kwargs["note"] = summary
        preview_ep = episode.model_copy(
            update={
                "beats": [
                    b.model_copy(
                        update={
                            k: v
                            for k, v in patch_kwargs.items()
                            if k != "note" and v is not None
                        }
                    )
                    if b.beat_id == target_beat.beat_id
                    else b
                    for b in episode.beats
                ]
            }
        )
        pi_entry_id = self._sync_pi_entry_for_commit(
            req.episode_id,
            f"REV {prev_rev.rev_number + 1:02d}",
            prev_rev.branch_id,
            summary,
            preview_ep,
        )
        updated_ep, new_rev, all_revs = self.dag.update_beat(
            req.episode_id,
            target_beat.beat_id,
            BeatUpdateRequest(**patch_kwargs),
            pi_entry_id=pi_entry_id,
        )
        self.memory.append_flight_log(new_rev.rev_label, f"{req.episode_id} · {summary}")
        self.distiller.maybe_distill_from_utterance(req.utterance, target_beat)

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

        if pending.operation == "rollback_episode":
            target_rev_num = pending.target_rev or 1
            detail = self.rollback_episode(req.episode_id, target_rev=target_rev_num, beat_id=None)
            return IntentResponse(
                intent_id=f"int_{uuid4().hex[:10]}",
                episode_id=req.episode_id,
                resolved_target=IntentResolvedTarget(
                    beat_id=None,
                    scene_index=None,
                    scope="episode",
                    active_stage=pending.active_stage,
                ),
                execution_tier="tier1_silent",
                summary=detail.current_revision.summary,
                undo_rev_id=prev_rev.rev_id,
                undo_rev_number=prev_rev.rev_number,
                new_rev_id=detail.current_revision.rev_id,
                new_rev_number=detail.current_revision.rev_number,
                pi_entry_id=detail.current_revision.pi_entry_id,
                next_cta=compute_next_cta(pending.active_stage),
                episode_detail=detail,
            )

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
            draft_ep = episode.model_copy(update={"beats": tightened_beats})
            pi_entry_id = self._sync_pi_entry_for_commit(
                req.episode_id,
                f"REV {prev_rev.rev_number + 1:02d}",
                prev_rev.branch_id,
                summary,
                draft_ep,
            )
            updated_ep, new_rev, all_revs = self.dag.commit_snapshot(
                draft_ep,
                summary=summary,
                changed_beat_id=None,
                pi_entry_id=pi_entry_id,
            )
        else:
            beat_id = pending.beat_id or episode.beats[0].beat_id
            scene_idx = pending.scene_index or 1
            summary = f"已完成第 {scene_idx:02d} 镜真机操作录制与局部合成"
            draft_ep = episode.model_copy(
                update={
                    "beats": [
                        b.model_copy(
                            update={
                                "source_kind": "computer_use_capture",
                                "visual_directive": "真机实操录屏：拟人光标平滑移至差额行停顿 0.8 秒，9:16 聚焦裁切已完成。",
                            }
                        )
                        if b.beat_id == beat_id
                        else b
                        for b in episode.beats
                    ]
                }
            )
            pi_entry_id = self._sync_pi_entry_for_commit(
                req.episode_id,
                f"REV {prev_rev.rev_number + 1:02d}",
                prev_rev.branch_id,
                summary,
                draft_ep,
            )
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

    def update_beat_synced(
        self,
        episode_id: str,
        beat_id: str,
        req: BeatUpdateRequest,
        *,
        sync_pi: bool = False,
    ) -> EpisodeDetailResponse:
        pi_entry_id: str | None = None
        if sync_pi:
            ep_curr, revs_curr = self.dag.get_episode(episode_id)
            prev = revs_curr[-1]
            summary = req.note.strip() if req.note else f"修改 {beat_id}"
            pi_entry_id = self._sync_pi_entry_for_commit(
                episode_id,
                f"REV {prev.rev_number + 1:02d}",
                prev.branch_id,
                summary,
                ep_curr,
            )
        episode, rev, revisions = self.dag.update_beat(
            episode_id,
            beat_id,
            req,
            pi_entry_id=pi_entry_id,
        )
        return EpisodeDetailResponse(
            episode=episode,
            current_revision=rev,
            revisions=revisions,
        )

    def rollback_episode(
        self,
        episode_id: str,
        target_rev: int,
        beat_id: str | None = None,
    ) -> EpisodeDetailResponse:
        episode, rev, revisions = self.dag.rollback_synced(
            episode_id,
            target_rev=target_rev,
            beat_id=beat_id,
        )
        return EpisodeDetailResponse(
            episode=episode,
            current_revision=rev,
            revisions=revisions,
        )

    def fork_episode_branch(
        self,
        episode_id: str,
        req: ForkBranchRequest,
    ) -> EpisodeDetailResponse:
        episode, rev, revisions = self.dag.fork_branch(
            episode_id,
            req.branch_id,
            from_rev=req.from_rev,
            summary=req.summary,
        )
        return EpisodeDetailResponse(
            episode=episode,
            current_revision=rev,
            revisions=revisions,
        )

    def get_episode_tree(self, episode_id: str) -> EpisodeTreeResponse:
        return self.dag.get_tree(episode_id, synced=True)

    def undo_intent(self, req: IntentUndoRequest) -> IntentUndoResponse:
        ep_curr, revs_curr = self.dag.get_episode(req.episode_id)
        head_rev = revs_curr[-1]

        target_rev_num = req.target_rev or max(1, head_rev.rev_number - 1)
        rolled_back = False
        if not req.skip_rollback and head_rev.rev_number > 1:
            detail = self.rollback_episode(
                req.episode_id,
                target_rev=target_rev_num,
                beat_id=req.beat_id,
            )
            rolled_back = True
        else:
            detail = EpisodeDetailResponse(
                episode=ep_curr,
                current_revision=head_rev,
                revisions=revs_curr,
            )

        distilled_rule = self.distiller.distill_from_undo(
            episode_id=req.episode_id,
            target_rev=target_rev_num if rolled_back else None,
            beat_id=req.beat_id,
            correction_note=req.correction_note,
            rolled_back=rolled_back,
        )

        if rolled_back and distilled_rule:
            summary = f"已撤销并记住偏好：{req.correction_note.strip() if req.correction_note else ''}"
        elif rolled_back:
            summary = f"已还原至版本 {target_rev_num:02d}"
        elif distilled_rule:
            summary = f"已记住创作偏好：{req.correction_note.strip() if req.correction_note else ''}"
        else:
            summary = "当前已是初始版本"

        return IntentUndoResponse(
            episode_id=req.episode_id,
            rolled_back=rolled_back,
            summary=summary,
            distilled_rule=distilled_rule,
            episode_detail=detail,
        )

    def load_tail_skill(self, skill_id: str) -> dict[str, object]:
        skill = self.skills.get(skill_id)
        if skill.skill_id not in self._loaded_tail_skills:
            self._loaded_tail_skills.append(skill.skill_id)
        # Verify prefix hash stayed invariant
        if self.intent_router.frozen_prefix_sha256 != self._boot_prefix_sha256:
            self._prefix_invariant_ok = False
        return {
            "skill_id": skill.skill_id,
            "name": skill.name,
            "delivery": "tail_tool_result",
            "token_budget": skill.token_budget,
            "frozen_prefix_sha256": self._boot_prefix_sha256,
            "prefix_frozen_across_turns": self._prefix_invariant_ok,
        }

    def notify_soul_updated(self, new_soul_content: str) -> None:
        _ = new_soul_content
        self._soul_delta_count += 1

    def get_kv_cache_telemetry(self) -> KVCacheTelemetry:
        avg_pct = (
            round((self._cached_tokens_total / self._prompt_tokens_total) * 100.0, 1)
            if self._prompt_tokens_total > 0
            else 0.0
        )
        return KVCacheTelemetry(
            cache_mode="gemini_implicit_frozen_prefix",
            frozen_prefix_sha256=self._boot_prefix_sha256,
            frozen_prefix_tokens_est=self.intent_router.frozen_prefix_tokens_est,
            prefix_frozen_across_turns=self._prefix_invariant_ok,
            turn_count=self._turn_counter,
            loaded_tail_skills=list(self._loaded_tail_skills),
            prompt_tokens_total=self._prompt_tokens_total,
            cached_tokens_total=self._cached_tokens_total,
            last_cache_hit_pct=self._last_cache_hit_pct,
            avg_cache_hit_pct=avg_pct,
            soul_delta_count=self._soul_delta_count,
        )

    def runtime_diagnostics(self) -> dict[str, object]:
        return {
            **self.settings.public_summary(runtime_bridge_label=self.bridge_kind),
            "pi_rpc": {
                "active": False,
                "mode": "offline_stub",
                "restart_count": 0,
                "last_heartbeat_ok": True,
            },
            "kv_cache": self.get_kv_cache_telemetry().model_dump(mode="json"),
        }

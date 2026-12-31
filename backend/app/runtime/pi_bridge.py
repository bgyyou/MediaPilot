"""PiRuntimeBridge contract and DeterministicStubPiBridge implementation.

Shared domain contract between Python FastAPI Control Plane and Stage 1's live
`PiRpcRuntimeBridge` (`node <pi-bundle>/cli.js --mode rpc`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

if TYPE_CHECKING:
    from app.visual.factory import VisualAssetFactory

from pydantic import BaseModel, Field

from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.intent.distiller import TasteDistiller
from app.intent.focus_anchor import resolve_focus_anchor
from app.intent.router import IntentClassification, StrongIntentRouter, compute_next_cta
from app.memory.store import MemoryStore
from app.runtime.director_session import PilotDirectorSession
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
    def sync_external_commit(
        self,
        episode_id: str,
        rev: RevisionRecord,
        episode: EpisodeSnapshot,
    ) -> RevisionRecord:
        """Bind a Pi SessionManager leafId onto an already-committed DAG revision when active."""
        entry_id = self._sync_pi_entry_for_commit(
            episode_id,
            rev.rev_label,
            rev.branch_id,
            rev.summary,
            episode,
        )
        if entry_id and rev.pi_entry_id != entry_id:
            return self.dag.bind_pi_entry_id(episode_id, rev.rev_number, entry_id)
        return rev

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
    def run_director_turn(
        self,
        prompt: str,
        *,
        tail_skill_id: str | None = None,
    ) -> dict[str, object]:
        """Execute a multi-turn Director session step against the >= 4,096-tok frozen prefix."""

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
        self.intent_router = StrongIntentRouter(self.settings)
        self.director_session = PilotDirectorSession(
            settings=self.settings,
            skills=self.skills,
            pilot_soul_snapshot=soul_boot,
        )

        self._boot_prefix_sha256: str = self.director_session.director_prefix_sha256
        self._pending_confirms: dict[str, _PendingConfirmation] = {}
        self._turn_counter: int = 0
        self.visual_factory: VisualAssetFactory | None = None

    def attach_visual_factory(self, visual_factory: VisualAssetFactory) -> None:
        self.visual_factory = visual_factory

    def close(self) -> None:
        self.intent_router.close()
        self.director_session.close()

    def _next_pi_entry_id(self) -> str:
        self._turn_counter += 1
        return f"entry_{self._turn_counter:04d}"

    def _record_turn_telemetry(
        self,
        classification: IntentClassification,
        active_stage: StageName,
    ) -> None:
        _ = classification
        # Lazy-load stage-appropriate skill at tail of Director session if not yet loaded
        stage_skill_map: dict[StageName, str] = {
            "topics": "owner_plain_speech",
            "script": "owner_plain_speech",
            "voice": "cinema_pacing_cadence",
            "visual": "a24_visual_slate",
            "reel": "ruthless_critic_audit",
        }
        auto_skill = stage_skill_map.get(active_stage, "owner_plain_speech")
        if auto_skill not in self.director_session.loaded_tail_skills:
            self.director_session.append_tail_skill(auto_skill)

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

        # Default: candid boss plain speech ("说人话" / "大白话" / "口语" / compliance scrub)
        from app.compliance.plain_rewriter import CORPORATE_ENGINEERING_JARGON_REPLACEMENTS
        from app.compliance.redline_scanner import RedlineScanner

        scrubbed = RedlineScanner().scan_text(clean).safe_patched_text
        for buzz, plain in CORPORATE_ENGINEERING_JARGON_REPLACEMENTS:
            if buzz in scrubbed:
                scrubbed = scrubbed.replace(buzz, plain)
        if scrubbed != clean:
            return scrubbed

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
        utterance: str = "",
    ) -> list[IntentForkOption]:
        selected = (focus.selected_text or "").strip()
        idx_str = f"{beat.scene_index:02d}"
        wants_two = any(tok in utterance for tok in ("两个", "2个", "两种", "两套", "二选一"))

        if focus.active_stage == "visual" or "画面" in utterance:
            cards = [
                IntentForkOption(
                    option_id="opt_visual_a",
                    title="方案 A · 三单对照电影动效",
                    preview_text=f"第 {idx_str} 镜采用 3D 景深三方单据对照与差额动态跳数。",
                    visual_directive="实景底图叠三方单据对照与差额动态计数，朱砂红细线标出差额行。",
                    variant_id=beat.variants[0].variant_id if beat.variants else None,
                    thumbnail_url=beat.visual_thumb_url or _EDITORIAL_THUMBS[0],
                    source_kind="hyperframes_motion",
                    template_id="ledger_comparison_split",
                ),
                IntentForkOption(
                    option_id="opt_visual_b",
                    title="方案 B · 深夜走纸光影动效",
                    preview_text=f"第 {idx_str} 镜采用景深走纸流水带与暖调光影扫掠，标红异常行。",
                    visual_directive="暗房走纸核单流水带配光束扫掠转场，突出尾数不符。",
                    variant_id=(
                        beat.variants[1].variant_id
                        if len(beat.variants) > 1
                        else (beat.variants[0].variant_id if beat.variants else None)
                    ),
                    thumbnail_url=_EDITORIAL_THUMBS[1],
                    source_kind="hyperframes_motion",
                    template_id="depth_parallax_receipt_reveal",
                ),
                IntentForkOption(
                    option_id="opt_visual_c",
                    title="方案 C · 实景静帧镜头慢推",
                    preview_text=f"第 {idx_str} 镜采用暖黑电影实景底图配缓慢推镜与衬线主标题。",
                    visual_directive="大面积暖黑实景静帧配缓慢镜头推近与单行象牙白衬线标题。",
                    variant_id=beat.variants[-1].variant_id if beat.variants else None,
                    thumbnail_url=_EDITORIAL_THUMBS[2],
                    source_kind="ai_image_still",
                    template_id=None,
                ),
            ]
            return cards[:2] if wants_two else cards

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
            options = self._build_fork_options(target_beat, req.focus, req.utterance)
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
            elif any(k in req.utterance.lower() for k in ("生视频", "ai视频", "ai 视频", "实景视频")):
                target_rev_num = None
                affected = [target_beat.beat_id]
                est_sec = 20
                op = "render_ai_video"
                msg = f"将为第 {target_beat.scene_index:02d} 镜生成动态镜头并局部重合成，预计 {est_sec} 秒。"
            elif any(k in req.utterance for k in ("动效", "对比", "走纸", "重渲", "重新渲染")) and not any(
                k in req.utterance for k in ("录屏", "真机", "重录")
            ):
                target_rev_num = None
                affected = [target_beat.beat_id]
                est_sec = 16
                op = "render_hyperframes_motion"
                msg = f"将为第 {target_beat.scene_index:02d} 镜合成电影动效画面并更新预览，预计 {est_sec} 秒。"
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
            if pending.operation == "render_hyperframes_motion":
                target_kind: Literal["computer_use_capture", "hyperframes_motion", "ai_video_clip"] = "hyperframes_motion"
                tpl_id: Literal["ledger_comparison_split", "depth_parallax_receipt_reveal", "kinetic_proof_verdict_slate"] = (
                    "depth_parallax_receipt_reveal"
                    if "走纸" in pending.utterance
                    else (
                        "kinetic_proof_verdict_slate"
                        if any(k in pending.utterance for k in ("准星", "定格", "收口"))
                        else "ledger_comparison_split"
                    )
                )
                directive = "电影动效：实景底图叠 3D 景深单据对照与差额动态跳数，安全区大白话字幕已完成合成。"
                summary = f"已完成第 {scene_idx:02d} 镜电影动效合成与预览更新"
            elif pending.operation == "render_ai_video":
                target_kind = "ai_video_clip"
                tpl_id = "ledger_comparison_split"
                directive = "AI 镜头：暖黑暗房影调动态片段已完成 9:16 竖屏 30fps 校准入库。"
                summary = f"已完成第 {scene_idx:02d} 镜动态镜头合成与预览更新"
            else:
                target_kind = "computer_use_capture"
                tpl_id = "ledger_comparison_split"
                directive = "真机实操录屏：拟人光标平滑移至差额行停顿 0.8 秒，9:16 聚焦裁切已完成。"
                summary = f"已完成第 {scene_idx:02d} 镜真机操作录制与局部合成"

            if self.visual_factory is not None:
                from app.visual.factory import BeatVisualRenderRequest

                # Use fast deterministic mode under stub/offline settings; live render when live mode is active
                render_res = self.visual_factory.render_beat_visual(
                    req.episode_id,
                    beat_id,
                    BeatVisualRenderRequest(
                        source_kind=target_kind,
                        template_id=tpl_id if target_kind == "hyperframes_motion" else None,
                        visual_directive=directive,
                        mode="auto",
                    ),
                )
                updated_ep = render_res.episode_detail.episode
                new_rev = render_res.episode_detail.current_revision
                pi_entry_id = self._sync_pi_entry_for_commit(
                    req.episode_id,
                    new_rev.rev_label,
                    new_rev.branch_id,
                    summary,
                    updated_ep,
                )
                if pi_entry_id and new_rev.pi_entry_id != pi_entry_id:
                    new_rev = self.dag.bind_pi_entry_id(req.episode_id, new_rev.rev_number, pi_entry_id)
                _, all_revs = self.dag.get_episode(req.episode_id)
            else:
                draft_ep = episode.model_copy(
                    update={
                        "beats": [
                            b.model_copy(
                                update={
                                    "source_kind": target_kind,
                                    "visual_directive": directive,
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
                        source_kind=target_kind,
                        visual_directive=directive,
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

    def sync_external_commit(
        self,
        episode_id: str,
        rev: RevisionRecord,
        episode: EpisodeSnapshot,
    ) -> RevisionRecord:
        """Bind a Pi SessionManager leafId onto an already-committed DAG revision when active."""
        entry_id = self._sync_pi_entry_for_commit(
            episode_id,
            rev.rev_label,
            rev.branch_id,
            rev.summary,
            episode,
        )
        if entry_id and rev.pi_entry_id != entry_id:
            return self.dag.bind_pi_entry_id(episode_id, rev.rev_number, entry_id)
        return rev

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
        return self.director_session.append_tail_skill(skill_id)

    def run_director_turn(
        self,
        prompt: str,
        *,
        tail_skill_id: str | None = None,
    ) -> dict[str, object]:
        if self.settings.has_live_llm:
            rec = self.director_session.run_live_turn(prompt, tail_skill_id=tail_skill_id)
            return {
                "mode": "live",
                "turn_index": rec.turn_index,
                "model": rec.model,
                "latency_ms": rec.latency_ms,
                "prompt_tokens": rec.prompt_tokens,
                "cached_tokens": rec.cached_tokens,
                "cache_hit_pct": rec.cache_hit_pct,
                "prefix_sha256": rec.prefix_sha256_after,
                "prefix_immutable": rec.prefix_immutable,
                "loaded_tail_skills": rec.loaded_tail_skills,
                "reply_preview": rec.reply_preview,
            }
        if tail_skill_id:
            self.director_session.append_tail_skill(tail_skill_id)
        self._turn_counter += 1
        return {
            "mode": "deterministic_offline",
            "turn_index": self._turn_counter,
            "model": "deterministic_stub",
            "latency_ms": 0.1,
            "prompt_tokens": 0,
            "cached_tokens": 0,
            "cache_hit_pct": 0.0,
            "prefix_sha256": self.director_session.director_prefix_sha256,
            "prefix_immutable": self.director_session.prefix_immutable,
            "loaded_tail_skills": self.director_session.loaded_tail_skills,
            "reply_preview": "离线模式已追加尾部技能并保持导演前缀不变。",
        }

    def notify_soul_updated(self, new_soul_content: str) -> None:
        self.director_session.append_soul_delta(new_soul_content)

    def get_kv_cache_telemetry(self) -> KVCacheTelemetry:
        ds = self.director_session.telemetry_summary()
        live_turns = int(ds["turn_count"])  # type: ignore[arg-type]
        return KVCacheTelemetry(
            cache_mode="scheme_b_dual_pipeline_implicit",
            router_prefix_sha256=self.intent_router.router_prefix_sha256,
            router_prefix_tokens_est=self.intent_router.router_prefix_tokens_est,
            router_live_calls=self.intent_router.live_calls_total,
            router_active_model=self.intent_router.active_live_model,
            frozen_prefix_sha256=str(ds["director_prefix_sha256"]),
            frozen_prefix_tokens_est=int(ds["director_prefix_tokens_est"]),  # type: ignore[arg-type]
            prefix_frozen_across_turns=bool(ds["prefix_sha256_immutable"]),
            turn_count=live_turns if live_turns > 0 else self._turn_counter,
            loaded_tail_skills=list(ds["loaded_tail_skills"]),  # type: ignore[arg-type]
            prompt_tokens_total=int(ds["prompt_tokens_total"]),  # type: ignore[arg-type]
            cached_tokens_total=int(ds["cached_tokens_total"]),  # type: ignore[arg-type]
            last_cache_hit_pct=float(ds["last_cache_hit_pct"]),  # type: ignore[arg-type]
            avg_cache_hit_pct=float(ds["avg_cache_hit_pct"]),  # type: ignore[arg-type]
            soul_delta_count=int(ds["soul_delta_count"]),  # type: ignore[arg-type]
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

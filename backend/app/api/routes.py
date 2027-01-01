"""REST & SSE routes for MediaPilot Control Plane."""

from __future__ import annotations

import asyncio
import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.agents.director import PilotDirector
from app.agents.specialists import SPECIALIST_REGISTRY
from app.audio.voice_engine import (
    BeatSynthesisResponse,
    BeatSynthesizeRequest,
    EpisodeSynthesisResponse,
    EpisodeSynthesizeAllRequest,
    VoiceCapsuleEngine,
    VoiceEnrollRequest,
    VoiceProfile,
)
from app.compliance.plain_rewriter import (
    BossPlainSpeechRewriter,
    ScriptRewriteRequest,
    ScriptRewriteResponse,
)
from app.compliance.redline_scanner import (
    ComplianceScanRequest,
    ComplianceScanResponse,
    RedlineScanner,
)
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.dna.extractor import StyleDnaExtractor
from app.knowledge.domain_pack import (
    DomainPackBundle,
    DomainPackCreateRequest,
    DomainPackImportRequest,
    DomainPackManager,
    DomainPackManifest,
)
from app.knowledge.lightrag_index import (
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
    KnowledgeVaultIndex,
)
from app.knowledge.parent_store import (
    KnowledgeCategory,
    ParentDocument,
    ParentFeedbackRequest,
    ParentIngestRequest,
    ParentStore,
)
from app.knowledge.topic_generator import (
    TopicGenerateRequest,
    TopicGenerateResponse,
    TopicSlateGenerator,
)
from app.knowledge.triage import BatchTriageReport, ViralBatchTriageEngine
from app.memory.store import MemoryStore
from app.render.critic import run_ruthless_critic_audit
from app.render.stitcher import (
    SegmentStitcher,
    measure_mp4_audio_loudness,
    measure_silence_dead_zones,
)
from app.runtime.pi_bridge import PiRuntimeBridge
from app.runtime.pi_rpc_bridge import PiRpcRuntimeBridge
from app.trends.adapters import (
    PlatformChannelStatus,
    TrendAdapterRegistry,
    TrendFetchRequest,
    TrendItem,
)
from app.visual.factory import (
    VISUAL_CHANNEL_LABELS_ZH,
    BeatVisualRenderRequest,
    BeatVisualRenderResponse,
    UserFootageUploadRequest,
    VisualAssetFactory,
    VisualChannelInfo,
    VisualForkProposeRequest,
    VisualForkProposeResponse,
    list_visual_channels,
)
from app.schemas import (
    BeatCreateRequest,
    BeatsReorderRequest,
    BeatUpdateRequest,
    DirectorTurnRequest,
    EpisodeCreativeProfileRequest,
    EpisodeDetailResponse,
    EpisodeProposal,
    EpisodeSnapshot,
    EpisodeTreeResponse,
    ExportArtifact,
    ExportRequest,
    ExportResponse,
    ExportRollbackRequest,
    ExportRollbackResponse,
    FlightPlan,
    FlightPlanActionRequest,
    ForkBranchRequest,
    HotfixRequest,
    HotfixResponse,
    IntentConfirmRequest,
    IntentRequest,
    IntentResponse,
    IntentUndoRequest,
    IntentUndoResponse,
    MemoryDistillRequest,
    MemoryDocument,
    MemoryTier,
    MemoryUpdateRequest,
    RevisionRecord,
    RollbackRequest,
    SkillDefinition,
    SkillInjectionResult,
    SkillResolveRequest,
    SpecialistArtifact,
    SpecialistRequest,
    StyleDnaApplyRequest,
    StyleDnaApplyResponse,
    StyleDnaProfile,
    VaultAmmoItem,
    VaultResponse,
    VaultStyleDna,
    VaultVoicePersona,
    utc_now_iso,
)
from app.skills.registry import SkillRegistry


class TriageBatchRequest(BaseModel):
    items: list[dict[str, Any]] = Field(..., min_length=1)
    persist: bool = True


@dataclass
class StudioState:
    settings: Settings
    memory: MemoryStore
    dag: EpisodeDAGStore
    skills: SkillRegistry
    director: PilotDirector
    pi_bridge: PiRuntimeBridge
    parent_store: ParentStore
    pack_manager: DomainPackManager
    triage_engine: ViralBatchTriageEngine
    vault_index: KnowledgeVaultIndex
    trend_registry: TrendAdapterRegistry
    topic_generator: TopicSlateGenerator
    redline_scanner: RedlineScanner
    plain_rewriter: BossPlainSpeechRewriter
    voice_engine: VoiceCapsuleEngine
    visual_factory: VisualAssetFactory
    style_dna_extractor: StyleDnaExtractor
    stitcher: SegmentStitcher | None = None
    events: deque[dict[str, object]] = field(default_factory=lambda: deque(maxlen=64))

    def emit(self, event_type: str, payload: dict[str, object]) -> None:
        self.events.append(
            {
                "event": event_type,
                "timestamp": utc_now_iso(),
                "payload": payload,
            }
        )


def _build_vault(settings: Settings) -> VaultResponse:
    return VaultResponse(
        voice_personas=[
            VaultVoicePersona(
                persona_id="voice-founder-calm",
                name="陈老板 · 仓库收工声线",
                cadence="语速偏慢 · 转折前留 0.4s 气口 · 零播音腔",
                provider=settings.tts_provider,
                sample_quote="做外贸做批发，利润本来就薄，少算清一笔杂费，这一柜就算白跑。",
                lufs_profile="-14.0 LUFS · 48kHz MONO",
            ),
            VaultVoicePersona(
                persona_id="voice-editorial-narrator",
                name="暗房纪录片旁白",
                cadence="克制冷峻 · 停顿明确 · 适配衬线字幕卡",
                provider=settings.tts_provider,
                sample_quote="三张纸从来没对上过。静默九百毫秒，看清差额所在。",
                lufs_profile="-14.0 LUFS · 48kHz MONO",
            ),
            VaultVoicePersona(
                persona_id="voice-fde-crisp",
                name="一线交付顾问 · 实操复盘声线",
                cadence="干脆利落 · 重点数字前轻停 0.3s",
                provider=settings.tts_provider,
                sample_quote="谁改过数量、差了几箱、差在哪张单，三分钟全摆在台面上。",
                lufs_profile="-14.0 LUFS · 48kHz MONO",
            ),
        ],
        style_dna_packs=[
            VaultStyleDna(
                dna_id="dna-a24-ledger-01",
                name="暖黑暗房账本（默认画面配方）",
                origin="MediaPilot Design Constitution v2.0",
                avg_shot_sec=4.5,
                palette_summary="#0A0A09 暖黑画布 · #F4F1EA 档案象牙白 · #D9381E 单点信号红",
                typography_note="衬线标题 + 无衬线老板口播正文 + 极简时间码",
                status="active",
            ),
            VaultStyleDna(
                dna_id="dna-ref-film-slot",
                name="参考短视频节奏提取配方",
                origin="选题页参考片投片槽",
                avg_shot_sec=3.1,
                palette_summary="Stage 6 拖入本地参考 MP4 自动逆向镜头长度与字幕比例",
                typography_note="自动测量呼吸停顿分布、切镜频率与开场钩子占比",
                status="v0.3_extractable",
            ),
        ],
        ammo_lattice=[
            VaultAmmoItem(
                ammo_id="AMMO-01",
                label="402 号装箱单与码头出库回执差异记录",
                source_type="交付案例",
                trace_ref="装箱单 #402",
                excerpt="工厂手写 620 箱，货代水单实装 572 箱，群内临时改数 +48 箱未同步表头。",
                verified=True,
            ),
            VaultAmmoItem(
                ammo_id="AMMO-02",
                label="19 号工厂打样色卡与多版报价单冲突复盘",
                source_type="老板原话",
                trace_ref="打样记录 #19",
                excerpt="文件名同为「最终版」的三份报价单导致车间按两周前旧工艺发样 12 箱。",
                verified=True,
            ),
            VaultAmmoItem(
                ammo_id="AMMO-03",
                label="批发档口旺季日发 80 票散货核单记录",
                source_type="交付案例",
                trace_ref="晚班流水 #80",
                excerpt="月末人工荧光笔逐行核单至凌晨一点十四分；错抄一位运单号引发老客流失。",
                verified=True,
            ),
        ],
    )


def create_router(state: StudioState) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    # ---- Memory (WorkBuddy 3-Tier Explicit Markdown) ----
    @router.get("/memory", response_model=list[MemoryDocument])
    def list_memory() -> list[MemoryDocument]:
        return state.memory.read_all()

    @router.get("/memory/{tier}", response_model=MemoryDocument)
    def read_memory_tier(tier: MemoryTier) -> MemoryDocument:
        return state.memory.read(tier)

    @router.put("/memory/{tier}", response_model=MemoryDocument)
    def update_memory_tier(tier: MemoryTier, req: MemoryUpdateRequest) -> MemoryDocument:
        doc = state.memory.write(tier, req.content)
        if tier == MemoryTier.SOUL:
            state.pi_bridge.notify_soul_updated(req.content)
        state.emit("memory_updated", {"tier": tier.value, "filename": doc.filename})
        return doc

    @router.post("/memory/distill", response_model=list[MemoryDocument])
    def distill_memory(req: MemoryDistillRequest) -> list[MemoryDocument]:
        docs = state.memory.distill(req.summary, taste_rule=req.taste_rule)
        state.emit("memory_distilled", {"summary": req.summary})
        return docs

    # ---- 4-Layer Strong Intent Router + Undo Distillation ----
    @router.post("/intent", response_model=IntentResponse)
    def handle_intent(req: IntentRequest) -> IntentResponse:
        try:
            res = state.pi_bridge.resolve_intent(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "intent_resolved",
            {
                "intent_id": res.intent_id,
                "episode_id": res.episode_id,
                "execution_tier": res.execution_tier,
                "new_rev_id": res.new_rev_id,
                "pi_entry_id": res.pi_entry_id,
                "frozen_prefix_sha256": state.pi_bridge.get_kv_cache_telemetry().frozen_prefix_sha256[:16],
            },
        )
        return res

    @router.post("/intent/confirm", response_model=IntentResponse)
    def confirm_intent(req: IntentConfirmRequest) -> IntentResponse:
        try:
            res = state.pi_bridge.confirm_intent(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "intent_confirmed",
            {
                "intent_id": res.intent_id,
                "episode_id": res.episode_id,
                "new_rev_id": res.new_rev_id,
                "pi_entry_id": res.pi_entry_id,
            },
        )
        return res

    @router.post("/intent/undo", response_model=IntentUndoResponse)
    def undo_and_distill_intent(req: IntentUndoRequest) -> IntentUndoResponse:
        try:
            res = state.pi_bridge.undo_intent(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "intent_undone",
            {
                "episode_id": res.episode_id,
                "rolled_back": res.rolled_back,
                "distilled_rule": res.distilled_rule,
                "current_rev": res.episode_detail.current_revision.rev_label,
            },
        )
        return res

    # ---- Dynamic Skill / MCP Registry (Tail-Appended KV-Cache Safe) ----
    @router.get("/skills", response_model=list[SkillDefinition])
    def list_skills() -> list[SkillDefinition]:
        return state.skills.list_all()

    @router.post("/skills/resolve", response_model=SkillInjectionResult)
    def resolve_skills(req: SkillResolveRequest) -> SkillInjectionResult:
        return state.skills.resolve(req.intent, segment_code=req.segment_code)

    @router.post("/skills/{skill_id}/load")
    def load_skill_at_tail(skill_id: str) -> dict[str, object]:
        try:
            result = state.pi_bridge.load_tail_skill(skill_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        state.emit(
            "tail_skill_loaded",
            {
                "skill_id": skill_id,
                "frozen_prefix_sha256": str(result.get("frozen_prefix_sha256", ""))[:16],
            },
        )
        return result

    # ---- Pilot Director Dynamic Flight Plan ----
    @router.get("/director/plan/{episode_id}", response_model=FlightPlan)
    def get_director_plan(episode_id: str) -> FlightPlan:
        try:
            episode, _ = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return state.director.get_or_create_plan(episode)

    @router.post("/director/turn")
    def run_director_multiturn(req: DirectorTurnRequest) -> dict[str, object]:
        try:
            result = state.pi_bridge.run_director_turn(
                req.prompt,
                tail_skill_id=req.tail_skill_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        state.emit(
            "director_turn_completed",
            {
                "turn_index": result.get("turn_index"),
                "cache_hit_pct": result.get("cache_hit_pct"),
                "prefix_immutable": result.get("prefix_immutable"),
            },
        )
        return result

    @router.post("/director/plan", response_model=FlightPlan)
    def mutate_director_plan(req: FlightPlanActionRequest) -> FlightPlan:
        try:
            episode, _ = state.dag.get_episode(req.episode_id)
            plan = state.director.apply_action(episode, req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "flight_plan_updated",
            {"episode_id": req.episode_id, "action": req.action, "plan_id": plan.plan_id},
        )
        return plan

    # ---- Screening Room Proposals & Episodes / CAS <-> SessionManager DAG ----
    @router.get("/proposals", response_model=list[EpisodeProposal])
    def list_proposals(pack_id: str | None = Query(default=None)) -> list[EpisodeProposal]:
        if pack_id is None:
            return state.dag.list_proposals()
        try:
            _ = state.pack_manager.get_pack(pack_id)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        existing = state.dag.list_proposals(pack_id=pack_id)
        if existing:
            return existing
        gen = state.topic_generator.generate(TopicGenerateRequest(pack_id=pack_id, count=3))
        return gen.proposals

    # ---- Stage 2: Multi-Domain Pack Vault, Triage Gate, LightRAG Retrieval & 5-Platform Trends ----
    @router.get("/packs", response_model=list[DomainPackManifest])
    def list_domain_packs() -> list[DomainPackManifest]:
        return state.pack_manager.list_packs()

    @router.post("/packs", response_model=DomainPackManifest)
    def create_or_update_domain_pack(req: DomainPackCreateRequest) -> DomainPackManifest:
        try:
            manifest = state.pack_manager.create_or_update_pack(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit("pack_upserted", {"pack_id": manifest.pack_id, "display_name": manifest.display_name})
        return manifest

    @router.get("/packs/{pack_id}/export", response_model=DomainPackBundle)
    def export_domain_pack(pack_id: str) -> DomainPackBundle:
        try:
            return state.pack_manager.export_pack(pack_id)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/packs/import")
    def import_domain_pack(req: DomainPackImportRequest) -> dict[str, object]:
        try:
            result = state.pack_manager.import_pack(req.bundle, merge_strategy=req.merge_strategy)
            state.vault_index.sync_pack(str(result["pack_id"]))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit("pack_imported", result)
        return result

    @router.post("/packs/{pack_id}/feedback", response_model=ParentDocument)
    def record_pack_item_feedback(pack_id: str, req: ParentFeedbackRequest) -> ParentDocument:
        try:
            updated = state.parent_store.apply_feedback(pack_id, req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "knowledge_feedback_recorded",
            {
                "pack_id": pack_id,
                "doc_id": updated.doc_id,
                "action": req.action,
                "win_score": updated.win_score,
                "outcome_status": updated.outcome_status,
            },
        )
        return updated

    @router.post("/knowledge/ingest")
    def ingest_parent_document(req: ParentIngestRequest) -> dict[str, object]:
        try:
            _ = state.pack_manager.get_pack(req.pack_id)
            doc, created = state.parent_store.put_document(req, allow_overwrite=False)
            state.vault_index.fts5.index_document(doc)
            manifest = state.pack_manager.refresh_manifest_counts(req.pack_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "knowledge_ingested",
            {
                "pack_id": doc.pack_id,
                "category": doc.category,
                "doc_id": doc.doc_id,
                "created": created,
                "char_count": len(doc.full_text),
            },
        )
        return {
            "created": created,
            "deduplicated": not created,
            "document": doc.model_dump(mode="json"),
            "category_counts": manifest.category_counts,
        }

    @router.post("/knowledge/triage-batch", response_model=BatchTriageReport)
    def triage_knowledge_batch(req: TriageBatchRequest) -> BatchTriageReport:
        report = state.triage_engine.triage_batch(req.items, persist=req.persist)
        if req.persist:
            for pid in ("fde_enterprise", "fde_frontier_ai_pm"):
                state.vault_index.sync_pack(pid)
        state.emit(
            "knowledge_batch_triaged",
            {
                "total_input": report.total_input,
                "persisted_counts": report.persisted_counts,
                "filtered_noise_count": report.filtered_noise_count,
            },
        )
        return report

    @router.post("/knowledge/query", response_model=KnowledgeQueryResponse)
    def query_knowledge_vault(req: KnowledgeQueryRequest) -> KnowledgeQueryResponse:
        try:
            _ = state.pack_manager.get_pack(req.pack_id)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return state.vault_index.query(req)

    @router.get("/knowledge/parents", response_model=list[ParentDocument])
    def list_parent_documents(
        pack_id: str = Query(default="fde_enterprise"),
        category: KnowledgeCategory | None = Query(default=None),
    ) -> list[ParentDocument]:
        try:
            _ = state.pack_manager.get_pack(pack_id)
            return state.parent_store.list_documents(pack_id, category=category)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/knowledge/parents/{doc_id}", response_model=ParentDocument)
    def get_parent_document(
        doc_id: str,
        pack_id: str | None = Query(default=None),
    ) -> ParentDocument:
        try:
            return state.parent_store.get_document(doc_id, pack_id=pack_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/topics/generate", response_model=TopicGenerateResponse)
    def generate_topics(req: TopicGenerateRequest) -> TopicGenerateResponse:
        try:
            res = state.topic_generator.generate(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "topics_generated",
            {
                "pack_id": res.pack_id,
                "mode": res.mode,
                "count": len(res.proposals),
            },
        )
        return res

    @router.get("/trends/channels", response_model=list[PlatformChannelStatus])
    def list_trend_channels() -> list[PlatformChannelStatus]:
        return state.trend_registry.channel_status_matrix()

    @router.post("/trends/fetch", response_model=list[TrendItem])
    def fetch_platform_trends(req: TrendFetchRequest) -> list[TrendItem]:
        try:
            return state.trend_registry.fetch_trends(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/episodes", response_model=list[EpisodeSnapshot])
    def list_episodes() -> list[EpisodeSnapshot]:
        return state.dag.list_episodes()

    @router.get("/episodes/{episode_id}", response_model=EpisodeDetailResponse)
    def get_episode(episode_id: str) -> EpisodeDetailResponse:
        try:
            episode, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return EpisodeDetailResponse(
            episode=episode,
            current_revision=revisions[-1],
            revisions=revisions,
        )

    @router.get("/episodes/{episode_id}/tree", response_model=EpisodeTreeResponse)
    def get_episode_tree(episode_id: str) -> EpisodeTreeResponse:
        try:
            return state.pi_bridge.get_episode_tree(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/episodes/{episode_id}/fork", response_model=EpisodeDetailResponse)
    def fork_episode(episode_id: str, req: ForkBranchRequest) -> EpisodeDetailResponse:
        try:
            detail = state.pi_bridge.fork_episode_branch(episode_id, req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.memory.append_flight_log(
            "FORK",
            f"{episode_id} · {detail.current_revision.summary} -> {detail.current_revision.rev_label}",
        )
        state.emit(
            "episode_forked",
            {
                "episode_id": episode_id,
                "branch_id": detail.current_revision.branch_id,
                "rev": detail.current_revision.rev_label,
                "pi_entry_id": detail.current_revision.pi_entry_id,
            },
        )
        return detail

    @router.post("/episodes/{episode_id}/beats", response_model=EpisodeDetailResponse)
    def add_episode_beat(
        episode_id: str,
        req: BeatCreateRequest,
    ) -> EpisodeDetailResponse:
        try:
            episode, rev, revisions = state.dag.add_beat(episode_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                rev = state.pi_bridge.sync_external_commit(episode_id, rev, episode)
                _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.memory.append_flight_log(rev.rev_label, f"{episode_id} · {rev.summary}")
        state.emit(
            "beat_added",
            {"episode_id": episode_id, "beat_id": rev.changed_beat_id, "rev": rev.rev_label},
        )
        return EpisodeDetailResponse(episode=episode, current_revision=rev, revisions=revisions)

    @router.delete("/episodes/{episode_id}/beats/{beat_id}", response_model=EpisodeDetailResponse)
    def delete_episode_beat(episode_id: str, beat_id: str) -> EpisodeDetailResponse:
        try:
            episode, rev, revisions = state.dag.delete_beat(episode_id, beat_id)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                rev = state.pi_bridge.sync_external_commit(episode_id, rev, episode)
                _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.memory.append_flight_log(rev.rev_label, f"{episode_id} · {rev.summary}")
        state.emit(
            "beat_deleted",
            {"episode_id": episode_id, "beat_id": beat_id, "rev": rev.rev_label},
        )
        return EpisodeDetailResponse(episode=episode, current_revision=rev, revisions=revisions)

    @router.post("/episodes/{episode_id}/beats-reorder", response_model=EpisodeDetailResponse)
    def reorder_episode_beats(
        episode_id: str,
        req: BeatsReorderRequest,
    ) -> EpisodeDetailResponse:
        try:
            episode, rev, revisions = state.dag.reorder_beats(episode_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                rev = state.pi_bridge.sync_external_commit(episode_id, rev, episode)
                _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.memory.append_flight_log(rev.rev_label, f"{episode_id} · {rev.summary}")
        state.emit(
            "beats_reordered",
            {"episode_id": episode_id, "beat_ids": req.beat_ids, "rev": rev.rev_label},
        )
        return EpisodeDetailResponse(episode=episode, current_revision=rev, revisions=revisions)

    @router.post("/episodes/{episode_id}/beats/{beat_id}", response_model=EpisodeDetailResponse)
    def update_beat(
        episode_id: str,
        beat_id: str,
        req: BeatUpdateRequest,
    ) -> EpisodeDetailResponse:
        sync_pi = state.pi_bridge.bridge_kind == "pi_rpc"
        try:
            detail = state.pi_bridge.update_beat_synced(
                episode_id,
                beat_id,
                req,
                sync_pi=sync_pi,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rev = detail.current_revision
        state.memory.append_flight_log(
            rev.rev_label,
            f"{episode_id} · updated {beat_id} ({rev.summary})",
        )
        state.emit(
            "beat_revised",
            {
                "episode_id": episode_id,
                "beat_id": beat_id,
                "rev": rev.rev_label,
                "rev_id": rev.rev_id,
                "pi_entry_id": rev.pi_entry_id,
            },
        )
        return detail

    @router.get("/episodes/{episode_id}/revisions", response_model=list[RevisionRecord])
    def list_revisions(episode_id: str) -> list[RevisionRecord]:
        try:
            _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return revisions

    @router.post("/episodes/{episode_id}/rollback", response_model=EpisodeDetailResponse)
    def rollback_episode(episode_id: str, req: RollbackRequest) -> EpisodeDetailResponse:
        try:
            detail = state.pi_bridge.rollback_episode(
                episode_id,
                target_rev=req.target_rev,
                beat_id=req.beat_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rev = detail.current_revision
        state.memory.append_flight_log("ROLLBACK", f"{episode_id} · {rev.summary} -> {rev.rev_label}")
        state.emit(
            "episode_rolled_back",
            {
                "episode_id": episode_id,
                "target_rev": req.target_rev,
                "beat_id": req.beat_id,
                "new_rev": rev.rev_label,
                "new_rev_id": rev.rev_id,
                "pi_entry_id": rev.pi_entry_id,
            },
        )
        return detail

    # ---- Isolated Specialist Subagents ----
    @router.post("/specialists/{specialist_name}/run", response_model=SpecialistArtifact)
    def run_specialist(specialist_name: str, req: SpecialistRequest) -> SpecialistArtifact:
        agent = SPECIALIST_REGISTRY.get(specialist_name)
        if agent is None:
            raise HTTPException(status_code=404, detail=f"Unknown specialist: {specialist_name}")
        try:
            episode, _ = state.dag.get_episode(req.episode_id)
            artifact = agent.execute(req, episode)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        state.emit(
            "specialist_completed",
            {
                "specialist": specialist_name,
                "episode_id": req.episode_id,
                "status": artifact.status,
            },
        )
        return artifact

    # ---- Stage 3: Redline Compliance Scan, Boss Plain-Speech Rewrite & Voice Capsules ----
    @router.post("/scripts/compliance-scan", response_model=ComplianceScanResponse)
    def scan_script_compliance(req: ComplianceScanRequest) -> ComplianceScanResponse:
        try:
            if req.episode_id and req.text is None:
                episode, _ = state.dag.get_episode(req.episode_id)
                return state.redline_scanner.scan_beats(episode.beats, pack_id=req.pack_id)
            return state.redline_scanner.scan_text(req.text or "", pack_id=req.pack_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/scripts/rewrite", response_model=ScriptRewriteResponse)
    def rewrite_script_plain_speech(req: ScriptRewriteRequest) -> ScriptRewriteResponse:
        try:
            res = state.plain_rewriter.rewrite(req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "script_rewritten",
            {
                "pack_id": res.pack_id,
                "mode_used": res.mode_used,
                "redlines_cleared": max(0, len(res.redlines_before) - len(res.redlines_after)),
            },
        )
        return res

    @router.get("/voices", response_model=list[VoiceProfile])
    def list_voice_profiles() -> list[VoiceProfile]:
        return state.voice_engine.list_voices()

    @router.post("/voices/enroll", response_model=VoiceProfile)
    def enroll_voice_profile(req: VoiceEnrollRequest) -> VoiceProfile:
        try:
            profile = state.voice_engine.enroll_voice(req)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        state.emit(
            "voice_enrolled",
            {
                "voice_id": profile.voice_id,
                "display_name": profile.display_name,
                "provider": profile.provider,
                "duration_sec": profile.sample_duration_sec,
            },
        )
        return profile

    @router.post(
        "/episodes/{episode_id}/beats/{beat_id}/synthesize",
        response_model=BeatSynthesisResponse,
    )
    def synthesize_episode_beat(
        episode_id: str,
        beat_id: str,
        req: BeatSynthesizeRequest,
    ) -> BeatSynthesisResponse:
        try:
            res = state.voice_engine.synthesize_beat(episode_id, beat_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    res.episode_detail.current_revision,
                    res.episode_detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                res = res.model_copy(
                    update={
                        "episode_detail": EpisodeDetailResponse(
                            episode=res.episode_detail.episode,
                            current_revision=synced_rev,
                            revisions=revs,
                        )
                    }
                )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        state.emit(
            "beat_voice_synthesized",
            {
                "episode_id": episode_id,
                "beat_id": beat_id,
                "voice_id": req.voice_id,
                "cache_hit": res.outcome.cache_hit,
                "audio_sha256": res.outcome.audio_sha256[:16],
                "lufs": res.outcome.loudness.integrated_lufs,
            },
        )
        return res

    @router.post(
        "/episodes/{episode_id}/synthesize-all",
        response_model=EpisodeSynthesisResponse,
    )
    def synthesize_all_episode_beats(
        episode_id: str,
        req: EpisodeSynthesizeAllRequest,
    ) -> EpisodeSynthesisResponse:
        try:
            res = state.voice_engine.synthesize_episode(episode_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    res.episode_detail.current_revision,
                    res.episode_detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                res = res.model_copy(
                    update={
                        "episode_detail": EpisodeDetailResponse(
                            episode=res.episode_detail.episode,
                            current_revision=synced_rev,
                            revisions=revs,
                        )
                    }
                )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        state.emit(
            "episode_voice_synthesized",
            {
                "episode_id": episode_id,
                "voice_id": req.voice_id,
                "cache_hits": res.cache_hits,
                "synthesized_count": res.synthesized_count,
                "total_duration_sec": res.total_duration_sec,
            },
        )
        return res

    @router.get("/audio/cas/{sha256}")
    def stream_cas_audio_wav(sha256: str, request: Request) -> Response:
        """Serve content-addressed 48kHz Mono WAV with HTTP Byte-Range support for HTML5 `<audio>`."""
        try:
            wav_path: Path = state.voice_engine.get_cas_wav_path(sha256)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        file_size = wav_path.stat().st_size
        range_header = request.headers.get("range")
        base_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=31536000, immutable",
        }

        if range_header and range_header.strip().lower().startswith("bytes="):
            spec = range_header.strip()[6:].split(",", 1)[0].strip()
            if "-" in spec:
                raw_start, raw_end = spec.split("-", 1)
                try:
                    if raw_start == "":
                        suffix_len = int(raw_end)
                        start = max(0, file_size - suffix_len)
                        end = file_size - 1
                    else:
                        start = int(raw_start)
                        end = int(raw_end) if raw_end else (file_size - 1)
                except ValueError as exc:
                    raise HTTPException(status_code=416, detail="Invalid Range header") from exc

                if start < 0 or start >= file_size or end < start:
                    return Response(
                        status_code=416,
                        headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
                    )
                end = min(end, file_size - 1)
                length = end - start + 1
                with wav_path.open("rb") as fh:
                    fh.seek(start)
                    chunk = fh.read(length)
                return Response(
                    content=chunk,
                    status_code=206,
                    media_type="audio/wav",
                    headers={
                        **base_headers,
                        "Content-Range": f"bytes {start}-{end}/{file_size}",
                        "Content-Length": str(len(chunk)),
                    },
                )

        raw_all = wav_path.read_bytes()
        return Response(
            content=raw_all,
            status_code=200,
            media_type="audio/wav",
            headers={**base_headers, "Content-Length": str(file_size)},
        )

    # ---- Stage 4: 5-Channel Visual Asset Factory, HyperFrames Motion & 30fps Capture ----
    @router.get("/visual/channels", response_model=list[VisualChannelInfo])
    def get_visual_channels() -> list[VisualChannelInfo]:
        return list_visual_channels()

    @router.get("/visual/templates")
    @router.get("/hyperframes/catalog")
    def get_hyperframes_templates() -> list[dict[str, str]]:
        return state.visual_factory.list_hyperframes_templates()

    @router.get("/visual/themes")
    def get_visual_themes_and_bgm() -> dict[str, object]:
        return state.visual_factory.list_themes_and_bgm()

    @router.post("/episodes/{episode_id}/creative-profile", response_model=EpisodeDetailResponse)
    def update_episode_creative_profile(
        episode_id: str,
        req: EpisodeCreativeProfileRequest,
    ) -> EpisodeDetailResponse:
        try:
            episode, rev, revisions = state.dag.update_episode_creative_profile(
                episode_id,
                visual_theme=req.visual_theme,
                bgm_preset=req.bgm_preset,
                pace_preset=req.pace_preset,
                note=req.note,
            )
            if state.pi_bridge.bridge_kind == "pi_rpc":
                rev = state.pi_bridge.sync_external_commit(episode_id, rev, episode)
                _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        state.emit(
            "episode_creative_profile_updated",
            {
                "episode_id": episode_id,
                "visual_theme": episode.visual_theme,
                "bgm_preset": episode.bgm_preset,
                "pace_preset": episode.pace_preset,
                "rev": rev.rev_label,
            },
        )
        return EpisodeDetailResponse(
            episode=episode,
            current_revision=rev,
            revisions=revisions,
        )

    @router.get("/visual/episodes/{episode_id}")
    def get_episode_visual_state(episode_id: str) -> dict[str, object]:
        try:
            episode, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        shots = [
            {
                "beat_id": b.beat_id,
                "scene_index": b.scene_index,
                "timecode": b.timecode,
                "duration_sec": b.duration_sec,
                "source_kind": b.source_kind,
                "source_label_zh": VISUAL_CHANNEL_LABELS_ZH.get(b.source_kind, "电影动效"),
                "visual_sha256": b.visual_sha256,
                "visual_url": b.visual_url,
                "visual_thumb_url": b.visual_thumb_url,
                "visual_provider": b.visual_provider,
                "visual_template_id": b.visual_template_id,
                "visual_fps": b.visual_fps,
                "visual_width": b.visual_width,
                "visual_height": b.visual_height,
                "visual_codec": b.visual_codec,
            }
            for b in episode.beats
        ]
        return {
            "episode_id": episode_id,
            "rev_label": revisions[-1].rev_label,
            "channels": [c.model_dump(mode="json") for c in list_visual_channels()],
            "shots": shots,
        }

    @router.post(
        "/visual/episodes/{episode_id}/beats/{beat_id}/render",
        response_model=BeatVisualRenderResponse,
    )
    @router.post(
        "/episodes/{episode_id}/beats/{beat_id}/visual",
        response_model=BeatVisualRenderResponse,
    )
    def render_or_switch_beat_visual(
        episode_id: str,
        beat_id: str,
        req: BeatVisualRenderRequest,
    ) -> BeatVisualRenderResponse:
        try:
            res = state.visual_factory.render_beat_visual(episode_id, beat_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    res.episode_detail.current_revision,
                    res.episode_detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                res = res.model_copy(
                    update={
                        "episode_detail": EpisodeDetailResponse(
                            episode=res.episode_detail.episode,
                            current_revision=synced_rev,
                            revisions=revs,
                        )
                    }
                )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        state.emit(
            "beat_visual_rendered",
            {
                "episode_id": episode_id,
                "beat_id": beat_id,
                "source_kind": req.source_kind,
                "cas_sha256": res.outcome.cas_sha256[:16],
                "cache_hit": res.outcome.cache_hit,
                "fps": res.outcome.fps,
            },
        )
        return res

    @router.post(
        "/visual/episodes/{episode_id}/beats/{beat_id}/forks",
        response_model=VisualForkProposeResponse,
    )
    def propose_beat_visual_forks(
        episode_id: str,
        beat_id: str,
        req: VisualForkProposeRequest | None = None,
    ) -> VisualForkProposeResponse:
        try:
            count = req.count if req is not None else 2
            return state.visual_factory.propose_visual_forks(episode_id, beat_id, count=count)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post(
        "/visual/episodes/{episode_id}/beats/{beat_id}/upload",
        response_model=BeatVisualRenderResponse,
    )
    def upload_beat_user_footage(
        episode_id: str,
        beat_id: str,
        req: UserFootageUploadRequest,
    ) -> BeatVisualRenderResponse:
        try:
            res = state.visual_factory.upload_user_footage_for_beat(episode_id, beat_id, req)
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    res.episode_detail.current_revision,
                    res.episode_detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                res = res.model_copy(
                    update={
                        "episode_detail": EpisodeDetailResponse(
                            episode=res.episode_detail.episode,
                            current_revision=synced_rev,
                            revisions=revs,
                        )
                    }
                )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        state.emit(
            "beat_user_footage_uploaded",
            {
                "episode_id": episode_id,
                "beat_id": beat_id,
                "cas_sha256": res.outcome.cas_sha256[:16],
                "fps": res.outcome.fps,
            },
        )
        return res

    @router.get("/visual/cas/{sha256}")
    def stream_cas_visual_mp4(sha256: str, request: Request) -> Response:
        """Serve content-addressed 1080x1920@30fps H.264 MP4 with HTTP Byte-Range scrubbing support."""
        try:
            mp4_path: Path = state.visual_factory.get_cas_video_path(sha256)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        file_size = mp4_path.stat().st_size
        range_header = request.headers.get("range")
        base_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=31536000, immutable",
        }

        if range_header and range_header.strip().lower().startswith("bytes="):
            spec = range_header.strip()[6:].split(",", 1)[0].strip()
            if "-" in spec:
                raw_start, raw_end = spec.split("-", 1)
                try:
                    if raw_start == "":
                        suffix_len = int(raw_end)
                        start = max(0, file_size - suffix_len)
                        end = file_size - 1
                    else:
                        start = int(raw_start)
                        end = int(raw_end) if raw_end else (file_size - 1)
                except ValueError as exc:
                    raise HTTPException(status_code=416, detail="Invalid Range header") from exc

                if start < 0 or start >= file_size or end < start:
                    return Response(
                        status_code=416,
                        headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
                    )
                end = min(end, file_size - 1)
                length = end - start + 1
                with mp4_path.open("rb") as fh:
                    fh.seek(start)
                    chunk = fh.read(length)
                return Response(
                    content=chunk,
                    status_code=206,
                    media_type="video/mp4",
                    headers={
                        **base_headers,
                        "Content-Range": f"bytes {start}-{end}/{file_size}",
                        "Content-Length": str(len(chunk)),
                    },
                )

        return Response(
            content=mp4_path.read_bytes(),
            status_code=200,
            media_type="video/mp4",
            headers={**base_headers, "Content-Length": str(file_size)},
        )

    @router.get("/visual/cas/{sha256}/thumb")
    def serve_cas_visual_thumbnail(sha256: str) -> Response:
        """Serve content-addressed 540x960 WebP keyframe thumbnail for a shot visual clip."""
        try:
            thumb_path: Path = state.visual_factory.get_cas_thumb_path(sha256)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        raw = thumb_path.read_bytes()
        return Response(
            content=raw,
            status_code=200,
            media_type="image/webp",
            headers={
                "Cache-Control": "public, max-age=31536000, immutable",
                "Content-Length": str(len(raw)),
            },
        )

    # ---- Stage 5: Segment-Hashed Export, Single-Beat Ripple Hotfix & Session<->CAS Rollback ----
    def _ensure_stitcher() -> SegmentStitcher:
        if state.stitcher is None:
            state.stitcher = SegmentStitcher(
                settings=state.settings,
                dag_store=state.dag,
                visual_factory=state.visual_factory,
                voice_engine=state.voice_engine,
            )
        return state.stitcher

    @router.post("/episodes/{episode_id}/critic")
    def run_episode_critic_gate(episode_id: str, pack_id: str = Query(default="fde_enterprise")) -> dict[str, object]:
        stitcher = _ensure_stitcher()
        try:
            episode, _ = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        tel: dict[str, object] = {}
        sheet_path: str | None = None
        if episode.active_export_sha256:
            try:
                mp4_p = stitcher.get_export_mp4_path(episode.active_export_sha256)
                from app.visual.factory import probe_mp4_stream_metrics

                metrics = probe_mp4_stream_metrics(mp4_p, inspect_black_and_motion=True)
                lufs, tp, a_dur = measure_mp4_audio_loudness(mp4_p, stitcher.scratch_dir)
                dead_zones = measure_silence_dead_zones(mp4_p, stitcher.scratch_dir)
                tel = {
                    "width": metrics.width,
                    "height": metrics.height,
                    "fps": metrics.fps,
                    "black_frame_segments": metrics.black_frame_segments,
                    "lufs": lufs,
                    "true_peak_dbfs": tp,
                    "video_duration_sec": metrics.duration_sec,
                    "audio_duration_sec": a_dur,
                    "silence_dead_zones_count": len(dead_zones),
                }
                sheet_p = stitcher.get_export_contact_sheet_path(episode.active_export_sha256)
                sheet_path = str(sheet_p)
            except Exception:
                pass

        report, pointer_json = run_ruthless_critic_audit(
            episode,
            cas_dir=state.settings.cas_dir,
            redline_scanner=state.redline_scanner,
            pack_id=pack_id,
            pack_manager=state.pack_manager,
            telemetry=tel,
            contact_sheet_path=sheet_path,
        )
        return {
            "verdict": report.verdict,
            "pointer": pointer_json,
            "pointer_bytes": len(pointer_json.encode("utf-8")),
            "report": report.model_dump(mode="json"),
        }

    @router.post("/episodes/{episode_id}/export", response_model=ExportResponse)
    def export_episode_reel(episode_id: str, req: ExportRequest) -> ExportResponse:
        try:
            episode, _ = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        # Pre-export cold-start isolated RuthlessCritic audit
        pre_report, pre_pointer = run_ruthless_critic_audit(
            episode,
            cas_dir=state.settings.cas_dir,
            redline_scanner=state.redline_scanner,
            pack_id=req.pack_id,
            pack_manager=state.pack_manager,
        )
        if not req.bypass_critic_for_test and pre_report.verdict == "block":
            raise HTTPException(
                status_code=409,
                detail={
                    "verdict": "block",
                    "message_zh": f"合规检查发现 {len(pre_report.issues)} 处风险，已拦截导出。",
                    "critic_pointer": pre_pointer,
                    "issues": [i.model_dump(mode="json") for i in pre_report.issues],
                },
            )

        stitcher = _ensure_stitcher()
        try:
            export_manifest = None
            try:
                export_manifest = state.pack_manager.get_pack(req.pack_id)
            except Exception:
                export_manifest = None
            artifact, detail = stitcher.export_episode(
                episode_id,
                mode=req.mode,
                force_rerender=req.force_rerender,
                pack_manifest=export_manifest,
            )
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    detail.current_revision,
                    detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                detail = EpisodeDetailResponse(
                    episode=detail.episode,
                    current_revision=synced_rev,
                    revisions=revs,
                )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        # Post-export full telemetry Critic audit (resolution, FPS, black frames, LUFS, A/V sync)
        mp4_p = stitcher.get_export_mp4_path(artifact.video_sha256)
        _, _, a_dur = measure_mp4_audio_loudness(mp4_p, stitcher.scratch_dir)
        dead_zones = measure_silence_dead_zones(mp4_p, stitcher.scratch_dir)
        post_tel = {
            "width": artifact.width,
            "height": artifact.height,
            "fps": artifact.fps,
            "black_frame_segments": artifact.black_frame_segments,
            "lufs": artifact.lufs,
            "true_peak_dbfs": artifact.true_peak_dbfs,
            "video_duration_sec": artifact.duration_sec,
            "audio_duration_sec": a_dur,
            "silence_dead_zones_count": len(dead_zones),
        }
        post_report, post_pointer = run_ruthless_critic_audit(
            detail.episode,
            cas_dir=state.settings.cas_dir,
            redline_scanner=state.redline_scanner,
            pack_id=req.pack_id,
            pack_manager=state.pack_manager,
            telemetry=post_tel,
            contact_sheet_path=str(stitcher.get_export_contact_sheet_path(artifact.video_sha256)),
        )

        state.emit(
            "episode_exported",
            {
                "episode_id": episode_id,
                "revision_id": detail.current_revision.rev_id,
                "video_sha256": artifact.video_sha256[:16],
                "reused_beats": artifact.reused_beats,
                "rerendered_beats": artifact.rerendered_beats,
                "lufs": artifact.lufs,
                "critic_verdict": post_report.verdict,
            },
        )
        return ExportResponse(
            export_artifact=artifact,
            critic_verdict=post_report.verdict,
            critic_pointer=post_pointer,
            critic_report=post_report,
            episode_detail=detail,
        )

    @router.post("/episodes/{episode_id}/hotfix", response_model=HotfixResponse)
    def hotfix_episode_beat(episode_id: str, req: HotfixRequest) -> HotfixResponse:
        stitcher = _ensure_stitcher()
        try:
            res = stitcher.hotfix_single_beat(episode_id, req)
            detail: EpisodeDetailResponse = res["episode_detail"]
            if state.pi_bridge.bridge_kind == "pi_rpc":
                synced_rev = state.pi_bridge.sync_external_commit(
                    episode_id,
                    detail.current_revision,
                    detail.episode,
                )
                _, revs = state.dag.get_episode(episode_id)
                detail = EpisodeDetailResponse(
                    episode=detail.episode,
                    current_revision=synced_rev,
                    revisions=revs,
                )
                res["episode_detail"] = detail
                res["revision_id"] = synced_rev.rev_id
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        state.emit(
            "episode_hotfixed",
            {
                "episode_id": episode_id,
                "beat_id": req.beat_id,
                "mode": req.mode,
                "elapsed_ms": res["hotfix_elapsed_ms"],
                "reused_count": len(res["reused_beat_ids"]),
                "rerendered_count": len(res["rerendered_beat_ids"]),
                "revision_id": res["revision_id"],
            },
        )
        return HotfixResponse(**res)

    @router.post("/episodes/{episode_id}/export/rollback", response_model=ExportRollbackResponse)
    def rollback_episode_export(
        episode_id: str,
        req: ExportRollbackRequest,
    ) -> ExportRollbackResponse:
        stitcher = _ensure_stitcher()
        try:
            _, revisions = state.dag.get_episode(episode_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        target_rec = next(
            (r for r in revisions if r.rev_id == req.target_revision_id),
            None,
        )
        if target_rec is None:
            raise HTTPException(
                status_code=404,
                detail=f"Target revision '{req.target_revision_id}' not found in episode '{episode_id}'",
            )

        try:
            detail = state.pi_bridge.rollback_episode(
                episode_id,
                target_rev=target_rec.rev_number,
                beat_id=None,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        restored_sha = detail.episode.active_export_sha256 or ""
        restored_url = detail.episode.active_export_url or ""
        restored_artifact = (
            stitcher.find_export_for_revision(episode_id, target_rec.rev_id)
            or (stitcher.find_export_by_video_sha(episode_id, restored_sha) if restored_sha else None)
        )
        if restored_artifact and not restored_sha:
            restored_sha = restored_artifact.video_sha256
            restored_url = restored_artifact.video_url

        rev = detail.current_revision
        state.memory.append_flight_log(
            "EXPORT_ROLLBACK",
            f"{episode_id} · 成片回退至 {target_rec.rev_label} ({restored_sha[:10]})",
        )
        state.emit(
            "episode_export_rolled_back",
            {
                "episode_id": episode_id,
                "active_revision_id": rev.rev_id,
                "restored_from_revision_id": target_rec.rev_id,
                "video_sha256": restored_sha[:16],
                "pi_entry_id": rev.pi_entry_id,
            },
        )
        return ExportRollbackResponse(
            episode_id=episode_id,
            active_revision_id=rev.rev_id,
            restored_from_revision_id=target_rec.rev_id,
            video_sha256=restored_sha,
            video_url=restored_url,
            pi_entry_id=rev.pi_entry_id,
            session_synced=True,
            export_artifact=restored_artifact,
            episode_detail=detail,
        )

    @router.get("/episodes/{episode_id}/exports", response_model=list[ExportArtifact])
    def list_episode_exports(episode_id: str) -> list[ExportArtifact]:
        return _ensure_stitcher().list_exports(episode_id)

    @router.get("/exports/cas/{sha256}")
    def stream_cas_export_mp4(sha256: str, request: Request) -> Response:
        """Serve content-addressed stitched final MP4 with HTTP Byte-Range support."""
        stitcher = _ensure_stitcher()
        try:
            mp4_path: Path = stitcher.get_export_mp4_path(sha256)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        file_size = mp4_path.stat().st_size
        range_header = request.headers.get("range")
        base_headers = {
            "Accept-Ranges": "bytes",
            "Cache-Control": "public, max-age=31536000, immutable",
        }
        if range_header and range_header.strip().lower().startswith("bytes="):
            spec = range_header.strip()[6:].split(",", 1)[0].strip()
            if "-" in spec:
                raw_start, raw_end = spec.split("-", 1)
                try:
                    if raw_start == "":
                        start = max(0, file_size - int(raw_end))
                        end = file_size - 1
                    else:
                        start = int(raw_start)
                        end = int(raw_end) if raw_end else (file_size - 1)
                except ValueError as exc:
                    raise HTTPException(status_code=416, detail="Invalid Range header") from exc
                if start < 0 or start >= file_size or end < start:
                    return Response(
                        status_code=416,
                        headers={**base_headers, "Content-Range": f"bytes */{file_size}"},
                    )
                end = min(end, file_size - 1)
                with mp4_path.open("rb") as fh:
                    fh.seek(start)
                    chunk = fh.read(end - start + 1)
                return Response(
                    content=chunk,
                    status_code=206,
                    media_type="video/mp4",
                    headers={
                        **base_headers,
                        "Content-Range": f"bytes {start}-{end}/{file_size}",
                        "Content-Length": str(len(chunk)),
                    },
                )
        return Response(
            content=mp4_path.read_bytes(),
            status_code=200,
            media_type="video/mp4",
            headers={**base_headers, "Content-Length": str(file_size)},
        )

    @router.get("/exports/cas/{sha256}/contact-sheet")
    def serve_cas_export_contact_sheet(sha256: str) -> Response:
        """Serve PNG contact sheet generated for a stitched final MP4."""
        stitcher = _ensure_stitcher()
        try:
            sheet_path: Path = stitcher.get_export_contact_sheet_path(sha256)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raw = sheet_path.read_bytes()
        return Response(
            content=raw,
            status_code=200,
            media_type="image/png",
            headers={
                "Cache-Control": "public, max-age=31536000, immutable",
                "Content-Length": str(len(raw)),
            },
        )

    # ---- Stage 6: Reference-Film Style-DNA Extract & Style Clone Apply ----
    @router.post("/style-dna/extract", response_model=StyleDnaProfile)
    async def extract_style_dna(
        file: UploadFile = File(...),
        pack_id: str = Form("fde_enterprise"),
        mode: str = Form("auto"),
    ) -> StyleDnaProfile:
        resolved_mode = (mode or "auto").strip().lower()
        if resolved_mode not in {"auto", "stub"}:
            raise HTTPException(status_code=400, detail=f"Unsupported mode: {mode}")
        safe_pack = (pack_id or "fde_enterprise").strip() or "fde_enterprise"
        raw_filename = Path(file.filename or "reference.mp4").name.strip() or "reference.mp4"

        upload_dir = state.settings.data_dir / "style_dna" / "_uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        suffix = Path(raw_filename).suffix or ".mp4"
        temp_path = upload_dir / f"upload_{uuid4().hex[:12]}{suffix}"
        try:
            payload = await file.read()
            temp_path.write_bytes(payload)
            profile = state.style_dna_extractor.extract_from_file(
                video_path=str(temp_path),
                filename=raw_filename,
                pack_id=safe_pack,
                mode=resolved_mode,  # type: ignore[arg-type]
            )
        finally:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
            await file.close()

        state.emit(
            "style_dna_extracted",
            {
                "dna_id": profile.dna_id,
                "pack_id": safe_pack,
                "shot_count": profile.shot_count,
                "extraction_mode": profile.extraction_mode,
                "dna_doc_id": profile.dna_doc_id,
                "script_doc_id": profile.script_doc_id,
            },
        )
        return profile

    @router.post("/style-dna/{dna_id}/apply", response_model=StyleDnaApplyResponse)
    def apply_style_dna(dna_id: str, req: StyleDnaApplyRequest) -> StyleDnaApplyResponse:
        try:
            result = state.style_dna_extractor.apply_to_topic(dna_id, req)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.emit(
            "style_dna_applied",
            {
                "dna_id": result.dna_id,
                "episode_id": result.episode_detail.episode.episode_id,
                "applied_theme": result.applied_theme,
                "applied_pace": result.applied_pace,
                "beat_count": len(result.episode_detail.episode.beats),
            },
        )
        return result

    # ---- Vault (Voice Personas, Style DNA, Traceable Case Library) ----
    @router.get("/vault", response_model=VaultResponse)
    def get_vault() -> VaultResponse:
        base_vault = _build_vault(state.settings)
        live_personas = [
            VaultVoicePersona(
                persona_id=vp.voice_id,
                name=vp.display_name,
                cadence=vp.cadence_label,
                provider=vp.provider,
                sample_quote=vp.sample_quote,
                lufs_profile="-14.0 LUFS · 48kHz MONO",
            )
            for vp in state.voice_engine.list_voices()
        ]
        return base_vault.model_copy(update={"voice_personas": live_personas or base_vault.voice_personas})

    # ---- Safe Runtime Diagnostics (Developer Drawer only; zero secrets exposed) ----
    @router.get("/runtime/status")
    def get_runtime_status() -> dict[str, object]:
        return {
            **state.pi_bridge.runtime_diagnostics(),
            "recent_events": list(state.events)[-12:],
        }

    @router.get("/runtime/heartbeat")
    def get_runtime_heartbeat() -> dict[str, object]:
        if isinstance(state.pi_bridge, PiRpcRuntimeBridge):
            return state.pi_bridge.health_check()
        return {"ok": True, "mode": "deterministic_stub", "restart_count": 0}

    # ---- Server-Sent Events (Studio Telemetry Stream) ----
    @router.get("/events")
    async def stream_events(
        request: Request,
        once: bool = Query(default=False, description="Emit initial snapshot and close immediately"),
    ) -> StreamingResponse:
        async def event_generator() -> AsyncGenerator[str, None]:
            hello = {
                "event": "studio_ready",
                "timestamp": utc_now_iso(),
                "payload": {
                    "mode": "llm" if state.settings.has_live_llm else "deterministic_offline",
                    "runtime": state.pi_bridge.runtime_diagnostics(),
                    "recent_events": list(state.events)[-5:],
                },
            }
            yield f"event: studio_ready\ndata: {json.dumps(hello, ensure_ascii=False)}\n\n"
            if once:
                return
            last_seen = len(state.events)
            for _ in range(60):
                if await request.is_disconnected():
                    break
                await asyncio.sleep(1.5)
                if len(state.events) > last_seen:
                    latest = state.events[-1]
                    last_seen = len(state.events)
                    yield f"event: {latest['event']}\ndata: {json.dumps(latest, ensure_ascii=False)}\n\n"
                else:
                    heartbeat = {"timestamp": utc_now_iso(), "status": "nominal"}
                    yield f"event: heartbeat\ndata: {json.dumps(heartbeat)}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return router

"""FastAPI application entrypoint for MediaPilot Control Plane."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import replace
import hmac
import os
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agents.director import PilotDirector
from app.api.routes import StudioState, create_router
from app.audio.alignment import AudioAligner
from app.audio.voice_engine import VoiceCapsuleEngine
from app.compliance.plain_rewriter import BossPlainSpeechRewriter
from app.compliance.redline_scanner import RedlineScanner
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.dna.extractor import StyleDnaExtractor
from app.knowledge.domain_pack import DomainPackManager
from app.knowledge.lightrag_index import KnowledgeVaultIndex
from app.knowledge.parent_store import ParentStore
from app.knowledge.topic_generator import TopicSlateGenerator
from app.knowledge.triage import ViralBatchTriageEngine
from app.memory.store import MemoryStore
from app.render.stitcher import SegmentStitcher
from app.runtime.pi_rpc_bridge import build_runtime_bridge
from app.skills.registry import SkillRegistry
from app.trends.adapters import TrendAdapterRegistry
from app.visual.factory import VisualAssetFactory


def create_app(
    data_dir: Path | None = None,
    web_dist_dir: Path | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    base_settings = settings if settings is not None else Settings.from_env()
    resolved_settings = replace(
        base_settings,
        data_dir=data_dir if data_dir is not None else base_settings.data_dir,
        web_dist_dir=web_dist_dir if web_dist_dir is not None else base_settings.web_dist_dir,
    )

    memory_store = MemoryStore(resolved_settings.memory_dir)
    dag_store = EpisodeDAGStore(resolved_settings.cas_dir, resolved_settings.episodes_dir)
    skill_registry = SkillRegistry()
    director = PilotDirector(resolved_settings, memory_store, skill_registry)
    pi_bridge = build_runtime_bridge(
        settings=resolved_settings,
        dag=dag_store,
        memory=memory_store,
        skills=skill_registry,
    )
    parent_store = ParentStore(resolved_settings.knowledge_packs_dir)
    pack_manager = DomainPackManager(parent_store)
    triage_engine = ViralBatchTriageEngine(parent_store, pack_manager)
    vault_index = KnowledgeVaultIndex(resolved_settings, parent_store)
    trend_registry = TrendAdapterRegistry(resolved_settings)
    topic_generator = TopicSlateGenerator(
        settings=resolved_settings,
        parent_store=parent_store,
        pack_manager=pack_manager,
        vault_index=vault_index,
        dag_store=dag_store,
    )
    redline_scanner = RedlineScanner(parent_store)
    plain_rewriter = BossPlainSpeechRewriter(
        settings=resolved_settings,
        parent_store=parent_store,
        memory_store=memory_store,
        scanner=redline_scanner,
    )
    audio_aligner = AudioAligner(resolved_settings)
    voice_engine = VoiceCapsuleEngine(
        settings=resolved_settings,
        dag_store=dag_store,
        aligner=audio_aligner,
    )
    visual_factory = VisualAssetFactory(
        settings=resolved_settings,
        dag_store=dag_store,
    )
    stitcher = SegmentStitcher(
        settings=resolved_settings,
        dag_store=dag_store,
        visual_factory=visual_factory,
        voice_engine=voice_engine,
    )
    style_dna_extractor = StyleDnaExtractor(
        settings=resolved_settings,
        parent_store=parent_store,
        dag_store=dag_store,
    )
    if hasattr(pi_bridge, "attach_visual_factory"):
        pi_bridge.attach_visual_factory(visual_factory)

    state = StudioState(
        settings=resolved_settings,
        memory=memory_store,
        dag=dag_store,
        skills=skill_registry,
        director=director,
        pi_bridge=pi_bridge,
        parent_store=parent_store,
        pack_manager=pack_manager,
        triage_engine=triage_engine,
        vault_index=vault_index,
        trend_registry=trend_registry,
        topic_generator=topic_generator,
        redline_scanner=redline_scanner,
        plain_rewriter=plain_rewriter,
        voice_engine=voice_engine,
        visual_factory=visual_factory,
        style_dna_extractor=style_dna_extractor,
        stitcher=stitcher,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            state.vault_index.close()
            state.pi_bridge.close()

    app = FastAPI(
        title="MediaPilot Control Plane",
        version="0.2.0",
        description="AI-Native Short-Film Creation Desk with Pi RPC runtime, KV-cache frozen prefix, and 1:1 Session<->CAS DAG.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def session_token_guard(request, call_next):  # type: ignore[no-untyped-def]
        expected_token = os.environ.get("MEDIAPILOT_SESSION_TOKEN", "").strip()
        if expected_token and request.url.path.startswith("/api/"):
            provided = request.headers.get("X-MediaPilot-Session", "").strip()
            if not provided or not hmac.compare_digest(provided, expected_token):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing MediaPilot session token"},
                )
        return await call_next(request)

    @app.get("/healthz")
    def healthz() -> dict[str, object]:
        return {
            "status": "ok",
            "version": "0.2.0",
            "director_mode": "llm" if resolved_settings.has_live_llm else "deterministic_offline",
            "runtime_bridge": pi_bridge.bridge_kind,
            "llm_provider": resolved_settings.llm_provider,
            "llm_model": resolved_settings.llm_model,
            "embedding_provider": resolved_settings.embedding_provider,
            "embedding_model": resolved_settings.embedding_model,
            "embedding_dim": resolved_settings.embedding_dim,
            "credentials_configured": resolved_settings.has_configured_key,
            "web_dist_mounted": bool(resolved_settings.web_dist_dir),
        }

    app.include_router(create_router(state))
    app.state.studio = state

    if resolved_settings.web_dist_dir and (resolved_settings.web_dist_dir / "index.html").is_file():
        dist = resolved_settings.web_dist_dir
        assets_dir = dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "healthz":
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and dist in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app


app = create_app()

"""FastAPI application entrypoint for MediaPilot Control Plane."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agents.director import PilotDirector
from app.api.routes import StudioState, create_router
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.memory.store import MemoryStore
from app.skills.registry import SkillRegistry


def create_app(data_dir: Path | None = None, web_dist_dir: Path | None = None) -> FastAPI:
    base_settings = Settings()
    settings = replace(
        base_settings,
        data_dir=data_dir if data_dir is not None else base_settings.data_dir,
        web_dist_dir=web_dist_dir if web_dist_dir is not None else base_settings.web_dist_dir,
    )

    memory_store = MemoryStore(settings.memory_dir)
    dag_store = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    skill_registry = SkillRegistry()
    director = PilotDirector(settings, memory_store, skill_registry)

    state = StudioState(
        settings=settings,
        memory=memory_store,
        dag=dag_store,
        skills=skill_registry,
        director=director,
    )

    app = FastAPI(
        title="MediaPilot Control Plane",
        version="0.1.0",
        description="AI-Native Short-Film Director's Desk with 3-tier Markdown memory and CAS DAG.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    def healthz() -> dict[str, object]:
        return {
            "status": "ok",
            "version": "0.1.0",
            "director_mode": "llm" if settings.has_live_llm else "deterministic_offline",
            "web_dist_mounted": bool(settings.web_dist_dir),
        }

    app.include_router(create_router(state))
    app.state.studio = state

    if settings.web_dist_dir and (settings.web_dist_dir / "index.html").is_file():
        dist = settings.web_dist_dir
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

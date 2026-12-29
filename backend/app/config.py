"""Environment-driven runtime settings using strictly relative project paths."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _resolve_relative(raw: str, base: Path = PROJECT_ROOT) -> Path:
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (base / candidate).resolve()


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = field(
        default_factory=lambda: _resolve_relative(os.getenv("MEDIAPILOT_DATA_DIR", "runtime_data"))
    )
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", "").strip())
    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    )
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini").strip())
    tts_provider: str = field(
        default_factory=lambda: os.getenv("TTS_PROVIDER", "hf_zerogpu_pool").strip()
    )
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            origin.strip()
            for origin in os.getenv(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        )
    )
    web_dist_dir: Path | None = field(default_factory=lambda: _detect_web_dist())

    @property
    def has_live_llm(self) -> bool:
        key = self.llm_api_key
        if not key or key.lower() in {"your_key_here", "placeholder", "changeme"}:
            return False
        return True

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    @property
    def cas_dir(self) -> Path:
        return self.data_dir / "cas"

    @property
    def episodes_dir(self) -> Path:
        return self.data_dir / "episodes"


def _detect_web_dist() -> Path | None:
    override = os.getenv("MEDIAPILOT_WEB_DIST", "").strip()
    candidates = [
        _resolve_relative(override) if override else None,
        PROJECT_ROOT / "web_dist",
        PROJECT_ROOT / "frontend" / "dist",
    ]
    for path in candidates:
        if path and path.is_dir() and (path / "index.html").is_file():
            return path
    return None

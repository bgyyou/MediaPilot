"""Environment-driven runtime settings with safe out-of-repo ~/.mediapilot/.env loading.

Precedence:
  1. Explicit process environment variables (os.environ)
  2. Out-of-repo user config: ~/.mediapilot/.env (if present)
  3. Project-local config: <project_root>/.env (if present)

Security invariant:
  Secret fields use repr=False and are never exposed in API payloads, summaries, or logs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[2]

_PLACEHOLDER_VALUES = {
    "",
    "your_key_here",
    "your_token_here",
    "your_secret_here",
    "placeholder",
    "changeme",
    "replace_me",
    "dummy",
}


def _resolve_relative(raw: str, base: Path = PROJECT_ROOT) -> Path:
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (base / candidate).resolve()


def parse_dotenv_file(path: Path) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without mutating global os.environ."""
    if not path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, raw_val = line.split("=", 1)
        key = key.strip()
        if not key:
            continue
        val = raw_val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].strip()
        parsed[key] = val
    return parsed


def load_merged_env(
    environ: Mapping[str, str] | None = None,
    user_env_path: Path | None = None,
    project_env_path: Path | None = None,
) -> dict[str, str]:
    """Merge project .env (lowest), ~/.mediapilot/.env (middle), and process environ (highest)."""
    proc_env = os.environ if environ is None else environ
    resolved_user_env = (
        user_env_path
        if user_env_path is not None
        else (Path.home() / ".mediapilot" / ".env")
    )
    resolved_project_env = (
        project_env_path if project_env_path is not None else (PROJECT_ROOT / ".env")
    )

    merged: dict[str, str] = {}
    for source in (
        parse_dotenv_file(resolved_project_env),
        parse_dotenv_file(resolved_user_env),
    ):
        for k, v in source.items():
            if v != "":
                merged[k] = v
            elif k not in merged:
                merged[k] = v

    for k, v in proc_env.items():
        if v != "" or k not in merged:
            merged[k] = v
    return merged


def _is_real_secret(value: str) -> bool:
    cleaned = value.strip()
    return bool(cleaned) and cleaned.lower() not in _PLACEHOLDER_VALUES


def _detect_web_dist(env: Mapping[str, str]) -> Path | None:
    override = env.get("MEDIAPILOT_WEB_DIST", "").strip()
    candidates = [
        _resolve_relative(override) if override else None,
        PROJECT_ROOT / "web_dist",
        PROJECT_ROOT / "frontend" / "dist",
    ]
    for path in candidates:
        if path and path.is_dir() and (path / "index.html").is_file():
            return path
    return None


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT
    data_dir: Path = field(default_factory=lambda: _resolve_relative("runtime_data"))
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3-flash-preview"
    llm_lite_model: str = "gemini-3.5-flash-lite"
    llm_base_url: str = "https://api.openai.com/v1"
    gemini_api_key: str = field(default="", repr=False)
    llm_api_key: str = field(default="", repr=False)
    hf_token: str = field(default="", repr=False)
    embedding_provider: str = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 3072
    tts_provider: str = "hf_zerogpu_pool"
    # Stage 0 hard boundary: never perform live external LLM HTTP calls in Stage 0.
    allow_live_network_llm: bool = False
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    web_dist_dir: Path | None = None

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        user_env_path: Path | None = None,
        project_env_path: Path | None = None,
    ) -> "Settings":
        env = load_merged_env(
            environ=environ,
            user_env_path=user_env_path,
            project_env_path=project_env_path,
        )
        raw_dim = env.get("EMBEDDING_DIM", "3072").strip()
        try:
            embedding_dim = max(64, int(raw_dim))
        except ValueError:
            embedding_dim = 3072

        origins = tuple(
            origin.strip()
            for origin in env.get(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        )
        return cls(
            project_root=PROJECT_ROOT,
            data_dir=_resolve_relative(env.get("MEDIAPILOT_DATA_DIR", "runtime_data").strip() or "runtime_data"),
            llm_provider=env.get("LLM_PROVIDER", "gemini").strip() or "gemini",
            llm_model=env.get("LLM_MODEL", "gemini-3-flash-preview").strip() or "gemini-3-flash-preview",
            llm_lite_model=env.get("LLM_LITE_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            llm_base_url=env.get("LLM_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1",
            gemini_api_key=env.get("GEMINI_API_KEY", "").strip(),
            llm_api_key=env.get("LLM_API_KEY", "").strip(),
            hf_token=env.get("HF_TOKEN", "").strip(),
            embedding_provider=env.get("EMBEDDING_PROVIDER", "gemini").strip() or "gemini",
            embedding_model=env.get("EMBEDDING_MODEL", "gemini-embedding-001").strip() or "gemini-embedding-001",
            embedding_dim=embedding_dim,
            tts_provider=env.get("TTS_PROVIDER", "hf_zerogpu_pool").strip() or "hf_zerogpu_pool",
            allow_live_network_llm=False,
            cors_origins=origins,
            web_dist_dir=_detect_web_dist(env),
        )

    @property
    def has_configured_key(self) -> bool:
        return _is_real_secret(self.gemini_api_key) or _is_real_secret(self.llm_api_key)

    @property
    def has_live_llm(self) -> bool:
        return self.allow_live_network_llm and self.has_configured_key

    def public_summary(self) -> dict[str, object]:
        """Safe non-sensitive runtime summary suitable for diagnostics/drawer endpoints."""
        return {
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_lite_model": self.llm_lite_model,
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model,
            "embedding_dim": self.embedding_dim,
            "credentials_configured": self.has_configured_key,
            "runtime_bridge": "deterministic_stub",
        }

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    @property
    def cas_dir(self) -> Path:
        return self.data_dir / "cas"

    @property
    def episodes_dir(self) -> Path:
        return self.data_dir / "episodes"

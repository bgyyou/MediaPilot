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
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Mapping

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

RuntimeBridgeMode = Literal["auto", "pi_rpc", "stub"]


def _resolve_relative(raw: str, base: Path = PROJECT_ROOT) -> Path:
    expanded = Path(raw).expanduser()
    return expanded.resolve() if expanded.is_absolute() else (base / expanded).resolve()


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


def _parse_bool_flag(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    cleaned = raw.strip().lower()
    if cleaned in {"1", "true", "yes", "on"}:
        return True
    if cleaned in {"0", "false", "no", "off"}:
        return False
    return default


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
    cache_dir_override: Path | None = None
    knowledge_dir_override: Path | None = None
    llm_provider: str = "gemini"
    llm_model: str = "gemini-3-flash-preview"
    llm_lite_model: str = "gemini-3.5-flash-lite"
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_base_url: str = "https://api.openai.com/v1"
    gemini_api_key: str = field(default="", repr=False)
    gemini_director_api_key: str = field(default="", repr=False)
    gemini_embedding_api_key: str = field(default="", repr=False)
    llm_api_key: str = field(default="", repr=False)
    bailian_api_key: str = field(default="", repr=False)
    siliconflow_api_key: str = field(default="", repr=False)
    fish_audio_api_key: str = field(default="", repr=False)
    hf_token: str = field(default="", repr=False)
    dashscope_ws_url: str = "wss://dashscope.aliyuncs.com/api-ws/v1/inference/"
    dashscope_http_base: str = "https://dashscope.aliyuncs.com/api/v1"
    dashscope_compat_base: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    embedding_provider: str = "gemini"
    embedding_model: str = "gemini-embedding-2"
    embedding_dim: int = 3072
    ammo_backend: str = "auto"
    dailyhot_base_url: str = "http://127.0.0.1:6688"
    douyin_api_base_url: str = "http://127.0.0.1:8080"
    xhs_mcp_url: str = "http://127.0.0.1:18060"
    reddit_client_id: str = field(default="", repr=False)
    reddit_client_secret: str = field(default="", repr=False)
    reddit_user_agent: str = "MediaPilot-OSS/0.2"
    tikhub_api_key: str = field(default="", repr=False)
    xurl_bearer_token: str = field(default="", repr=False)
    tts_provider: str = "hf_zerogpu_pool"
    runtime_bridge_mode: RuntimeBridgeMode = "auto"
    offline_mode: bool = False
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
        raw_bailian = env.get("BAILIAN_API_KEY", "").strip()
        raw_dashscope = env.get("DASHSCOPE_API_KEY", "").strip()
        bailian_cred = (
            raw_bailian
            if _is_real_secret(raw_bailian)
            else (
                raw_dashscope
                if _is_real_secret(raw_dashscope)
                else (raw_bailian or raw_dashscope)
            )
        )
        silicon_cred = env.get("SILICONFLOW_API_KEY", "").strip()

        raw_emb_prov = env.get("EMBEDDING_PROVIDER", "").strip().lower()
        if raw_emb_prov in {"", "auto"}:
            if _is_real_secret(bailian_cred):
                resolved_emb_prov = "bailian"
            elif _is_real_secret(silicon_cred):
                resolved_emb_prov = "siliconflow"
            else:
                resolved_emb_prov = "gemini"
        elif raw_emb_prov in {"bailian", "dashscope"}:
            resolved_emb_prov = "bailian"
        else:
            resolved_emb_prov = raw_emb_prov

        raw_emb_model = env.get("EMBEDDING_MODEL", "").strip()
        if resolved_emb_prov == "bailian":
            resolved_emb_model = (
                raw_emb_model
                if (raw_emb_model and "gemini" not in raw_emb_model.lower())
                else "text-embedding-v4"
            )
        elif resolved_emb_prov == "siliconflow":
            resolved_emb_model = (
                raw_emb_model
                if (raw_emb_model and "gemini" not in raw_emb_model.lower())
                else "BAAI/bge-m3"
            )
        else:
            resolved_emb_model = (
                raw_emb_model
                if (raw_emb_model and "text-embedding-v" not in raw_emb_model.lower())
                else "gemini-embedding-2"
            )

        default_dim = 1024 if resolved_emb_prov in {"bailian", "siliconflow"} else 3072
        raw_dim = env.get("EMBEDDING_DIM", "").strip()
        if raw_dim:
            try:
                embedding_dim = max(64, int(raw_dim))
            except ValueError:
                embedding_dim = default_dim
        else:
            embedding_dim = default_dim
        if resolved_emb_prov == "bailian" and embedding_dim not in {64, 128, 256, 512, 768, 1024, 1536, 2048}:
            embedding_dim = 1024

        origins = tuple(
            origin.strip()
            for origin in env.get(
                "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if origin.strip()
        )

        raw_bridge = env.get("MEDIAPILOT_RUNTIME_BRIDGE", "auto").strip().lower()
        bridge_mode: RuntimeBridgeMode = (
            raw_bridge if raw_bridge in {"auto", "pi_rpc", "stub"} else "auto"  # type: ignore[assignment]
        )
        offline_mode = _parse_bool_flag(env.get("MEDIAPILOT_OFFLINE"), default=False)

        # Live outbound LLM HTTP calls are strictly opt-in via MEDIAPILOT_LIVE_LLM=1 in tests,
        # or auto-enabled in normal server startup when not running under pytest/offline mode.
        explicit_live = env.get("MEDIAPILOT_LIVE_LLM")
        if explicit_live is not None:
            allow_live = _parse_bool_flag(explicit_live, default=False) and not offline_mode
        else:
            in_pytest = "PYTEST_CURRENT_TEST" in os.environ or environ is not None
            allow_live = (not in_pytest) and (not offline_mode)

        raw_kb_dir = env.get("MEDIAPILOT_KNOWLEDGE_DIR", "").strip()
        kb_override = _resolve_relative(raw_kb_dir) if raw_kb_dir else None
        raw_cache_dir = env.get("MEDIAPILOT_CACHE_DIR", "").strip()
        cache_override = _resolve_relative(raw_cache_dir) if raw_cache_dir else None

        fish_cred = env.get("FISH_AUDIO_API_KEY", "").strip()
        raw_tts_prov = env.get("TTS_PROVIDER", "").strip()
        if raw_tts_prov.lower() in {"", "auto"}:
            if _is_real_secret(bailian_cred):
                resolved_tts_prov = "bailian_cosyvoice_v35"
            elif _is_real_secret(fish_cred):
                resolved_tts_prov = "fish_audio_s3"
            elif any(
                _is_real_secret(env.get(k, ""))
                for k in ("GEMINI_DIRECTOR_API_KEY", "GEMINI_API_KEY", "GEMINI_EMBEDDING_API_KEY")
            ):
                resolved_tts_prov = "gemini_flash_tts"
            else:
                resolved_tts_prov = "hf_zerogpu_pool"
        else:
            resolved_tts_prov = raw_tts_prov

        return cls(
            project_root=PROJECT_ROOT,
            data_dir=_resolve_relative(env.get("MEDIAPILOT_DATA_DIR", "runtime_data").strip() or "runtime_data"),
            cache_dir_override=cache_override,
            knowledge_dir_override=kb_override,
            llm_provider=env.get("LLM_PROVIDER", "gemini").strip() or "gemini",
            llm_model=env.get("LLM_MODEL", "gemini-3-flash-preview").strip() or "gemini-3-flash-preview",
            llm_lite_model=env.get("LLM_LITE_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite",
            gemini_api_base=env.get(
                "GEMINI_API_BASE", "https://generativelanguage.googleapis.com/v1beta"
            ).strip()
            or "https://generativelanguage.googleapis.com/v1beta",
            llm_base_url=env.get("LLM_BASE_URL", "https://api.openai.com/v1").strip() or "https://api.openai.com/v1",
            gemini_api_key=env.get("GEMINI_API_KEY", "").strip(),
            gemini_director_api_key=env.get("GEMINI_DIRECTOR_API_KEY", "").strip(),
            gemini_embedding_api_key=env.get("GEMINI_EMBEDDING_API_KEY", "").strip(),
            llm_api_key=env.get("LLM_API_KEY", "").strip(),
            bailian_api_key=bailian_cred,
            siliconflow_api_key=silicon_cred,
            fish_audio_api_key=fish_cred,
            hf_token=env.get("HF_TOKEN", "").strip(),
            dashscope_ws_url=env.get(
                "DASHSCOPE_WS_URL", "wss://dashscope.aliyuncs.com/api-ws/v1/inference/"
            ).strip()
            or "wss://dashscope.aliyuncs.com/api-ws/v1/inference/",
            dashscope_http_base=env.get(
                "DASHSCOPE_HTTP_BASE", "https://dashscope.aliyuncs.com/api/v1"
            ).strip()
            or "https://dashscope.aliyuncs.com/api/v1",
            dashscope_compat_base=env.get(
                "DASHSCOPE_COMPAT_BASE", "https://dashscope.aliyuncs.com/compatible-mode/v1"
            ).strip()
            or "https://dashscope.aliyuncs.com/compatible-mode/v1",
            embedding_provider=resolved_emb_prov,
            embedding_model=resolved_emb_model,
            embedding_dim=embedding_dim,
            ammo_backend=env.get("AMMO_BACKEND", "auto").strip().lower() or "auto",
            dailyhot_base_url=env.get("DAILYHOT_BASE_URL", "http://127.0.0.1:6688").strip() or "http://127.0.0.1:6688",
            douyin_api_base_url=env.get("DOUYIN_API_BASE_URL", "http://127.0.0.1:8080").strip() or "http://127.0.0.1:8080",
            xhs_mcp_url=env.get("XHS_MCP_URL", "http://127.0.0.1:18060").strip() or "http://127.0.0.1:18060",
            reddit_client_id=env.get("REDDIT_CLIENT_ID", "").strip(),
            reddit_client_secret=env.get("REDDIT_CLIENT_SECRET", "").strip(),
            reddit_user_agent=env.get("REDDIT_USER_AGENT", "MediaPilot-OSS/0.2").strip() or "MediaPilot-OSS/0.2",
            tikhub_api_key=env.get("TIKHUB_API_KEY", "").strip(),
            xurl_bearer_token=env.get("XURL_BEARER_TOKEN", "").strip(),
            tts_provider=resolved_tts_prov,
            runtime_bridge_mode=bridge_mode,
            offline_mode=offline_mode,
            allow_live_network_llm=allow_live,
            cors_origins=origins,
            web_dist_dir=_detect_web_dist(env),
        )

    @property
    def candidate_gemini_keys(self) -> tuple[str, ...]:
        """Ordered deduplicated Gemini Developer API credentials for Free Tier PerDay failover."""
        ordered: list[str] = []
        for candidate in (
            self.gemini_director_api_key,
            self.gemini_api_key,
            self.gemini_embedding_api_key,
        ):
            if _is_real_secret(candidate):
                cleaned = candidate.strip()
                if cleaned not in ordered:
                    ordered.append(cleaned)
        return tuple(ordered)

    @property
    def effective_gemini_director_key(self) -> str:
        creds = self.candidate_gemini_keys
        return creds[0] if creds else ""

    @property
    def effective_gemini_embedding_key(self) -> str:
        if _is_real_secret(self.gemini_embedding_api_key):
            return self.gemini_embedding_api_key.strip()
        if _is_real_secret(self.gemini_api_key):
            return self.gemini_api_key.strip()
        if _is_real_secret(self.gemini_director_api_key):
            return self.gemini_director_api_key.strip()
        return ""

    @property
    def effective_bailian_api_key(self) -> str:
        return self.bailian_api_key.strip() if _is_real_secret(self.bailian_api_key) else ""

    @property
    def effective_siliconflow_api_key(self) -> str:
        return self.siliconflow_api_key.strip() if _is_real_secret(self.siliconflow_api_key) else ""

    @property
    def effective_fish_audio_api_key(self) -> str:
        return self.fish_audio_api_key.strip() if _is_real_secret(self.fish_audio_api_key) else ""

    @property
    def has_configured_key(self) -> bool:
        return (
            bool(self.effective_gemini_director_key)
            or _is_real_secret(self.gemini_embedding_api_key)
            or _is_real_secret(self.llm_api_key)
            or bool(self.effective_bailian_api_key)
            or bool(self.effective_siliconflow_api_key)
            or bool(self.effective_fish_audio_api_key)
        )

    @property
    def has_live_llm(self) -> bool:
        return self.allow_live_network_llm and (
            bool(self.effective_gemini_director_key)
            or _is_real_secret(self.llm_api_key)
            or bool(self.effective_bailian_api_key)
        )

    def public_summary(self, runtime_bridge_label: str = "deterministic_stub") -> dict[str, object]:
        """Safe non-sensitive runtime summary suitable for diagnostics/drawer endpoints."""
        return {
            "llm_provider": self.llm_provider,
            "llm_model": self.llm_model,
            "llm_lite_model": self.llm_lite_model,
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model,
            "embedding_dim": self.embedding_dim,
            "credentials_configured": self.has_configured_key,
            "live_llm_enabled": self.has_live_llm,
            "runtime_bridge": runtime_bridge_label,
        }

    @property
    def memory_dir(self) -> Path:
        return self.data_dir / "memory"

    @property
    def cas_dir(self) -> Path:
        return self.data_dir / "cas"

    @property
    def audio_cas_dir(self) -> Path:
        return self.cas_dir / "audio"

    @property
    def visual_cas_dir(self) -> Path:
        return self.cas_dir / "visual"

    @property
    def visual_thumbs_dir(self) -> Path:
        return self.cas_dir / "visual_thumbs"

    @property
    def scratch_cache_dir(self) -> Path:
        """Off-repo scratch directory for HyperFrames frame renders and browser capture temp files."""
        if self.cache_dir_override is not None:
            return self.cache_dir_override
        env_cache = os.environ.get("MEDIAPILOT_CACHE_DIR", "").strip()
        if env_cache:
            return _resolve_relative(env_cache)
        return Path(tempfile.gettempdir()) / "mediapilot-cache"

    @property
    def voices_dir(self) -> Path:
        return self.data_dir / "voices"

    @property
    def episodes_dir(self) -> Path:
        return self.data_dir / "episodes"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def knowledge_dir(self) -> Path:
        return self.knowledge_dir_override if self.knowledge_dir_override is not None else (self.data_dir / "knowledge")

    @property
    def knowledge_packs_dir(self) -> Path:
        kb = self.knowledge_dir
        if self.knowledge_dir_override is not None and (
            kb.name == "domain_packs" or any((kb / p / "pack.json").is_file() for p in ("fde_enterprise", "fde_frontier_ai_pm"))
        ):
            return kb
        return kb / "packs"

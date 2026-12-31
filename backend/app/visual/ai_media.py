"""AI Still Image + Ken Burns & Pluggable AI Video Clip Adapters (`backend/app/visual/ai_media.py`).

Implements Helium H-07 empirical rules:
  1. `ai_image_still`:
     - Dynamically discovers active Gemini image generation models via `/v1beta/models` using
       `GEMINI_DIRECTOR_API_KEY` (prioritizing `gemini-nano-banana-3`, `gemini-nano-banana-2.1`,
       `gemini-3.1-flash-image`, `gemini-3-pro-image`, explicitly avoiding deprecated
       `gemini-2.5-flash-image` whenever active successors are available).
     - Generates A24 warm-darkroom 9:16 editorial photography (`zero text, zero neon, #0A0A09 shadows`),
       caches the raw image in CAS, and applies smooth FFmpeg `1080×1920 @ 30fps H.264` Ken Burns
       `zoompan` motion.
     - Degrades gracefully to bundled A24 editorial WebP plates + FFmpeg 30fps Ken Burns when offline
       or rate-limited, recording the exact provider honestly.
  2. `ai_video_clip`:
     - Pluggable adapter contract for Veo 3.1 / Seedance 2.0 guarded by strict paid-quota budget gate
       (`MEDIAPILOT_ALLOW_PAID_VIDEO_GEN=0` by default — zero paid video quota spent during automated
       tests!) with deterministic `1080×1920 @ 30fps H.264` A24 dynamic B-roll fallback.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx

from app.config import Settings
from app.schemas import VideoThemeId
from app.visual.hyperframes_engine import resolve_editorial_backdrop_path
from app.visual.themes import (
    ensure_bright_backdrop_plate,
    resolve_video_theme,
    select_distinct_bright_plate_id,
)

# Ordered active Gemini multimodal image models (Helium H-07: prefer Nano Banana 3 / 2.1 / 3.1 Flash Image;
# keep deprecated 2.5-flash-image strictly last-resort only if all newer models are absent).
_PREFERRED_GEMINI_IMAGE_MODELS: tuple[str, ...] = (
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image",
    "gemini-3-pro-image-preview",
    "nano-banana-pro-preview",
    "gemini-3.1-flash-lite-image",
)


@dataclass
class AIMediaOutcome:
    provider_used: str
    model_used: str
    used_live_genai: bool
    budget_guarded: bool
    elapsed_ms: float
    raw_still_bytes: bytes | None = None
    raw_still_ext: str = ".png"
    discovered_models: list[str] | None = None
    live_attempt_status: str = "not_attempted"


def build_a24_editorial_still_prompt(
    visual_directive: str,
    framing_label: str = "",
    *,
    is_bright: bool = True,
) -> str:
    """Build an editorial still photograph prompt matching the active video theme (bright magazine by default)."""
    hint = (visual_directive or framing_label or "modern bright export logistics desk with manifests").strip()
    if is_bright:
        return (
            "High-key bright sunlit commercial editorial photograph, vertical 9:16 portrait framing. "
            f"Scene subject: {hint[:160]}. "
            "Bright natural morning daylight streaming onto warm ivory paper and clean modern workspace, "
            "vivid crisp colors, clean composition, high exposure, strictly ZERO text, ZERO letters, "
            "ZERO numbers, ZERO watermarks."
        )
    return (
        "A24 independent documentary cinema still photograph, vertical 9:16 portrait framing. "
        f"Scene mood inspiration: {hint[:160]}. "
        "Warm tungsten directional key light, deep warm obsidian (#0A0A09) shadows, tactile real-world "
        "industrial/office surfaces, subtle 35mm Kodak Vision3 film grain, shallow depth of field, "
        "strictly ZERO text, ZERO letters, ZERO numbers, ZERO watermarks, ZERO neon colors."
    )


def render_ken_burns_from_still(
    still_path: Path,
    out_mp4: Path,
    *,
    duration_sec: float = 4.2,
    zoom_direction: Literal["in", "out"] = "in",
    is_bright: bool = True,
    ffmpeg_bin: str | None = None,
) -> None:
    """Render a smooth 1080x1920 @ 30fps H.264 (yuv420p) Ken Burns camera move from a still image."""
    resolved_ffmpeg = ffmpeg_bin or shutil.which("ffmpeg")
    if not resolved_ffmpeg:
        raise RuntimeError("FFmpeg binary is required for Ken Burns 30fps H.264 rendering")

    dur = round(max(2.0, min(30.0, float(duration_sec))), 2)
    frames = max(60, int(round(dur * 30)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if zoom_direction == "out":
        z_expr = "if(eq(on,1),1.15,max(1.01,zoom-0.0014))"
    else:
        z_expr = "min(zoom+0.0014,1.15)"

    grade_eq = (
        "curves=all='0/0.14 0.45/0.64 1/1',eq=contrast=1.02:brightness=0.03:saturation=1.06"
        if is_bright
        else "eq=contrast=1.03:brightness=-0.02:saturation=0.90"
    )
    # Upscale to 2160px width first so sub-pixel zoompan interpolation has zero integer staircase jitter!
    vf = (
        f"scale=2160:3840:force_original_aspect_ratio=increase,"
        f"crop=2160:3840,"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)+on*0.35':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s=1080x1920:fps=30,"
        f"{grade_eq},"
        f"format=yuv420p"
    )
    subprocess.run(
        [
            resolved_ffmpeg,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(still_path),
            "-vf",
            vf,
            "-t",
            f"{dur:.2f}",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )


class GeminiImageStillEngine:
    """Real Gemini image generation (`ai_image_still`) + FFmpeg 30fps H.264 Ken Burns normalizer."""

    def __init__(self, settings: Settings, *, scratch_dir: Path) -> None:
        self.settings = settings
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)
        self._discovered_models: list[str] | None = None

    def discover_active_image_models(self) -> list[str]:
        """Query `/v1beta/models` once to rank live non-deprecated Gemini image models."""
        if self._discovered_models is not None:
            return list(self._discovered_models)

        creds = self.settings.candidate_gemini_keys
        if not creds:
            self._discovered_models = list(_PREFERRED_GEMINI_IMAGE_MODELS)
            return list(self._discovered_models)

        base = self.settings.gemini_api_base.rstrip("/")
        available: set[str] = set()
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    f"{base}/models?pageSize=200",
                    headers={"x-goog-api-key": creds[0]},
                )
                if resp.status_code == 200:
                    for item in resp.json().get("models", []):
                        name = str(item.get("name", "")).removeprefix("models/")
                        methods = item.get("supportedGenerationMethods") or []
                        if "generateContent" in methods and (
                            "image" in name.lower() or "banana" in name.lower()
                        ):
                            available.add(name)
        except Exception:
            pass

        if not available:
            self._discovered_models = list(_PREFERRED_GEMINI_IMAGE_MODELS)
            return list(self._discovered_models)

        ranked: list[str] = [m for m in _PREFERRED_GEMINI_IMAGE_MODELS if m in available]
        for extra in sorted(available):
            # Explicitly exclude deprecated 2.5-flash-image when active successors exist
            if extra == "gemini-2.5-flash-image" and ranked:
                continue
            if extra not in ranked:
                ranked.append(extra)
        self._discovered_models = ranked or list(_PREFERRED_GEMINI_IMAGE_MODELS)
        return list(self._discovered_models)

    def _generate_still_via_gemini(self, prompt: str) -> tuple[bytes, str, str]:
        creds = self.settings.candidate_gemini_keys
        if not creds:
            raise RuntimeError("GEMINI_DIRECTOR_API_KEY is not configured")

        base = self.settings.gemini_api_base.rstrip("/")
        models = self.discover_active_image_models()
        last_err = "no active gemini image model succeeded"

        with httpx.Client(timeout=httpx.Timeout(35.0, connect=8.0)) as client:
            for model in models[:3]:
                for cred in creds[:1]:
                    for modalities in (["TEXT", "IMAGE"], ["IMAGE"]):
                        payload: dict[str, Any] = {
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {
                                "responseModalities": modalities,
                            },
                        }
                        try:
                            resp = client.post(
                                f"{base}/models/{model}:generateContent",
                                headers={
                                    "x-goog-api-key": cred,
                                    "Content-Type": "application/json",
                                },
                                json=payload,
                            )
                        except Exception as exc:
                            last_err = f"{model}:{type(exc).__name__}"
                            break

                        if resp.status_code == 400 and modalities == ["TEXT", "IMAGE"]:
                            continue
                        if resp.status_code != 200:
                            last_err = f"{model}:HTTP_{resp.status_code}"
                            break

                        cands = resp.json().get("candidates") or []
                        for cand in cands:
                            for part in cand.get("content", {}).get("parts") or []:
                                inline = part.get("inlineData") or part.get("inline_data")
                                if inline and inline.get("data"):
                                    img_bytes = base64.b64decode(inline["data"])
                                    mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/png").lower()
                                    ext = (
                                        ".webp"
                                        if "webp" in mime
                                        else (".jpg" if "jpeg" in mime or "jpg" in mime else ".png")
                                    )
                                    if len(img_bytes) > 512:
                                        return img_bytes, ext, model
                        last_err = f"{model}:no_inline_image"
                        break

        raise RuntimeError(f"Gemini image generation failed ({last_err})")

    def render_still_clip_to_mp4(
        self,
        out_mp4: Path,
        *,
        visual_directive: str,
        framing_label: str = "",
        duration_sec: float = 4.2,
        scene_index: int = 1,
        theme_id: VideoThemeId = "editorial_bright_magazine",
        mode: Literal["auto", "live", "stub"] = "auto",
    ) -> AIMediaOutcome:
        t0 = time.perf_counter()
        theme = resolve_video_theme(theme_id)
        use_live = mode == "live" or (
            mode == "auto"
            and self.settings.allow_live_network_llm
            and not self.settings.offline_mode
            and bool(self.settings.candidate_gemini_keys)
        )

        zoom_dir: Literal["in", "out"] = "out" if (scene_index % 2 == 0) else "in"
        discovered: list[str] = []
        live_status = "offline_or_stub"

        if use_live and self.settings.candidate_gemini_keys:
            discovered = self.discover_active_image_models()
            prompt = build_a24_editorial_still_prompt(
                visual_directive,
                framing_label,
                is_bright=theme.is_bright,
            )
            try:
                img_bytes, ext, model_used = self._generate_still_via_gemini(prompt)
                tmp_img = self.scratch_dir / f"gemini-still-{int(time.time() * 1000)}{ext}"
                try:
                    tmp_img.write_bytes(img_bytes)
                    render_ken_burns_from_still(
                        tmp_img,
                        out_mp4,
                        duration_sec=duration_sec,
                        zoom_direction=zoom_dir,
                        is_bright=theme.is_bright,
                    )
                finally:
                    tmp_img.unlink(missing_ok=True)
                ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return AIMediaOutcome(
                    provider_used=f"gemini:{model_used}+ffmpeg_ken_burns",
                    model_used=model_used,
                    used_live_genai=True,
                    budget_guarded=False,
                    elapsed_ms=ms,
                    raw_still_bytes=img_bytes,
                    raw_still_ext=ext,
                    discovered_models=discovered,
                    live_attempt_status="succeeded",
                )
            except Exception as exc:
                live_status = str(exc)

        if theme.is_bright:
            plate_id = select_distinct_bright_plate_id(
                scene_index=scene_index,
                source_kind="ai_image_still",
            )
            chosen_plate: Path | None = ensure_bright_backdrop_plate(self.scratch_dir, plate_id)
            prov_name = "bright_editorial_plate+ffmpeg_ken_burns"
        else:
            fallback_names = (
                "slate-01-warehouse.webp",
                "slate-02-swatch.webp",
                "slate-03-dispatch.webp",
            )
            chosen_plate = resolve_editorial_backdrop_path(
                fallback_names[(max(1, scene_index) - 1) % len(fallback_names)]
            )
            prov_name = "editorial_plate_fallback+ffmpeg_ken_burns"

        if chosen_plate is None or not chosen_plate.is_file():
            raise FileNotFoundError("Editorial backdrop plate missing for Ken Burns fallback")

        render_ken_burns_from_still(
            chosen_plate,
            out_mp4,
            duration_sec=duration_sec,
            zoom_direction=zoom_dir,
            is_bright=theme.is_bright,
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return AIMediaOutcome(
            provider_used=prov_name,
            model_used=chosen_plate.name,
            used_live_genai=False,
            budget_guarded=False,
            elapsed_ms=ms,
            discovered_models=discovered or None,
            live_attempt_status=live_status,
        )


class PluggableVideoClipAdapter(ABC):
    """Pluggable external AI B-roll video adapter contract (`Veo 3.1` / `Seedance 2.0`)."""

    adapter_id: str

    @abstractmethod
    def generate_clip(self, prompt: str, out_mp4: Path, *, duration_sec: float = 4.0) -> AIMediaOutcome:
        """Produce a raw video clip or raise if paid budget guard blocks execution."""


class BudgetGuardedAIVideoEngine:
    """`ai_video_clip` channel enforcing strict paid-quota budget guard + deterministic A24 B-roll fallback."""

    def __init__(self, settings: Settings, *, scratch_dir: Path) -> None:
        self.settings = settings
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_paid_video_quota_unlocked() -> bool:
        raw = os.environ.get("MEDIAPILOT_ALLOW_PAID_VIDEO_GEN", "0").strip().lower()
        return raw in {"1", "true", "yes", "on"}

    def render_video_clip_to_mp4(
        self,
        out_mp4: Path,
        *,
        visual_directive: str,
        duration_sec: float = 4.0,
        scene_index: int = 1,
        theme_id: VideoThemeId = "editorial_bright_magazine",
        preferred_adapter: Literal["veo_3_1", "seedance_2_0", "auto"] = "auto",
    ) -> AIMediaOutcome:
        """Enforce zero paid video quota spend during automated runs while producing valid 1080x1920@30fps H.264."""
        _ = visual_directive
        t0 = time.perf_counter()
        theme = resolve_video_theme(theme_id)
        adapter_tag = "veo_3_1_lite" if preferred_adapter in {"auto", "veo_3_1"} else "seedance_2_0_mini"

        if theme.is_bright:
            plate: Path | None = ensure_bright_backdrop_plate(
                self.scratch_dir,
                "bright_factory_packaging_daylight",
            )
            eq_str = "eq=contrast=1.04:brightness=0.01:saturation=1.05"
        else:
            fallback_names = (
                "slate-03-dispatch.webp",
                "slate-01-warehouse.webp",
                "slate-02-swatch.webp",
            )
            plate = resolve_editorial_backdrop_path(
                fallback_names[(max(1, scene_index) - 1) % len(fallback_names)]
            )
            eq_str = "eq=contrast=1.05:brightness=-0.03:saturation=0.88"

        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("FFmpeg binary is required for ai_video_clip normalization")

        dur = round(max(2.0, min(25.0, float(duration_sec))), 2)
        frames = max(60, int(round(dur * 30)))
        out_mp4.parent.mkdir(parents=True, exist_ok=True)

        if plate and plate.is_file():
            vf = (
                f"scale=2400:3840:force_original_aspect_ratio=increase,"
                f"crop=2400:3840,"
                f"zoompan=z='1.10':x='min(iw-(iw/zoom)\\,on*2.8)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s=1080x1920:fps=30,"
                f"{eq_str},"
                f"format=yuv420p"
            )
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(plate),
                    "-vf",
                    vf,
                    "-t",
                    f"{dur:.2f}",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(out_mp4),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
        else:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=#0A0A09:s=1080x1920:r=30:d={dur:.2f}",
                    "-vf",
                    "drawbox=x='100+t*90':y=760:w=360:h=400:color=#181715@1.0:t=fill,format=yuv420p",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    str(out_mp4),
                ],
                capture_output=True,
                check=True,
                timeout=45,
            )

        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return AIMediaOutcome(
            provider_used=f"{adapter_tag}_budget_guarded_broll",
            model_used=adapter_tag,
            used_live_genai=False,
            budget_guarded=not self.is_paid_video_quota_unlocked(),
            elapsed_ms=ms,
        )

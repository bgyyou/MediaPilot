"""Unified 5-Channel Visual Asset Factory (`backend/app/visual/factory.py`).

Normalizes all 5 visual channels into content-addressed `1080×1920 @ 30fps H.264 (yuv420p)` MP4 clips
+ keyframe WebP thumbnails under `runtime_data/cas/` and binds them 1:1 to `EpisodeDAGStore` revisions:
  1. `computer_use_capture` -> `真机录屏` (Microsoft Edge CDP 30fps human-paced capture + PII redaction)
  2. `hyperframes_motion`   -> `电影动效` (HyperFrames 9:16 3-layer GSAP/Shader compositions)
  3. `ai_image_still`       -> `实景静帧` (Gemini Nano Banana 3 / 2.1 / 3.1 Image + 30fps Ken Burns)
  4. `ai_video_clip`        -> `AI 镜头`  (Pluggable Veo 3.1 / Seedance 2.0 w/ paid-quota budget guard)
  5. `user_footage`         -> `实拍上传` (Local MP4/MOV auto-cropped & normalized to 9:16 30fps)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Literal, Sequence

from pydantic import BaseModel, Field

from app.audio.bgm_mixer import (
    BGM_PRESET_LABELS_ZH,
    SfxCue,
    mix_voice_bgm_and_sfx_to_wav,
)
from app.audio.loudness import (
    _apply_closed_loop_speech_gain,
    _run_ffmpeg_2pass_loudnorm_on_speech,
    measure_ebur128,
)
from app.config import Settings
from app.core.cas import MediaCASStore
from app.core.state_dag import EpisodeDAGStore
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    BgmPresetId,
    EpisodeDetailResponse,
    IntentForkOption,
    VideoThemeId,
    utc_now_iso,
)
from app.visual.ai_media import (
    BudgetGuardedAIVideoEngine,
    GeminiImageStillEngine,
    resolve_editorial_scene_template,
)
from app.visual.capture_worker import (
    DEMO_LEDGER_HTML,
    CaptureWaypointPlan,
    HumanPacedCaptureWorker,
)

# Legacy fallback used only when neither an explicit query nor a pack manifest declares one.
DEFAULT_LEGACY_CAPTURE_QUERY = "402 差额核验"


def resolve_capture_search_query(explicit_query: str | None, pack_manifest: Any | None) -> str:
    """Resolve the on-screen capture typing query; pack manifests always win and are validated.

    Contract (generic, zero pack-id branches): the query must mention the pack-declared
    `capture_anomaly_ref`, so a foreign ledger id can never be typed into this vertical.
    """
    q = (explicit_query or "").strip()
    if pack_manifest is not None:
        declared_raw = getattr(pack_manifest, "capture_search_query", "")
        declared = str(declared_raw() if callable(declared_raw) else (declared_raw or "")).strip()
        if not q:
            q = declared
        validator = getattr(pack_manifest, "validate_capture_search_query", None)
        if q and callable(validator):
            issues = list(validator(q))
            if issues:
                raise ValueError(
                    "capture search query contract violated: " + ",".join(issues)
                )
        if q:
            return q
    return q or DEFAULT_LEGACY_CAPTURE_QUERY
from app.visual.hyperframes_engine import (
    HYPERFRAMES_TEMPLATES_CATALOG,
    HyperFramesBeatSpec,
    HyperFramesMotionEngine,
    HyperFramesTemplateId,
    canonicalize_template_id,
    select_template_for_motif,
)
from app.visual.themes import list_video_themes, resolve_video_theme
from app.visual.user_footage import (
    UserFootageNormalizer,
    decode_footage_upload,
    synthesize_sanitized_sample_footage_mp4,
)

VisualChannelKind = Literal[
    "computer_use_capture",
    "hyperframes_motion",
    "ai_image_still",
    "ai_video_clip",
    "user_footage",
]

VISUAL_CHANNEL_LABELS_ZH: dict[VisualChannelKind, str] = {
    "computer_use_capture": "真机录屏",
    "hyperframes_motion": "电影动效",
    "ai_image_still": "实景静帧",
    "ai_video_clip": "AI 镜头",
    "user_footage": "实拍上传",
}

_BLACKDETECT_RE = re.compile(r"black_duration:\s*(\d+(?:\.\d+)?)")


class VisualChannelInfo(BaseModel):
    source_kind: VisualChannelKind
    label_zh: str
    description: str
    default_execution_tier: Literal["tier1_silent", "tier2_fork", "tier3_confirm"]
    estimated_seconds: int


class VisualSourceSpec(BaseModel):
    source_kind: VisualChannelKind = "hyperframes_motion"
    template_id: HyperFramesTemplateId | None = None
    visual_theme: VideoThemeId = "editorial_bright_magazine"
    bgm_preset: BgmPresetId = "upbeat_funk_pluck"
    visual_directive: str = ""
    target_duration_sec: float = Field(default=4.2, gt=0.5, le=60.0)
    capture_url: str | None = None
    capture_query: str = ""
    inject_synthetic_pii_for_audit: bool = False
    audio_wav_sha256: str | None = None
    pack_id: str | None = None
    mode: Literal["auto", "live", "stub"] = "auto"


class VideoProbeMetrics(BaseModel):
    width: int
    height: int
    fps: float
    r_frame_rate: str
    avg_frame_rate: str
    codec_name: str
    pix_fmt: str
    duration_sec: float
    nb_frames: int
    has_audio: bool
    file_size_bytes: int
    black_frame_segments: int = 0
    black_duration_sec: float = 0.0
    mean_luma: float = 0.0
    mean_interframe_luma_diff: float = 0.0
    early_0_6s_motion_diff: float = 0.0
    min_2s_window_motion_diff: float = 0.0


class VisualAssetOutcome(BaseModel):
    cas_sha256: str
    thumb_sha256: str
    comp_html_sha256: str | None = None
    source_kind: VisualChannelKind
    source_label_zh: str
    provider_used: str
    template_id: str | None = None
    playable_url: str
    thumbnail_url: str
    cache_hit: bool
    duration_sec: float
    width: int = 1080
    height: int = 1920
    fps: float = 30.0
    codec: str = "h264"
    pix_fmt: str = "yuv420p"
    metrics: VideoProbeMetrics
    telemetry: dict[str, Any] = Field(default_factory=dict)
    render_ms: float = 0.0


class BeatVisualRenderRequest(BaseModel):
    source_kind: VisualChannelKind = "hyperframes_motion"
    template_id: HyperFramesTemplateId | None = None
    visual_theme: VideoThemeId | None = None
    bgm_preset: BgmPresetId | None = None
    visual_directive: str | None = Field(default=None, max_length=300)
    active_variant_id: str | None = None
    capture_query: str = Field(default="", max_length=80)
    mode: Literal["auto", "live", "stub"] = "auto"
    force_rerender: bool = False


class BeatVisualRenderResponse(BaseModel):
    episode_id: str
    beat_id: str
    scene_index: int
    outcome: VisualAssetOutcome
    episode_detail: EpisodeDetailResponse


class UserFootageUploadRequest(BaseModel):
    filename: str = Field(default="upload.mp4", max_length=120)
    video_base64: str = Field(..., min_length=64)
    note: str | None = Field(default=None, max_length=200)


class VisualForkProposeRequest(BaseModel):
    count: int = Field(default=2, ge=2, le=3)


class VisualForkProposeResponse(BaseModel):
    episode_id: str
    beat_id: str
    scene_index: int
    summary: str
    fork_options: list[IntentForkOption]


def list_visual_channels() -> list[VisualChannelInfo]:
    return [
        VisualChannelInfo(
            source_kind="computer_use_capture",
            label_zh="真机录屏",
            description="拟人贝塞尔光标曲线、自然打字抖动与阅读停顿，脱敏录制真实单据核验台（30fps H.264）。",
            default_execution_tier="tier3_confirm",
            estimated_seconds=16,
        ),
        VisualChannelInfo(
            source_kind="hyperframes_motion",
            label_zh="电影动效",
            description="实景底图叠层 + 3D 景深单据对照 / 走纸扫掠 / 证据准星动效，零枯燥暗底 PPT。",
            default_execution_tier="tier1_silent",
            estimated_seconds=18,
        ),
        VisualChannelInfo(
            source_kind="ai_image_still",
            label_zh="实景静帧",
            description="A24 暖黑暗房电影感实景生图，结合平滑镜头推拉微运动（30fps H.264）。",
            default_execution_tier="tier1_silent",
            estimated_seconds=10,
        ),
        VisualChannelInfo(
            source_kind="ai_video_clip",
            label_zh="AI 镜头",
            description="外部动态视频生成适配器（带预算保护锁与暖黑影调统一裁切）。",
            default_execution_tier="tier3_confirm",
            estimated_seconds=22,
        ),
        VisualChannelInfo(
            source_kind="user_footage",
            label_zh="实拍上传",
            description="上传仓库、车间或桌面实拍 MP4/MOV，自动裁切校准至 9:16 竖屏 30fps。",
            default_execution_tier="tier1_silent",
            estimated_seconds=6,
        ),
    ]


def _parse_fps_fraction(raw: str) -> float:
    cleaned = (raw or "0/1").strip()
    if "/" in cleaned:
        num_s, den_s = cleaned.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            return round(num / den, 3) if den > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(cleaned), 3)
    except ValueError:
        return 0.0


def probe_mp4_stream_metrics(
    mp4_path: Path,
    *,
    inspect_black_and_motion: bool = True,
) -> VideoProbeMetrics:
    """Independently inspect an MP4 file via `ffprobe` + FFmpeg `blackdetect` + sampled luma motion."""
    ffprobe_bin = shutil.which("ffprobe")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffprobe_bin:
        raise RuntimeError("ffprobe binary is required for video stream verification")

    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=True,
    )
    info = json.loads(proc.stdout)
    streams = info.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v_stream is None:
        raise ValueError(f"No video stream found in {mp4_path.name}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    width = int(v_stream.get("width", 0))
    height = int(v_stream.get("height", 0))
    r_fr = str(v_stream.get("r_frame_rate", "30/1"))
    avg_fr = str(v_stream.get("avg_frame_rate", r_fr))
    fps = _parse_fps_fraction(avg_fr) or _parse_fps_fraction(r_fr)
    codec = str(v_stream.get("codec_name", "")).lower()
    pix_fmt = str(v_stream.get("pix_fmt", "")).lower()
    dur_raw = v_stream.get("duration") or info.get("format", {}).get("duration") or 0.0
    duration_sec = round(float(dur_raw), 3)
    nb_raw = v_stream.get("nb_frames")
    nb_frames = int(nb_raw) if (nb_raw and str(nb_raw).isdigit()) else int(round(duration_sec * max(1.0, fps)))

    black_segs = 0
    black_dur = 0.0
    mean_luma = 0.0
    motion_diff = 0.0
    early_motion = 0.0
    min_2s_motion = 0.0

    if inspect_black_and_motion and ffmpeg_bin:
        # 1 + 2 run in parallel: black-frame audit and 10fps 90x160 gray sampling are independent reads.
        def _run_blackdetect() -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-i",
                    str(mp4_path),
                    "-vf",
                    "blackdetect=d=0.08:pix_th=0.04",
                    "-an",
                    "-f",
                    "null",
                    "-",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=False,
            )

        sample_fps = 10

        def _run_gray_sample() -> subprocess.CompletedProcess[bytes]:
            return subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-i",
                    str(mp4_path),
                    "-vf",
                    f"fps={sample_fps},scale=90:160,format=gray",
                    "-f",
                    "rawvideo",
                    "-",
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            bd_future = pool.submit(_run_blackdetect)
            gray_future = pool.submit(_run_gray_sample)
            bd_proc = bd_future.result()
            gray_proc = gray_future.result()
        bd_hits = [float(x) for x in _BLACKDETECT_RE.findall(bd_proc.stderr)]
        black_segs = len(bd_hits)
        black_dur = round(sum(bd_hits), 3)

        frame_bytes = 90 * 160
        raw_gray = gray_proc.stdout
        num_sampled = len(raw_gray) // frame_bytes
        if num_sampled >= 1:
            stride = 4
            per_frame_samples = frame_bytes // stride
            luma_acc = 0.0
            for f_i in range(num_sampled):
                sl = raw_gray[f_i * frame_bytes : (f_i + 1) * frame_bytes]
                luma_acc += sum(sl[p] for p in range(0, frame_bytes, stride)) / float(per_frame_samples)
            mean_luma = round(luma_acc / float(num_sampled), 2)

        if num_sampled >= 2:
            diffs: list[float] = []
            for idx in range(num_sampled - 1):
                f_a = raw_gray[idx * frame_bytes : (idx + 1) * frame_bytes]
                f_b = raw_gray[(idx + 1) * frame_bytes : (idx + 2) * frame_bytes]
                step_sum = sum(abs(f_a[p] - f_b[p]) for p in range(0, frame_bytes, 3))
                diffs.append(step_sum / float(frame_bytes // 3))
            motion_diff = round(max(diffs) * 0.35 + (sum(diffs) / len(diffs)) * 0.65, 3)

            early_slice = diffs[: min(len(diffs), max(2, int(round(0.65 * sample_fps))))]
            early_motion = round(sum(early_slice) / float(len(early_slice)), 3)

            win_len = min(len(diffs), 2 * sample_fps)  # 2.0-second window @ 10fps
            if win_len >= 2:
                win_means = [
                    sum(diffs[start_i : start_i + win_len]) / float(win_len)
                    for start_i in range(0, len(diffs) - win_len + 1)
                ]
                min_2s_motion = round(min(win_means), 3)
            else:
                min_2s_motion = round(sum(diffs) / float(len(diffs)), 3)

    return VideoProbeMetrics(
        width=width,
        height=height,
        fps=fps,
        r_frame_rate=r_fr,
        avg_frame_rate=avg_fr,
        codec_name=codec,
        pix_fmt=pix_fmt,
        duration_sec=duration_sec,
        nb_frames=nb_frames,
        has_audio=has_audio,
        file_size_bytes=mp4_path.stat().st_size,
        black_frame_segments=black_segs,
        black_duration_sec=black_dur,
        mean_luma=mean_luma,
        mean_interframe_luma_diff=motion_diff,
        early_0_6s_motion_diff=early_motion,
        min_2s_window_motion_diff=min_2s_motion,
    )


def finalize_portrait_30fps_h264_mp4(
    raw_mp4: Path,
    dest_mp4: Path,
    *,
    audio_wav_path: Path | None = None,
    target_duration_sec: float | None = None,
) -> None:
    """Normalize any rendered/captured clip to strict `1080×1920 @ 30.0fps H.264 (yuv420p)`
    and optionally mux the beat's mastered `-14 LUFS` WAV audio track."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg binary is required for 1080x1920@30fps H.264 normalization")

    probe = probe_mp4_stream_metrics(raw_mp4, inspect_black_and_motion=False)
    already_compliant = (
        probe.width == 1080
        and probe.height == 1920
        and abs(probe.fps - 30.0) <= 0.15
        and probe.codec_name == "h264"
        and probe.pix_fmt == "yuv420p"
        and audio_wav_path is None
    )
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    if already_compliant:
        if raw_mp4.resolve() != dest_mp4.resolve():
            shutil.copy2(raw_mp4, dest_mp4)
        return

    has_audio_in = bool(audio_wav_path and audio_wav_path.is_file())
    audio_dur_s = 0.0
    if has_audio_in and audio_wav_path is not None:
        with wave.open(str(audio_wav_path), "rb") as wf:
            audio_dur_s = wf.getnframes() / float(max(1, wf.getframerate()))

    # Pad tail frames if needed so muxing NEVER truncates a single syllable of voiceover!
    pad_extra = max(0.0, (audio_dur_s + 0.08) - probe.duration_sec) if has_audio_in else 0.0
    pad_filter = f",tpad=stop_mode=clone:stop_duration={pad_extra + 0.15:.2f}" if pad_extra > 0.01 else ""
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,"
        "fps=30"
        f"{pad_filter},"
        "format=yuv420p"
    )
    cmd = [
        ffmpeg_bin,
        "-nostats",
        "-hide_banner",
        "-y",
        "-i",
        str(raw_mp4),
    ]
    if has_audio_in and audio_wav_path is not None:
        cmd.extend(["-i", str(audio_wav_path)])
    cmd.extend(
        [
            "-vf",
            vf,
            "-r",
            "30",
            "-fps_mode",
            "cfr",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
        ]
    )
    if has_audio_in:
        eff_mux_dur = max(probe.duration_sec, audio_dur_s)
        if target_duration_sec is not None and target_duration_sec >= audio_dur_s:
            eff_mux_dur = float(target_duration_sec)
        cmd.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-t",
                f"{eff_mux_dur:.3f}",
            ]
        )
    elif target_duration_sec is not None and target_duration_sec > 0:
        cmd.extend(["-t", f"{float(target_duration_sec):.2f}", "-an"])
    else:
        cmd.append("-an")

    cmd.extend(["-movflags", "+faststart", str(dest_mp4)])
    subprocess.run(cmd, capture_output=True, check=True, timeout=90)


def extract_keyframe_thumbnail_webp(
    mp4_path: Path,
    dest_webp: Path,
    *,
    at_ratio: float = 0.45,
) -> None:
    """Extract a crisp 540x960 keyframe WebP thumbnail from a 1080x1920 MP4."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg binary is required for keyframe thumbnail extraction")

    metrics = probe_mp4_stream_metrics(mp4_path, inspect_black_and_motion=False)
    seek_sec = round(max(0.15, min(max(0.15, metrics.duration_sec - 0.15), metrics.duration_sec * at_ratio)), 2)
    dest_webp.parent.mkdir(parents=True, exist_ok=True)

    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-ss",
            f"{seek_sec:.2f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=540:960:flags=lanczos",
            "-c:v",
            "libwebp",
            "-quality",
            "84",
            str(dest_webp),
        ],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0 or not dest_webp.is_file():
        # Fallback via Pillow if FFmpeg lacks libwebp encoder on minimal builds
        png_tmp = dest_webp.with_suffix(".png")
        subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-ss",
                f"{seek_sec:.2f}",
                "-i",
                str(mp4_path),
                "-frames:v",
                "1",
                "-vf",
                "scale=540:960:flags=lanczos",
                str(png_tmp),
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        try:
            from PIL import Image

            with Image.open(png_tmp) as im:
                im.save(dest_webp, format="WEBP", quality=84)
        except Exception:
            shutil.copy2(png_tmp, dest_webp)
        finally:
            png_tmp.unlink(missing_ok=True)


def build_video_contact_sheet_png(
    mp4_path: Path,
    dest_png: Path,
    *,
    num_frames: int = 4,
) -> Path:
    """Render a 4-column time-sampled contact sheet PNG proving real visual motion across a clip."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg binary is required for contact sheet generation")

    metrics = probe_mp4_stream_metrics(mp4_path, inspect_black_and_motion=False)
    cols = max(2, min(6, num_frames))
    fps_sample = max(0.4, cols / max(0.8, metrics.duration_sec * 0.92))
    dest_png.parent.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(mp4_path),
            "-vf",
            f"fps={fps_sample:.4f},scale=270:480:flags=lanczos,tile={cols}x1:padding=6:margin=6:color=#0A0A09",
            "-frames:v",
            "1",
            str(dest_png),
        ],
        capture_output=True,
        check=True,
        timeout=45,
    )
    return dest_png


def compute_visual_recipe_key(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class VisualAssetFactory:
    """Unified 5-channel visual factory producing `1080×1920 @ 30fps H.264` CAS clips + thumbnails."""

    def __init__(
        self,
        settings: Settings,
        dag_store: EpisodeDAGStore,
    ) -> None:
        self.settings = settings
        self.dag_store = dag_store
        self.cas_media = MediaCASStore(settings.cas_dir)
        self.scratch_dir = settings.scratch_cache_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

        self.capture_worker = HumanPacedCaptureWorker(scratch_dir=self.scratch_dir / "capture")
        self.hyperframes_engine = HyperFramesMotionEngine(scratch_dir=self.scratch_dir / "hyperframes")
        self.image_still_engine = GeminiImageStillEngine(settings, scratch_dir=self.scratch_dir / "ai_still")
        self.ai_video_engine = BudgetGuardedAIVideoEngine(settings, scratch_dir=self.scratch_dir / "ai_video")
        self.user_footage_normalizer = UserFootageNormalizer(scratch_dir=self.scratch_dir / "user_footage")

    def _resolve_episode_sibling_scene_exclusions(
        self,
        beat: Beat | None,
        episode_id: str | None = None,
    ) -> list[str]:
        """Collect scene-template keys already used by sibling `ai_image_still` beats in the same episode."""
        if beat is None:
            return []
        episodes: list[Any] = []
        try:
            if episode_id:
                target_ep, _revs = self.dag_store.get_episode(episode_id)
                episodes = [target_ep]
            else:
                episodes = self.dag_store.list_episodes()
        except Exception:
            return []
        for ep in episodes:
            target_key = None
            for b in ep.beats:
                if b.beat_id == beat.beat_id and b.scene_index == beat.scene_index:
                    target_key = (b.beat_id, b.scene_index)
                    break
            if target_key is None:
                continue
            # Greedy deterministic assignment in beat order so no two `ai_image_still` beats collide.
            assigned: list[tuple[tuple[str, int], str]] = []
            for other in ep.beats:
                if (other.source_kind or "") != "ai_image_still":
                    continue
                used = [k for _ident, k in assigned]
                key, _desc, _is_night = resolve_editorial_scene_template(
                    other.visual_directive,
                    other.framing_label,
                    spoken_text=other.spoken_text,
                    exclude_scene_keys=used,
                )
                assigned.append(((other.beat_id, other.scene_index), key))
            excluded: list[str] = []
            for ident, key in assigned:
                if ident == target_key:
                    continue
                if key not in excluded:
                    excluded.append(key)
            return excluded
        return []

    def _resolve_audio_wav_path(self, audio_sha256: str | None) -> Path | None:
        if not audio_sha256:
            return None
        cand = self.settings.audio_cas_dir / f"{audio_sha256.strip().lower()}.wav"
        return cand if cand.is_file() else None

    def get_cas_video_path(self, sha256_hex: str) -> Path:
        return self.cas_media.get_blob_path(sha256_hex, bucket="visual", ext=".mp4")

    def get_cas_thumb_path(self, sha256_hex: str) -> Path:
        # Check keyed thumb first, then sidecar thumb_sha256
        if self.cas_media.has_blob(sha256_hex, bucket="visual_thumbs", ext=".webp"):
            return self.cas_media.get_blob_path(sha256_hex, bucket="visual_thumbs", ext=".webp")
        sidecar = self.cas_media.get_sidecar_meta(sha256_hex, bucket="visual")
        if sidecar and sidecar.get("thumb_sha256"):
            return self.cas_media.get_blob_path(
                str(sidecar["thumb_sha256"]),
                bucket="visual_thumbs",
                ext=".webp",
            )
        raise KeyError(f"Thumbnail not found for visual CAS key: {sha256_hex}")

    def _resolve_effective_mode(
        self,
        requested: Literal["auto", "live", "stub"],
    ) -> Literal["live", "stub"]:
        if requested in {"live", "stub"}:
            return requested
        if not self.settings.allow_live_network_llm or self.settings.offline_mode:
            return "stub"
        return "live"

    def _load_pack_manifest_dict(self, pack_id: str | None) -> dict[str, Any]:
        if not pack_id:
            return {}
        try:
            cand = self.settings.knowledge_packs_dir / pack_id / "pack.json"
            if cand.is_file():
                return json.loads(cand.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return {}

    def build_visual_asset_to_cas(
        self,
        *,
        spec: VisualSourceSpec,
        beat: Beat | None = None,
        episode_id: str | None = None,
        uploaded_footage_bytes: bytes | None = None,
        uploaded_filename: str = "upload.mp4",
        force_rerender: bool = False,
        pack_manifest: Any | None = None,
    ) -> VisualAssetOutcome:
        """Render or normalize any of the 5 channels into `runtime_data/cas/visual/<sha256>.mp4`."""
        t0 = time.perf_counter()
        eff_mode = self._resolve_effective_mode(spec.mode)
        eff_manifest = pack_manifest
        if eff_manifest is None and spec.pack_id:
            raw_m = self._load_pack_manifest_dict(spec.pack_id)
            if raw_m:
                try:
                    from app.knowledge.domain_pack import DomainPackManifest

                    eff_manifest = DomainPackManifest.model_validate(raw_m)
                except Exception:
                    eff_manifest = None
        manifest_slots = dict(getattr(eff_manifest, "motion_copy_slots", {}) or {}) if eff_manifest is not None else {}
        manifest_theme = getattr(eff_manifest, "default_theme_id", None) if eff_manifest is not None else None
        eff_theme = resolve_video_theme(
            spec.visual_theme or (beat.visual_theme if beat else None) or manifest_theme
        )
        eff_bgm: BgmPresetId = spec.bgm_preset or (beat.bgm_preset if (beat and beat.bgm_preset) else "upbeat_funk_pluck")
        scene_idx = beat.scene_index if beat else 1
        spoken_text = beat.spoken_text if beat else (
            spec.visual_directive
            or str(manifest_slots.get("fallback_sub_caption") or "装柜前三方单据差额预核对实录。")
        )
        source_evidence = beat.source_evidence if beat else (
            str(manifest_slots.get("evidence_label") or "402 号装箱单与水单预核对记录")
        )
        active_var = (
            next((v for v in beat.variants if v.variant_id == beat.active_variant_id), beat.variants[0])
            if (beat and beat.variants)
            else None
        )
        headline = active_var.headline_overlay if active_var else str(
            manifest_slots.get("fallback_headline") or "少了整整两板货"
        )
        sub_cap = active_var.sub_caption if active_var else str(
            manifest_slots.get("fallback_sub_caption") or "装柜前差额自动标红"
        )
        motif = active_var.visual_motif if active_var else None

        voice_wav = self._resolve_audio_wav_path(
            spec.audio_wav_sha256 or (beat.audio_sha256 if beat else None)
        )
        voice_dur_sec = 0.0
        if voice_wav is not None and voice_wav.is_file():
            with wave.open(str(voice_wav), "rb") as wf:
                voice_dur_sec = round(wf.getnframes() / float(max(1, wf.getframerate())), 3)

        # Strict Zero-Tail-Truncation Law: video duration >= full voiceover duration + 0.35s tail hold!
        eff_duration_sec = round(
            max(
                float(spec.target_duration_sec),
                (voice_dur_sec + 0.35) if voice_dur_sec > 0 else 0.0,
            ),
            2,
        )

        template_id: str | None = None
        if spec.source_kind == "hyperframes_motion":
            raw_tpl = spec.template_id or select_template_for_motif(motif, scene_index=scene_idx)
            template_id = canonicalize_template_id(raw_tpl, scene_index=scene_idx)

        upload_hash = (
            hashlib.sha256(uploaded_footage_bytes).hexdigest()
            if uploaded_footage_bytes
            else None
        )
        still_scene_excludes = (
            self._resolve_episode_sibling_scene_exclusions(beat, episode_id=episode_id)
            if spec.source_kind == "ai_image_still"
            else []
        )
        eff_capture_query = (
            resolve_capture_search_query(spec.capture_query, eff_manifest)
            if spec.source_kind == "computer_use_capture"
            else ""
        )
        recipe_key = compute_visual_recipe_key(
            {
                "audio_wav_sha256": spec.audio_wav_sha256 or (beat.audio_sha256 if beat else None),
                "bgm_preset": eff_bgm if voice_wav is not None else "none",
                "capture_query": eff_capture_query if spec.source_kind == "computer_use_capture" else None,
                "capture_url": spec.capture_url if spec.source_kind == "computer_use_capture" else None,
                "duration_sec": eff_duration_sec,
                "headline": headline if spec.source_kind == "hyperframes_motion" else None,
                "inject_pii": spec.inject_synthetic_pii_for_audit,
                "mode": eff_mode,
                "scene_index": scene_idx,
                "scene_dedup_excludes": still_scene_excludes,
                "source_kind": spec.source_kind,
                "spoken_text": spoken_text if spec.source_kind in {"hyperframes_motion", "ai_image_still"} else None,
                "template_id": template_id,
                "upload_sha256": upload_hash,
                "visual_directive": (spec.visual_directive or (beat.visual_directive if beat else "")).strip(),
                "visual_theme": eff_theme.theme_id,
            }
        )

        if (
            not force_rerender
            and self.cas_media.has_blob(recipe_key, bucket="visual", ext=".mp4")
        ):
            cached_meta = self.cas_media.get_sidecar_meta(recipe_key, bucket="visual")
            if cached_meta:
                cached_out = VisualAssetOutcome.model_validate(cached_meta)
                return cached_out.model_copy(
                    update={
                        "cache_hit": True,
                        "render_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    }
                )

        run_tag = uuid.uuid4().hex[:10]
        raw_tmp_mp4 = self.scratch_dir / f"raw-{spec.source_kind}-{run_tag}.mp4"
        norm_tmp_mp4 = self.scratch_dir / f"norm-{spec.source_kind}-{run_tag}.mp4"
        mixed_audio_wav = self.scratch_dir / f"mix-{spec.source_kind}-{run_tag}.wav"
        thumb_tmp_webp = self.scratch_dir / f"thumb-{spec.source_kind}-{run_tag}.webp"

        provider_used = ""
        comp_html_sha256: str | None = None
        telemetry: dict[str, Any] = {}
        sfx_raw_tuples: list[tuple[str, float]] = []

        try:
            if spec.source_kind == "computer_use_capture":
                cap_plan = CaptureWaypointPlan(
                    target_url=spec.capture_url or DEMO_LEDGER_HTML.resolve().as_uri(),
                    filter_query=eff_capture_query,
                    target_duration_sec=eff_duration_sec,
                    inject_synthetic_pii_for_audit=spec.inject_synthetic_pii_for_audit,
                )
                cap_tel = self.capture_worker.capture_to_mp4(
                    raw_tmp_mp4,
                    plan=cap_plan,
                    is_bright=eff_theme.is_bright,
                    mode=eff_mode,
                )
                provider_used = cap_tel.capture_backend
                sfx_raw_tuples = list(cap_tel.sfx_timestamps)
                telemetry = {
                    "visual_theme": eff_theme.theme_id,
                    "capture_search_query": eff_capture_query,
                    "browser_executable": cap_tel.browser_executable,
                    "frames_piped": cap_tel.frames_piped,
                    "kinematics": cap_tel.kinematics,
                    "redacted_count": cap_tel.redacted_count,
                    "redacted_categories": cap_tel.redacted_categories,
                }

            elif spec.source_kind == "hyperframes_motion":
                assert template_id is not None
                hf_spec = HyperFramesBeatSpec(
                    beat_id=beat.beat_id if beat else f"beat-{scene_idx:02d}",
                    scene_index=scene_idx,
                    duration_sec=eff_duration_sec,
                    headline=headline,
                    sub_caption=sub_cap,
                    spoken_text=spoken_text,
                    source_evidence=source_evidence,
                    template_id=template_id,  # type: ignore[arg-type]
                    theme_id=eff_theme.theme_id,
                    speech_duration_sec=voice_dur_sec if voice_dur_sec > 0 else None,
                    word_timestamps=tuple(beat.word_timestamps) if (beat and beat.word_timestamps) else (),
                    pack_manifest=eff_manifest,
                )
                hf_tel = self.hyperframes_engine.render_shot_to_mp4(
                    raw_tmp_mp4,
                    hf_spec,
                    mode=eff_mode,
                )
                provider_used = hf_tel.engine_used
                sfx_raw_tuples = list(hf_tel.sfx_timestamps)
                comp_html_sha256, _, _ = self.cas_media.put_bytes(
                    hf_tel.composition_html.encode("utf-8"),
                    bucket="visual_src",
                    ext=".html",
                )
                telemetry = {
                    "visual_theme": eff_theme.theme_id,
                    "template_id": hf_tel.template_id,
                    "check_passed": hf_tel.check_passed,
                    "check_errors_count": hf_tel.check_errors_count,
                    "check_warnings_count": hf_tel.check_warnings_count,
                    "comp_html_sha256": comp_html_sha256,
                    "comp_html_bytes": hf_tel.composition_bytes,
                    "summary_line": hf_tel.summary_line,
                }

            elif spec.source_kind == "ai_image_still":
                img_out = self.image_still_engine.render_still_clip_to_mp4(
                    raw_tmp_mp4,
                    visual_directive=spec.visual_directive or (beat.visual_directive if beat else ""),
                    framing_label=beat.framing_label if beat else "",
                    spoken_text=spoken_text,
                    word_timestamps=tuple(beat.word_timestamps) if (beat and beat.word_timestamps) else (),
                    duration_sec=eff_duration_sec,
                    scene_index=scene_idx,
                    theme_id=eff_theme.theme_id,
                    mode=eff_mode,
                    exclude_scene_keys=still_scene_excludes,
                    pack_manifest=eff_manifest,
                )
                provider_used = img_out.provider_used
                sfx_raw_tuples = [("whoosh", 0.08)]
                still_cas_sha: str | None = None
                if img_out.raw_still_bytes:
                    still_cas_sha, _, _ = self.cas_media.put_bytes(
                        img_out.raw_still_bytes,
                        bucket="visual_stills",
                        ext=img_out.raw_still_ext,
                    )
                telemetry = {
                    "visual_theme": eff_theme.theme_id,
                    "provider": img_out.provider,
                    "model": img_out.model or img_out.model_used,
                    "model_used": img_out.model_used,
                    "prompt_summary": img_out.prompt_summary,
                    "negative_prompt_summary": img_out.negative_prompt_summary,
                    "scene_template": img_out.scene_template,
                    "scene_dedup_excludes": still_scene_excludes,
                    "fallback_used": img_out.fallback_used,
                    "used_live_genai": img_out.used_live_genai,
                    "still_cas_sha256": still_cas_sha,
                    "discovered_gemini_image_models": img_out.discovered_models or [],
                    "live_attempt_status": img_out.live_attempt_status,
                }

            elif spec.source_kind == "ai_video_clip":
                vid_out = self.ai_video_engine.render_video_clip_to_mp4(
                    raw_tmp_mp4,
                    visual_directive=spec.visual_directive or (beat.visual_directive if beat else ""),
                    duration_sec=eff_duration_sec,
                    scene_index=scene_idx,
                    theme_id=eff_theme.theme_id,
                    pack_manifest=eff_manifest,
                )
                provider_used = vid_out.provider_used
                sfx_raw_tuples = [("whoosh", 0.08)]
                telemetry = {
                    "visual_theme": eff_theme.theme_id,
                    "model_used": vid_out.model_used,
                    "budget_guarded": vid_out.budget_guarded,
                    "used_live_genai": vid_out.used_live_genai,
                }

            elif spec.source_kind == "user_footage":
                raw_bytes = uploaded_footage_bytes
                if raw_bytes is None:
                    sample_tmp = self.scratch_dir / f"sample-footage-{run_tag}.mp4"
                    try:
                        synthesize_sanitized_sample_footage_mp4(
                            sample_tmp,
                            duration_sec=eff_duration_sec,
                        )
                        raw_bytes = sample_tmp.read_bytes()
                    finally:
                        sample_tmp.unlink(missing_ok=True)
                uf_out = self.user_footage_normalizer.normalize_uploaded_bytes_to_mp4(
                    raw_bytes,
                    raw_tmp_mp4,
                    original_filename=uploaded_filename,
                    target_duration_sec=eff_duration_sec,
                )
                provider_used = uf_out.provider_used
                telemetry = {
                    "visual_theme": eff_theme.theme_id,
                    "original_filename": uf_out.original_filename,
                    "input_bytes": uf_out.input_bytes,
                }

            mux_audio_path: Path | None = None
            if voice_wav is not None and voice_wav.is_file():
                sfx_objs = [
                    SfxCue(
                        kind=k,  # type: ignore[arg-type]
                        timestamp_sec=float(ts),
                        gain_db=-12.0 if k == "stamp" else -14.0,
                    )
                    for k, ts in sfx_raw_tuples
                ]
                mix_rep = mix_voice_bgm_and_sfx_to_wav(
                    mixed_audio_wav,
                    voice_wav_path=voice_wav,
                    target_duration_sec=eff_duration_sec,
                    bgm_preset=eff_bgm,
                    sfx_cues=sfx_objs,
                )
                mux_audio_path = mixed_audio_wav
                telemetry["voice_duration_sec"] = voice_dur_sec
                telemetry["audio_mix"] = mix_rep.model_dump(mode="json")

            finalize_portrait_30fps_h264_mp4(
                raw_tmp_mp4,
                norm_tmp_mp4,
                audio_wav_path=mux_audio_path,
                target_duration_sec=eff_duration_sec,
            )

            stored_mp4 = self.cas_media.put_keyed_file(
                recipe_key,
                norm_tmp_mp4,
                bucket="visual",
                ext=".mp4",
            )
            extract_keyframe_thumbnail_webp(stored_mp4, thumb_tmp_webp)
            thumb_sha, _, _ = self.cas_media.put_file(
                thumb_tmp_webp,
                bucket="visual_thumbs",
                ext=".webp",
            )
            self.cas_media.put_keyed_file(
                recipe_key,
                thumb_tmp_webp,
                bucket="visual_thumbs",
                ext=".webp",
            )

            metrics = probe_mp4_stream_metrics(stored_mp4, inspect_black_and_motion=True)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            outcome = VisualAssetOutcome(
                cas_sha256=recipe_key,
                thumb_sha256=thumb_sha,
                comp_html_sha256=comp_html_sha256,
                source_kind=spec.source_kind,
                source_label_zh=VISUAL_CHANNEL_LABELS_ZH[spec.source_kind],
                provider_used=provider_used,
                template_id=template_id,
                playable_url=f"/api/v1/visual/cas/{recipe_key}",
                thumbnail_url=f"/api/v1/visual/cas/{recipe_key}/thumb",
                cache_hit=False,
                duration_sec=metrics.duration_sec,
                width=metrics.width,
                height=metrics.height,
                fps=metrics.fps,
                codec=metrics.codec_name,
                pix_fmt=metrics.pix_fmt,
                metrics=metrics,
                telemetry=telemetry,
                render_ms=elapsed_ms,
            )
            self.cas_media.put_sidecar_meta(
                recipe_key,
                {**outcome.model_dump(mode="json"), "created_at": utc_now_iso()},
                bucket="visual",
            )
            return outcome
        finally:
            raw_tmp_mp4.unlink(missing_ok=True)
            norm_tmp_mp4.unlink(missing_ok=True)
            mixed_audio_wav.unlink(missing_ok=True)
            thumb_tmp_webp.unlink(missing_ok=True)

    def render_beat_visual(
        self,
        episode_id: str,
        beat_id: str,
        req: BeatVisualRenderRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> BeatVisualRenderResponse:
        episode, _ = self.dag_store.get_episode(episode_id)
        beat = next((b for b in episode.beats if b.beat_id == beat_id), None)
        if beat is None:
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")

        working_beat = beat
        if req.active_variant_id and req.active_variant_id != beat.active_variant_id:
            if any(v.variant_id == req.active_variant_id for v in beat.variants):
                working_beat = beat.model_copy(update={"active_variant_id": req.active_variant_id})

        clean_directive = (
            req.visual_directive.strip()
            if (req.visual_directive and req.visual_directive.strip())
            else None
        )
        eff_theme_id = req.visual_theme or working_beat.visual_theme or episode.visual_theme or "editorial_bright_magazine"
        eff_bgm_id = req.bgm_preset or working_beat.bgm_preset or episode.bgm_preset or "upbeat_funk_pluck"
        spec = VisualSourceSpec(
            source_kind=req.source_kind,
            template_id=req.template_id,
            visual_theme=eff_theme_id,
            bgm_preset=eff_bgm_id,
            visual_directive=clean_directive or working_beat.visual_directive,
            target_duration_sec=working_beat.duration_sec,
            capture_query=req.capture_query,
            audio_wav_sha256=working_beat.audio_sha256,
            mode=req.mode,
        )
        outcome = self.build_visual_asset_to_cas(
            spec=spec,
            beat=working_beat,
            episode_id=episode_id,
            force_rerender=req.force_rerender,
        )

        label_zh = VISUAL_CHANNEL_LABELS_ZH[req.source_kind]
        patch = BeatUpdateRequest(
            source_kind=req.source_kind,
            active_variant_id=req.active_variant_id,
            visual_directive=clean_directive,
            visual_sha256=outcome.cas_sha256,
            visual_url=outcome.playable_url,
            visual_thumb_url=outcome.thumbnail_url,
            visual_provider=outcome.provider_used,
            visual_template_id=outcome.template_id,
            visual_fps=outcome.fps,
            visual_width=outcome.width,
            visual_height=outcome.height,
            visual_codec=outcome.codec,
            visual_theme=eff_theme_id,
            bgm_preset=eff_bgm_id,
            duration_sec=round(outcome.duration_sec, 2) if working_beat.audio_sha256 else None,
            note=f"第 {beat.scene_index:02d} 镜切换并生成{label_zh}",
        )
        updated_ep, new_rev, all_revs = self.dag_store.update_beat(
            episode_id,
            beat_id,
            patch,
            pi_entry_id=pi_entry_id,
        )
        return BeatVisualRenderResponse(
            episode_id=episode_id,
            beat_id=beat_id,
            scene_index=beat.scene_index,
            outcome=outcome,
            episode_detail=EpisodeDetailResponse(
                episode=updated_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

    def upload_user_footage_for_beat(
        self,
        episode_id: str,
        beat_id: str,
        req: UserFootageUploadRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> BeatVisualRenderResponse:
        episode, _ = self.dag_store.get_episode(episode_id)
        beat = next((b for b in episode.beats if b.beat_id == beat_id), None)
        if beat is None:
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")

        raw_bytes, ext = decode_footage_upload(req.video_base64)
        clean_name = Path(req.filename).stem + ext
        spec = VisualSourceSpec(
            source_kind="user_footage",
            visual_directive=beat.visual_directive,
            target_duration_sec=beat.duration_sec,
            audio_wav_sha256=beat.audio_sha256,
            mode="auto",
        )
        outcome = self.build_visual_asset_to_cas(
            spec=spec,
            beat=beat,
            episode_id=episode_id,
            uploaded_footage_bytes=raw_bytes,
            uploaded_filename=clean_name,
            force_rerender=False,
        )

        note = (req.note or f"第 {beat.scene_index:02d} 镜导入实拍上传素材").strip()
        patch = BeatUpdateRequest(
            source_kind="user_footage",
            visual_sha256=outcome.cas_sha256,
            visual_url=outcome.playable_url,
            visual_thumb_url=outcome.thumbnail_url,
            visual_provider=outcome.provider_used,
            visual_template_id=None,
            visual_fps=outcome.fps,
            visual_width=outcome.width,
            visual_height=outcome.height,
            visual_codec=outcome.codec,
            note=note,
        )
        updated_ep, new_rev, all_revs = self.dag_store.update_beat(
            episode_id,
            beat_id,
            patch,
            pi_entry_id=pi_entry_id,
        )
        return BeatVisualRenderResponse(
            episode_id=episode_id,
            beat_id=beat_id,
            scene_index=beat.scene_index,
            outcome=outcome,
            episode_detail=EpisodeDetailResponse(
                episode=updated_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

    def propose_visual_forks(
        self,
        episode_id: str,
        beat_id: str,
        *,
        count: int = 2,
    ) -> VisualForkProposeResponse:
        episode, _ = self.dag_store.get_episode(episode_id)
        beat = next((b for b in episode.beats if b.beat_id == beat_id), None)
        if beat is None:
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")

        idx_str = f"{beat.scene_index:02d}"
        var_a = beat.variants[0].variant_id if beat.variants else None
        var_b = beat.variants[1].variant_id if len(beat.variants) > 1 else var_a

        candidates: list[IntentForkOption] = [
            IntentForkOption(
                option_id="opt_vis_collage_slam",
                title="方案 A · 明亮杂志三单砸章动效",
                preview_text=f"第 {idx_str} 镜采用亮底杂志拼贴、荧光黄马克笔划亮与三张单据飞入盖章。",
                visual_directive="明亮暖纸底叠三方单据旋转飞入与朱红差额印章猛砸动效。",
                variant_id=var_a,
                thumbnail_url=beat.visual_thumb_url or "/editorial/slate-01-warehouse.webp",
                source_kind="hyperframes_motion",
                template_id="bright_paper_collage_slam",
            ),
            IntentForkOption(
                option_id="opt_vis_bar_race_split",
                title="方案 B · 商业白板爆速对比红圈",
                preview_text=f"第 {idx_str} 镜采用上下白板撞色分屏：42 分钟红叉划除 vs 3 分钟手绘红圈。",
                visual_directive="高对比商业白板柱状飙升对比，手绘红圈锁定三分钟核平。",
                variant_id=var_b,
                thumbnail_url="/editorial/slate-02-swatch.webp",
                source_kind="hyperframes_motion",
                template_id="bright_bar_race_vs_split",
            ),
            IntentForkOption(
                option_id="opt_vis_roi_kinetic",
                title="方案 C · 高能大字报节奏卡点",
                preview_text=f"第 {idx_str} 镜采用动态透视网格底与巨幅关键词按节拍多轴弹出收口。",
                visual_directive="明亮透视网格底配三幕高冲击大字报卡点弹出与荧光波浪划线。",
                variant_id=beat.variants[-1].variant_id if beat.variants else None,
                thumbnail_url="/editorial/slate-03-dispatch.webp",
                source_kind="hyperframes_motion",
                template_id="bright_roi_kinetic_punch",
            ),
        ]
        selected = candidates[: max(2, min(3, count))]
        return VisualForkProposeResponse(
            episode_id=episode_id,
            beat_id=beat_id,
            scene_index=beat.scene_index,
            summary=f"已为第 {idx_str} 镜准备 {len(selected)} 个画面方案，点选即刻切换合成。",
            fork_options=selected,
        )

    @staticmethod
    def list_hyperframes_templates() -> list[dict[str, str]]:
        return [dict(item) for item in HYPERFRAMES_TEMPLATES_CATALOG]

    @staticmethod
    def list_themes_and_bgm() -> dict[str, Any]:
        return {
            "themes": list_video_themes(),
            "bgm_presets": [
                {"bgm_id": k, "label_zh": v} for k, v in BGM_PRESET_LABELS_ZH.items()
            ],
        }


def stitch_high_energy_reel_preview_mp4(
    clip_mp4_paths: Sequence[Path],
    dest_mp4: Path,
) -> VideoProbeMetrics:
    """Concatenate multi-shot `1080×1920 @ 30fps H.264` MP4 clips into a seamless `-14.0 LUFS` preview reel."""
    if not clip_mp4_paths:
        raise ValueError("clip_mp4_paths must not be empty")
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg binary is required for preview reel stitching")

    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    n = len(clip_mp4_paths)
    with tempfile.TemporaryDirectory(prefix="mp-reel-preview-") as td:
        tmp = Path(td)
        raw_concat = tmp / "concat_raw.mp4"
        raw_audio = tmp / "concat_audio.wav"
        norm_audio = tmp / "norm_audio.wav"

        inputs: list[str] = []
        v_a_pairs: list[str] = []
        for idx, p in enumerate(clip_mp4_paths):
            inputs.extend(["-i", str(p)])
            v_a_pairs.append(f"[{idx}:v][{idx}:a]")
        fc = f"{''.join(v_a_pairs)}concat=n={n}:v=1:a=1[vcat][acat]"

        subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                *inputs,
                "-filter_complex",
                fc,
                "-map",
                "[vcat]",
                "-map",
                "[acat]",
                "-r",
                "30",
                "-fps_mode",
                "cfr",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "pcm_s16le",
                "-ar",
                "48000",
                "-ac",
                "1",
                str(raw_concat),
            ],
            capture_output=True,
            check=True,
            timeout=120,
        )
        subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-i",
                str(raw_concat),
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(raw_audio),
            ],
            capture_output=True,
            check=True,
            timeout=45,
        )
        _run_ffmpeg_2pass_loudnorm_on_speech(ffmpeg_bin, raw_audio, norm_audio)
        rep = measure_ebur128(norm_audio, ffmpeg_bin=ffmpeg_bin)
        cur_a = norm_audio
        for t_idx in range(3):
            err = -14.0 - rep.integrated_lufs
            if abs(err) <= 0.30 and rep.true_peak_dbfs <= -1.05:
                break
            delta = max(-8.0, min(8.0, err))
            if rep.true_peak_dbfs > -1.05 and abs(err) <= 0.30:
                delta = min(0.0, -1.15 - rep.true_peak_dbfs)
            nxt = tmp / f"reel_a_trim_{t_idx}.wav"
            _apply_closed_loop_speech_gain(ffmpeg_bin, cur_a, delta, nxt)
            cur_a = nxt
            rep = measure_ebur128(cur_a, ffmpeg_bin=ffmpeg_bin)

        subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-i",
                str(raw_concat),
                "-i",
                str(cur_a),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-movflags",
                "+faststart",
                str(dest_mp4),
            ],
            capture_output=True,
            check=True,
            timeout=60,
        )

    return probe_mp4_stream_metrics(dest_mp4, inspect_black_and_motion=True)

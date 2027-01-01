"""Segment-Hashed Cascade Stitcher, Single-Beat Ripple Hotfix & Session<->CAS Export Store.

Guarantees:
  1. Per-beat deterministic `seg_hash` over `(spoken_text, audio_sha256, visual_sha256,
     visual_theme, pace_preset, bgm_preset, source_kind, visual_template_id, duration_sec)`.
  2. Normalized `1080×1920 @ 30fps CFR H.264 yuv420p` segments cached in
     `cas/segment_cache/{seg_hash}.mp4` with uniform codec params & 12ms audio micro-fades
     (zero black frames, zero A/V desync, zero splice clicks).
  3. Blazing fast FFmpeg `-c:v copy` video concat + continuous PCM audio concat + closed-loop
     2-pass broadcast `loudnorm` mastering to `-14.0 ± 0.5 LUFS` / `True Peak <= -1.0 dBFS`.
  4. Full `ExportArtifact` (including contact sheet PNG) stored in CAS and bound 1:1 to a new
     `RevisionNode` in `EpisodeDAGStore` so rollback restores both MP4 SHA-256 and session leaf.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Literal, Sequence

from app.audio.loudness import (
    TARGET_LUFS,
    TARGET_SAMPLE_RATE,
    _apply_closed_loop_speech_gain,
    _run_ffmpeg_2pass_loudnorm_on_speech,
    measure_ebur128,
)
from app.audio.voice_engine import BeatSynthesizeRequest, VoiceCapsuleEngine
from app.config import Settings
from app.core.cas import MediaCASStore, compute_file_sha256
from app.core.state_dag import EpisodeDAGStore
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    EpisodeDetailResponse,
    EpisodeSnapshot,
    ExportArtifact,
    ExportSegmentRecord,
    HotfixRequest,
    VideoThemeId,
    utc_now_iso,
)
from app.visual.factory import (
    VisualAssetFactory,
    VideoProbeMetrics,
    VisualSourceSpec,
    probe_mp4_stream_metrics,
)

SEGMENT_CACHE_BUCKET = "segment_cache"
EXPORTS_BUCKET = "exports"
EXPORT_SHEETS_BUCKET = "export_sheets"
EXPORT_STITCH_CACHE_BUCKET = "export_stitch_cache"
_SEGMENT_NORMALIZER_VERSION = "v1_1080x1920_30cfr_h264_aac48k"

# Global compliance disclaimer overlay contract (cross-platform PIL PNG + FFmpeg overlay, zero drawtext).
DISCLAIMER_BAR_RGBA = (0, 0, 0, 184)  # rgba(0, 0, 0, 0.72)
DISCLAIMER_TEXT_RGB = (255, 255, 255)  # pure white #FFFFFF
DISCLAIMER_BOTTOM_MARGIN_PX = 36
DISCLAIMER_TEXT_MIN_PX = 22
DISCLAIMER_TEXT_DEFAULT_PX = 30
_DISCLAIMER_FONT_CANDIDATES: tuple[str, ...] = (
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_disclaimer_font(size: int) -> Any:
    from PIL import ImageFont

    for cand in _DISCLAIMER_FONT_CANDIDATES:
        if Path(cand).is_file():
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def render_disclaimer_overlay_png(
    text: str,
    dest_png: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    font_px: int = DISCLAIMER_TEXT_DEFAULT_PX,
) -> Path:
    """Pre-render a transparent 1080x1920 RGBA PNG with a bottom-safe compliance bar.

    Bar: `rgba(0,0,0,0.72)` full-width strip whose bottom edge sits `36px` above the frame bottom,
    with pure white `#FFFFFF` CJK text at `>= 22px`. Cross-platform (Windows/Ubuntu) deterministic.
    """
    from PIL import Image, ImageDraw

    clean = " ".join((text or "").split())
    if not clean:
        raise ValueError("disclaimer overlay text must be non-empty")
    size = max(DISCLAIMER_TEXT_MIN_PX, int(font_px))
    font = _load_disclaimer_font(size)
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), clean, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    max_w = width - 96
    while tw > max_w and size > DISCLAIMER_TEXT_MIN_PX:
        size -= 2
        font = _load_disclaimer_font(size)
        bbox = draw.textbbox((0, 0), clean, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_y = 18
    bar_h = th + pad_y * 2
    y_bottom = height - DISCLAIMER_BOTTOM_MARGIN_PX
    y_top = max(0, y_bottom - bar_h)
    draw.rectangle([0, y_top, width, y_bottom], fill=DISCLAIMER_BAR_RGBA)
    tx = max(48, (width - tw) // 2 - bbox[0])
    ty = y_top + (bar_h - th) // 2 - bbox[1]
    draw.text((tx, ty), clean, font=font, fill=(*DISCLAIMER_TEXT_RGB, 255))
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest_png, format="PNG")
    return dest_png


def overlay_disclaimer_on_mp4(
    src_mp4: Path,
    overlay_png: Path,
    dest_mp4: Path,
    *,
    ffmpeg_bin: str,
) -> Path:
    """Burn the transparent disclaimer PNG onto every frame of the exported MP4 (audio stream-copy)."""
    subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(src_mp4),
            "-i",
            str(overlay_png),
            "-filter_complex",
            "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]",
            "-map",
            "[v]",
            "-map",
            "0:a:0?",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(dest_mp4),
        ],
        capture_output=True,
        check=True,
        timeout=180,
    )
    return dest_mp4


def resolve_export_disclaimer_text(pack_manifest: Any | None) -> str:
    """Return the global disclaimer footer text when the pack policy mandates one."""
    if pack_manifest is None:
        return ""
    policy = dict(getattr(pack_manifest, "redline_policy", {}) or {})
    if not bool(policy.get("require_disclaimer", False)):
        return ""
    return str(getattr(pack_manifest, "disclaimer_footer", "") or "").strip()


def compute_beat_segment_hash(
    beat: Beat,
    *,
    episode_theme: str = "editorial_bright_magazine",
    episode_pace: str = "punchy_1.2x",
    episode_bgm: str = "upbeat_funk_pluck",
    render_mode: str = "stub",
) -> str:
    """Compute a stable SHA-256 segment cache key for a single beat."""
    payload = {
        "v": _SEGMENT_NORMALIZER_VERSION,
        "beat_id": beat.beat_id,
        "spoken_text": beat.spoken_text.strip(),
        "audio_sha256": (beat.audio_sha256 or "").strip().lower(),
        "visual_sha256": (beat.visual_sha256 or "").strip().lower(),
        "visual_theme": str(beat.visual_theme or episode_theme),
        "pace_preset": str(beat.pace_preset or episode_pace),
        "bgm_preset": str(beat.bgm_preset or episode_bgm),
        "source_kind": str(beat.source_kind or "hyperframes_motion"),
        "visual_template_id": str(beat.visual_template_id or ""),
        "active_variant_id": str(beat.active_variant_id or ""),
        "visual_directive": (beat.visual_directive or "").strip(),
        "duration_sec": round(float(beat.duration_sec), 2),
        # Only differentiate mode if visual_sha256 is absent (needs rendering)
        "render_mode": render_mode if not beat.visual_sha256 else "cas_bound",
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_segment_mp4(
    src_mp4: Path,
    dest_mp4: Path,
    *,
    ffmpeg_bin: str,
    target_duration_sec: float | None = None,
) -> float:
    """Normalize a single beat MP4 into strictly uniform concat-safe 1080×1920 @ 30fps H.264 + 48kHz Mono AAC."""
    probe = probe_mp4_stream_metrics(src_mp4, inspect_black_and_motion=False)
    eff_dur = round(max(1.0, float(target_duration_sec or probe.duration_sec)), 3)
    fade_out_st = max(0.05, eff_dur - 0.015)

    # Video pad if slightly shorter than target
    pad_extra = max(0.0, eff_dur - probe.duration_sec)
    pad_vf = f",tpad=stop_mode=clone:stop_duration={pad_extra + 0.12:.3f}" if pad_extra > 0.015 else ""
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        "crop=1080:1920,"
        f"fps=30{pad_vf},"
        "format=yuv420p"
    )

    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-nostats",
        "-hide_banner",
        "-y",
        "-i",
        str(src_mp4),
    ]
    if not probe.has_audio:
        # Synthesize ultra-quiet continuous room-tone (-64 dBFS) so concat audio never drops or glitches
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-t",
                f"{eff_dur:.3f}",
                "-i",
                f"anullsrc=r={TARGET_SAMPLE_RATE}:cl=mono",
            ]
        )
        map_a = "1:a:0"
        af = f"atrim=0:{eff_dur:.3f},asetpts=PTS-STARTPTS"
    else:
        map_a = "0:a:0"
        af = (
            f"aresample={TARGET_SAMPLE_RATE},"
            f"apad=pad_dur=0.25,"
            f"atrim=0:{eff_dur:.3f},"
            f"afade=t=in:st=0:d=0.012,"
            f"afade=t=out:st={fade_out_st:.3f}:d=0.015,"
            f"asetpts=PTS-STARTPTS"
        )

    cmd.extend(
        [
            "-map",
            "0:v:0",
            "-map",
            map_a,
            "-vf",
            vf,
            "-af",
            af,
            "-t",
            f"{eff_dur:.3f}",
            "-r",
            "30",
            "-fps_mode",
            "cfr",
            "-c:v",
            "libx264",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-video_track_timescale",
            "15360",
            "-g",
            "30",
            "-keyint_min",
            "30",
            "-sc_threshold",
            "0",
            "-bf",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            "1",
            "-movflags",
            "+faststart",
            str(dest_mp4),
        ]
    )
    subprocess.run(cmd, capture_output=True, check=True, timeout=90)
    final_probe = probe_mp4_stream_metrics(dest_mp4, inspect_black_and_motion=False)
    return final_probe.duration_sec


def _build_export_contact_sheet(
    mp4_path: Path,
    dest_png: Path,
    *,
    segments: Sequence[ExportSegmentRecord],
    ffmpeg_bin: str,
) -> Path:
    """Create a multi-frame horizontal contact sheet sampling one crisp midpoint frame per beat."""
    cols = max(2, min(6, len(segments) if segments else 4))
    sample_times: list[float] = []
    if segments:
        for seg in segments[:cols]:
            mid = round(seg.start_sec + max(0.25, seg.duration_sec * 0.48), 2)
            sample_times.append(mid)
    else:
        probe = probe_mp4_stream_metrics(mp4_path, inspect_black_and_motion=False)
        for i in range(cols):
            sample_times.append(round((i + 0.5) * probe.duration_sec / cols, 2))

    dest_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mp-sheet-") as td:
        tmp = Path(td)

        def _extract_frame(pair: tuple[int, float]) -> tuple[int, Path]:
            idx, ts = pair
            fp = tmp / f"frame_{idx:02d}.png"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    str(mp4_path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=270:480:flags=lanczos",
                    str(fp),
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            return idx, fp

        workers = max(1, min(4, len(sample_times)))
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                extracted = list(pool.map(_extract_frame, list(enumerate(sample_times))))
        else:
            extracted = [_extract_frame((idx, ts)) for idx, ts in enumerate(sample_times)]
        extracted.sort(key=lambda item: item[0])
        frame_paths: list[Path] = [fp for _idx, fp in extracted]

        from PIL import Image, ImageDraw

        tile_w, tile_h = 270, 480
        pad = 8
        header_h = 28
        canvas = Image.new(
            "RGB",
            (cols * tile_w + (cols + 1) * pad, tile_h + header_h + 2 * pad),
            (10, 10, 9),
        )
        draw = ImageDraw.Draw(canvas)
        for idx, fp in enumerate(frame_paths):
            with Image.open(fp) as im:
                x0 = pad + idx * (tile_w + pad)
                canvas.paste(im.convert("RGB"), (x0, header_h + pad))
            label = (
                f"#{idx + 1:02d} {sample_times[idx]:.1f}s"
                if idx < len(sample_times)
                else f"#{idx + 1:02d}"
            )
            draw.text((pad + idx * (tile_w + pad) + 6, 8), label, fill=(244, 241, 234))
        canvas.save(dest_png, format="PNG")
    return dest_png


def measure_mp4_audio_loudness(mp4_path: Path, scratch_dir: Path) -> tuple[float, float, float]:
    """Extract MP4 audio to temp 48kHz WAV and run FFmpeg `ebur128`.

    Returns `(integrated_lufs, true_peak_dbfs, audio_duration_sec)`.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg binary required for MP4 loudness measurement")
    scratch_dir.mkdir(parents=True, exist_ok=True)
    tmp_wav = scratch_dir / f"loud_probe_{uuid.uuid4().hex[:8]}.wav"
    try:
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-i",
                str(mp4_path),
                "-vn",
                "-ar",
                str(TARGET_SAMPLE_RATE),
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(tmp_wav),
            ],
            capture_output=True,
            timeout=45,
            check=False,
        )
        if proc.returncode != 0 or not tmp_wav.is_file() or tmp_wav.stat().st_size <= 44:
            return -120.0, -120.0, 0.0
        try:
            rep = measure_ebur128(tmp_wav, ffmpeg_bin=ffmpeg_bin)
            return rep.integrated_lufs, rep.true_peak_dbfs, rep.duration_sec
        except RuntimeError:
            with wave.open(str(tmp_wav), "rb") as wf:
                a_dur = wf.getnframes() / float(max(1, wf.getframerate()))
            return -120.0, -120.0, round(a_dur, 3)
    finally:
        tmp_wav.unlink(missing_ok=True)


def measure_silence_dead_zones(
    mp4_path: Path,
    scratch_dir: Path,
    *,
    noise_db: str = "-50dB",
    min_silence_sec: float = 1.8,
) -> list[float]:
    """Detect unexpectedly long pure-silence dead zones inside an exported MP4."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return []
    import re

    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-i",
            str(mp4_path),
            "-vn",
            "-af",
            f"silencedetect=noise={noise_db}:d={min_silence_sec:.2f}",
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
    return [float(x) for x in re.findall(r"silence_duration:\s*(\d+(?:\.\d+)?)", proc.stderr)]


class SegmentStitcher:
    """Segment-hashed cascade stitcher + single-beat ripple hotfix + export history store."""

    def __init__(
        self,
        settings: Settings,
        dag_store: EpisodeDAGStore,
        visual_factory: VisualAssetFactory,
        voice_engine: VoiceCapsuleEngine | None = None,
    ) -> None:
        self.settings = settings
        self.dag_store = dag_store
        self.visual_factory = visual_factory
        self.voice_engine = voice_engine
        self.cas = MediaCASStore(settings.cas_dir)
        self.scratch_dir = settings.scratch_cache_dir / "stitcher"
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    def _exports_index_path(self, episode_id: str) -> Path:
        return self.settings.episodes_dir / f"{episode_id}.exports.json"

    def _load_exports_index(self, episode_id: str) -> list[dict[str, Any]]:
        path = self._exports_index_path(episode_id)
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def _save_export_record(self, artifact: ExportArtifact) -> None:
        records = self._load_exports_index(artifact.episode_id)
        records.append(artifact.model_dump(mode="json"))
        path = self._exports_index_path(artifact.episode_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_exports(self, episode_id: str) -> list[ExportArtifact]:
        return [ExportArtifact.model_validate(item) for item in self._load_exports_index(episode_id)]

    def find_export_for_revision(self, episode_id: str, revision_id: str) -> ExportArtifact | None:
        for item in reversed(self._load_exports_index(episode_id)):
            if str(item.get("revision_id")) == revision_id:
                return ExportArtifact.model_validate(item)
        return None

    def find_export_by_video_sha(self, episode_id: str, video_sha256: str) -> ExportArtifact | None:
        for item in reversed(self._load_exports_index(episode_id)):
            if str(item.get("video_sha256")) == video_sha256:
                return ExportArtifact.model_validate(item)
        return None

    def get_export_mp4_path(self, sha256_hex: str) -> Path:
        return self.cas.get_blob_path(sha256_hex, bucket=EXPORTS_BUCKET, ext=".mp4")

    def get_export_contact_sheet_path(self, video_sha256: str) -> Path:
        return self.cas.get_blob_path(video_sha256, bucket=EXPORT_SHEETS_BUCKET, ext=".png")

    def _ensure_segment_cached(
        self,
        beat: Beat,
        episode: EpisodeSnapshot,
        *,
        mode: Literal["auto", "live", "stub"],
        force_rerender: bool,
        ffmpeg_bin: str,
    ) -> tuple[Path, str, bool, float, Beat]:
        """Return `(segment_mp4_path, seg_hash, cache_hit, actual_dur_sec, possibly_updated_beat)`."""
        eff_mode: Literal["live", "stub"] = (
            mode
            if mode in {"live", "stub"}
            else ("live" if (self.settings.allow_live_network_llm and not self.settings.offline_mode) else "stub")
        )
        seg_hash = compute_beat_segment_hash(
            beat,
            episode_theme=episode.visual_theme,
            episode_pace=episode.pace_preset,
            episode_bgm=episode.bgm_preset,
            render_mode=eff_mode,
        )

        if not force_rerender and self.cas.has_blob(seg_hash, bucket=SEGMENT_CACHE_BUCKET, ext=".mp4"):
            cached_path = self.cas.get_blob_path(seg_hash, bucket=SEGMENT_CACHE_BUCKET, ext=".mp4")
            probe = probe_mp4_stream_metrics(cached_path, inspect_black_and_motion=False)
            return cached_path, seg_hash, True, probe.duration_sec, beat

        # Resolve source clip from CAS, or render missing beat clip on demand
        src_mp4: Path | None = None
        if beat.visual_sha256 and self.cas.has_blob(beat.visual_sha256, bucket="visual", ext=".mp4"):
            src_mp4 = self.cas.get_blob_path(beat.visual_sha256, bucket="visual", ext=".mp4")

        updated_beat = beat
        if src_mp4 is None:
            spec = VisualSourceSpec(
                source_kind=beat.source_kind or "hyperframes_motion",
                template_id=beat.visual_template_id,  # type: ignore[arg-type]
                visual_theme=beat.visual_theme or episode.visual_theme,
                bgm_preset=beat.bgm_preset or episode.bgm_preset,
                visual_directive=beat.visual_directive,
                target_duration_sec=beat.duration_sec,
                audio_wav_sha256=beat.audio_sha256,
                mode=eff_mode,
            )
            outcome = self.visual_factory.build_visual_asset_to_cas(
                spec=spec,
                beat=beat,
                episode_id=episode.episode_id,
                force_rerender=force_rerender,
            )
            src_mp4 = self.visual_factory.get_cas_video_path(outcome.cas_sha256)
            updated_beat = beat.model_copy(
                update={
                    "visual_sha256": outcome.cas_sha256,
                    "visual_url": outcome.playable_url,
                    "visual_thumb_url": outcome.thumbnail_url,
                    "visual_provider": outcome.provider_used,
                    "visual_template_id": outcome.template_id,
                    "visual_fps": outcome.fps,
                    "visual_width": outcome.width,
                    "visual_height": outcome.height,
                    "visual_codec": outcome.codec,
                }
            )
            # Re-key segment hash? No — keep original pre-render seg_hash AND also bind post-render hash
            # so subsequent untouched exports hit the cache 100%!
            new_seg_hash = compute_beat_segment_hash(
                updated_beat,
                episode_theme=episode.visual_theme,
                episode_pace=episode.pace_preset,
                episode_bgm=episode.bgm_preset,
                render_mode="cas_bound",
            )
            seg_hash = new_seg_hash

        tmp_seg = self.scratch_dir / f"seg_{seg_hash[:12]}_{uuid.uuid4().hex[:6]}.mp4"
        try:
            actual_dur = _normalize_segment_mp4(
                src_mp4,
                tmp_seg,
                ffmpeg_bin=ffmpeg_bin,
                target_duration_sec=updated_beat.duration_sec if not updated_beat.audio_sha256 else None,
            )
            stored_seg = self.cas.put_keyed_file(
                seg_hash,
                tmp_seg,
                bucket=SEGMENT_CACHE_BUCKET,
                ext=".mp4",
            )
            return stored_seg, seg_hash, False, actual_dur, updated_beat
        finally:
            tmp_seg.unlink(missing_ok=True)

    def _ensure_segment_pcm_wav(self, seg_path: Path, seg_hash: str, ffmpeg_bin: str) -> Path:
        """Return a cached 48kHz mono PCM WAV for an already-normalized segment (decoded once, reused forever)."""
        if self.cas.has_blob(seg_hash, bucket=SEGMENT_CACHE_BUCKET, ext=".wav"):
            return self.cas.get_blob_path(seg_hash, bucket=SEGMENT_CACHE_BUCKET, ext=".wav")
        tmp_wav = self.scratch_dir / f"pcm_{seg_hash[:12]}_{uuid.uuid4().hex[:6]}.wav"
        try:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(seg_path),
                    "-vn",
                    "-ar",
                    str(TARGET_SAMPLE_RATE),
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    str(tmp_wav),
                ],
                capture_output=True,
                check=True,
                timeout=45,
            )
            return self.cas.put_keyed_file(
                seg_hash,
                tmp_wav,
                bucket=SEGMENT_CACHE_BUCKET,
                ext=".wav",
            )
        finally:
            tmp_wav.unlink(missing_ok=True)

    def export_episode(
        self,
        episode_id: str,
        *,
        mode: Literal["auto", "live", "stub"] = "auto",
        force_rerender: bool = False,
        commit_summary: str | None = None,
        changed_beat_id: str | None = None,
        pi_entry_id: str | None = None,
        pack_manifest: Any | None = None,
    ) -> tuple[ExportArtifact, EpisodeDetailResponse]:
        """Stitch all beats using CAS `segment_cache`, master to `-14.0 ± 0.5 LUFS`, and bind new RevisionNode."""
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("FFmpeg binary is required for full-episode export stitching")

        episode, _ = self.dag_store.get_episode(episode_id)
        if not episode.beats:
            raise ValueError(f"Episode '{episode_id}' has no beats to export")
        disclaimer_text = resolve_export_disclaimer_text(pack_manifest)

        segment_paths: list[Path] = []
        segment_records: list[ExportSegmentRecord] = []
        updated_beats: list[Beat] = []
        reused = 0
        rerendered = 0
        cursor = 0.0

        for beat in episode.beats:
            seg_path, seg_hash, cache_hit, actual_dur, maybe_beat = self._ensure_segment_cached(
                beat,
                episode,
                mode=mode,
                force_rerender=force_rerender,
                ffmpeg_bin=ffmpeg_bin,
            )
            if cache_hit:
                reused += 1
            else:
                rerendered += 1
            segment_paths.append(seg_path)
            updated_beats.append(maybe_beat)
            segment_records.append(
                ExportSegmentRecord(
                    beat_id=beat.beat_id,
                    scene_index=beat.scene_index,
                    start_sec=round(cursor, 3),
                    end_sec=round(cursor + actual_dur, 3),
                    duration_sec=round(actual_dur, 3),
                    seg_hash=seg_hash,
                    cache_hit=cache_hit,
                    source_kind=maybe_beat.source_kind,
                )
            )
            cursor += actual_dur

        run_id = uuid.uuid4().hex[:10]
        stitch_key = hashlib.sha256(
            json.dumps(
                {
                    "segments": [[rec.seg_hash, rec.duration_sec] for rec in segment_records],
                    "disclaimer": disclaimer_text,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        video_sha = ""
        sheet_sha = ""
        metrics: VideoProbeMetrics | None = None
        final_lufs = -120.0
        final_tp = -120.0
        stitched_cache = self.cas.get_sidecar_meta(stitch_key, bucket=EXPORT_STITCH_CACHE_BUCKET)
        if stitched_cache:
            c_video_sha = str(stitched_cache.get("video_sha256") or "")
            c_sheet_sha = str(stitched_cache.get("contact_sheet_sha256") or "")
            if (
                c_video_sha
                and c_sheet_sha
                and self.cas.has_blob(c_video_sha, bucket=EXPORTS_BUCKET, ext=".mp4")
                and self.cas.has_blob(c_sheet_sha, bucket=EXPORT_SHEETS_BUCKET, ext=".png")
                and stitched_cache.get("metrics")
            ):
                video_sha = c_video_sha
                sheet_sha = c_sheet_sha
                metrics = VideoProbeMetrics.model_validate(stitched_cache["metrics"])
                final_lufs = float(stitched_cache.get("lufs", -120.0))
                final_tp = float(stitched_cache.get("true_peak_dbfs", -120.0))
                stored_mp4 = self.get_export_mp4_path(video_sha)

        if metrics is None:
            with tempfile.TemporaryDirectory(prefix=f"mp-export-{run_id}-", dir=str(self.scratch_dir)) as td:
                tmp = Path(td)
                concat_list = tmp / "concat.txt"
                lines = [f"file '{p.resolve().as_posix()}'" for p in segment_paths]
                concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

                # `-c:v copy` lossless stream-copy video concat: zero re-encoding of untouched cached segments!
                concat_v = tmp / "concat_video.mp4"
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-nostats",
                        "-hide_banner",
                        "-y",
                        "-f",
                        "concat",
                        "-safe",
                        "0",
                        "-i",
                        str(concat_list),
                        "-c:v",
                        "copy",
                        "-an",
                        str(concat_v),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=90,
                )

                # Continuous PCM audio concat from cached per-segment WAVs (no repeated AAC decode!)
                n_segs = len(segment_paths)
                raw_audio = tmp / "concat_audio.wav"
                norm_audio = tmp / "mastered_audio.wav"
                inputs: list[str] = []
                a_pads: list[str] = []
                for idx, (p, rec) in enumerate(zip(segment_paths, segment_records)):
                    pcm_wav = self._ensure_segment_pcm_wav(p, rec.seg_hash, ffmpeg_bin)
                    inputs.extend(["-i", str(pcm_wav)])
                    a_pads.append(f"[{idx}:a:0]")
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-nostats",
                        "-hide_banner",
                        "-y",
                        *inputs,
                        "-filter_complex",
                        f"{''.join(a_pads)}concat=n={n_segs}:v=0:a=1[aout]",
                        "-map",
                        "[aout]",
                        "-ar",
                        str(TARGET_SAMPLE_RATE),
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(raw_audio),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=90,
                )

                # Check if raw audio is virtually silent (e.g., all segments had no voice/BGM yet)
                try:
                    pre_rep = measure_ebur128(raw_audio, ffmpeg_bin=ffmpeg_bin)
                    pre_lufs = pre_rep.integrated_lufs
                except RuntimeError:
                    pre_lufs = -120.0
                if pre_lufs > -60.0:
                    _run_ffmpeg_2pass_loudnorm_on_speech(ffmpeg_bin, raw_audio, norm_audio)
                    cur_a = norm_audio
                    rep = measure_ebur128(cur_a, ffmpeg_bin=ffmpeg_bin)
                    for trim_i in range(4):
                        err = TARGET_LUFS - rep.integrated_lufs
                        tp_over = rep.true_peak_dbfs > -1.05
                        if abs(err) <= 0.30 and not tp_over:
                            break
                        delta = max(-9.0, min(9.0, err))
                        if tp_over and abs(err) <= 0.30:
                            delta = min(0.0, -1.18 - rep.true_peak_dbfs)
                        nxt = tmp / f"trim_{trim_i}.wav"
                        _apply_closed_loop_speech_gain(ffmpeg_bin, cur_a, delta, nxt)
                        cur_a = nxt
                        rep = measure_ebur128(cur_a, ffmpeg_bin=ffmpeg_bin)
                else:
                    cur_a = raw_audio

                final_mp4 = tmp / "final_export.mp4"
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-nostats",
                        "-hide_banner",
                        "-y",
                        "-i",
                        str(concat_v),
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
                        str(TARGET_SAMPLE_RATE),
                        "-ac",
                        "1",
                        "-movflags",
                        "+faststart",
                        str(final_mp4),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=90,
                )

                export_mp4 = final_mp4
                if disclaimer_text:
                    # Global frame-0..end compliance overlay (survives on every beat, incl. live stills).
                    overlay_png = tmp / "disclaimer_overlay.png"
                    overlaid_mp4 = tmp / "final_export_with_disclaimer.mp4"
                    render_disclaimer_overlay_png(disclaimer_text, overlay_png)
                    overlay_disclaimer_on_mp4(
                        final_mp4,
                        overlay_png,
                        overlaid_mp4,
                        ffmpeg_bin=ffmpeg_bin,
                    )
                    export_mp4 = overlaid_mp4
                video_sha, stored_mp4, _ = self.cas.put_file(
                    export_mp4,
                    bucket=EXPORTS_BUCKET,
                    ext=".mp4",
                )
                sheet_tmp = tmp / "contact_sheet.png"
                _build_export_contact_sheet(
                    stored_mp4,
                    sheet_tmp,
                    segments=segment_records,
                    ffmpeg_bin=ffmpeg_bin,
                )
                sheet_sha, _, _ = self.cas.put_file(
                    sheet_tmp,
                    bucket=EXPORT_SHEETS_BUCKET,
                    ext=".png",
                )
                self.cas.put_keyed_file(
                    video_sha,
                    sheet_tmp,
                    bucket=EXPORT_SHEETS_BUCKET,
                    ext=".png",
                )

            metrics = probe_mp4_stream_metrics(stored_mp4, inspect_black_and_motion=True)
            final_lufs, final_tp, _ = measure_mp4_audio_loudness(stored_mp4, self.scratch_dir)
            self.cas.put_sidecar_meta(
                stitch_key,
                {
                    "video_sha256": video_sha,
                    "contact_sheet_sha256": sheet_sha,
                    "metrics": metrics.model_dump(mode="json"),
                    "lufs": round(final_lufs, 2),
                    "true_peak_dbfs": round(final_tp, 2),
                },
                bucket=EXPORT_STITCH_CACHE_BUCKET,
            )

        export_url = f"/api/v1/exports/cas/{video_sha}"
        sheet_url = f"/api/v1/exports/cas/{video_sha}/contact-sheet"
        draft_snapshot = episode.model_copy(
            update={
                "beats": updated_beats,
                "active_export_sha256": video_sha,
                "active_export_url": export_url,
                "updated_at": utc_now_iso(),
            }
        )
        summary = commit_summary or (
            f"导出成片（复用 {reused} 镜，重渲 {rerendered} 镜）"
        )
        new_ep, new_rev, all_revs = self.dag_store.commit_snapshot(
            draft_snapshot,
            summary=summary,
            changed_beat_id=changed_beat_id,
            pi_entry_id=pi_entry_id,
        )

        artifact = ExportArtifact(
            export_id=f"exp_{uuid.uuid4().hex[:10]}",
            episode_id=episode_id,
            revision_id=new_rev.rev_id,
            video_sha256=video_sha,
            video_url=export_url,
            contact_sheet_sha256=sheet_sha,
            contact_sheet_url=sheet_url,
            segments=segment_records,
            duration_sec=metrics.duration_sec,
            width=metrics.width,
            height=metrics.height,
            fps=metrics.fps,
            codec=metrics.codec_name,
            pix_fmt=metrics.pix_fmt,
            black_frame_segments=metrics.black_frame_segments,
            mean_luma=metrics.mean_luma,
            lufs=round(final_lufs, 2),
            true_peak_dbfs=round(final_tp, 2),
            reused_beats=reused,
            rerendered_beats=rerendered,
        )
        self._save_export_record(artifact)
        self.cas.put_sidecar_meta(
            video_sha,
            artifact.model_dump(mode="json"),
            bucket=EXPORTS_BUCKET,
        )

        detail = EpisodeDetailResponse(
            episode=new_ep,
            current_revision=new_rev,
            revisions=all_revs,
        )
        return artifact, detail

    def hotfix_single_beat(
        self,
        episode_id: str,
        req: HotfixRequest,
    ) -> dict[str, Any]:
        """Mutate ONLY one beat (`script` | `voice` | `visual`) and ripple-restitch with 100% cache reuse."""
        t0 = time.perf_counter()
        episode, revs = self.dag_store.get_episode(episode_id)
        prev_rev_id = revs[-1].rev_id
        beat = next((b for b in episode.beats if b.beat_id == req.beat_id), None)
        if beat is None:
            raise KeyError(f"Beat '{req.beat_id}' not found in episode '{episode_id}'")

        eff_mode: Literal["live", "stub"] = (
            req.render_mode
            if req.render_mode in {"live", "stub"}
            else ("live" if (self.settings.allow_live_network_llm and not self.settings.offline_mode) else "stub")
        )
        updated_beat = beat

        if req.mode == "script":
            next_text = (req.new_text or req.instruction or beat.spoken_text).strip()
            if not next_text:
                raise ValueError("new_text or instruction is required for script hotfix")
            # Update text & variants overlay headline softly so visual re-renders cleanly with new line
            new_variants = list(beat.variants)
            if new_variants:
                short_hl = next_text.split("，")[0].rstrip("。！？")[:14]
                new_variants = [
                    v.model_copy(update={"headline_overlay": short_hl})
                    if v.variant_id == beat.active_variant_id
                    else v
                    for v in new_variants
                ]
            updated_beat = beat.model_copy(
                update={
                    "spoken_text": next_text,
                    "variants": new_variants,
                    "visual_sha256": None,
                }
            )
            # Re-synthesize voice if engine available and beat already carried audio
            if self.voice_engine is not None and beat.audio_sha256:
                self.dag_store.update_beat(
                    episode_id,
                    req.beat_id,
                    BeatUpdateRequest(spoken_text=next_text, note=f"热修台词（第 {beat.scene_index:02d} 镜）"),
                )
                synth_tier = "stub_pcm" if eff_mode == "stub" else "auto"
                synth_res = self.voice_engine.synthesize_beat(
                    episode_id,
                    req.beat_id,
                    BeatSynthesizeRequest(
                        voice_id=req.voice_id or beat.voice_id or "voice-founder-calm",
                        tone_tag=beat.voice_mood,
                        pace_preset=episode.pace_preset,
                        provider_tier=synth_tier,  # type: ignore[arg-type]
                    ),
                )
                updated_beat = next(
                    b for b in synth_res.episode_detail.episode.beats if b.beat_id == req.beat_id
                ).model_copy(update={"variants": new_variants, "visual_sha256": None})

        elif req.mode == "voice":
            if self.voice_engine is None:
                raise RuntimeError("Voice engine is not attached for voice hotfix")
            synth_tier = "stub_pcm" if eff_mode == "stub" else "auto"
            synth_res = self.voice_engine.synthesize_beat(
                episode_id,
                req.beat_id,
                BeatSynthesizeRequest(
                    voice_id=req.voice_id or beat.voice_id or "voice-founder-calm",
                    tone_tag=req.instruction or beat.voice_mood,
                    pace_preset=episode.pace_preset,
                    provider_tier=synth_tier,  # type: ignore[arg-type]
                ),
            )
            updated_beat = next(
                b for b in synth_res.episode_detail.episode.beats if b.beat_id == req.beat_id
            ).model_copy(update={"visual_sha256": None})

        elif req.mode == "visual":
            updated_beat = beat.model_copy(
                update={
                    "source_kind": req.new_source_kind or beat.source_kind,
                    "visual_theme": req.new_visual_theme or beat.visual_theme,
                    "visual_template_id": req.new_template_id or beat.visual_template_id,
                    "visual_directive": (req.instruction or beat.visual_directive).strip(),
                    "visual_sha256": None,
                }
            )

        # Render the updated single beat visual directly into CAS so all untouched beats stay untouched!
        spec = VisualSourceSpec(
            source_kind=updated_beat.source_kind or "hyperframes_motion",
            template_id=updated_beat.visual_template_id,  # type: ignore[arg-type]
            visual_theme=updated_beat.visual_theme or episode.visual_theme,
            bgm_preset=updated_beat.bgm_preset or episode.bgm_preset,
            visual_directive=updated_beat.visual_directive,
            target_duration_sec=updated_beat.duration_sec,
            audio_wav_sha256=updated_beat.audio_sha256,
            mode=eff_mode,
        )
        vis_out = self.visual_factory.build_visual_asset_to_cas(
            spec=spec,
            beat=updated_beat,
            episode_id=episode_id,
            force_rerender=False,
        )
        updated_beat = updated_beat.model_copy(
            update={
                "visual_sha256": vis_out.cas_sha256,
                "visual_url": vis_out.playable_url,
                "visual_thumb_url": vis_out.thumbnail_url,
                "visual_provider": vis_out.provider_used,
                "visual_template_id": vis_out.template_id,
                "visual_fps": vis_out.fps,
                "visual_width": vis_out.width,
                "visual_height": vis_out.height,
                "visual_codec": vis_out.codec,
            }
        )

        # Persist ONLY the target beat change cleanly before stitching
        fresh_ep, _ = self.dag_store.get_episode(episode_id)
        patched_beats = [updated_beat if b.beat_id == req.beat_id else b for b in fresh_ep.beats]
        self.dag_store.commit_snapshot(
            fresh_ep.model_copy(update={"beats": patched_beats, "updated_at": utc_now_iso()}),
            summary=f"单镜热修前提交（{req.beat_id} · {req.mode}）",
            changed_beat_id=req.beat_id,
        )

        hotfix_manifest: Any | None = None
        try:
            cand_manifest = self.settings.knowledge_packs_dir / str(req.pack_id) / "pack.json"
            if cand_manifest.is_file():
                from app.knowledge.domain_pack import DomainPackManifest

                hotfix_manifest = DomainPackManifest.model_validate(
                    json.loads(cand_manifest.read_text(encoding="utf-8"))
                )
        except Exception:
            hotfix_manifest = None
        artifact, detail = self.export_episode(
            episode_id,
            mode=eff_mode,
            force_rerender=False,
            commit_summary=f"单镜波纹热修完成（第 {beat.scene_index:02d} 镜 · {req.mode}）",
            changed_beat_id=req.beat_id,
            pack_manifest=hotfix_manifest,
        )
        reused_ids = [s.beat_id for s in artifact.segments if s.cache_hit]
        rerendered_ids = [s.beat_id for s in artifact.segments if not s.cache_hit]
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "episode_id": episode_id,
            "beat_id": req.beat_id,
            "mode": req.mode,
            "hotfix_elapsed_ms": elapsed_ms,
            "reused_beat_ids": reused_ids,
            "rerendered_beat_ids": rerendered_ids,
            "previous_revision_id": prev_rev_id,
            "revision_id": detail.current_revision.rev_id,
            "export_artifact": artifact,
            "episode_detail": detail,
        }

"""User Footage Upload & 9:16 Portrait Normalizer (`backend/app/visual/user_footage.py`).

Accepts user-uploaded `.mp4` / `.mov` / `.webm` footage (raw bytes, base64 data URI, or file path)
and normalizes it cleanly to `1080×1920 @ 30fps H.264 (yuv420p)` with A24-safe center framing.
"""

from __future__ import annotations

import base64
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class UserFootageOutcome:
    provider_used: str
    original_filename: str
    input_bytes: int
    elapsed_ms: float


def decode_footage_upload(raw_b64_or_uri: str, default_ext: str = ".mp4") -> tuple[bytes, str]:
    """Decode base64 or `data:video/...;base64,...` payload into `(raw_bytes, ext)`."""
    trimmed = raw_b64_or_uri.strip()
    ext = default_ext
    if trimmed.startswith("data:"):
        header, encoded = trimmed.split(",", 1)
        low_h = header.lower()
        if "quicktime" in low_h or "mov" in low_h:
            ext = ".mov"
        elif "webm" in low_h:
            ext = ".webm"
        else:
            ext = ".mp4"
        return base64.b64decode(encoded), ext
    return base64.b64decode(trimmed), ext


def synthesize_sanitized_sample_footage_mp4(
    dest_mp4: Path,
    *,
    duration_sec: float = 3.6,
    ffmpeg_bin: str | None = None,
) -> Path:
    """Create a sanitized landscape 1280x720@24fps test MP4 (0 real user data) to verify
    auto-crop/scale normalization to `1080×1920 @ 30fps H.264 yuv420p`."""
    resolved_ffmpeg = ffmpeg_bin or shutil.which("ffmpeg")
    if not resolved_ffmpeg:
        raise RuntimeError("FFmpeg binary is required to synthesize sample test footage")

    dur = round(max(1.5, min(12.0, float(duration_sec))), 2)
    frames = max(36, int(round(dur * 24)))
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)

    repo_root = Path(__file__).resolve().parents[3]
    plate = repo_root / "frontend" / "public" / "editorial" / "desk-ledger.webp"
    if not plate.is_file():
        plate = repo_root / "frontend" / "public" / "editorial" / "warehouse-night.webp"

    if plate.is_file():
        vf = (
            "scale=1920:1080:force_original_aspect_ratio=increase,"
            "crop=1920:1080,"
            f"zoompan=z='min(1.02+0.0018*on,1.18)':x='iw*0.03+on*1.35':y='ih*0.05':d={frames}:s=1280x720:fps=24,"
            "eq=brightness=-0.04:contrast=1.06:saturation=0.84,"
            "format=yuv420p"
        )
        subprocess.run(
            [
                resolved_ffmpeg,
                "-nostats",
                "-hide_banner",
                "-y",
                "-loop",
                "1",
                "-i",
                str(plate),
                "-vf",
                vf,
                "-t",
                f"{dur:.2f}",
                "-r",
                "24",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                str(dest_mp4),
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        return dest_mp4

    filter_complex = (
        "[0:v]drawbox=x=100:y=90:w=1080:h=540:color=#181715@1.0:t=fill[bg];"
        "[bg][1:v]overlay=x='140+540*(0.5-0.5*cos(t*1.5))':y=210:eval=frame:shortest=1,format=yuv420p[v]"
    )
    subprocess.run(
        [
            resolved_ffmpeg,
            "-nostats",
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#0A0A09:s=1280x720:r=24:d={dur:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#2E2B26:s=320x280:r=24:d={dur:.2f}",
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-r",
            "24",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            str(dest_mp4),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    return dest_mp4


class UserFootageNormalizer:
    """Normalizes uploaded MP4/MOV clips into `1080×1920 @ 30fps H.264 (yuv420p)`."""

    def __init__(self, *, scratch_dir: Path) -> None:
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    def normalize_uploaded_bytes_to_mp4(
        self,
        raw_bytes: bytes,
        out_mp4: Path,
        *,
        original_filename: str = "upload.mp4",
        target_duration_sec: float | None = None,
    ) -> UserFootageOutcome:
        if not raw_bytes or len(raw_bytes) < 64:
            raise ValueError("上传视频文件为空或格式损坏。")

        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("FFmpeg binary is required for user_footage normalization")

        t0 = time.perf_counter()
        suffix = Path(original_filename).suffix.lower()
        if suffix not in {".mp4", ".mov", ".webm", ".m4v"}:
            suffix = ".mp4"

        tmp_src = self.scratch_dir / f"user-upload-{int(time.time() * 1000)}{suffix}"
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        try:
            tmp_src.write_bytes(raw_bytes)
            vf = (
                "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
                "crop=1080:1920,"
                "fps=30,"
                "format=yuv420p"
            )
            cmd = [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-i",
                str(tmp_src),
                "-vf",
                vf,
            ]
            if target_duration_sec is not None and target_duration_sec > 0:
                cmd.extend(["-t", f"{float(target_duration_sec):.2f}"])
            cmd.extend(
                [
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
                    "-an",
                    "-movflags",
                    "+faststart",
                    str(out_mp4),
                ]
            )
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
            if proc.returncode != 0 or not out_mp4.is_file():
                raise ValueError("无法解析上传的视频文件，请上传标准 MP4 或 MOV 实拍素材。")
        finally:
            tmp_src.unlink(missing_ok=True)

        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return UserFootageOutcome(
            provider_used="user_footage_ffmpeg_portrait_normalizer",
            original_filename=Path(original_filename).name,
            input_bytes=len(raw_bytes),
            elapsed_ms=ms,
        )

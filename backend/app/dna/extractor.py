"""Stage 6 Reference-Film Style-DNA Extractor & Style-Clone Applier (`backend/app/dna/extractor.py`).

Two operating paths:
  1. `ffmpeg_live` (`mode="auto"` + readable video file + `ffprobe`/`ffmpeg` available):
     - `ffprobe` total duration
     - `ffmpeg select='gt(scene,0.32)'` scene-cut timestamps (falls back to 3.5s uniform splits)
     - 3 sampled frames averaged RGB -> color temperature (`R>B+12` warm, `B>R+12` cool, else neutral)
     - bottom 25% bright-pixel ratio -> `subtitle_area_ratio`
     - optional live ASR only when an online ASR key/endpoint is configured; otherwise a
       deterministic Chinese placeholder transcript is generated (never raises uncaught errors)
  2. `deterministic_stub` (`mode="stub"`, missing file, or FFmpeg unavailable):
     - `sha256(filename + pack_id)` drives a deterministic 4-6 shot split summing to 36.0s,
       `dominant_color_temp="warm"`, `subtitle_area_ratio=0.14`, and timestamped stub transcript.

Dual knowledge vault persistence:
  - `ParentStore` category `visual_rhythm_dna`  -> `dna_doc_id`
  - `ParentStore` category `viral_scripts`      -> `script_doc_id`
  - `{settings.data_dir}/style_dna/{dna_id}.json`

`apply_to_topic` rebuilds a brand-new `Beat` list whose shot count / durations follow the
extracted `shot_intervals`, but whose spoken copy is 100% grounded in the active Domain Pack
facts + the creator's `topic_title` (never copied from the reference film transcript).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx

from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.knowledge.parent_store import ParentIngestRequest, ParentStore
from app.knowledge.topic_generator import sanitize_editorial_copy
from app.schemas import (
    Beat,
    BeatVariant,
    EpisodeDetailResponse,
    EpisodeProposal,
    EpisodeSnapshot,
    PauseCue,
    ShotInterval,
    StyleDnaApplyRequest,
    StyleDnaApplyResponse,
    StyleDnaProfile,
)

_DNA_ID_RE = re.compile(r"^dna_[0-9a-f]{6,40}$")

_STUB_TOTAL_SEC = 36.0
_STUB_SUBTITLE_AREA_RATIO = 0.14
_STUB_COLOR_TEMP: Literal["warm", "neutral", "cool"] = "warm"
_LIVE_FALLBACK_SHOT_SEC = 3.5
_COLOR_TEMP_DELTA = 12.0
_SCENE_THRESHOLD = 0.32
_SAMPLE_FRAME_SIZE = 48
_SUBTITLE_LUMA_THRESHOLD = 190.0
_SUBTITLE_BRIGHT_RATIO_SPAN = 0.35

_PACE_FAST_MAX_AVG_SEC = 3.2
_PACE_PUNCHY_MAX_AVG_SEC = 5.0

_THEME_BY_COLOR_TEMP: dict[str, Literal["editorial_bright_magazine", "clean_white_infographic", "dark_cinema"]] = {
    "warm": "editorial_bright_magazine",
    "neutral": "dark_cinema",
    "cool": "clean_white_infographic",
}

_COLOR_TEMP_LABELS_ZH: dict[str, str] = {
    "warm": "暖调",
    "neutral": "中性",
    "cool": "冷调",
}

_STUB_TRANSCRIPT_LINES: tuple[str, ...] = (
    "参考片占位逐字稿：开头直接把账目缺口摆上桌面。",
    "参考片占位逐字稿：镜头切到单据特写，逐项对照差额来源。",
    "参考片占位逐字稿：现场负责人讲清这笔损耗是怎么被漏掉的。",
    "参考片占位逐字稿：给出可复现的核对动作，标红异常行。",
    "参考片占位逐字稿：转折处停顿，让关键数字单独停留。",
    "参考片占位逐字稿：收口回到一句大白话，交代人工终审边界。",
)

_VISUAL_MOTIFS: tuple[str, ...] = (
    "ledger_diff",
    "split_invoice",
    "macro_stamp",
    "quiet_slate",
    "receipt_proof",
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _round2(value: float) -> float:
    return round(float(value), 2)


class StyleDnaExtractor:
    """Extracts reference-film style DNA, persists it, and applies it to new topics."""

    def __init__(
        self,
        settings: Settings,
        parent_store: ParentStore,
        dag_store: EpisodeDAGStore,
    ) -> None:
        self.settings = settings
        self.parent_store = parent_store
        self.dag_store = dag_store
        self._profiles: dict[str, StyleDnaProfile] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def style_dna_dir(self) -> Path:
        return self.settings.data_dir / "style_dna"

    def extract_from_file(
        self,
        *,
        video_path: str | None,
        filename: str = "reference.mp4",
        pack_id: str = "fde_enterprise",
        mode: Literal["auto", "stub"] = "auto",
    ) -> StyleDnaProfile:
        safe_filename = Path(filename or "reference.mp4").name.strip() or "reference.mp4"
        safe_pack = (pack_id or "fde_enterprise").strip() or "fde_enterprise"
        resolved_mode: Literal["auto", "stub"] = "stub" if mode == "stub" else "auto"

        file_path = Path(video_path) if video_path else None
        live_ready = (
            resolved_mode == "auto"
            and file_path is not None
            and file_path.is_file()
            and shutil.which("ffprobe") is not None
            and shutil.which("ffmpeg") is not None
        )

        if live_ready and file_path is not None:
            try:
                profile = self._extract_live(file_path=file_path, filename=safe_filename, pack_id=safe_pack)
            except Exception:
                profile = self._extract_stub(filename=safe_filename, pack_id=safe_pack)
        else:
            profile = self._extract_stub(filename=safe_filename, pack_id=safe_pack)

        dna_doc_id, script_doc_id = self._persist_knowledge(profile, pack_id=safe_pack)
        profile = profile.model_copy(update={"dna_doc_id": dna_doc_id, "script_doc_id": script_doc_id})
        self._persist_profile_file(profile)
        self._profiles[profile.dna_id] = profile
        return profile

    def get_profile(self, dna_id: str) -> StyleDnaProfile:
        key = (dna_id or "").strip()
        if not _DNA_ID_RE.match(key):
            raise KeyError(f"Style DNA not found: {dna_id}")
        cached = self._profiles.get(key)
        if cached is not None:
            return cached
        profile_path = self.style_dna_dir / f"{key}.json"
        if not profile_path.is_file():
            raise KeyError(f"Style DNA not found: {dna_id}")
        raw = json.loads(profile_path.read_text(encoding="utf-8"))
        profile = StyleDnaProfile.model_validate(raw)
        self._profiles[key] = profile
        return profile

    def apply_to_topic(self, dna_id: str, req: StyleDnaApplyRequest) -> StyleDnaApplyResponse:
        profile = self.get_profile(dna_id)
        topic_title = (req.topic_title or "").strip()
        if len(topic_title) < 2:
            raise ValueError("topic_title must be at least 2 characters")
        pack_id = (req.pack_id or "fde_enterprise").strip() or "fde_enterprise"

        facts = self._collect_pack_facts(pack_id)
        beats = self._build_style_beats(
            profile=profile,
            topic_title=topic_title,
            pack_id=pack_id,
            facts=facts,
        )
        theme = profile.recommended_theme
        pace = profile.recommended_pace

        if req.episode_id:
            head, _ = self.dag_store.get_episode(req.episode_id)
            updated = head.model_copy(
                update={
                    "title": topic_title,
                    "visual_theme": theme,
                    "pace_preset": pace,
                    "beats": beats,
                    "active_export_sha256": None,
                    "active_export_url": None,
                }
            )
            snapshot, revision, revisions = self.dag_store.commit_snapshot(
                updated,
                summary=f"套用参考片风格配方 {dna_id} · {len(beats)} 镜",
            )
        else:
            episode_id = f"ep-{pack_id[:8].replace('_', '-')}-style-{uuid4().hex[:4]}"
            cover = "/editorial/slate-01-warehouse.webp"
            snapshot_seed = EpisodeSnapshot(
                episode_id=episode_id,
                title=topic_title,
                slate_label=f"风格克隆 · {profile.source_filename}"[:80],
                cover_image=cover,
                is_sample_slate=False,
                visual_theme=theme,
                pace_preset=pace,
                beats=beats,
            )
            proposal = EpisodeProposal(
                index_code="01",
                episode_id=episode_id,
                pack_id=pack_id,
                title=topic_title,
                owner_hook=beats[0].spoken_text if beats else topic_title,
                estimated_duration=f"{int(round(sum(b.duration_sec for b in beats)))} 秒",
                source_material=f"参考片节奏配方 {dna_id} + 交付账本边界",
                angle_tag=f"风格克隆 · {_COLOR_TEMP_LABELS_ZH.get(profile.dominant_color_temp, '中性')}节奏",
                cover_image=cover,
                is_sample_slate=False,
                beat_count=len(beats),
                cited_doc_ids=[d for d in (profile.dna_doc_id, profile.script_doc_id) if d],
            )
            self.dag_store.register_generated_episode(snapshot_seed, proposal)
            snapshot, revision, revisions = self.dag_store.commit_snapshot(
                snapshot_seed,
                summary=f"套用参考片风格配方 {dna_id} · {len(beats)} 镜",
            )

        return StyleDnaApplyResponse(
            dna_id=profile.dna_id,
            applied_theme=theme,
            applied_pace=pace,
            episode_detail=EpisodeDetailResponse(
                episode=snapshot,
                current_revision=revision,
                revisions=revisions,
            ),
        )

    # ------------------------------------------------------------------
    # Live FFmpeg extraction
    # ------------------------------------------------------------------

    def _run(self, cmd: list[str], timeout: int) -> tuple[int, str, str]:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            stdout = proc.stdout.decode("utf-8", errors="replace") if proc.stdout else ""
            stderr = proc.stderr.decode("utf-8", errors="replace") if proc.stderr else ""
            return proc.returncode, stdout, stderr
        except Exception:
            return 1, "", ""

    def _extract_live(self, *, file_path: Path, filename: str, pack_id: str) -> StyleDnaProfile:
        duration = self._probe_duration(file_path)
        if duration is None:
            return self._extract_stub(filename=filename, pack_id=pack_id)

        cuts = self._detect_scene_cuts(file_path, duration)
        shot_intervals = self._build_intervals(duration=duration, cuts=cuts)

        frames = self._sample_frames(file_path, duration)
        avg_rgb = self._average_rgb(frames)
        color_temp = self._classify_color_temp(avg_rgb)
        subtitle_ratio = self._estimate_subtitle_area_ratio(frames)

        segments = self._try_live_transcribe(file_path=file_path, duration=duration, shot_intervals=shot_intervals)
        if not segments:
            segments = self._stub_transcript_segments(shot_intervals, seed_text=filename)
        full_transcript = self._join_transcript(segments)

        digest = self._compute_digest(
            filename=filename,
            pack_id=pack_id,
            extra=self._file_digest(file_path),
        )
        dna_id = f"dna_{digest[:10]}"
        avg_shot = _round2(duration / max(1, len(shot_intervals)))
        return StyleDnaProfile(
            dna_id=dna_id,
            source_filename=filename,
            duration_sec=_round2(duration),
            shot_count=len(shot_intervals),
            avg_shot_sec=avg_shot,
            shot_intervals=shot_intervals,
            dominant_color_temp=color_temp,
            subtitle_area_ratio=subtitle_ratio,
            recommended_theme=_THEME_BY_COLOR_TEMP.get(color_temp, "dark_cinema"),
            recommended_pace=self._recommend_pace(avg_shot),
            transcript_segments=segments,
            full_transcript=full_transcript,
            dna_doc_id="",
            script_doc_id="",
            extraction_mode="ffmpeg_live",
        )

    def _probe_duration(self, file_path: Path) -> float | None:
        code, out, _ = self._run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(file_path),
            ],
            timeout=30,
        )
        if code != 0:
            return None
        for line in out.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                value = float(line)
            except ValueError:
                continue
            if value > 0.5:
                return value
        return None

    def _detect_scene_cuts(self, file_path: Path, duration: float) -> list[float]:
        code, _, err = self._run(
            [
                "ffmpeg",
                "-hide_banner",
                "-i",
                str(file_path),
                "-filter:v",
                f"select='gt(scene,{_SCENE_THRESHOLD})',showinfo",
                "-f",
                "null",
                "-",
            ],
            timeout=180,
        )
        if code != 0:
            return []
        cuts: list[float] = []
        for match in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", err):
            moment = float(match.group(1))
            if 0.4 < moment < duration - 0.3 and moment not in cuts:
                cuts.append(_round2(moment))
        return sorted(cuts)

    def _build_intervals(self, *, duration: float, cuts: list[float]) -> list[ShotInterval]:
        boundaries: list[float] = [0.0]
        for cut in cuts:
            if cut > boundaries[-1] + 0.4:
                boundaries.append(cut)
        boundaries.append(_round2(duration))

        if len(boundaries) <= 2:
            shot_count = max(1, int(duration // _LIVE_FALLBACK_SHOT_SEC))
            step = duration / shot_count
            boundaries = [0.0] + [_round2(step * i) for i in range(1, shot_count)] + [_round2(duration)]

        intervals: list[ShotInterval] = []
        for idx in range(1, len(boundaries)):
            start = _round2(boundaries[idx - 1])
            end = _round2(boundaries[idx])
            if end - start <= 0.05:
                continue
            intervals.append(
                ShotInterval(
                    index=len(intervals) + 1,
                    start_sec=start,
                    end_sec=end,
                    duration_sec=_round2(end - start),
                )
            )
        if not intervals:
            intervals.append(
                ShotInterval(
                    index=1,
                    start_sec=0.0,
                    end_sec=_round2(duration),
                    duration_sec=_round2(duration),
                )
            )
        return intervals

    def _sample_frames(self, file_path: Path, duration: float) -> list[bytes]:
        frames: list[bytes] = []
        expected = _SAMPLE_FRAME_SIZE * _SAMPLE_FRAME_SIZE * 3
        for ratio in (0.2, 0.5, 0.8):
            at_sec = max(0.0, min(duration - 0.1, duration * ratio))
            cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{at_sec:.2f}",
                "-i",
                str(file_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale={_SAMPLE_FRAME_SIZE}:{_SAMPLE_FRAME_SIZE}",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "pipe:1",
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
            except Exception:
                continue
            if proc.returncode == 0 and proc.stdout and len(proc.stdout) >= expected:
                frames.append(proc.stdout[:expected])
        return frames

    def _average_rgb(self, frames: list[bytes]) -> tuple[float, float, float]:
        if not frames:
            return (128.0, 128.0, 128.0)
        r_total = 0.0
        g_total = 0.0
        b_total = 0.0
        pixels = 0
        for frame in frames:
            for offset in range(0, len(frame) - 2, 3):
                r_total += frame[offset]
                g_total += frame[offset + 1]
                b_total += frame[offset + 2]
                pixels += 1
        if pixels == 0:
            return (128.0, 128.0, 128.0)
        return (r_total / pixels, g_total / pixels, b_total / pixels)

    def _classify_color_temp(self, avg_rgb: tuple[float, float, float]) -> Literal["warm", "neutral", "cool"]:
        red, _, blue = avg_rgb
        if red > blue + _COLOR_TEMP_DELTA:
            return "warm"
        if blue > red + _COLOR_TEMP_DELTA:
            return "cool"
        return "neutral"

    def _estimate_subtitle_area_ratio(self, frames: list[bytes]) -> float:
        if not frames:
            return 0.0
        frame = frames[len(frames) // 2]
        size = _SAMPLE_FRAME_SIZE
        bottom_start_row = int(size * 0.75)
        bright = 0
        total = 0
        for row in range(bottom_start_row, size):
            row_offset = row * size * 3
            for col in range(size):
                offset = row_offset + col * 3
                r = frame[offset]
                g = frame[offset + 1]
                b = frame[offset + 2]
                luma = 0.299 * r + 0.587 * g + 0.114 * b
                if luma >= _SUBTITLE_LUMA_THRESHOLD:
                    bright += 1
                total += 1
        if total == 0:
            return 0.0
        ratio = bright / total
        normalized = _clamp(ratio / _SUBTITLE_BRIGHT_RATIO_SPAN, 0.0, 1.0)
        return round(normalized, 3)

    def _try_live_transcribe(
        self,
        *,
        file_path: Path,
        duration: float,
        shot_intervals: list[ShotInterval],
    ) -> list[dict[str, object]] | None:
        endpoint = os.environ.get("MEDIAPILOT_ASR_ENDPOINT", "").strip()
        api_key = os.environ.get("MEDIAPILOT_ASR_API_KEY", "").strip()
        if not endpoint or not api_key:
            return None
        try:
            with file_path.open("rb") as handle:
                response = httpx.post(
                    endpoint,
                    headers={"Authorization": f"Bearer {api_key}"},
                    files={"file": (file_path.name, handle, "video/mp4")},
                    timeout=25.0,
                )
            if response.status_code != 200:
                return None
            payload = response.json()
        except Exception:
            return None

        raw_segments = payload.get("segments") if isinstance(payload, dict) else None
        if not isinstance(raw_segments, list) or not raw_segments:
            return None
        segments: list[dict[str, object]] = []
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            try:
                start = float(item.get("start", 0.0))
                end = float(item.get("end", start + 1.0))
            except (TypeError, ValueError):
                continue
            start = _clamp(start, 0.0, max(0.0, duration))
            end = _clamp(end, start + 0.2, max(start + 0.2, duration))
            segments.append(
                {
                    "start_sec": _round2(start),
                    "end_sec": _round2(end),
                    "text": text,
                    "pause_after_sec": 0.4,
                }
            )
        if not segments:
            return None
        return segments

    # ------------------------------------------------------------------
    # Deterministic stub path
    # ------------------------------------------------------------------

    def _compute_digest(self, *, filename: str, pack_id: str, extra: str = "") -> str:
        seed_text = f"{filename}{pack_id}{extra}"
        return hashlib.sha256(seed_text.encode("utf-8")).hexdigest()

    def _file_digest(self, file_path: Path) -> str:
        hasher = hashlib.sha256()
        try:
            with file_path.open("rb") as handle:
                while True:
                    chunk = handle.read(1024 * 256)
                    if not chunk:
                        break
                    hasher.update(chunk)
        except Exception:
            return ""
        return hasher.hexdigest()

    def _recommend_pace(self, avg_shot_sec: float) -> Literal["punchy_1.2x", "standard_1.0x", "fast_1.28x"]:
        if avg_shot_sec <= _PACE_FAST_MAX_AVG_SEC:
            return "fast_1.28x"
        if avg_shot_sec <= _PACE_PUNCHY_MAX_AVG_SEC:
            return "punchy_1.2x"
        return "standard_1.0x"

    def _extract_stub(self, *, filename: str, pack_id: str) -> StyleDnaProfile:
        digest = self._compute_digest(filename=filename, pack_id=pack_id)
        dna_id = f"dna_{digest[:10]}"

        shot_count = 4 + (int(digest[:2], 16) % 3)  # deterministic 4-6 shots
        weights: list[float] = []
        for idx in range(shot_count):
            nibble = int(digest[2 + idx], 16)
            weights.append(1.0 + ((nibble % 5) - 2) * 0.08)
        weight_sum = sum(weights) or 1.0

        boundaries: list[float] = [0.0]
        cursor = 0.0
        for idx in range(shot_count - 1):
            cursor += _STUB_TOTAL_SEC * (weights[idx] / weight_sum)
            boundaries.append(_round2(cursor))
        boundaries.append(_STUB_TOTAL_SEC)

        intervals: list[ShotInterval] = []
        for idx in range(1, len(boundaries)):
            start = _round2(boundaries[idx - 1])
            end = _round2(boundaries[idx])
            intervals.append(
                ShotInterval(
                    index=idx,
                    start_sec=start,
                    end_sec=end,
                    duration_sec=_round2(end - start),
                )
            )

        segments = self._stub_transcript_segments(intervals, seed_text=digest)
        full_transcript = self._join_transcript(segments)
        avg_shot = _round2(_STUB_TOTAL_SEC / shot_count)
        return StyleDnaProfile(
            dna_id=dna_id,
            source_filename=filename,
            duration_sec=_STUB_TOTAL_SEC,
            shot_count=shot_count,
            avg_shot_sec=avg_shot,
            shot_intervals=intervals,
            dominant_color_temp=_STUB_COLOR_TEMP,
            subtitle_area_ratio=_STUB_SUBTITLE_AREA_RATIO,
            recommended_theme=_THEME_BY_COLOR_TEMP[_STUB_COLOR_TEMP],
            recommended_pace=self._recommend_pace(avg_shot),
            transcript_segments=segments,
            full_transcript=full_transcript,
            dna_doc_id="",
            script_doc_id="",
            extraction_mode="deterministic_stub",
        )

    def _stub_transcript_segments(
        self,
        intervals: list[ShotInterval],
        *,
        seed_text: str,
    ) -> list[dict[str, object]]:
        seed_int = int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:4], 16)
        segments: list[dict[str, object]] = []
        for idx, interval in enumerate(intervals):
            line = _STUB_TRANSCRIPT_LINES[(seed_int + idx) % len(_STUB_TRANSCRIPT_LINES)]
            pause = 0.9 if idx == len(intervals) - 1 else (0.4 if idx % 2 == 0 else 0.3)
            segments.append(
                {
                    "start_sec": interval.start_sec,
                    "end_sec": interval.end_sec,
                    "text": line,
                    "pause_after_sec": pause,
                }
            )
        return segments

    def _join_transcript(self, segments: list[dict[str, object]]) -> str:
        lines: list[str] = []
        for seg in segments:
            start = float(seg.get("start_sec", 0.0) or 0.0)
            end = float(seg.get("end_sec", 0.0) or 0.0)
            text = str(seg.get("text", "")).strip()
            if not text:
                continue
            lines.append(f"[{start:05.2f}s - {end:05.2f}s] {text}")
        return "\n".join(lines) if lines else "参考片逐字稿为空"

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _build_dna_document_text(self, profile: StyleDnaProfile) -> str:
        color_label = _COLOR_TEMP_LABELS_ZH.get(profile.dominant_color_temp, profile.dominant_color_temp)
        shot_lines = [
            f"- 镜 {interval.index}：{interval.start_sec:.2f}s - {interval.end_sec:.2f}s（{interval.duration_sec:.2f}s）"
            for interval in profile.shot_intervals
        ]
        return "\n".join(
            [
                f"参考片风格配方 {profile.dna_id}",
                f"源文件：{profile.source_filename}",
                f"提取模式：{profile.extraction_mode}",
                f"总时长：{profile.duration_sec:.2f} 秒 / 镜数：{profile.shot_count} / 均镜时长：{profile.avg_shot_sec:.2f} 秒",
                f"色温倾向：{color_label}（{profile.dominant_color_temp}） / 字幕区高亮占比：{profile.subtitle_area_ratio:.3f}",
                f"推荐主题：{profile.recommended_theme} / 推荐语速：{profile.recommended_pace}",
                "镜头切分：",
                *shot_lines,
                "使用约束：仅迁移镜头长度与节奏骨架，新选题逐字稿必须 100% 使用当前弹药包业务事实重写。",
            ]
        )

    def _persist_knowledge(self, profile: StyleDnaProfile, *, pack_id: str) -> tuple[str, str]:
        dna_text = self._build_dna_document_text(profile)
        dna_doc, _ = self.parent_store.put_document(
            ParentIngestRequest(
                pack_id=pack_id,
                category="visual_rhythm_dna",
                doc_id=profile.dna_id,
                title=f"参考片节奏配方 · {profile.source_filename}"[:120],
                full_text=dna_text,
                tags=["style_dna", "visual_rhythm_dna", profile.dominant_color_temp],
                metrics={
                    "shot_count": profile.shot_count,
                    "duration_sec": profile.duration_sec,
                    "avg_shot_sec": profile.avg_shot_sec,
                    "subtitle_area_ratio": profile.subtitle_area_ratio,
                },
                structured_meta={
                    "dna_id": profile.dna_id,
                    "source_filename": profile.source_filename,
                    "shot_count": profile.shot_count,
                    "avg_shot_sec": profile.avg_shot_sec,
                    "dominant_color_temp": profile.dominant_color_temp,
                    "subtitle_area_ratio": profile.subtitle_area_ratio,
                    "recommended_theme": profile.recommended_theme,
                    "recommended_pace": profile.recommended_pace,
                    "shot_intervals": [i.model_dump(mode="json") for i in profile.shot_intervals],
                    "extraction_mode": profile.extraction_mode,
                },
            )
        )

        script_doc_id = f"script_{profile.dna_id}"
        try:
            script_doc, _ = self.parent_store.put_document(
                ParentIngestRequest(
                    pack_id=pack_id,
                    category="viral_scripts",
                    doc_id=script_doc_id,
                    title=f"参考片逐字稿 · {profile.source_filename}"[:120],
                    full_text=profile.full_transcript,
                    tags=["style_dna", "reference_transcript", profile.extraction_mode],
                    metrics={"segment_count": len(profile.transcript_segments)},
                    structured_meta={
                        "dna_id": profile.dna_id,
                        "source_filename": profile.source_filename,
                        "extraction_mode": profile.extraction_mode,
                        "segment_count": len(profile.transcript_segments),
                        "reference_only": True,
                    },
                )
            )
        except ValueError:
            # Transcript could theoretically be empty/whitespace; fall back to the DNA summary text.
            script_doc, _ = self.parent_store.put_document(
                ParentIngestRequest(
                    pack_id=pack_id,
                    category="viral_scripts",
                    doc_id=script_doc_id,
                    title=f"参考片逐字稿 · {profile.source_filename}"[:120],
                    full_text=dna_text,
                    tags=["style_dna", "reference_transcript"],
                    structured_meta={
                        "dna_id": profile.dna_id,
                        "source_filename": profile.source_filename,
                        "extraction_mode": profile.extraction_mode,
                    },
                )
            )
        return dna_doc.doc_id, script_doc.doc_id

    def _persist_profile_file(self, profile: StyleDnaProfile) -> None:
        target_dir = self.style_dna_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{profile.dna_id}.json"
        target.write_text(
            json.dumps(profile.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ------------------------------------------------------------------
    # Style-clone beat construction
    # ------------------------------------------------------------------

    def _collect_pack_facts(self, pack_id: str) -> dict[str, str]:
        ledgers = self.parent_store.list_documents(pack_id, category="delivery_ledger")
        quotes = self.parent_store.list_documents(pack_id, category="boss_quotes")

        ledger_label = "交付账本"
        if ledgers:
            meta_sku = ledgers[0].structured_meta.get("sku_name")
            ledger_label = str(meta_sku or ledgers[0].title.split("：")[-1])

        quote_excerpt = "所有异常项都要交人工主管核实签字"
        if quotes:
            raw_quote = quotes[0].full_text.replace("\n", " ").strip()
            quote_excerpt = raw_quote[:26].rstrip("，。；、 ") or quote_excerpt

        return {
            "ledger_label": ledger_label,
            "quote_excerpt": quote_excerpt,
            "pack_id": pack_id,
        }

    def _compose_spoken_lines(
        self,
        *,
        topic_title: str,
        pack_id: str,
        facts: dict[str, str],
        count: int,
    ) -> list[str]:
        ledger_label = facts["ledger_label"]
        quote_excerpt = facts["quote_excerpt"]
        base_lines = [
            f"{topic_title}：先把单据里最容易漏算的那笔差额摊开算清楚。",
            f"对照{ledger_label}，把错报数量与漏记金额逐行摆到台面上。",
            f"一线现场原话是「{quote_excerpt}」，这类错漏在月底核表时最容易被放大。",
            "按交付能力边界，异常项当场标红，再由人工主管复核签字。",
            f"把{topic_title}这笔账算明白，省下来的每一分才是真利润。",
        ]
        lines: list[str] = []
        for idx in range(count):
            if idx < len(base_lines):
                raw = base_lines[idx]
            else:
                raw = f"回到单据本身，把{topic_title}的每一笔差额核对到原始凭证。"
            cleaned, _ = sanitize_editorial_copy(raw, parent_store=self.parent_store, pack_id=pack_id)
            lines.append(cleaned or raw)
        return lines

    def _build_style_beats(
        self,
        *,
        profile: StyleDnaProfile,
        topic_title: str,
        pack_id: str,
        facts: dict[str, str],
    ) -> list[Beat]:
        intervals = profile.shot_intervals or [
            ShotInterval(index=1, start_sec=0.0, end_sec=6.0, duration_sec=6.0)
        ]
        lines = self._compose_spoken_lines(
            topic_title=topic_title,
            pack_id=pack_id,
            facts=facts,
            count=len(intervals),
        )

        segment_pauses: list[float] = []
        for seg in profile.transcript_segments:
            raw_pause = seg.get("pause_after_sec", 0.4)
            try:
                segment_pauses.append(_clamp(float(raw_pause), 0.15, 1.5))
            except (TypeError, ValueError):
                segment_pauses.append(0.4)

        framing_labels = (
            "开场钩子 · 差额亮账",
            "单据对照 · 错漏特写",
            "现场复盘 · 责任归属",
            "标红复核 · 人工终签",
            "收口定格 · 利润落袋",
        )
        voice_moods = ("平实算账", "略带无奈", "冷静复盘", "干脆收尾", "低声收口")

        beats: list[Beat] = []
        cursor = 0.0
        for idx, interval in enumerate(intervals, start=1):
            shot_dur = _clamp(interval.duration_sec, 1.5, 18.0)
            whole = int(cursor)
            timecode = f"{whole // 60:02d}:{whole % 60:02d}:{int(round((cursor - whole) * 30)) % 30:02d}"
            cursor += shot_dur

            pause_seconds = segment_pauses[(idx - 1) % len(segment_pauses)] if segment_pauses else 0.4
            pause_kind: Literal["PAUSE", "SILENCE"] = "SILENCE" if pause_seconds >= 0.8 else "PAUSE"
            spoken = lines[(idx - 1) % len(lines)]
            framing = framing_labels[(idx - 1) % len(framing_labels)]
            motif = _VISUAL_MOTIFS[(idx - 1) % len(_VISUAL_MOTIFS)]
            beat_id = f"beat-{idx:02d}"
            variant_id = f"var-{beat_id}-a"
            source_evidence = (
                f"交付账本 {facts['ledger_label']} + 参考片节奏配方 {profile.dna_id}（仅借镜长，不抄原词）"
            )

            beats.append(
                Beat(
                    beat_id=beat_id,
                    scene_index=idx,
                    timecode=timecode,
                    duration_sec=_round2(shot_dur),
                    spoken_text=spoken,
                    pause_cues=[
                        PauseCue(
                            kind=pause_kind,
                            seconds=_round2(pause_seconds),
                            position="after",
                        )
                    ],
                    visual_directive=f"暖黑画布呈现 {framing}，按参考片 {shot_dur:.1f}s 镜长节奏克制推进。",
                    framing_label=framing,
                    lufs_target=-14.0,
                    active_variant_id=variant_id,
                    source_kind="hyperframes_motion",
                    voice_mood=voice_moods[(idx - 1) % len(voice_moods)],
                    visual_theme=profile.recommended_theme,
                    pace_preset=profile.recommended_pace,
                    variants=[
                        BeatVariant(
                            variant_id=variant_id,
                            label=f"方案 A · {framing}",
                            composition="暖黑 #0A0A09 底色 + 象牙白主标题 + 单点朱砂红标记",
                            camera_note="定焦 50mm · 按参考片镜长切分",
                            headline_overlay=spoken[:12].rstrip("，。！？"),
                            sub_caption=facts["ledger_label"][:28],
                            visual_motif=motif,  # type: ignore[arg-type]
                        )
                    ],
                    source_evidence=source_evidence,
                )
            )
        return beats

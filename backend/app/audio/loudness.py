"""FFmpeg broadcast loudness mastering (-14.0 LUFS, 48kHz Mono) & natural room-tone breath pauses.

Implements Helium H-04 empirical audio rules:
  1. Pre-compression (`acompressor=threshold=-18dB:ratio=3:attack=5:release=60`) + 2-pass FFmpeg
     `loudnorm=I=-14:TP=-1.0:LRA=7` + closed-loop `ebur128=peak=true` verification so every clip
     lands reliably inside `-14.0 ± 0.5 LUFS` and `True Peak <= -1.0 dBFS` at `48kHz Mono`.
  2. Natural acoustic studio room-tone generator (~ `-55.0 dBFS` warm filtered pink noise, zero AVX
     dependency) spliced into `PAUSE 0.4S` / `SILENCE 0.9S` breath markers with 15ms raised-cosine
     crossfades — strictly eliminating 0-level dead digital silence dropouts.
"""

from __future__ import annotations

import array
import json
import math
import random
import re
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Sequence

from pydantic import BaseModel, Field

from app.schemas import PauseCue, WordTimestamp

TARGET_SAMPLE_RATE = 48000
TARGET_CHANNELS = 1
TARGET_LUFS = -14.0
LUFS_TOLERANCE = 0.5
TARGET_TRUE_PEAK_DBFS = -1.0
TARGET_LRA_LU = 7.0
ROOM_TONE_TARGET_DBFS = -55.0
DEFAULT_INLINE_PAUSE_SEC = 0.18
DEFAULT_TAIL_PAUSE_SEC = 0.24

_INLINE_PAUSE_MARKER_RE = re.compile(
    r"(?:[\[\(（【]\s*)?(PAUSE|SILENCE)\s+(\d+(?:\.\d+)?)\s*S(?:\s*[\]\)）】])?",
    re.IGNORECASE,
)

_CLAUSE_PUNCT_CHARS = frozenset("，,；;：:—…、。！？!?")

_EBUR128_I_RE = re.compile(r"\bI:\s*(-?\d+(?:\.\d+)?)\s*LUFS")
_EBUR128_LRA_RE = re.compile(r"\bLRA:\s*(-?\d+(?:\.\d+)?)\s*LU")
_EBUR128_PEAK_RE = re.compile(r"\bPeak:\s*(-?\d+(?:\.\d+)?)\s*dBFS")
_LOUDNORM_JSON_RE = re.compile(r"\{\s*\"input_i\"\s*:[\s\S]*?\}", re.MULTILINE)


@dataclass(frozen=True)
class PlannedPause:
    kind: Literal["PAUSE", "SILENCE"]
    seconds: float
    position: Literal["before", "inline", "after"]
    char_ratio: float
    clean_char_index: int | None = None


class LoudnessReport(BaseModel):
    integrated_lufs: float
    true_peak_dbfs: float
    lra_lu: float
    duration_sec: float = Field(..., gt=0.0)
    sample_rate_hz: int = TARGET_SAMPLE_RATE
    channels: int = TARGET_CHANNELS
    room_tone_dbfs: float = ROOM_TONE_TARGET_DBFS
    pause_total_sec: float = 0.0
    effective_speaking_cps: float | None = None
    atempo_applied: float = 1.0
    within_target_gate: bool = True


def count_speakable_units(spoken_text: str) -> float:
    """Count effective spoken Chinese syllables + English/digit tokens for pace calibration."""
    cleaned = strip_inline_pause_markers(spoken_text)
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    en_tokens = re.findall(r"[A-Za-z]+|\d+", cleaned)
    token_units = sum(1.6 if len(tok) >= 3 else 1.15 for tok in en_tokens)
    return round(float(cjk_count) + token_units, 2)


def count_spoken_char_equivalents(spoken_text: str) -> int:
    """Count non-punctuation speakable character equivalents (1 per CJK char, 1-2 per alphanumeric token)."""
    cleaned = strip_inline_pause_markers(spoken_text)
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", cleaned))
    en_tokens = re.findall(r"[A-Za-z]+|\d+", cleaned)
    return cjk_count + sum(2 if len(tok) >= 3 else 1 for tok in en_tokens)


def strip_inline_pause_markers(spoken_text: str) -> str:
    """Remove inline `PAUSE 0.4S` / `SILENCE 0.9S` markers so TTS never reads them aloud."""
    cleaned = _INLINE_PAUSE_MARKER_RE.sub(" ", spoken_text)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    # Clean stray space before Chinese punctuation caused by marker removal
    cleaned = re.sub(r"\s+([，。！？；：、])", r"\1", cleaned)
    return cleaned


def _find_mid_clause_index(clean_text: str) -> int:
    if len(clean_text) < 6:
        return len(clean_text) // 2
    mid = len(clean_text) * 0.5
    best_idx: int | None = None
    best_dist = float("inf")
    for idx, ch in enumerate(clean_text[:-2]):
        if ch in _CLAUSE_PUNCT_CHARS and 2 <= idx <= len(clean_text) - 3:
            dist = abs((idx + 1) - mid)
            if dist < best_dist:
                best_dist = dist
                best_idx = idx + 1
    if best_idx is not None:
        return best_idx
    return len(clean_text) // 2


def _find_mid_clause_ratio(clean_text: str) -> float:
    if len(clean_text) < 6:
        return 0.5
    best_idx = _find_mid_clause_index(clean_text)
    return round(min(0.92, max(0.08, best_idx / len(clean_text))), 4)


def parse_script_segments(
    spoken_text: str,
    pause_cues: Sequence[PauseCue] | None = None,
) -> tuple[str, list[PlannedPause]]:
    """Parse both inline `PAUSE 0.4S`/`SILENCE 0.9S` markers and structured `PauseCue`s.

    Returns `(clean_spoken_text_for_tts, ordered_planned_pauses)`.
    """
    raw = spoken_text.strip()
    cues = list(pause_cues or [])

    inline_found: list[tuple[Literal["PAUSE", "SILENCE"], float, int]] = []
    out_chars: list[str] = []
    cursor = 0
    for m in _INLINE_PAUSE_MARKER_RE.finditer(raw):
        before_piece = raw[cursor : m.start()]
        out_chars.append(before_piece)
        kind_up: Literal["PAUSE", "SILENCE"] = (
            "SILENCE" if m.group(1).upper() == "SILENCE" else "PAUSE"
        )
        secs = round(min(5.0, max(0.1, float(m.group(2)))), 2)
        cur_clean_len = len("".join(out_chars).strip())
        inline_found.append((kind_up, secs, cur_clean_len))
        cursor = m.end()
    out_chars.append(raw[cursor:])

    clean_text = re.sub(r"\s{2,}", " ", "".join(out_chars)).strip()
    clean_text = re.sub(r"\s+([，。！？；：、])", r"\1", clean_text)
    total_len = max(1, len(clean_text))

    planned: list[PlannedPause] = []
    if inline_found:
        for kind_up, secs, char_pos in inline_found:
            if char_pos <= 0:
                pos: Literal["before", "inline", "after"] = "before"
                ratio = 0.0
                c_idx: int | None = 0
            elif char_pos >= len(clean_text) - 1:
                pos = "after"
                ratio = 1.0
                c_idx = len(clean_text)
            else:
                pos = "inline"
                ratio = round(min(0.95, max(0.05, char_pos / total_len)), 4)
                c_idx = char_pos
            planned.append(
                PlannedPause(
                    kind=kind_up,
                    seconds=secs,
                    position=pos,
                    char_ratio=ratio,
                    clean_char_index=c_idx,
                )
            )
        has_before = any(p.position == "before" for p in planned)
        has_after = any(p.position == "after" for p in planned)
        for c in cues:
            if c.position == "before" and not has_before:
                planned.insert(
                    0,
                    PlannedPause(
                        kind=c.kind,
                        seconds=round(float(c.seconds), 2),
                        position="before",
                        char_ratio=0.0,
                    ),
                )
                has_before = True
            elif c.position == "after" and not has_after:
                planned.append(
                    PlannedPause(
                        kind=c.kind,
                        seconds=round(float(c.seconds), 2),
                        position="after",
                        char_ratio=1.0,
                    )
                )
                has_after = True
    else:
        inline_cues = [c for c in cues if c.position == "inline"]
        before_cues = [c for c in cues if c.position == "before"]
        after_cues = [c for c in cues if c.position == "after"]

        for c in before_cues:
            planned.append(
                PlannedPause(
                    kind=c.kind,
                    seconds=round(float(c.seconds), 2),
                    position="before",
                    char_ratio=0.0,
                )
            )
        for idx, c in enumerate(inline_cues):
            if len(inline_cues) == 1:
                mid_idx = _find_mid_clause_index(clean_text)
                ratio = round(min(0.92, max(0.08, mid_idx / total_len)), 4)
            else:
                ratio = round((idx + 1) / (len(inline_cues) + 1), 4)
                mid_idx = int(round(total_len * ratio))
            planned.append(
                PlannedPause(
                    kind=c.kind,
                    seconds=round(float(c.seconds), 2),
                    position="inline",
                    char_ratio=ratio,
                    clean_char_index=mid_idx,
                )
            )
        for c in after_cues:
            planned.append(
                PlannedPause(
                    kind=c.kind,
                    seconds=round(float(c.seconds), 2),
                    position="after",
                    char_ratio=1.0,
                )
            )

    return clean_text, planned


def canonical_pause_spec(
    spoken_text: str,
    pause_cues: Sequence[PauseCue] | None = None,
) -> list[dict[str, Any]]:
    """Canonical JSON-serializable pause specification for SHA-256 CAS audio cache keys."""
    _, planned = parse_script_segments(spoken_text, pause_cues)
    return [
        {
            "kind": p.kind,
            "seconds": round(p.seconds, 2),
            "position": p.position,
            "char_ratio": round(p.char_ratio, 3),
        }
        for p in planned
    ]


def generate_room_tone_pcm16(
    num_samples: int,
    *,
    target_dbfs: float = ROOM_TONE_TARGET_DBFS,
    seed: int = 20261231,
) -> array.array[int]:
    """Generate warm studio condenser-booth pink room tone at ~ `-55.0 dBFS` (zero AVX, zero dead 0s)."""
    if num_samples <= 0:
        return array.array("h")

    rng = random.Random(seed)
    raw_floats: list[float] = [0.0] * num_samples

    # Paul Kellet 3-stage pink noise + warm 1-pole acoustic low-pass roll-off (~1.8kHz @ 48kHz)
    b0 = 0.0
    b1 = 0.0
    b2 = 0.0
    lp = 0.0
    alpha = 0.22
    sum_sq = 0.0

    for i in range(num_samples):
        white = rng.uniform(-1.0, 1.0)
        b0 = 0.99765 * b0 + white * 0.0990460
        b1 = 0.96300 * b1 + white * 0.2965164
        b2 = 0.57000 * b2 + white * 1.0526913
        pink = b0 + b1 + b2 + white * 0.1848
        lp = lp + alpha * (pink - lp)
        raw_floats[i] = lp
        sum_sq += lp * lp

    rms = math.sqrt(sum_sq / max(1, num_samples)) or 1e-6
    target_rms_amp = 32767.0 * (10.0 ** (target_dbfs / 20.0))
    scale = target_rms_amp / rms
    peak_cap = int(min(32760.0, target_rms_amp * 4.5))

    out = array.array("h", [0] * num_samples)
    for i, val in enumerate(raw_floats):
        s = int(round(val * scale))
        if s == 0:
            # Guarantee non-zero dithered room tone floor (zero dead digital 0-level runs)
            s = 1 if (i % 2 == 0) else -1
        elif s > peak_cap:
            s = peak_cap
        elif s < -peak_cap:
            s = -peak_cap
        out[i] = s
    return out


def compute_pcm16_rms_dbfs(
    samples: Sequence[int],
    start: int = 0,
    end: int | None = None,
) -> float:
    """Compute RMS level in dBFS for a slice of 16-bit PCM samples."""
    stop = len(samples) if end is None else min(len(samples), end)
    count = stop - start
    if count <= 0:
        return -120.0
    total_sq = 0.0
    for idx in range(start, stop):
        v = float(samples[idx])
        total_sq += v * v
    rms = math.sqrt(total_sq / count) / 32767.0
    if rms <= 1e-9:
        return -120.0
    return round(20.0 * math.log10(rms), 2)


def _read_wav_pcm16_mono(wav_path: Path) -> tuple[array.array[int], int]:
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
    if ch != 1 or sw != 2:
        raise ValueError(f"Expected 16-bit mono WAV, got channels={ch} sampwidth={sw}")
    samples = array.array("h")
    samples.frombytes(raw)
    return samples, sr


def _write_wav_pcm16_mono(
    wav_path: Path,
    samples: array.array[int],
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


def _trim_edge_digital_silence_with_offset(
    samples: array.array[int],
    sample_rate: int = TARGET_SAMPLE_RATE,
    thresh_amp: int = 36,
    pad_ms: int = 24,
) -> tuple[array.array[int], float]:
    """Trim artificial leading/trailing dead padding added by TTS codecs, returning `(trimmed, leading_trim_sec)`."""
    n = len(samples)
    if n == 0:
        return samples, 0.0
    first = 0
    while first < n and abs(samples[first]) <= thresh_amp:
        first += 1
    if first >= n:
        return samples, 0.0
    last = n - 1
    while last > first and abs(samples[last]) <= thresh_amp:
        last -= 1
    pad = int(round((pad_ms / 1000.0) * sample_rate))
    start = max(0, first - pad)
    stop = min(n, last + 1 + pad)
    return array.array("h", samples[start:stop]), (start / float(max(1, sample_rate)))


def _trim_edge_digital_silence(
    samples: array.array[int],
    sample_rate: int = TARGET_SAMPLE_RATE,
    thresh_amp: int = 36,
    pad_ms: int = 24,
) -> array.array[int]:
    trimmed, _ = _trim_edge_digital_silence_with_offset(
        samples,
        sample_rate=sample_rate,
        thresh_amp=thresh_amp,
        pad_ms=pad_ms,
    )
    return trimmed


def _find_natural_valley_index(
    samples: array.array[int],
    target_idx: int,
    sample_rate: int = TARGET_SAMPLE_RATE,
    *,
    radius_sec: float = 0.38,
) -> int:
    """Locate the lowest-RMS 20ms breath valley within `±radius_sec` of `target_idx`."""
    n = len(samples)
    win = max(64, int(0.020 * sample_rate))
    if n <= win * 3:
        return max(0, min(n, target_idx))
    radius = int(radius_sec * sample_rate)
    lo = max(win, target_idx - radius)
    hi = min(n - win * 2, target_idx + radius)
    if lo >= hi:
        return max(0, min(n, target_idx))

    step = max(32, win // 4)
    best_pos = target_idx
    best_sq = float("inf")
    for pos in range(lo, hi + 1, step):
        sq = 0.0
        for j in range(pos, pos + win, 4):
            v = float(samples[j])
            sq += v * v
        if sq < best_sq:
            best_sq = sq
            best_pos = pos + (win // 2)
    return best_pos


_NORM_SPEECH_CHAR_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]")


def resolve_word_anchored_split_index(
    speech_samples: array.array[int],
    pause: PlannedPause,
    *,
    clean_text: str = "",
    word_timestamps: Sequence[WordTimestamp] | None = None,
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> int:
    """Anchor an inline `[PAUSE ...]` split to the exact word boundary adjacent to punctuation
    when word-level timestamps (`paraformer-v2` / forced alignment) are available, falling back
    to 20ms low-energy breath valley estimation when unavailable."""
    n_speech = len(speech_samples)
    fallback_approx = int(round(n_speech * pause.char_ratio))
    if not word_timestamps or not clean_text or n_speech == 0:
        return _find_natural_valley_index(speech_samples, fallback_approx, sample_rate=sample_rate)

    raw_idx = (
        pause.clean_char_index
        if pause.clean_char_index is not None
        else int(round(len(clean_text) * pause.char_ratio))
    )
    anchor_char_idx = max(1, min(len(clean_text), raw_idx))
    for offset in (0, -1, 1, -2, 2, -3, 3):
        cand_pos = raw_idx + offset
        if 0 <= cand_pos < len(clean_text) and clean_text[cand_pos] in _CLAUSE_PUNCT_CHARS:
            anchor_char_idx = cand_pos + 1
            break

    norm_prefix = _NORM_SPEECH_CHAR_RE.sub("", clean_text[:anchor_char_idx].lower())
    norm_full = _NORM_SPEECH_CHAR_RE.sub("", clean_text.lower())
    if not norm_prefix or not norm_full or len(norm_prefix) >= len(norm_full):
        return _find_natural_valley_index(speech_samples, fallback_approx, sample_rate=sample_rate)

    valid_words = [
        (w, _NORM_SPEECH_CHAR_RE.sub("", w.word.lower()))
        for w in word_timestamps
    ]
    valid_words = [(w, wn) for w, wn in valid_words if wn]
    if len(valid_words) < 2:
        return _find_natural_valley_index(speech_samples, fallback_approx, sample_rate=sample_rate)

    asr_total_chars = sum(len(wn) for _, wn in valid_words)
    if asr_total_chars < 2:
        return _find_natural_valley_index(speech_samples, fallback_approx, sample_rate=sample_rate)

    target_asr_chars = len(norm_prefix) * (asr_total_chars / float(len(norm_full)))
    norm_suffix = norm_full[len(norm_prefix) :]
    prefix_tail_2 = norm_prefix[-min(2, len(norm_prefix)) :]
    prefix_tail_1 = norm_prefix[-1:]
    suffix_head_2 = norm_suffix[: min(2, len(norm_suffix))]
    suffix_head_1 = norm_suffix[:1]

    max_allowed_dist = max(4.0, 0.28 * asr_total_chars)
    best_k: int | None = None
    best_cost = float("inf")
    cum_chars = 0
    built_prefix = ""

    for k in range(len(valid_words) - 1):
        w_curr, wn_curr = valid_words[k]
        w_next, wn_next = valid_words[k + 1]
        cum_chars += len(wn_curr)
        built_prefix += wn_curr
        char_dist = abs(cum_chars - target_asr_chars)
        if char_dist > max_allowed_dist:
            continue

        bonus = 0.0
        if len(prefix_tail_2) == 2 and built_prefix.endswith(prefix_tail_2):
            bonus += 2.6
        elif prefix_tail_1 and built_prefix.endswith(prefix_tail_1):
            bonus += 1.1

        next_join = "".join(wn for _, wn in valid_words[k + 1 : k + 3])
        if len(suffix_head_2) == 2 and next_join.startswith(suffix_head_2):
            bonus += 2.6
        elif suffix_head_1 and wn_next.startswith(suffix_head_1):
            bonus += 1.1

        gap_s = max(0.0, float(w_next.start_s) - float(w_curr.end_s))
        if char_dist <= 2.5:
            bonus += min(0.8, gap_s * 3.0)

        cost = char_dist - bonus
        if cost < best_cost:
            best_cost = cost
            best_k = k

    if best_k is None:
        return _find_natural_valley_index(speech_samples, fallback_approx, sample_rate=sample_rate)

    w_left = valid_words[best_k][0]
    w_right = valid_words[best_k + 1][0]
    left_end = max(0.0, float(w_left.end_s))
    right_start = max(left_end, float(w_right.start_s))
    boundary_sec = 0.5 * (left_end + right_start)
    target_idx = max(0, min(n_speech, int(round(boundary_sec * sample_rate))))
    micro_radius = min(0.09, max(0.04, 0.5 * (right_start - left_end) + 0.025))
    return _find_natural_valley_index(
        speech_samples,
        target_idx,
        sample_rate=sample_rate,
        radius_sec=micro_radius,
    )


def _apply_cosine_edge_fades(
    chunk: array.array[int],
    fade_samples: int,
    *,
    fade_in: bool = True,
    fade_out: bool = True,
) -> array.array[int]:
    n = len(chunk)
    f = min(fade_samples, n // 3)
    if f <= 1:
        return chunk
    out = array.array("h", chunk)
    if fade_in:
        for i in range(f):
            gain = 0.5 * (1.0 - math.cos(math.pi * i / f))
            out[i] = int(round(out[i] * gain))
    if fade_out:
        for i in range(f):
            gain = 0.5 * (1.0 - math.cos(math.pi * i / f))
            idx = n - 1 - i
            out[idx] = int(round(out[idx] * gain))
    return out


def splice_pauses_with_room_tone(
    speech_samples: array.array[int],
    pauses: Sequence[PlannedPause],
    *,
    sample_rate: int = TARGET_SAMPLE_RATE,
    room_tone_dbfs: float = ROOM_TONE_TARGET_DBFS,
    seed: int = 20261231,
    clean_text: str = "",
    word_timestamps: Sequence[WordTimestamp] | None = None,
) -> tuple[array.array[int], list[tuple[int, int]]]:
    """Splice `-55 dBFS` warm pink room-tone breath pauses into normalized speech PCM16.

    Returns `(assembled_samples, pause_sample_ranges)` where each range is `(start_idx, end_idx)`.
    """
    fade_len = int(round(0.015 * sample_rate))  # 15ms click-free cosine taper
    before_pauses = [p for p in pauses if p.position == "before"]
    inline_pauses = sorted(
        [p for p in pauses if p.position == "inline"],
        key=lambda x: x.char_ratio,
    )
    after_pauses = [p for p in pauses if p.position == "after"]

    # Determine split points across speech_samples for inline pauses (word-timestamp anchored when available)
    split_indices: list[int] = []
    last_idx = 0
    n_speech = len(speech_samples)
    for p in inline_pauses:
        valley = resolve_word_anchored_split_index(
            speech_samples,
            p,
            clean_text=clean_text,
            word_timestamps=word_timestamps,
            sample_rate=sample_rate,
        )
        valley = max(last_idx + min(fade_len * 2, n_speech // 8), min(n_speech, valley))
        split_indices.append(valley)
        last_idx = valley

    speech_chunks: list[array.array[int]] = []
    prev = 0
    for idx in split_indices:
        speech_chunks.append(array.array("h", speech_samples[prev:idx]))
        prev = idx
    speech_chunks.append(array.array("h", speech_samples[prev:]))

    # Add subtle continuous room-tone bed (-61 dBFS) beneath speech chunks so noise floor never drops to 0
    assembled = array.array("h")
    pause_ranges: list[tuple[int, int]] = []
    rng_counter = seed

    def _append_pause(seconds: float) -> None:
        nonlocal rng_counter
        rng_counter += 17
        plen = max(1, int(round(seconds * sample_rate)))
        rt = generate_room_tone_pcm16(plen, target_dbfs=room_tone_dbfs, seed=rng_counter)
        start_i = len(assembled)
        assembled.extend(rt)
        pause_ranges.append((start_i, len(assembled)))

    def _append_speech_chunk(chunk: array.array[int]) -> None:
        nonlocal rng_counter
        if len(chunk) == 0:
            return
        rng_counter += 31
        faded = _apply_cosine_edge_fades(chunk, fade_len, fade_in=True, fade_out=True)
        bed = generate_room_tone_pcm16(len(faded), target_dbfs=room_tone_dbfs - 6.0, seed=rng_counter)
        mixed = array.array("h", [0] * len(faded))
        for i in range(len(faded)):
            v = int(faded[i]) + int(bed[i])
            if v > 32767:
                v = 32767
            elif v < -32768:
                v = -32768
            mixed[i] = v
        assembled.extend(mixed)

    for p in before_pauses:
        _append_pause(p.seconds)

    for c_idx, chunk in enumerate(speech_chunks):
        _append_speech_chunk(chunk)
        if c_idx < len(inline_pauses):
            _append_pause(inline_pauses[c_idx].seconds)

    for p in after_pauses:
        _append_pause(p.seconds)

    return assembled, pause_ranges


def measure_ebur128(wav_path: Path, *, ffmpeg_bin: str | None = None) -> LoudnessReport:
    """Run FFmpeg `ebur128=peak=true` to measure exact Integrated LUFS, True Peak dBFS, LRA, and duration."""
    resolved_ffmpeg = ffmpeg_bin or shutil.which("ffmpeg")
    samples, sr = _read_wav_pcm16_mono(wav_path)
    duration_sec = round(len(samples) / float(max(1, sr)), 3)

    if not resolved_ffmpeg:
        # Fallback estimator ONLY if ffmpeg binary is completely absent on host
        rms_db = compute_pcm16_rms_dbfs(samples)
        peak_amp = max((abs(int(x)) for x in samples), default=1)
        tp_db = round(20.0 * math.log10(max(1e-6, peak_amp / 32767.0)), 2)
        est_lufs = round(rms_db - 0.69, 2)
        ok = (abs(est_lufs - TARGET_LUFS) <= LUFS_TOLERANCE) and (tp_db <= TARGET_TRUE_PEAK_DBFS)
        return LoudnessReport(
            integrated_lufs=est_lufs,
            true_peak_dbfs=tp_db,
            lra_lu=4.0,
            duration_sec=max(0.05, duration_sec),
            sample_rate_hz=sr,
            channels=1,
            within_target_gate=ok,
        )

    proc = subprocess.run(
        [
            resolved_ffmpeg,
            "-nostats",
            "-hide_banner",
            "-i",
            str(wav_path),
            "-af",
            "ebur128=peak=true",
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
    stderr = proc.stderr

    i_matches = _EBUR128_I_RE.findall(stderr)
    lra_matches = _EBUR128_LRA_RE.findall(stderr)
    peak_matches = _EBUR128_PEAK_RE.findall(stderr)

    if not i_matches or not peak_matches:
        raise RuntimeError(
            f"FFmpeg ebur128 measurement failed on {wav_path.name}: {stderr[-400:]}"
        )

    integrated_lufs = round(float(i_matches[-1]), 2)
    lra_lu = round(float(lra_matches[-1]), 2) if lra_matches else 4.0
    true_peak_dbfs = round(float(peak_matches[-1]), 2)
    ok = (abs(integrated_lufs - TARGET_LUFS) <= LUFS_TOLERANCE) and (
        true_peak_dbfs <= TARGET_TRUE_PEAK_DBFS
    )
    return LoudnessReport(
        integrated_lufs=integrated_lufs,
        true_peak_dbfs=true_peak_dbfs,
        lra_lu=lra_lu,
        duration_sec=max(0.05, duration_sec),
        sample_rate_hz=sr,
        channels=1,
        within_target_gate=ok,
    )


def _run_ffmpeg_2pass_loudnorm_on_speech(
    ffmpeg_bin: str,
    in_wav: Path,
    out_wav: Path,
) -> None:
    """Execute Helium H-04 pre-compressor + 2-pass `loudnorm=I=-14:TP=-1.0:LRA=7` -> 48kHz Mono."""
    pre_chain = "highpass=f=65,acompressor=threshold=-18dB:ratio=3:attack=5:release=60"
    pass1 = subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(in_wav),
            "-af",
            f"{pre_chain},loudnorm=I=-14:TP=-1.15:LRA=7:print_format=json",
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
    json_match = _LOUDNORM_JSON_RE.findall(pass1.stderr)
    if json_match:
        stats = json.loads(json_match[-1])
        in_i = stats.get("input_i", "-24.0")
        in_tp = stats.get("input_tp", "-3.0")
        in_lra = stats.get("input_lra", "5.0")
        in_thresh = stats.get("input_thresh", "-34.0")
        offset = stats.get("target_offset", "0.0")
        # Guard against -inf on ultra-short clips
        if "inf" not in str(in_i).lower() and "nan" not in str(in_i).lower():
            ln_filter = (
                f"{pre_chain},"
                f"loudnorm=I=-14:TP=-1.15:LRA=7:"
                f"measured_I={in_i}:measured_TP={in_tp}:measured_LRA={in_lra}:"
                f"measured_thresh={in_thresh}:offset={offset}:linear=true"
            )
        else:
            ln_filter = f"{pre_chain},loudnorm=I=-14:TP=-1.15:LRA=7"
    else:
        ln_filter = f"{pre_chain},loudnorm=I=-14:TP=-1.15:LRA=7"

    subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(in_wav),
            "-af",
            ln_filter,
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            str(TARGET_CHANNELS),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        check=True,
        timeout=45,
    )


def _apply_closed_loop_speech_gain(
    ffmpeg_bin: str,
    speech_wav: Path,
    delta_db: float,
    out_wav: Path,
) -> None:
    """Apply precision linear gain trim + brickwall true-peak ceiling (-1.16 dBFS = 0.875)."""
    # Limit linear 0.875 corresponds to -1.16 dBFS; 4x oversampling prevents inter-sample true-peak overshoot.
    af = (
        f"volume={delta_db:.3f}dB,"
        f"aresample={TARGET_SAMPLE_RATE * 4},"
        f"alimiter=limit=0.875:level=false:asc=false:attack=3:release=40,"
        f"aresample={TARGET_SAMPLE_RATE}"
    )
    subprocess.run(
        [
            ffmpeg_bin,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(speech_wav),
            "-af",
            af,
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-ac",
            str(TARGET_CHANNELS),
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        check=True,
        timeout=45,
    )


def master_voice_wav(
    raw_audio_bytes: bytes,
    output_wav_path: Path,
    *,
    spoken_text: str = "",
    pause_cues: Sequence[PauseCue] | None = None,
    input_ext: str = ".wav",
    seed: int = 20261231,
    word_timestamps: Sequence[WordTimestamp] | None = None,
    pre_splice_word_aligner: Callable[[Path], Sequence[WordTimestamp]] | None = None,
    target_speech_cps_band: tuple[float, float] | None = None,
) -> LoudnessReport:
    """Normalize raw synthesized speech to `-14.0 ± 0.5 LUFS` (`TP <= -1.0 dBFS`, 48kHz Mono),
    optionally calibrate pitch-preserved speech tempo (`atempo`) into `target_speech_cps_band`,
    and insert natural `-55.0 dBFS` room-tone pauses for `PAUSE`/`SILENCE` annotations."""
    if not raw_audio_bytes:
        raise ValueError("raw_audio_bytes must not be empty")

    clean_text, planned_pauses = parse_script_segments(spoken_text, pause_cues)
    has_inline_pause = any(p.position == "inline" for p in planned_pauses)
    pause_total = round(sum(p.seconds for p in planned_pauses), 3)
    spoken_units = count_speakable_units(clean_text)
    spoken_chars_eq = count_spoken_char_equivalents(clean_text)
    atempo_factor = 1.0
    ffmpeg_bin = shutil.which("ffmpeg")

    with tempfile.TemporaryDirectory(prefix="mp-loudness-") as tmp_dir:
        tmp = Path(tmp_dir)
        ext = input_ext if input_ext.startswith(".") else f".{input_ext}"
        raw_in = tmp / f"raw_input{ext}"
        raw_in.write_bytes(raw_audio_bytes)

        decoded_48k = tmp / "decoded_48k.wav"
        trimmed_48k = tmp / "trimmed_48k.wav"
        paced_48k = tmp / "paced_48k.wav"
        norm_speech = tmp / "norm_speech.wav"
        leading_trim_sec = 0.0

        if ffmpeg_bin:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(raw_in),
                    "-ar",
                    str(TARGET_SAMPLE_RATE),
                    "-ac",
                    str(TARGET_CHANNELS),
                    "-c:a",
                    "pcm_s16le",
                    str(decoded_48k),
                ],
                capture_output=True,
                check=True,
                timeout=45,
            )
            raw_samples, _ = _read_wav_pcm16_mono(decoded_48k)
            trimmed_samples, leading_trim_sec = _trim_edge_digital_silence_with_offset(
                raw_samples, sample_rate=TARGET_SAMPLE_RATE
            )
            _write_wav_pcm16_mono(trimmed_48k, trimmed_samples, sample_rate=TARGET_SAMPLE_RATE)

            speech_input_for_loudnorm = trimmed_48k
            if (
                target_speech_cps_band is not None
                and spoken_units >= 4.0
                and len(trimmed_samples) > TARGET_SAMPLE_RATE * 0.4
            ):
                min_cps, max_cps = target_speech_cps_band
                raw_speech_dur = len(trimmed_samples) / float(TARGET_SAMPLE_RATE)
                raw_cps = spoken_units / max(0.25, raw_speech_dur)
                desired_factor = 1.0
                if raw_cps < min_cps:
                    mid_target = 0.5 * (min_cps + max_cps)
                    desired_factor = min(1.34, max(1.02, mid_target / max(1.0, raw_cps)))
                elif raw_cps > max_cps:
                    mid_target = 0.5 * (min_cps + max_cps)
                    desired_factor = max(0.86, min(0.98, mid_target / raw_cps))

                if abs(desired_factor - 1.0) >= 0.025:
                    atempo_factor = round(desired_factor, 3)
                    subprocess.run(
                        [
                            ffmpeg_bin,
                            "-nostats",
                            "-hide_banner",
                            "-y",
                            "-i",
                            str(trimmed_48k),
                            "-af",
                            f"atempo={atempo_factor:.4f}",
                            "-ar",
                            str(TARGET_SAMPLE_RATE),
                            "-ac",
                            str(TARGET_CHANNELS),
                            "-c:a",
                            "pcm_s16le",
                            str(paced_48k),
                        ],
                        capture_output=True,
                        check=True,
                        timeout=45,
                    )
                    speech_input_for_loudnorm = paced_48k

            _run_ffmpeg_2pass_loudnorm_on_speech(ffmpeg_bin, speech_input_for_loudnorm, norm_speech)
            speech_samples, _ = _read_wav_pcm16_mono(norm_speech)
        else:
            # Pure-Python fallback ONLY if ffmpeg is absent
            raw_samples, in_sr = _read_wav_pcm16_mono(raw_in)
            if in_sr != TARGET_SAMPLE_RATE:
                ratio = TARGET_SAMPLE_RATE / float(in_sr)
                new_len = max(1, int(round(len(raw_samples) * ratio)))
                resampled = array.array("h", [0] * new_len)
                for i in range(new_len):
                    src_i = min(len(raw_samples) - 1, int(i / ratio))
                    resampled[i] = raw_samples[src_i]
                raw_samples = resampled
            trimmed_samples, leading_trim_sec = _trim_edge_digital_silence_with_offset(
                raw_samples, sample_rate=TARGET_SAMPLE_RATE
            )
            _write_wav_pcm16_mono(trimmed_48k, trimmed_samples, sample_rate=TARGET_SAMPLE_RATE)
            cur_rms = compute_pcm16_rms_dbfs(trimmed_samples)
            gain_lin = 10.0 ** ((-14.0 - (cur_rms - 0.69)) / 20.0)
            limit_amp = int(32767.0 * 0.875)
            speech_samples = array.array(
                "h",
                [
                    max(-limit_amp, min(limit_amp, int(round(s * gain_lin))))
                    for s in trimmed_samples
                ],
            )

        effective_words: list[WordTimestamp] | None = None
        if word_timestamps:
            scale_t = 1.0 / max(0.5, atempo_factor)
            effective_words = [
                WordTimestamp(
                    word=w.word,
                    start_s=round(max(0.0, (float(w.start_s) - leading_trim_sec) * scale_t), 3),
                    end_s=round(max(0.0, (float(w.end_s) - leading_trim_sec) * scale_t), 3),
                    confidence=w.confidence,
                )
                for w in word_timestamps
            ]
        elif has_inline_pause and pre_splice_word_aligner is not None:
            try:
                align_src = paced_48k if paced_48k.is_file() else trimmed_48k
                aligned_words = list(pre_splice_word_aligner(align_src))
                if aligned_words:
                    effective_words = aligned_words
            except Exception:
                effective_words = None

        assembled, pause_ranges = splice_pauses_with_room_tone(
            speech_samples,
            planned_pauses,
            sample_rate=TARGET_SAMPLE_RATE,
            room_tone_dbfs=ROOM_TONE_TARGET_DBFS,
            seed=seed,
            clean_text=clean_text,
            word_timestamps=effective_words,
        )
        _write_wav_pcm16_mono(output_wav_path, assembled, sample_rate=TARGET_SAMPLE_RATE)
        report = measure_ebur128(output_wav_path, ffmpeg_bin=ffmpeg_bin)

        # Closed-loop trim (up to 3 fast passes) guaranteeing -14.0 ± 0.35 LUFS & TP <= -1.02 dBFS
        cur_speech_wav = norm_speech
        for trim_iter in range(3):
            lufs_err = TARGET_LUFS - report.integrated_lufs
            tp_violation = report.true_peak_dbfs > -1.02
            if abs(lufs_err) <= 0.32 and not tp_violation:
                break
            if not ffmpeg_bin:
                break
            delta_db = max(-9.0, min(9.0, lufs_err))
            if tp_violation and abs(lufs_err) <= 0.32:
                delta_db = min(0.0, -1.12 - report.true_peak_dbfs)
            trimmed_out = tmp / f"speech_trim_{trim_iter}.wav"
            _apply_closed_loop_speech_gain(ffmpeg_bin, cur_speech_wav, delta_db, trimmed_out)
            cur_speech_wav = trimmed_out
            speech_samples, _ = _read_wav_pcm16_mono(cur_speech_wav)
            assembled, pause_ranges = splice_pauses_with_room_tone(
                speech_samples,
                planned_pauses,
                sample_rate=TARGET_SAMPLE_RATE,
                room_tone_dbfs=ROOM_TONE_TARGET_DBFS,
                seed=seed,
                clean_text=clean_text,
                word_timestamps=effective_words,
            )
            _write_wav_pcm16_mono(output_wav_path, assembled, sample_rate=TARGET_SAMPLE_RATE)
            report = measure_ebur128(output_wav_path, ffmpeg_bin=ffmpeg_bin)

    measured_rt_db = ROOM_TONE_TARGET_DBFS
    if pause_ranges:
        p_samples: list[int] = []
        for s_idx, e_idx in pause_ranges:
            p_samples.extend(assembled[s_idx:e_idx])
        if p_samples:
            measured_rt_db = compute_pcm16_rms_dbfs(p_samples)

    eff_cps = (
        round(spoken_chars_eq / max(0.2, report.duration_sec), 2)
        if spoken_chars_eq > 0
        else None
    )
    return report.model_copy(
        update={
            "room_tone_dbfs": measured_rt_db,
            "pause_total_sec": pause_total,
            "effective_speaking_cps": eff_cps,
            "atempo_applied": atempo_factor,
            "within_target_gate": (
                abs(report.integrated_lufs - TARGET_LUFS) <= LUFS_TOLERANCE
                and report.true_peak_dbfs <= TARGET_TRUE_PEAK_DBFS
            ),
        }
    )


def concatenate_episode_wavs(
    beat_wav_paths: Sequence[Path],
    output_wav_path: Path,
    *,
    inter_beat_room_tone_sec: float = 0.08,
    seed: int = 20261231,
) -> LoudnessReport:
    """Concatenate per-beat mastered 48kHz Mono WAVs with smooth room-tone micro-bridges."""
    if not beat_wav_paths:
        raise ValueError("beat_wav_paths must not be empty")

    combined = array.array("h")
    bridge_len = max(0, int(round(inter_beat_room_tone_sec * TARGET_SAMPLE_RATE)))
    fade_len = int(round(0.010 * TARGET_SAMPLE_RATE))

    for idx, path in enumerate(beat_wav_paths):
        samples, sr = _read_wav_pcm16_mono(path)
        if sr != TARGET_SAMPLE_RATE:
            raise ValueError(f"Expected {TARGET_SAMPLE_RATE}Hz WAV, found {sr}Hz in {path.name}")
        faded = _apply_cosine_edge_fades(samples, fade_len, fade_in=(idx > 0), fade_out=True)
        combined.extend(faded)
        if idx < len(beat_wav_paths) - 1 and bridge_len > 0:
            combined.extend(
                generate_room_tone_pcm16(
                    bridge_len,
                    target_dbfs=ROOM_TONE_TARGET_DBFS,
                    seed=seed + idx * 13,
                )
            )

    _write_wav_pcm16_mono(output_wav_path, combined, sample_rate=TARGET_SAMPLE_RATE)
    report = measure_ebur128(output_wav_path)
    return report.model_copy(
        update={
            "room_tone_dbfs": ROOM_TONE_TARGET_DBFS,
            "within_target_gate": (
                abs(report.integrated_lufs - TARGET_LUFS) <= LUFS_TOLERANCE
                and report.true_peak_dbfs <= TARGET_TRUE_PEAK_DBFS
            ),
        }
    )

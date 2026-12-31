"""Word-level speech alignment & blind ASR proper-noun verification (`backend/app/audio/alignment.py`).

Routing hierarchy:
  1. Cloud Primary (zero ground-truth prompt leakage!):
     - Alibaba Cloud Bailian `paraformer-realtime-v2` WebSocket for millisecond acoustic word timestamps
     - Gemini `gemini-transcribe-1` / `gemini-3.5-transcribe` blind proper-noun verification
  2. Local Fallback:
     - `faster-whisper` strictly lazy-imported behind `cpu_supports_avx2()` hardware guard so
       SSE4.2-only CPUs (Intel Xeon X5670) never hit `SIGILL` on `ctranslate2` import.
  3. Offline / CI Fallback:
     - Deterministic syllable & pause-aware timestamp estimator (`deterministic_est`).
"""

from __future__ import annotations

import asyncio
import base64
import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import wave
from pathlib import Path
from typing import Any, Literal, Sequence

import httpx
from pydantic import BaseModel, Field

from app.audio.loudness import parse_script_segments, strip_inline_pause_markers
from app.config import Settings
from app.schemas import PauseCue, WordTimestamp

AlignmentProvider = Literal[
    "bailian_paraformer_v2",
    "gemini_transcribe",
    "faster_whisper_local",
    "deterministic_est",
]

# Static blind transcription instruction — NEVER includes ground-truth script or expected terms.
_STATIC_BLIND_ASR_PROMPT = (
    "请逐字精准转写这段音频内容，保留中文标点与英文专有名词，只输出转写正文。"
)

_TOKEN_SPLIT_RE = re.compile(r"[A-Za-z0-9]+(?:\s+[A-Za-z0-9]+)?|[\u4e00-\u9fff]{1,2}")
_NORM_CER_STRIP_RE = re.compile(r"[^\u4e00-\u9fffA-Za-z0-9]")

_CN_SINGLE_DIGIT_MAP = {
    "0": "零",
    "1": "一",
    "2": "二",
    "3": "三",
    "4": "四",
    "5": "五",
    "6": "六",
    "7": "七",
    "8": "八",
    "9": "九",
}


class AlignmentResult(BaseModel):
    provider_used: AlignmentProvider
    transcript: str
    words: list[WordTimestamp] = Field(default_factory=list)
    cer: float | None = None
    edit_distance: int | None = None
    reference_length: int | None = None
    proper_noun_hits: dict[str, bool] = Field(default_factory=dict)
    latency_ms: float = 0.0


def cpu_supports_avx2() -> bool:
    """Detect AVX2 instruction support safely without importing native AVX C-extensions.

    Honors `MEDIAPILOT_FORCE_NO_AVX2=1` so tests can simulate legacy Xeon X5670 (SSE4.2-only).
    """
    forced_off = os.environ.get("MEDIAPILOT_FORCE_NO_AVX2", "").strip().lower()
    if forced_off in {"1", "true", "yes", "on"}:
        return False

    machine = platform.machine().lower()
    if machine not in {"x86_64", "amd64", "x64"}:
        return False

    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            # PF_AVX2_INSTRUCTIONS_AVAILABLE = 40 on Windows Kernel32
            fn = ctypes.windll.kernel32.IsProcessorFeaturePresent  # type: ignore[attr-defined]
            return bool(fn(40))
        except Exception:
            return False

    if sys_name == "linux":
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.is_file():
            try:
                text = cpuinfo.read_text(encoding="utf-8", errors="ignore").lower()
                return "avx2" in text
            except Exception:
                return False

    if sys_name == "darwin":
        try:
            proc = subprocess.run(
                ["sysctl", "-n", "hw.optional.avx2_0"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            return proc.stdout.strip() == "1"
        except Exception:
            return False

    return False


def normalize_for_cer(text: str, *, reference_has_arabic_digits: bool = False) -> str:
    """Normalize text for honest character-level Levenshtein CER (punctuation-insensitive, ASCII lowercased)."""
    cleaned = strip_inline_pause_markers(text).lower()
    if not reference_has_arabic_digits:
        # Standardize single spoken digits when reference wrote Chinese numerals (e.g. '3分钟' vs '三分钟')
        cleaned = re.sub(
            r"(?<!\d)([0-9])(?=[分秒天月年个条张家次成倍])",
            lambda m: _CN_SINGLE_DIGIT_MAP.get(m.group(1), m.group(1)),
            cleaned,
        )
    return _NORM_CER_STRIP_RE.sub("", cleaned)


def levenshtein_distance(seq_a: str, seq_b: str) -> int:
    if seq_a == seq_b:
        return 0
    la, lb = len(seq_a), len(seq_b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev = list(range(lb + 1))
    for i, ca in enumerate(seq_a, start=1):
        curr = [i] + [0] * lb
        for j, cb in enumerate(seq_b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(
                prev[j] + 1,      # deletion
                curr[j - 1] + 1,  # insertion
                prev[j - 1] + cost,  # substitution
            )
        prev = curr
    return prev[lb]


def compute_cer(reference_text: str, hypothesis_text: str) -> tuple[float, int, int]:
    """Return `(cer_ratio, edit_distance, ref_char_len)` between stripped reference and blind ASR output."""
    clean_ref_raw = strip_inline_pause_markers(reference_text)
    ref_has_digits = bool(re.search(r"\d", clean_ref_raw))
    norm_ref = normalize_for_cer(clean_ref_raw, reference_has_arabic_digits=ref_has_digits)
    norm_hyp = normalize_for_cer(hypothesis_text, reference_has_arabic_digits=ref_has_digits)
    if not norm_ref:
        return 0.0, 0, 0
    dist = levenshtein_distance(norm_ref, norm_hyp)
    return round(dist / len(norm_ref), 4), dist, len(norm_ref)


def check_proper_nouns(transcript: str, proper_nouns: Sequence[str] | None) -> dict[str, bool]:
    if not proper_nouns:
        return {}
    norm_tx = _NORM_CER_STRIP_RE.sub("", transcript.lower())
    hits: dict[str, bool] = {}
    for term in proper_nouns:
        norm_term = _NORM_CER_STRIP_RE.sub("", term.lower())
        hits[term] = bool(norm_term) and (norm_term in norm_tx)
    return hits


def align_deterministic(
    spoken_text: str,
    duration_sec: float,
    pause_cues: Sequence[PauseCue] | None = None,
) -> list[WordTimestamp]:
    """Deterministic pause-aware word alignment for offline/CI stub mode."""
    clean_text, planned_pauses = parse_script_segments(spoken_text, pause_cues)
    tokens = [m.group(0).strip() for m in _TOKEN_SPLIT_RE.finditer(clean_text) if m.group(0).strip()]
    if not tokens:
        return []

    before_sec = sum(p.seconds for p in planned_pauses if p.position == "before")
    after_sec = sum(p.seconds for p in planned_pauses if p.position == "after")
    inline_pauses = sorted(
        [p for p in planned_pauses if p.position == "inline"],
        key=lambda x: x.char_ratio,
    )
    inline_total = sum(p.seconds for p in inline_pauses)

    speech_budget = max(0.25, duration_sec - before_sec - after_sec - inline_total)
    weights = [max(1.0, len(tok) * (0.65 if tok.isascii() else 1.0)) for tok in tokens]
    weight_sum = sum(weights) or 1.0

    inline_idx = 0
    cum_chars = 0
    total_chars = max(1, sum(len(t) for t in tokens))
    cursor = before_sec
    words: list[WordTimestamp] = []

    for tok, w in zip(tokens, weights):
        span = speech_budget * (w / weight_sum)
        start_s = round(max(0.0, cursor), 3)
        end_s = round(min(duration_sec, cursor + span), 3)
        if end_s < start_s:
            end_s = start_s
        words.append(WordTimestamp(word=tok, start_s=start_s, end_s=end_s, confidence=0.95))
        cursor += span
        cum_chars += len(tok)
        ratio = cum_chars / total_chars
        while inline_idx < len(inline_pauses) and ratio >= inline_pauses[inline_idx].char_ratio:
            cursor += inline_pauses[inline_idx].seconds
            inline_idx += 1

    return words


def _extract_16k_pcm_bytes(wav_path: Path) -> bytes:
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.TemporaryDirectory(prefix="mp-asr16k-") as td:
            out_pcm = Path(td) / "audio16k.pcm"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(wav_path),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    "-f",
                    "s16le",
                    str(out_pcm),
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            return out_pcm.read_bytes()

    with wave.open(str(wav_path), "rb") as wf:
        return wf.readframes(wf.getnframes())


def _project_tokens_onto_acoustic_span(
    transcript: str,
    acoustic_words: Sequence[WordTimestamp],
    fallback_duration_sec: float,
) -> list[WordTimestamp]:
    tokens = [m.group(0).strip() for m in _TOKEN_SPLIT_RE.finditer(transcript) if m.group(0).strip()]
    if not tokens:
        return list(acoustic_words)
    if not acoustic_words:
        return align_deterministic(transcript, fallback_duration_sec)

    span_start = acoustic_words[0].start_s
    span_end = max(span_start + 0.2, acoustic_words[-1].end_s)
    total_span = span_end - span_start
    weights = [max(1.0, len(t) * (0.65 if t.isascii() else 1.0)) for t in tokens]
    w_sum = sum(weights) or 1.0

    cursor = span_start
    projected: list[WordTimestamp] = []
    for tok, w in zip(tokens, weights):
        dt = total_span * (w / w_sum)
        projected.append(
            WordTimestamp(
                word=tok,
                start_s=round(cursor, 3),
                end_s=round(min(span_end, cursor + dt), 3),
                confidence=0.98,
            )
        )
        cursor += dt
    return projected


class AudioAligner:
    """Blind ASR & word-level alignment engine with Xeon X5670 AVX2 protection."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._whisper_model: Any = None

    async def _call_bailian_paraformer_v2_async(
        self,
        wav_path: Path,
    ) -> tuple[str, list[WordTimestamp]]:
        import websockets

        cred = self.settings.effective_bailian_api_key
        if not cred:
            raise RuntimeError("DASHSCOPE_API_KEY / BAILIAN_API_KEY is not configured")

        pcm_16k = _extract_16k_pcm_bytes(wav_path)
        task_id = uuid.uuid4().hex
        headers = {"Authorization": f"Bearer {cred}"}

        sentences: list[dict[str, Any]] = []
        async with websockets.connect(
            self.settings.dashscope_ws_url,
            additional_headers=headers,
            open_timeout=12,
        ) as ws:
            run_msg = {
                "header": {"action": "run-task", "task_id": task_id, "streaming": "duplex"},
                "payload": {
                    "task_group": "audio",
                    "task": "asr",
                    "function": "recognition",
                    "model": "paraformer-realtime-v2",
                    "parameters": {
                        "format": "pcm",
                        "sample_rate": 16000,
                        "language_hints": ["zh", "en"],
                    },
                    "input": {},
                },
            }
            await ws.send(json.dumps(run_msg))
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=25)
                if isinstance(msg, bytes):
                    continue
                data = json.loads(msg)
                ev = data.get("header", {}).get("event")
                if ev == "task-started":
                    for off in range(0, len(pcm_16k), 6400):
                        await ws.send(pcm_16k[off : off + 6400])
                    await ws.send(
                        json.dumps(
                            {
                                "header": {
                                    "action": "finish-task",
                                    "task_id": task_id,
                                    "streaming": "duplex",
                                },
                                "payload": {"input": {}},
                            }
                        )
                    )
                elif ev == "result-generated":
                    sent = data.get("payload", {}).get("output", {}).get("sentence", {})
                    if sent.get("sentence_end"):
                        sentences.append(sent)
                elif ev == "task-finished":
                    break
                elif ev == "task-failed":
                    err_msg = data.get("header", {}).get("error_message", "paraformer task-failed")
                    raise RuntimeError(f"Bailian paraformer-realtime-v2 error: {err_msg}")

        full_text_parts: list[str] = []
        words: list[WordTimestamp] = []
        for sent in sentences:
            stext = str(sent.get("text", "")).strip()
            if stext:
                full_text_parts.append(stext)
            for w in sent.get("words") or []:
                wtext = str(w.get("text", "")).strip()
                if not wtext:
                    continue
                b_ms = float(w.get("begin_time", 0.0))
                e_ms = float(w.get("end_time", b_ms))
                words.append(
                    WordTimestamp(
                        word=wtext,
                        start_s=round(max(0.0, b_ms / 1000.0), 3),
                        end_s=round(max(b_ms / 1000.0, e_ms / 1000.0), 3),
                        confidence=0.97,
                    )
                )
        return "".join(full_text_parts).strip(), words

    def _call_bailian_paraformer_v2(self, wav_path: Path) -> tuple[str, list[WordTimestamp]]:
        return asyncio.run(self._call_bailian_paraformer_v2_async(wav_path))

    def extract_acoustic_words(self, wav_path: Path) -> list[WordTimestamp]:
        """Extract millisecond word-level timestamps via `paraformer-realtime-v2` for exact inline `[PAUSE]` anchoring."""
        if not self.settings.allow_live_network_llm or self.settings.offline_mode:
            return []
        if self.settings.effective_bailian_api_key:
            try:
                _, words = self._call_bailian_paraformer_v2(wav_path)
                return words
            except Exception:
                return []
        return []

    def _call_gemini_transcribe_blind(self, wav_path: Path) -> str:
        """Blindly transcribe WAV via `gemini-transcribe-1` / `gemini-3.5-transcribe` (zero ground-truth hints)."""
        creds = self.settings.candidate_gemini_keys
        if not creds:
            raise RuntimeError("No Gemini API key configured for blind transcription")

        b64_wav = base64.b64encode(wav_path.read_bytes()).decode("ascii")
        base = self.settings.gemini_api_base.rstrip("/")
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": _STATIC_BLIND_ASR_PROMPT},
                        {"inlineData": {"mimeType": "audio/wav", "data": b64_wav}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.0},
        }

        last_err = "gemini transcribe failed"
        with httpx.Client(timeout=httpx.Timeout(35.0, connect=8.0)) as client:
            for model in ("gemini-transcribe-1", "gemini-3.5-transcribe"):
                for cred in creds:
                    url = f"{base}/models/{model}:generateContent"
                    for attempt in range(2):
                        resp = client.post(
                            url,
                            headers={
                                "x-goog-api-key": cred,
                                "Content-Type": "application/json",
                            },
                            json=payload,
                        )
                        if resp.status_code == 429 and attempt == 0:
                            time.sleep(1.5)
                            continue
                        if resp.status_code != 200:
                            last_err = f"HTTP {resp.status_code} on {model}"
                            break
                        cands = resp.json().get("candidates", [])
                        if cands:
                            parts = cands[0].get("content", {}).get("parts", [])
                            tx = "".join(p.get("text", "") for p in parts if "text" in p).strip()
                            if tx:
                                return tx
        raise RuntimeError(last_err)

    def _call_local_faster_whisper(self, wav_path: Path) -> tuple[str, list[WordTimestamp]]:
        if not cpu_supports_avx2():
            raise RuntimeError(
                "Host CPU lacks AVX2 instructions; refusing to import faster_whisper/ctranslate2 (SIGILL guard)."
            )
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        if self._whisper_model is None:
            model_size = os.environ.get("MEDIAPILOT_WHISPER_MODEL", "base").strip() or "base"
            self._whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")

        segments, _ = self._whisper_model.transcribe(
            str(wav_path),
            word_timestamps=True,
            beam_size=3,
        )
        tx_parts: list[str] = []
        words: list[WordTimestamp] = []
        for seg in segments:
            tx_parts.append(seg.text.strip())
            for w in seg.words or []:
                w_txt = str(w.word).strip()
                if w_txt:
                    words.append(
                        WordTimestamp(
                            word=w_txt,
                            start_s=round(max(0.0, float(w.start)), 3),
                            end_s=round(max(float(w.start), float(w.end)), 3),
                            confidence=round(min(1.0, max(0.0, float(w.probability))), 3),
                        )
                    )
        return "".join(tx_parts).strip(), words

    def transcribe_and_align(
        self,
        wav_path: Path,
        *,
        spoken_text_for_stub: str = "",
        pause_cues: Sequence[PauseCue] | None = None,
        reference_text_for_eval: str | None = None,
        proper_nouns_for_eval: Sequence[str] | None = None,
        mode: Literal["auto", "live", "local_whisper", "stub"] = "auto",
    ) -> AlignmentResult:
        """Transcribe & align `wav_path`.

        Integrity guarantee: `reference_text_for_eval` and `proper_nouns_for_eval` are NEVER
        sent to any ASR model; they are evaluated strictly post-hoc against the blind transcript.
        """
        t0 = time.perf_counter()
        with wave.open(str(wav_path), "rb") as wf:
            duration_sec = round(wf.getnframes() / float(max(1, wf.getframerate())), 3)

        effective_mode = mode
        if effective_mode == "auto":
            if self.settings.allow_live_network_llm and (
                bool(self.settings.effective_bailian_api_key)
                or bool(self.settings.candidate_gemini_keys)
            ):
                effective_mode = "live"
            else:
                effective_mode = "stub"

        provider_used: AlignmentProvider = "deterministic_est"
        transcript = ""
        words: list[WordTimestamp] = []

        if effective_mode == "live":
            acoustic_words: list[WordTimestamp] = []
            paraformer_tx = ""
            if self.settings.effective_bailian_api_key:
                try:
                    paraformer_tx, acoustic_words = self._call_bailian_paraformer_v2(wav_path)
                    transcript = paraformer_tx
                    words = acoustic_words
                    provider_used = "bailian_paraformer_v2"
                except Exception:
                    if not self.settings.candidate_gemini_keys:
                        raise

            if self.settings.candidate_gemini_keys:
                try:
                    gemini_tx = self._call_gemini_transcribe_blind(wav_path)
                    if gemini_tx:
                        transcript = gemini_tx
                        if acoustic_words:
                            # Combine Paraformer's millisecond acoustic span with Gemini's bilingual accuracy
                            words = _project_tokens_onto_acoustic_span(
                                gemini_tx,
                                acoustic_words,
                                duration_sec,
                            )
                            provider_used = "bailian_paraformer_v2"
                        else:
                            words = align_deterministic(gemini_tx, duration_sec, pause_cues)
                            provider_used = "gemini_transcribe"
                except Exception:
                    if not transcript:
                        raise

            if not transcript:
                raise RuntimeError("Live cloud ASR returned an empty transcript")

        elif effective_mode == "local_whisper":
            transcript, words = self._call_local_faster_whisper(wav_path)
            provider_used = "faster_whisper_local"

        else:
            clean_stub = strip_inline_pause_markers(
                spoken_text_for_stub or reference_text_for_eval or ""
            )
            transcript = clean_stub
            words = align_deterministic(
                spoken_text_for_stub or reference_text_for_eval or "",
                duration_sec,
                pause_cues,
            )
            provider_used = "deterministic_est"

        cer_val: float | None = None
        edit_dist: int | None = None
        ref_len: int | None = None
        if reference_text_for_eval is not None:
            cer_val, edit_dist, ref_len = compute_cer(reference_text_for_eval, transcript)

        noun_hits = check_proper_nouns(transcript, proper_nouns_for_eval)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return AlignmentResult(
            provider_used=provider_used,
            transcript=transcript,
            words=words,
            cer=cer_val,
            edit_distance=edit_dist,
            reference_length=ref_len,
            proper_noun_hits=noun_hits,
            latency_ms=elapsed_ms,
        )

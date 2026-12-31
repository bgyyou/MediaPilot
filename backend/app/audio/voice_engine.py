"""Unified 3-Tier Per-Shot Voice Capsule Engine & CAS Audio Cache (`backend/app/audio/voice_engine.py`).

Three-Tier Architecture (Helium H-04 & H-04b verified):
  1. `prod_cloud` (Default Production Primary when `DASHSCOPE_API_KEY` / `BAILIAN_API_KEY` is present):
     - Primary: Alibaba Cloud Bailian `cosyvoice-v3.5-plus` / `cosyvoice-v3.5-flash` (supports custom
       cloned voice enrollment via `voice-enrollment` + voice-designed Chinese male/female personas +
       natural mood/pace/instruction controls, with seamless fallback to `cosyvoice-v3-plus`).
     - Compatible Adapters: Gemini `gemini-3.8-flash-tts` (50 built-in voices, zero `systemInstruction`
       HTTP 400 trap, zero meta-instruction bloat) & Fish Audio `s3-pro`.
  2. `free_zerogpu` (Zero-Cost Open-Source GPU Tier):
     - HuggingFace `FunAudioLLM/Fun-CosyVoice3-0.5B` -> fallback `IndexTeam/IndexTTS-2-Demo`
       (both Apache-2.0; enforces Python `bool` `stream=False`, strict `3-10s` dry reference audio,
       verbatim `prompt_text`, and `30s` hard timeout).
  3. `draft_edge` (Offline / Zero-Key Storyboard Draft Tier) + `stub_pcm` (Zero-Network CI Tier):
     - `edge-tts` for offline storyboard timing without API keys;
     - `stub_pcm` deterministic multi-harmonic formant synthesizer for sub-second zero-network `pytest`.

Content-Addressed Audio Cache (CAS):
  - Keyed by SHA-256 of `(spoken_text, voice_id, tone_tag, pause_spec, provider_tier)` and persisted
    at `runtime_data/cas/audio/<sha256>.wav` (`48kHz Mono`, `-14.0 ± 0.5 LUFS`, `TP <= -1.0 dBFS`).
  - Editing 1 word in Beat 2 achieves 100% CAS cache hits (0 re-synthesis) on Beats 1/3/4/5 while
    automatically ripple-recomputing `duration_sec` and `timecode` across the episode.
"""

from __future__ import annotations

import array
import asyncio
import base64
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping, Sequence

import httpx
from pydantic import BaseModel, Field

from app.audio.alignment import AlignmentResult, AudioAligner, align_deterministic
from app.audio.loudness import (
    LoudnessReport,
    TARGET_SAMPLE_RATE,
    canonical_pause_spec,
    master_voice_wav,
    parse_script_segments,
    strip_inline_pause_markers,
)
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    EpisodeDetailResponse,
    PauseCue,
    VoicePacePreset,
    WordTimestamp,
    utc_now_iso,
)

VoiceTier = Literal["prod_cloud", "free_zerogpu", "draft_edge", "stub_pcm"]

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class PacePresetSpec:
    preset_id: VoicePacePreset
    label_zh: str
    rate_multiplier: float
    edge_delta_pct: int
    speech_cps_band: tuple[float, float] | None


PACE_PRESET_MAP: dict[VoicePacePreset, PacePresetSpec] = {
    "punchy_1.2x": PacePresetSpec(
        preset_id="punchy_1.2x",
        label_zh="紧凑干脆 1.2x",
        rate_multiplier=1.17,
        edge_delta_pct=20,
        speech_cps_band=(5.05, 5.75),
    ),
    "standard_1.0x": PacePresetSpec(
        preset_id="standard_1.0x",
        label_zh="自然常速 1.0x",
        rate_multiplier=1.02,
        edge_delta_pct=2,
        speech_cps_band=None,
    ),
    "fast_1.28x": PacePresetSpec(
        preset_id="fast_1.28x",
        label_zh="高能快嘴 1.28x",
        rate_multiplier=1.30,
        edge_delta_pct=30,
        speech_cps_band=(5.50, 6.20),
    ),
}


def resolve_pace_preset(pace_preset: str | None) -> PacePresetSpec:
    cleaned = (pace_preset or "punchy_1.2x").strip()
    if cleaned in PACE_PRESET_MAP:
        return PACE_PRESET_MAP[cleaned]  # type: ignore[index]
    return PACE_PRESET_MAP["punchy_1.2x"]


@dataclass(frozen=True)
class ToneStyleSpec:
    mood_label: str
    cosyvoice_instruction: str
    rate: float
    pitch: float
    edge_rate_pct: str


TONE_STYLE_MAP: dict[str, ToneStyleSpec] = {
    "平实算账": ToneStyleSpec(
        mood_label="平实算账",
        cosyvoice_instruction="用干脆利落、语速明快有力的一线实业老板口吻讲商业干货，吐字清晰果断，节奏紧凑不拖沓，零播音腔。",
        rate=1.02,
        pitch=1.00,
        edge_rate_pct="+2%",
    ),
    "冷静复盘": ToneStyleSpec(
        mood_label="冷静复盘",
        cosyvoice_instruction="用条理清晰、节奏紧凑果断的商业复盘口吻说话，重点数字干净有力，不拖腔拉调。",
        rate=1.01,
        pitch=1.00,
        edge_rate_pct="+1%",
    ),
    "略带无奈": ToneStyleSpec(
        mood_label="略带无奈",
        cosyvoice_instruction="用过来人一针见血点破行业痛点的真实快节奏口语说话，自然有张力，绝不慢吞吞。",
        rate=1.00,
        pitch=0.99,
        edge_rate_pct="+0%",
    ),
    "干脆收尾": ToneStyleSpec(
        mood_label="干脆收尾",
        cosyvoice_instruction="用干脆利落、一锤定音的笃定高能口吻收口，短促有力、掷地有声。",
        rate=1.05,
        pitch=1.01,
        edge_rate_pct="+5%",
    ),
    "收工慢聊": ToneStyleSpec(
        mood_label="收工慢聊",
        cosyvoice_instruction="用收工后自然明快聊实战干货的松弛口语说话，流畅不墨迹。",
        rate=0.98,
        pitch=0.99,
        edge_rate_pct="-2%",
    ),
}


def apply_pace_to_tone(tone: ToneStyleSpec, pace: PacePresetSpec) -> ToneStyleSpec:
    eff_rate = round(min(1.55, max(0.80, tone.rate * pace.rate_multiplier)), 2)
    base_pct = int(tone.edge_rate_pct.replace("%", "").replace("+", "") or "0")
    eff_pct = max(-20, min(55, base_pct + pace.edge_delta_pct))
    pct_str = f"+{eff_pct}%" if eff_pct >= 0 else f"{eff_pct}%"
    return ToneStyleSpec(
        mood_label=tone.mood_label,
        cosyvoice_instruction=tone.cosyvoice_instruction,
        rate=eff_rate,
        pitch=tone.pitch,
        edge_rate_pct=pct_str,
    )


def resolve_tone_style(tone_tag: str | None) -> ToneStyleSpec:
    cleaned = (tone_tag or "平实算账").strip() or "平实算账"
    return TONE_STYLE_MAP.get(cleaned, TONE_STYLE_MAP["平实算账"])


class VoiceProfile(BaseModel):
    voice_id: str = Field(..., min_length=2, max_length=96)
    display_name: str = Field(..., min_length=2, max_length=80)
    cadence_label: str = Field(..., min_length=2, max_length=140)
    gender: Literal["male", "female", "neutral"] = "male"
    tier: VoiceTier = "prod_cloud"
    provider: str = "bailian_cosyvoice_v35"
    is_cloned: bool = False
    sample_quote: str = ""
    bailian_voice_id: str | None = None
    bailian_v3_fallback_voice: str = "longanyang"
    bailian_design_prefix: str = "mpv35m1"
    bailian_design_prompt: str = (
        "一位38岁沉稳实在的中国制造业与外贸老板，声音自然厚实，语速适中，像在仓库桌边平实聊天算账，无播音腔。"
    )
    gemini_voice_name: str = "Kore"
    edge_voice_name: str = "zh-CN-YunxiNeural"
    ref_text: str | None = None
    has_local_sample: bool = False
    sample_duration_sec: float | None = None
    created_at: str = Field(default_factory=utc_now_iso)


class VoiceEnrollRequest(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=60)
    ref_text: str = Field(..., min_length=4, max_length=300)
    audio_base64: str = Field(..., min_length=32)
    audio_mime_type: str = Field(default="audio/wav", max_length=64)
    gender: Literal["male", "female", "neutral"] = "male"
    cadence_label: str | None = Field(default=None, max_length=120)
    target_model: Literal["cosyvoice-v3.5-plus", "cosyvoice-v3.5-flash"] = "cosyvoice-v3.5-plus"


class BeatSynthesizeRequest(BaseModel):
    voice_id: str = Field(default="voice-founder-calm", min_length=2, max_length=96)
    tone_tag: str | None = Field(default=None, max_length=40)
    pace_preset: VoicePacePreset = "punchy_1.2x"
    provider_tier: Literal["auto", "prod_cloud", "free_zerogpu", "draft_edge", "stub_pcm"] = "auto"
    cloud_adapter: Literal["auto", "bailian_cosyvoice_v35", "gemini_flash_tts", "fish_audio_s3"] = "auto"
    prefer_flash: bool = False
    run_alignment: bool = False


class EpisodeSynthesizeAllRequest(BaseModel):
    voice_id: str = Field(default="voice-founder-calm", min_length=2, max_length=96)
    pace_preset: VoicePacePreset | None = None
    provider_tier: Literal["auto", "prod_cloud", "free_zerogpu", "draft_edge", "stub_pcm"] = "auto"
    cloud_adapter: Literal["auto", "bailian_cosyvoice_v35", "gemini_flash_tts", "fish_audio_s3"] = "auto"
    prefer_flash: bool = False
    run_alignment: bool = False


class BeatSynthesisOutcome(BaseModel):
    episode_id: str
    beat_id: str
    scene_index: int
    voice_id: str
    tone_tag: str
    pace_preset: VoicePacePreset = "punchy_1.2x"
    provider_tier: VoiceTier
    provider_used: str
    audio_sha256: str
    audio_url: str
    cache_hit: bool
    loudness: LoudnessReport
    alignment: AlignmentResult | None = None
    timecode: str
    duration_sec: float
    effective_speaking_cps: float | None = None
    synthesis_ms: float


class BeatSynthesisResponse(BaseModel):
    outcome: BeatSynthesisOutcome
    episode_detail: EpisodeDetailResponse


class EpisodeSynthesisResponse(BaseModel):
    episode_id: str
    voice_id: str
    provider_tier: VoiceTier
    total_beats: int
    cache_hits: int
    synthesized_count: int
    cache_hit_rate: float
    total_duration_sec: float
    outcomes: list[BeatSynthesisOutcome]
    episode_detail: EpisodeDetailResponse


def compute_voice_cas_key(
    *,
    spoken_text: str,
    voice_id: str,
    tone_tag: str,
    pause_spec: Sequence[Mapping[str, Any]],
    provider_tier: str,
    pace_preset: str = "standard_1.0x",
) -> str:
    """Compute deterministic SHA-256 CAS key over `(spoken_text, voice_id, tone_tag, pause_spec, provider_tier, pace_preset)`."""
    payload: dict[str, Any] = {
        "pause_spec": list(pause_spec),
        "provider_tier": provider_tier.strip(),
        "spoken_text": spoken_text.strip(),
        "tone_tag": tone_tag.strip(),
        "voice_id": voice_id.strip(),
    }
    if pace_preset.strip() and pace_preset.strip() != "standard_1.0x":
        payload["pace_preset"] = pace_preset.strip()
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_zerogpu_reference(
    ref_wav_path: Path,
    prompt_text: str,
    *,
    stream: bool = False,
    timeout_sec: float = 30.0,
) -> float:
    """Enforce Helium H-04 ZeroGPU safety invariants (`stream` Python bool, `3-10s` dry WAV, verbatim text)."""
    if type(stream) is not bool or stream is not False:
        raise TypeError("ZeroGPU CosyVoice3/IndexTTS-2 requires Python bool `stream=False` (never string 'False').")
    if timeout_sec <= 0 or timeout_sec > 30.0:
        raise ValueError(f"ZeroGPU timeout_sec must be <= 30.0s (got {timeout_sec})")
    clean_prompt = prompt_text.strip()
    if len(clean_prompt) < 4:
        raise ValueError("ZeroGPU reference `prompt_text` must be verbatim and >= 4 characters")
    if not ref_wav_path.is_file():
        raise FileNotFoundError(f"Reference WAV missing: {ref_wav_path.name}")
    with wave.open(str(ref_wav_path), "rb") as wf:
        dur = wf.getnframes() / float(max(1, wf.getframerate()))
    if dur < 3.0 or dur > 10.0:
        raise ValueError(
            f"ZeroGPU reference audio must be 3.0-10.0s dry speech to avoid truncation (got {dur:.2f}s)"
        )
    return round(dur, 2)


def synthesize_stub_speech_wav_bytes(
    clean_spoken_text: str,
    *,
    gender: Literal["male", "female", "neutral"] = "male",
    rate: float = 1.0,
    sample_rate: int = 24000,
) -> bytes:
    """Zero-network deterministic syllable-modulated multi-harmonic speech-like WAV for fast CI/pytest."""
    # Estimate realistic conversational speech duration (~4.3 chars/sec for Chinese + English words)
    en_words = re.findall(r"[A-Za-z0-9]+", clean_spoken_text)
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", clean_spoken_text)
    syllable_count = max(4, len(cjk_chars) + len(en_words) * 2)
    speech_dur = max(1.1, min(14.0, (syllable_count / 4.4) / max(0.75, min(1.35, rate))))

    total_samples = int(round(speech_dur * sample_rate))
    f0_base = 188.0 if gender == "female" else 132.0
    samples = array.array("h", [0] * total_samples)
    syl_samples = max(120, total_samples // syllable_count)

    phase1 = 0.0
    phase2 = 0.0
    phase3 = 0.0
    phase4 = 0.0
    two_pi = 2.0 * math.pi

    for i in range(total_samples):
        syl_idx = i // syl_samples
        pos_in_syl = (i % syl_samples) / float(syl_samples)
        # Natural syllable attack-sustain-decay envelope with micro inter-syllable dips
        if pos_in_syl < 0.14:
            env = math.sin((pos_in_syl / 0.14) * (math.pi * 0.5))
        elif pos_in_syl < 0.76:
            env = 1.0 - 0.12 * ((pos_in_syl - 0.14) / 0.62)
        elif pos_in_syl < 0.92:
            env = 0.88 * math.cos(((pos_in_syl - 0.76) / 0.16) * (math.pi * 0.5))
        else:
            env = 0.05

        # Gentle conversational pitch inflection across the sentence
        sent_pos = i / float(max(1, total_samples))
        pitch_contour = 1.0 + 0.08 * math.sin(two_pi * 1.7 * sent_pos + (syl_idx % 3) * 0.5) - 0.06 * sent_pos
        f0 = f0_base * pitch_contour

        phase1 += two_pi * f0 / sample_rate
        phase2 += two_pi * (f0 * 2.0) / sample_rate
        phase3 += two_pi * (f0 * 3.0) / sample_rate
        phase4 += two_pi * (f0 * 5.0) / sample_rate

        sig = (
            0.54 * math.sin(phase1)
            + 0.27 * math.sin(phase2 + 0.3)
            + 0.13 * math.sin(phase3 + 0.7)
            + 0.06 * math.sin(phase4 + 1.1)
        )
        # Raw level around -21 LUFS (like real raw TTS) so FFmpeg acompressor + 2-pass loudnorm exercises full path
        amp = int(round(sig * env * 6200.0))
        samples[i] = max(-32760, min(32760, amp))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def _builtin_voice_profiles(default_provider: str = "bailian_cosyvoice_v35") -> list[VoiceProfile]:
    return [
        VoiceProfile(
            voice_id="voice-founder-calm",
            display_name="陈老板 · 仓库收工声线",
            cadence_label="语速沉稳 · 转折留气口 · 零播音腔",
            gender="male",
            tier="prod_cloud",
            provider=default_provider,
            is_cloned=False,
            sample_quote="做外贸做批发，利润本来就薄，少算清一笔杂费，这一柜就算白跑。",
            bailian_v3_fallback_voice="longanyang",
            bailian_design_prefix="mpv35m1",
            bailian_design_prompt="一位38岁沉稳实在的中国制造业与外贸老板，声音浑厚自然，语速适中，像坐在仓库桌边平实聊天算账，零播音腔。",
            gemini_voice_name="Kore",
            edge_voice_name="zh-CN-YunxiNeural",
        ),
        VoiceProfile(
            voice_id="voice-fde-crisp",
            display_name="林顾问 · 驻场复盘声线",
            cadence_label="干脆利落 · 重点数字轻顿 · 算账清晰",
            gender="male",
            tier="prod_cloud",
            provider=default_provider,
            is_cloned=False,
            sample_quote="谁改过数量、差了几箱、差在哪张单，三分钟全摆在台面上。",
            bailian_v3_fallback_voice="longanyang",
            bailian_design_prefix="mpv35m2",
            bailian_design_prompt="一位32岁干脆利落的一线企业交付顾问，声音清晰笃定、节奏明快，像在会议桌前拿真实单据做复盘汇报，不拿腔拿调。",
            gemini_voice_name="Puck",
            edge_voice_name="zh-CN-YunjianNeural",
        ),
        VoiceProfile(
            voice_id="voice-editorial-narrator",
            display_name="苏导演 · 暗房纪实女声",
            cadence_label="温润克制 · 停顿明确 · 纪录片叙事感",
            gender="female",
            tier="prod_cloud",
            provider=default_provider,
            is_cloned=False,
            sample_quote="三张纸从来没对上过。静默九百毫秒，看清差额所在。",
            bailian_v3_fallback_voice="longanhuan",
            bailian_design_prefix="mpv35f1",
            bailian_design_prompt="一位34岁冷静克制的独立纪录片女性旁白讲述者，声音温润干净、自然平实，完全没有推销叫卖腔。",
            gemini_voice_name="Aoede",
            edge_voice_name="zh-CN-XiaoxiaoNeural",
        ),
    ]


class VoiceCapsuleEngine:
    """Unified 3-Tier Voice Capsule Synthesizer with SHA-256 CAS audio caching."""

    def __init__(
        self,
        settings: Settings,
        dag_store: EpisodeDAGStore,
        aligner: AudioAligner | None = None,
    ) -> None:
        self.settings = settings
        self.dag_store = dag_store
        self.aligner = aligner or AudioAligner(settings)
        self.audio_cas_dir = settings.audio_cas_dir
        self.voices_dir = settings.voices_dir
        self.samples_dir = self.voices_dir / "samples"
        self.profiles_path = self.voices_dir / "profiles.json"
        self.bailian_v35_cache_path = self.voices_dir / "bailian_v35_personas.json"

        self.audio_cas_dir.mkdir(parents=True, exist_ok=True)
        self.samples_dir.mkdir(parents=True, exist_ok=True)
        self._synthesis_call_count: int = 0
        self._seed_profiles_if_missing()

    @property
    def synthesis_call_count(self) -> int:
        """Monotonic counter of actual provider synthesis executions (excludes CAS cache hits)."""
        return self._synthesis_call_count

    def _default_provider_label(self) -> str:
        if self.settings.effective_bailian_api_key:
            return "bailian_cosyvoice_v35"
        if self.settings.effective_fish_audio_api_key:
            return "fish_audio_s3"
        if self.settings.candidate_gemini_keys:
            return "gemini_flash_tts"
        return "edge_tts"

    def _seed_profiles_if_missing(self) -> None:
        if self.profiles_path.is_file():
            return
        defaults = _builtin_voice_profiles(self._default_provider_label())
        self._save_profiles(defaults)

    def _load_profiles(self) -> list[VoiceProfile]:
        self._seed_profiles_if_missing()
        raw = json.loads(self.profiles_path.read_text(encoding="utf-8"))
        return [VoiceProfile.model_validate(item) for item in raw]

    def _save_profiles(self, profiles: Sequence[VoiceProfile]) -> None:
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        serialized = [p.model_dump(mode="json") for p in profiles]
        self.profiles_path.write_text(
            json.dumps(serialized, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_voices(self) -> list[VoiceProfile]:
        prov = self._default_provider_label()
        profiles = self._load_profiles()
        return [
            p.model_copy(update={"provider": prov}) if not p.is_cloned else p
            for p in profiles
        ]

    def get_voice(self, voice_id: str) -> VoiceProfile:
        cleaned = voice_id.strip()
        for p in self.list_voices():
            if p.voice_id == cleaned:
                return p
        raise KeyError(f"Voice profile not found: {cleaned}")

    def get_cas_wav_path(self, sha256_hex: str) -> Path:
        cleaned = sha256_hex.strip().lower()
        if not _SHA256_HEX_RE.match(cleaned):
            raise ValueError(f"Invalid SHA-256 audio CAS key: '{sha256_hex}'")
        path = self.audio_cas_dir / f"{cleaned}.wav"
        if not path.is_file():
            raise KeyError(f"CAS audio not found: {cleaned}")
        return path

    def _meta_sidecar_path(self, sha256_hex: str) -> Path:
        return self.audio_cas_dir / f"{sha256_hex}.meta.json"

    def resolve_effective_tier(
        self,
        requested: Literal["auto", "prod_cloud", "free_zerogpu", "draft_edge", "stub_pcm"] = "auto",
    ) -> VoiceTier:
        if requested != "auto":
            return requested
        if not self.settings.allow_live_network_llm or self.settings.offline_mode:
            return "stub_pcm"
        if (
            self.settings.effective_bailian_api_key
            or self.settings.effective_fish_audio_api_key
            or self.settings.candidate_gemini_keys
        ):
            return "prod_cloud"
        return "draft_edge"

    # -------------------------------------------------------------------------
    # Voice Enrollment (Local private storage + Bailian cosyvoice-v3.5-plus)
    # -------------------------------------------------------------------------
    @staticmethod
    def _decode_data_uri_or_b64(raw_b64: str, default_mime: str = "audio/wav") -> tuple[bytes, str]:
        trimmed = raw_b64.strip()
        mime = default_mime
        if trimmed.startswith("data:"):
            header, encoded = trimmed.split(",", 1)
            if ";" in header and ":" in header:
                mime = header.split(":", 1)[1].split(";", 1)[0].strip() or default_mime
            return base64.b64decode(encoded), mime
        return base64.b64decode(trimmed), mime

    def _normalize_enroll_sample_to_wav(self, audio_bytes: bytes, mime_type: str, dest_wav: Path) -> float:
        """Convert uploaded 3-15s dry reference sample to clean 24kHz Mono WAV in private `runtime_data/voices/samples/`."""
        ffmpeg_bin = shutil.which("ffmpeg")
        ext = ".mp3" if "mpeg" in mime_type or "mp3" in mime_type else (
            ".webm" if "webm" in mime_type else (".m4a" if "mp4" in mime_type or "m4a" in mime_type else ".wav")
        )
        with tempfile.TemporaryDirectory(prefix="mp-enroll-") as td:
            src_path = Path(td) / f"upload{ext}"
            src_path.write_bytes(audio_bytes)
            dest_wav.parent.mkdir(parents=True, exist_ok=True)
            if ffmpeg_bin:
                subprocess.run(
                    [
                        ffmpeg_bin,
                        "-nostats",
                        "-hide_banner",
                        "-y",
                        "-i",
                        str(src_path),
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        "-c:a",
                        "pcm_s16le",
                        str(dest_wav),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=30,
                )
            else:
                dest_wav.write_bytes(audio_bytes)

        with wave.open(str(dest_wav), "rb") as wf:
            dur = wf.getnframes() / float(max(1, wf.getframerate()))
        if dur < 3.0 or dur > 15.0:
            dest_wav.unlink(missing_ok=True)
            raise ValueError(
                f"克隆参考干声时长需在 3 至 15 秒之间（当前实测 {dur:.1f} 秒）。"
            )
        return round(dur, 2)

    def _enroll_on_bailian(
        self,
        *,
        sample_wav_path: Path,
        prefix: str,
        target_model: str = "cosyvoice-v3.5-plus",
    ) -> str:
        cred = self.settings.effective_bailian_api_key
        if not cred:
            raise RuntimeError("Bailian API key not configured")

        b64_uri = "data:audio/wav;base64," + base64.b64encode(sample_wav_path.read_bytes()).decode("ascii")
        url = f"{self.settings.dashscope_http_base.rstrip('/')}/services/audio/tts/customization"
        with httpx.Client(timeout=httpx.Timeout(35.0, connect=8.0)) as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Bearer {cred}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "voice-enrollment",
                    "input": {
                        "action": "create_voice",
                        "target_model": target_model,
                        "prefix": prefix[:10],
                        "audio": b64_uri,
                        "language_hints": ["zh"],
                    },
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(
                    f"Bailian voice-enrollment HTTP {resp.status_code}: {resp.text[:240]}"
                )
            vid = str(resp.json().get("output", {}).get("voice_id", "")).strip()
            if not vid:
                raise RuntimeError("Bailian voice-enrollment returned empty voice_id")
            return vid

    def enroll_voice(self, req: VoiceEnrollRequest) -> VoiceProfile:
        """Validate 3-15s dry reference audio + verbatim transcript, persist privately outside Git,
        and enroll on Bailian `cosyvoice-v3.5-plus` when live cloud credentials are active."""
        raw_bytes, mime = self._decode_data_uri_or_b64(req.audio_base64, req.audio_mime_type)
        slug = uuid.uuid4().hex[:8]
        voice_id = f"voice-custom-{slug}"
        sample_path = self.samples_dir / f"{voice_id}.wav"
        dur_sec = self._normalize_enroll_sample_to_wav(raw_bytes, mime, sample_path)

        bailian_vid: str | None = None
        provider_label = "local_cloned_capsule"
        tier_label: VoiceTier = "draft_edge"

        if self.settings.allow_live_network_llm and self.settings.effective_bailian_api_key:
            bailian_vid = self._enroll_on_bailian(
                sample_wav_path=sample_path,
                prefix=f"mpc{slug[:6]}",
                target_model=req.target_model,
            )
            provider_label = f"bailian_{req.target_model}"
            tier_label = "prod_cloud"

        profile = VoiceProfile(
            voice_id=voice_id,
            display_name=req.display_name.strip(),
            cadence_label=(req.cadence_label or f"个人复刻声线 · {dur_sec:.1f}s 干声样本").strip(),
            gender=req.gender,
            tier=tier_label,
            provider=provider_label,
            is_cloned=True,
            sample_quote=req.ref_text.strip(),
            bailian_voice_id=bailian_vid,
            bailian_v3_fallback_voice="longanhuan" if req.gender == "female" else "longanyang",
            gemini_voice_name="Aoede" if req.gender == "female" else "Kore",
            edge_voice_name="zh-CN-XiaoxiaoNeural" if req.gender == "female" else "zh-CN-YunxiNeural",
            ref_text=req.ref_text.strip(),
            has_local_sample=True,
            sample_duration_sec=dur_sec,
        )
        existing = self._load_profiles()
        existing.append(profile)
        self._save_profiles(existing)
        return profile

    # -------------------------------------------------------------------------
    # Tier 1: `prod_cloud` (Bailian CosyVoice v3.5, Gemini 3.8 Flash TTS, Fish S3)
    # -------------------------------------------------------------------------
    def _ensure_bailian_v35_persona_voice_id(
        self,
        voice: VoiceProfile,
        target_model: str = "cosyvoice-v3.5-plus",
    ) -> str | None:
        """Resolve or create-once a `cosyvoice-v3.5-plus` / `cosyvoice-v3.5-flash` voice_id for built-in personas."""
        if voice.bailian_voice_id and voice.bailian_voice_id.startswith(target_model):
            return voice.bailian_voice_id

        cred = self.settings.effective_bailian_api_key
        if not cred:
            return None

        cache_key = f"{target_model}::{voice.voice_id}"
        local_cache: dict[str, str] = {}
        if self.bailian_v35_cache_path.is_file():
            try:
                local_cache = json.loads(self.bailian_v35_cache_path.read_text(encoding="utf-8"))
            except Exception:
                local_cache = {}
        if cache_key in local_cache and local_cache[cache_key]:
            return local_cache[cache_key]

        url = f"{self.settings.dashscope_http_base.rstrip('/')}/services/audio/tts/customization"
        prefix = re.sub(r"[^a-z0-9]", "", voice.bailian_design_prefix.lower())[:10] or "mpv35p1"

        with httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0)) as client:
            # 1. Check account's existing voice_list first so we reuse across fresh workspaces/evals!
            try:
                lr = client.post(
                    url,
                    headers={"Authorization": f"Bearer {cred}", "Content-Type": "application/json"},
                    json={
                        "model": "voice-enrollment",
                        "input": {"action": "list_voice", "prefix": prefix, "page_index": 0, "page_size": 10},
                    },
                )
                if lr.status_code == 200:
                    vlist = lr.json().get("output", {}).get("voice_list") or []
                    for item in vlist:
                        cand_id = str(item.get("voice_id", ""))
                        if cand_id.startswith(target_model) and item.get("status", "OK") in {"OK", "READY", ""}:
                            local_cache[cache_key] = cand_id
                            self.bailian_v35_cache_path.write_text(
                                json.dumps(local_cache, ensure_ascii=False, indent=2),
                                encoding="utf-8",
                            )
                            return cand_id
            except Exception:
                pass

            # 2. If custom dry sample exists locally, enroll via audio; otherwise provision via Voice Design!
            local_sample = self.samples_dir / f"{voice.voice_id}.wav"
            if voice.is_cloned and local_sample.is_file():
                b64_uri = "data:audio/wav;base64," + base64.b64encode(local_sample.read_bytes()).decode("ascii")
                create_input: dict[str, Any] = {
                    "action": "create_voice",
                    "target_model": target_model,
                    "prefix": prefix,
                    "audio": b64_uri,
                    "language_hints": ["zh"],
                }
            else:
                create_input = {
                    "action": "create_voice",
                    "target_model": target_model,
                    "prefix": prefix,
                    "voice_prompt": voice.bailian_design_prompt,
                    "preview_text": voice.sample_quote or "做实业做交付，先把每一张单据的损耗账算清楚。",
                }

            cr = client.post(
                url,
                headers={"Authorization": f"Bearer {cred}", "Content-Type": "application/json"},
                json={"model": "voice-enrollment", "input": create_input},
            )
            if cr.status_code == 200:
                new_vid = str(cr.json().get("output", {}).get("voice_id", "")).strip()
                if new_vid:
                    local_cache[cache_key] = new_vid
                    self.bailian_v35_cache_path.write_text(
                        json.dumps(local_cache, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    return new_vid
        return None

    async def _synthesize_bailian_ws_async(
        self,
        *,
        model: str,
        voice_param: str,
        clean_text: str,
        tone: ToneStyleSpec,
        include_instruction: bool,
    ) -> bytes:
        import websockets

        cred = self.settings.effective_bailian_api_key
        if not cred:
            raise RuntimeError("Missing Bailian / DashScope API key")

        task_id = uuid.uuid4().hex
        headers = {"Authorization": f"Bearer {cred}"}
        params: dict[str, Any] = {
            "text_type": "PlainText",
            "voice": voice_param,
            "format": "wav",
            "sample_rate": TARGET_SAMPLE_RATE,
            "volume": 50,
            "rate": tone.rate,
            "pitch": tone.pitch,
        }
        if include_instruction and tone.cosyvoice_instruction:
            params["instruction"] = tone.cosyvoice_instruction

        audio_chunks = bytearray()
        async with websockets.connect(
            self.settings.dashscope_ws_url,
            additional_headers=headers,
            open_timeout=12,
        ) as ws:
            await ws.send(
                json.dumps(
                    {
                        "header": {"action": "run-task", "task_id": task_id, "streaming": "duplex"},
                        "payload": {
                            "task_group": "audio",
                            "task": "tts",
                            "function": "SpeechSynthesizer",
                            "model": model,
                            "parameters": params,
                            "input": {},
                        },
                    }
                )
            )
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=25)
                if isinstance(msg, bytes):
                    audio_chunks.extend(msg)
                    continue
                data = json.loads(msg)
                ev = data.get("header", {}).get("event")
                if ev == "task-started":
                    await ws.send(
                        json.dumps(
                            {
                                "header": {
                                    "action": "continue-task",
                                    "task_id": task_id,
                                    "streaming": "duplex",
                                },
                                "payload": {"input": {"text": clean_text}},
                            }
                        )
                    )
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
                elif ev == "task-finished":
                    break
                elif ev == "task-failed":
                    err_msg = data.get("header", {}).get("error_message", "SpeechSynthesizer failed")
                    raise RuntimeError(f"Bailian {model} synthesis failed: {err_msg}")

        if not audio_chunks:
            raise RuntimeError(f"Bailian {model} returned 0 audio bytes")
        return bytes(audio_chunks)

    def _synthesize_bailian_cosyvoice(
        self,
        voice: VoiceProfile,
        clean_text: str,
        tone: ToneStyleSpec,
        *,
        prefer_flash: bool = False,
    ) -> tuple[bytes, str, str]:
        target_v35 = "cosyvoice-v3.5-flash" if prefer_flash else "cosyvoice-v3.5-plus"
        v35_vid = self._ensure_bailian_v35_persona_voice_id(voice, target_model=target_v35)
        if v35_vid:
            try:
                wav_bytes = asyncio.run(
                    self._synthesize_bailian_ws_async(
                        model=target_v35,
                        voice_param=v35_vid,
                        clean_text=clean_text,
                        tone=tone,
                        include_instruction=True,
                    )
                )
                return wav_bytes, ".wav", f"bailian_{target_v35}"
            except Exception:
                # Retry v3.5 without instruction if custom voice rejected instruction
                try:
                    wav_bytes = asyncio.run(
                        self._synthesize_bailian_ws_async(
                            model=target_v35,
                            voice_param=v35_vid,
                            clean_text=clean_text,
                            tone=tone,
                            include_instruction=False,
                        )
                    )
                    return wav_bytes, ".wav", f"bailian_{target_v35}"
                except Exception:
                    pass

        # Clean fallback to cosyvoice-v3-plus / flash system voice (`longanyang` / `longanhuan`)
        v3_model = "cosyvoice-v3-flash" if prefer_flash else "cosyvoice-v3-plus"
        wav_bytes = asyncio.run(
            self._synthesize_bailian_ws_async(
                model=v3_model,
                voice_param=voice.bailian_v3_fallback_voice or "longanyang",
                clean_text=clean_text,
                tone=tone,
                include_instruction=False,
            )
        )
        return wav_bytes, ".wav", f"bailian_{v3_model}"

    def list_gemini_builtin_voices(self) -> list[dict[str, Any]]:
        """Query Gemini `/v1beta/voices` catalog (50 built-in expressive voices)."""
        creds = self.settings.candidate_gemini_keys
        if not creds:
            return []
        url = f"{self.settings.gemini_api_base.rstrip('/')}/voices"
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, headers={"x-goog-api-key": creds[0]})
            if resp.status_code == 200:
                return list(resp.json().get("voices") or [])
        return []

    def _synthesize_gemini_flash_tts(
        self,
        voice: VoiceProfile,
        clean_text: str,
        *,
        prefer_flash_lite: bool = False,
    ) -> tuple[bytes, str, str]:
        """Synthesize via `gemini-3.8-flash-tts` / `gemini-3.8-flash-lite-tts`.

        Strictly obeys Helium H-04b redlines:
          - ZERO `systemInstruction` field (prevents HTTP 400).
          - ZERO Chinese style meta-prefix inside `contents` (prevents 2.5x clip bloat).
        """
        creds = self.settings.candidate_gemini_keys
        if not creds:
            raise RuntimeError("No Gemini API key configured for gemini-3.8-flash-tts")

        models = (
            ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts")
            if prefer_flash_lite
            else ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
        )
        payload = {
            "contents": [{"parts": [{"text": clean_text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": voice.gemini_voice_name or "Kore"}
                    }
                },
            },
        }
        assert "systemInstruction" not in payload

        base = self.settings.gemini_api_base.rstrip("/")
        last_err = "gemini flash tts failed"
        with httpx.Client(timeout=httpx.Timeout(40.0, connect=8.0)) as client:
            for model in models:
                for cred in creds:
                    resp = client.post(
                        f"{base}/models/{model}:generateContent",
                        headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                        json=payload,
                    )
                    if resp.status_code != 200:
                        last_err = f"HTTP {resp.status_code} on {model}"
                        continue
                    cands = resp.json().get("candidates") or []
                    for cand in cands:
                        for part in cand.get("content", {}).get("parts") or []:
                            inline = part.get("inlineData")
                            if inline and inline.get("data"):
                                raw = base64.b64decode(inline["data"])
                                mime = str(inline.get("mimeType", "")).upper()
                                if "L16" in mime or "PCM" in mime:
                                    rate = 24000
                                    for seg in mime.split(";"):
                                        if "RATE=" in seg:
                                            try:
                                                rate = int(seg.split("=", 1)[1].strip())
                                            except ValueError:
                                                pass
                                    buf = io.BytesIO()
                                    with wave.open(buf, "wb") as wf:
                                        wf.setnchannels(1)
                                        wf.setsampwidth(2)
                                        wf.setframerate(rate)
                                        wf.writeframes(raw)
                                    return buf.getvalue(), ".wav", model
                                ext = ".mp3" if "MP3" in mime or "MPEG" in mime else ".wav"
                                return raw, ext, model
        raise RuntimeError(last_err)

    def _synthesize_fish_audio_s3(
        self,
        voice: VoiceProfile,
        clean_text: str,
    ) -> tuple[bytes, str, str]:
        """Compatible production adapter for Fish Audio `s3-pro` (`POST /v1/tts`)."""
        cred = self.settings.effective_fish_audio_api_key
        if not cred:
            raise RuntimeError("FISH_AUDIO_API_KEY is not configured")

        body: dict[str, Any] = {
            "text": clean_text,
            "format": "wav",
            "sample_rate": TARGET_SAMPLE_RATE,
            "normalize": False,
        }
        local_sample = self.samples_dir / f"{voice.voice_id}.wav"
        if voice.is_cloned and local_sample.is_file() and voice.ref_text:
            body["references"] = [
                {
                    "audio": base64.b64encode(local_sample.read_bytes()).decode("ascii"),
                    "text": voice.ref_text,
                }
            ]

        with httpx.Client(timeout=httpx.Timeout(35.0, connect=8.0)) as client:
            resp = client.post(
                "https://api.fish.audio/v1/tts",
                headers={
                    "Authorization": f"Bearer {cred}",
                    "Content-Type": "application/json",
                    "model": "s3-pro",
                },
                json=body,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Fish Audio s3-pro HTTP {resp.status_code}: {resp.text[:200]}")
            return resp.content, ".wav", "fish_audio_s3_pro"

    # -------------------------------------------------------------------------
    # Tier 2: `free_zerogpu` (Fun-CosyVoice3-0.5B -> IndexTTS-2-Demo, Apache-2.0)
    # -------------------------------------------------------------------------
    def _ensure_zerogpu_ref_clip(self, voice: VoiceProfile) -> tuple[Path, str]:
        local_sample = self.samples_dir / f"{voice.voice_id}.wav"
        if local_sample.is_file() and voice.ref_text:
            validate_zerogpu_reference(local_sample, voice.ref_text, stream=False, timeout_sec=30.0)
            return local_sample, voice.ref_text

        fallback_ref = self.samples_dir / f"_zerogpu_ref_{voice.voice_id}.wav"
        ref_quote = (
            voice.sample_quote
            or "做外贸做批发，利润本来就薄，少算清一笔杂费，这一柜就算白跑。"
        )
        if not fallback_ref.is_file():
            raw = synthesize_stub_speech_wav_bytes(ref_quote, gender=voice.gender, sample_rate=24000)
            fallback_ref.write_bytes(raw)
        validate_zerogpu_reference(fallback_ref, ref_quote, stream=False, timeout_sec=30.0)
        return fallback_ref, ref_quote

    def _synthesize_free_zerogpu(
        self,
        voice: VoiceProfile,
        clean_text: str,
    ) -> tuple[bytes, str, str]:
        """Call HuggingFace ZeroGPU `FunAudioLLM/Fun-CosyVoice3-0.5B` -> `IndexTeam/IndexTTS-2-Demo`."""
        import concurrent.futures

        ref_wav, prompt_text = self._ensure_zerogpu_ref_clip(voice)
        stream_flag: bool = False
        validate_zerogpu_reference(ref_wav, prompt_text, stream=stream_flag, timeout_sec=30.0)

        try:
            from gradio_client import Client, handle_file  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("gradio_client not installed for free_zerogpu tier") from exc

        hf_tok = self.settings.hf_token.strip() or None

        def _call_cosy3() -> bytes:
            client = Client("FunAudioLLM/Fun-CosyVoice3-0.5B", hf_token=hf_tok)
            out_file = client.predict(
                clean_text,
                "3s极速复刻",
                prompt_text,
                handle_file(str(ref_wav)),
                None,
                "",
                0,
                stream_flag,  # MUST be Python bool False (Helium H-04 trap)
                1.0,
                api_name="/generate_audio",
            )
            return Path(str(out_file)).read_bytes()

        def _call_indextts2() -> bytes:
            client = Client("IndexTeam/IndexTTS-2-Demo", hf_token=hf_tok)
            out_file = client.predict(
                "Same as the voice reference",
                handle_file(str(ref_wav)),
                clean_text,
                None,
                0.8,
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
                api_name="/gen_single",
            )
            res_path = out_file["value"] if isinstance(out_file, dict) and "value" in out_file else out_file
            return Path(str(res_path)).read_bytes()

        errors: list[str] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for space_label, fn in (
                ("hf_fun_cosyvoice3_0.5b", _call_cosy3),
                ("hf_indextts2_demo", _call_indextts2),
            ):
                fut = pool.submit(fn)
                try:
                    wav_bytes = fut.result(timeout=30.0)
                    if wav_bytes:
                        return wav_bytes, ".wav", space_label
                except Exception as exc:
                    errors.append(f"{space_label}:{type(exc).__name__}")
        raise RuntimeError(f"ZeroGPU spaces unavailable or timed out (30s): {'; '.join(errors)}")

    # -------------------------------------------------------------------------
    # Tier 3: `draft_edge` (`edge-tts`) & `stub_pcm` (Deterministic CI)
    # -------------------------------------------------------------------------
    async def _synthesize_edge_tts_async(
        self,
        edge_voice: str,
        clean_text: str,
        rate_pct: str,
    ) -> bytes:
        import edge_tts  # type: ignore[import-not-found]

        comm = edge_tts.Communicate(clean_text, voice=edge_voice, rate=rate_pct)
        mp3_buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                mp3_buf.extend(chunk["data"])
        if not mp3_buf:
            raise RuntimeError("edge-tts returned 0 audio bytes")
        return bytes(mp3_buf)

    def _synthesize_draft_edge(
        self,
        voice: VoiceProfile,
        clean_text: str,
        tone: ToneStyleSpec,
    ) -> tuple[bytes, str, str]:
        mp3_bytes = asyncio.run(
            self._synthesize_edge_tts_async(
                voice.edge_voice_name or "zh-CN-YunxiNeural",
                clean_text,
                tone.edge_rate_pct,
            )
        )
        return mp3_bytes, ".mp3", "edge_tts"

    # -------------------------------------------------------------------------
    # Unified Per-Shot Capsule Execution + SHA-256 CAS Cache + DAG Ripple Sync
    # -------------------------------------------------------------------------
    def _synthesize_raw_audio(
        self,
        *,
        voice: VoiceProfile,
        clean_text: str,
        tone: ToneStyleSpec,
        tier: VoiceTier,
        cloud_adapter: Literal["auto", "bailian_cosyvoice_v35", "gemini_flash_tts", "fish_audio_s3"] = "auto",
        prefer_flash: bool = False,
    ) -> tuple[bytes, str, str]:
        self._synthesis_call_count += 1

        if tier == "stub_pcm":
            raw = synthesize_stub_speech_wav_bytes(
                clean_text,
                gender=voice.gender,
                rate=tone.rate,
            )
            return raw, ".wav", "stub_pcm"

        if tier == "draft_edge":
            return self._synthesize_draft_edge(voice, clean_text, tone)

        if tier == "free_zerogpu":
            try:
                return self._synthesize_free_zerogpu(voice, clean_text)
            except Exception:
                return self._synthesize_draft_edge(voice, clean_text, tone)

        # tier == "prod_cloud"
        adapters: list[str] = []
        if cloud_adapter != "auto":
            adapters.append(cloud_adapter)
        else:
            if self.settings.effective_bailian_api_key:
                adapters.append("bailian_cosyvoice_v35")
            if self.settings.effective_fish_audio_api_key:
                adapters.append("fish_audio_s3")
            if self.settings.candidate_gemini_keys:
                adapters.append("gemini_flash_tts")

        last_err = "no prod_cloud credentials configured"
        for adp in adapters:
            try:
                if adp == "bailian_cosyvoice_v35":
                    return self._synthesize_bailian_cosyvoice(
                        voice,
                        clean_text,
                        tone,
                        prefer_flash=prefer_flash,
                    )
                if adp == "fish_audio_s3":
                    return self._synthesize_fish_audio_s3(voice, clean_text)
                if adp == "gemini_flash_tts":
                    return self._synthesize_gemini_flash_tts(
                        voice,
                        clean_text,
                        prefer_flash_lite=prefer_flash,
                    )
            except Exception as exc:
                last_err = f"{adp}: {exc}"
                continue

        raise RuntimeError(f"prod_cloud voice synthesis failed: {last_err}")

    def synthesize_capsule_to_cas(
        self,
        *,
        spoken_text: str,
        pause_cues: Sequence[PauseCue] | None,
        voice_id: str,
        tone_tag: str | None = None,
        pace_preset: VoicePacePreset = "punchy_1.2x",
        provider_tier: Literal["auto", "prod_cloud", "free_zerogpu", "draft_edge", "stub_pcm"] = "auto",
        cloud_adapter: Literal["auto", "bailian_cosyvoice_v35", "gemini_flash_tts", "fish_audio_s3"] = "auto",
        prefer_flash: bool = False,
        run_alignment: bool = False,
    ) -> tuple[str, Path, bool, str, VoiceTier, LoudnessReport, AlignmentResult]:
        """Synthesize (or hit SHA-256 CAS cache) a single per-shot capsule into `runtime_data/cas/audio/<sha256>.wav`."""
        voice = self.get_voice(voice_id)
        pace_spec = resolve_pace_preset(pace_preset)
        base_tone = resolve_tone_style(tone_tag)
        tone = apply_pace_to_tone(base_tone, pace_spec)
        resolved_tier = self.resolve_effective_tier(provider_tier)
        p_spec = canonical_pause_spec(spoken_text, pause_cues)
        cas_key = compute_voice_cas_key(
            spoken_text=spoken_text,
            voice_id=voice.voice_id,
            tone_tag=tone.mood_label,
            pause_spec=p_spec,
            provider_tier=resolved_tier if cloud_adapter == "auto" else f"{resolved_tier}:{cloud_adapter}",
            pace_preset=pace_spec.preset_id,
        )

        wav_path = self.audio_cas_dir / f"{cas_key}.wav"
        meta_path = self._meta_sidecar_path(cas_key)

        if wav_path.is_file() and meta_path.is_file():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            loudness = LoudnessReport.model_validate(meta["loudness"])
            cached_align = AlignmentResult.model_validate(meta["alignment"])
            if run_alignment and resolved_tier == "prod_cloud" and cached_align.provider_used == "deterministic_est":
                cached_align = self.aligner.transcribe_and_align(
                    wav_path,
                    spoken_text_for_stub=spoken_text,
                    pause_cues=pause_cues,
                    reference_text_for_eval=spoken_text,
                    mode="live",
                )
                meta["alignment"] = cached_align.model_dump(mode="json")
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            return (
                cas_key,
                wav_path,
                True,
                str(meta.get("provider_used", voice.provider)),
                resolved_tier,
                loudness,
                cached_align,
            )

        clean_text, _ = parse_script_segments(spoken_text, pause_cues)
        if not clean_text:
            raise ValueError("Beat spoken_text has no speakable content after stripping pause markers")

        raw_bytes, raw_ext, provider_used = self._synthesize_raw_audio(
            voice=voice,
            clean_text=clean_text,
            tone=tone,
            tier=resolved_tier,
            cloud_adapter=cloud_adapter,
            prefer_flash=prefer_flash,
        )

        seed_int = int(cas_key[:8], 16)
        pre_aligner_fn = (
            self.aligner.extract_acoustic_words
            if (
                resolved_tier == "prod_cloud"
                and self.settings.allow_live_network_llm
                and bool(self.settings.effective_bailian_api_key)
            )
            else None
        )
        loudness = master_voice_wav(
            raw_bytes,
            wav_path,
            spoken_text=spoken_text,
            pause_cues=pause_cues,
            input_ext=raw_ext,
            seed=seed_int,
            pre_splice_word_aligner=pre_aligner_fn,
            target_speech_cps_band=pace_spec.speech_cps_band,
        )

        align_mode: Literal["live", "stub"] = (
            "live" if (run_alignment and resolved_tier == "prod_cloud") else "stub"
        )
        alignment = self.aligner.transcribe_and_align(
            wav_path,
            spoken_text_for_stub=spoken_text,
            pause_cues=pause_cues,
            reference_text_for_eval=spoken_text if run_alignment else None,
            mode=align_mode,
        )

        meta_payload = {
            "cas_sha256": cas_key,
            "voice_id": voice.voice_id,
            "tone_tag": tone.mood_label,
            "pace_preset": pace_spec.preset_id,
            "provider_tier": resolved_tier,
            "provider_used": provider_used,
            "pause_spec": p_spec,
            "clean_spoken_text": strip_inline_pause_markers(spoken_text),
            "loudness": loudness.model_dump(mode="json"),
            "alignment": alignment.model_dump(mode="json"),
            "created_at": utc_now_iso(),
        }
        meta_path.write_text(
            json.dumps(meta_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return cas_key, wav_path, False, provider_used, resolved_tier, loudness, alignment

    def synthesize_beat(
        self,
        episode_id: str,
        beat_id: str,
        req: BeatSynthesizeRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> BeatSynthesisResponse:
        """Synthesize a single beat, persist to CAS audio cache, update its exact duration, and ripple episode timecodes."""
        t0 = time.perf_counter()
        episode, _ = self.dag_store.get_episode(episode_id)
        target_beat = next((b for b in episode.beats if b.beat_id == beat_id), None)
        if target_beat is None:
            raise KeyError(f"Beat '{beat_id}' not found in episode '{episode_id}'")

        effective_tone = (req.tone_tag or target_beat.voice_mood or "平实算账").strip()
        eff_pace = req.pace_preset or episode.pace_preset or "punchy_1.2x"
        cas_key, _, cache_hit, provider_used, resolved_tier, loudness, alignment = (
            self.synthesize_capsule_to_cas(
                spoken_text=target_beat.spoken_text,
                pause_cues=target_beat.pause_cues,
                voice_id=req.voice_id,
                tone_tag=effective_tone,
                pace_preset=eff_pace,
                provider_tier=req.provider_tier,
                cloud_adapter=req.cloud_adapter,
                prefer_flash=req.prefer_flash,
                run_alignment=req.run_alignment,
            )
        )

        audio_url = f"/api/v1/audio/cas/{cas_key}"
        patch = BeatUpdateRequest(
            voice_mood=effective_tone,
            pace_preset=eff_pace,
            effective_speaking_cps=loudness.effective_speaking_cps,
            duration_sec=round(loudness.duration_sec, 2),
            voice_id=req.voice_id,
            audio_sha256=cas_key,
            audio_url=audio_url,
            audio_provider=provider_used,
            audio_tier=resolved_tier,
            measured_lufs=loudness.integrated_lufs,
            true_peak_dbfs=loudness.true_peak_dbfs,
            word_timestamps=alignment.words,
            note=(
                f"复用第 {target_beat.scene_index:02d} 镜语音缓存 ({loudness.duration_sec:.1f}s)"
                if cache_hit
                else f"生成第 {target_beat.scene_index:02d} 镜配音 ({loudness.duration_sec:.1f}s)"
            ),
        )
        updated_ep, new_rev, all_revs = self.dag_store.update_beat(
            episode_id,
            beat_id,
            patch,
            pi_entry_id=pi_entry_id,
        )
        refreshed_beat = next(b for b in updated_ep.beats if b.beat_id == beat_id)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        outcome = BeatSynthesisOutcome(
            episode_id=episode_id,
            beat_id=beat_id,
            scene_index=refreshed_beat.scene_index,
            voice_id=req.voice_id,
            tone_tag=effective_tone,
            pace_preset=eff_pace,
            provider_tier=resolved_tier,
            provider_used=provider_used,
            audio_sha256=cas_key,
            audio_url=audio_url,
            cache_hit=cache_hit,
            loudness=loudness,
            alignment=alignment,
            timecode=refreshed_beat.timecode,
            duration_sec=refreshed_beat.duration_sec,
            effective_speaking_cps=loudness.effective_speaking_cps,
            synthesis_ms=elapsed_ms,
        )
        return BeatSynthesisResponse(
            outcome=outcome,
            episode_detail=EpisodeDetailResponse(
                episode=updated_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

    def synthesize_episode(
        self,
        episode_id: str,
        req: EpisodeSynthesizeAllRequest,
        *,
        pi_entry_id: str | None = None,
    ) -> EpisodeSynthesisResponse:
        """Synthesize all beats in an episode, reusing 100% of unchanged CAS blobs and committing one rippled snapshot."""
        episode, _ = self.dag_store.get_episode(episode_id)
        resolved_tier = self.resolve_effective_tier(req.provider_tier)
        eff_pace = req.pace_preset or episode.pace_preset or "punchy_1.2x"

        updated_beats: list[Beat] = []
        raw_outcomes: list[tuple[BeatSynthesisOutcome, Beat]] = []
        cache_hits = 0

        for beat in episode.beats:
            t_b = time.perf_counter()
            tone = (beat.voice_mood or "平实算账").strip()
            cas_key, _, cache_hit, provider_used, eff_tier, loudness, alignment = (
                self.synthesize_capsule_to_cas(
                    spoken_text=beat.spoken_text,
                    pause_cues=beat.pause_cues,
                    voice_id=req.voice_id,
                    tone_tag=tone,
                    pace_preset=eff_pace,
                    provider_tier=req.provider_tier,
                    cloud_adapter=req.cloud_adapter,
                    prefer_flash=req.prefer_flash,
                    run_alignment=req.run_alignment,
                )
            )
            if cache_hit:
                cache_hits += 1
            resolved_tier = eff_tier
            audio_url = f"/api/v1/audio/cas/{cas_key}"
            next_beat = beat.model_copy(
                update={
                    "duration_sec": round(loudness.duration_sec, 2),
                    "voice_id": req.voice_id,
                    "voice_mood": tone,
                    "pace_preset": eff_pace,
                    "effective_speaking_cps": loudness.effective_speaking_cps,
                    "audio_sha256": cas_key,
                    "audio_url": audio_url,
                    "audio_provider": provider_used,
                    "audio_tier": eff_tier,
                    "measured_lufs": loudness.integrated_lufs,
                    "true_peak_dbfs": loudness.true_peak_dbfs,
                    "word_timestamps": alignment.words,
                }
            )
            updated_beats.append(next_beat)
            ms = round((time.perf_counter() - t_b) * 1000.0, 2)
            raw_outcomes.append(
                (
                    BeatSynthesisOutcome(
                        episode_id=episode_id,
                        beat_id=beat.beat_id,
                        scene_index=beat.scene_index,
                        voice_id=req.voice_id,
                        tone_tag=tone,
                        pace_preset=eff_pace,
                        provider_tier=eff_tier,
                        provider_used=provider_used,
                        audio_sha256=cas_key,
                        audio_url=audio_url,
                        cache_hit=cache_hit,
                        loudness=loudness,
                        alignment=alignment,
                        timecode=beat.timecode,
                        duration_sec=next_beat.duration_sec,
                        effective_speaking_cps=loudness.effective_speaking_cps,
                        synthesis_ms=ms,
                    ),
                    next_beat,
                )
            )

        total = len(episode.beats)
        synth_count = total - cache_hits
        summary = f"全片配音同步完成（新合成 {synth_count} 镜 · 命中缓存 {cache_hits} 镜）"
        draft_snapshot = episode.model_copy(update={"beats": updated_beats, "pace_preset": eff_pace})
        committed_ep, new_rev, all_revs = self.dag_store.commit_snapshot(
            draft_snapshot,
            summary=summary,
            pi_entry_id=pi_entry_id,
        )

        # Backfill rippled timecodes onto outcomes
        beat_by_id = {b.beat_id: b for b in committed_ep.beats}
        final_outcomes = [
            out.model_copy(
                update={
                    "timecode": beat_by_id[b.beat_id].timecode,
                    "scene_index": beat_by_id[b.beat_id].scene_index,
                    "duration_sec": beat_by_id[b.beat_id].duration_sec,
                }
            )
            for out, b in raw_outcomes
        ]
        hit_rate = round(cache_hits / float(max(1, total)), 4)
        total_dur = round(sum(b.duration_sec for b in committed_ep.beats), 2)

        return EpisodeSynthesisResponse(
            episode_id=episode_id,
            voice_id=req.voice_id,
            provider_tier=resolved_tier,
            total_beats=total,
            cache_hits=cache_hits,
            synthesized_count=synth_count,
            cache_hit_rate=hit_rate,
            total_duration_sec=total_dur,
            outcomes=final_outcomes,
            episode_detail=EpisodeDetailResponse(
                episode=committed_ep,
                current_revision=new_rev,
                revisions=all_revs,
            ),
        )

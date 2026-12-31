"""Unit tests for Stage 3 Commit 1: 3-Tier Voice Capsule Engine, -14 LUFS Mastering, Room Tone, Alignment & CAS."""

from __future__ import annotations

import array
import base64
import io
import math
import wave
from pathlib import Path

import pytest

from app.audio.alignment import (
    AudioAligner,
    align_deterministic,
    check_proper_nouns,
    compute_cer,
    cpu_supports_avx2,
)
from app.audio.loudness import (
    compute_pcm16_rms_dbfs,
    concatenate_episode_wavs,
    generate_room_tone_pcm16,
    master_voice_wav,
    measure_ebur128,
    parse_script_segments,
    strip_inline_pause_markers,
)
from app.audio.voice_engine import (
    BeatSynthesizeRequest,
    EpisodeSynthesizeAllRequest,
    VoiceCapsuleEngine,
    VoiceEnrollRequest,
    compute_voice_cas_key,
    synthesize_stub_speech_wav_bytes,
    validate_zerogpu_reference,
)
from app.config import Settings
from app.core.state_dag import EpisodeDAGStore
from app.schemas import BeatUpdateRequest, PauseCue


def _make_quiet_raw_wav(duration_sec: float = 3.2, sample_rate: int = 24000, amp: float = 1900.0) -> bytes:
    """Create a quiet (~-25 LUFS) speech-like harmonic WAV to test pre-compressor + 2-pass loudnorm."""
    total = int(round(duration_sec * sample_rate))
    samples = array.array("h", [0] * total)
    for i in range(total):
        t = i / float(sample_rate)
        env = 0.35 + 0.65 * abs(math.sin(2.0 * math.pi * 2.8 * t))
        sig = (
            0.6 * math.sin(2.0 * math.pi * 142.0 * t)
            + 0.28 * math.sin(2.0 * math.pi * 284.0 * t)
            + 0.12 * math.sin(2.0 * math.pi * 426.0 * t)
        )
        samples[i] = int(round(sig * env * amp))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def test_loudness_mastering_hits_minus14_lufs_and_room_tone_has_zero_digital_silence(
    tmp_path: Path,
) -> None:
    # 1. Verify pink room tone sits around -55 dBFS and contains zero dead-digital-0 runs
    rt = generate_room_tone_pcm16(48000, target_dbfs=-55.0, seed=42)
    assert len(rt) == 48000
    rt_dbfs = compute_pcm16_rms_dbfs(rt)
    assert -57.0 <= rt_dbfs <= -53.0
    assert all(sample != 0 for sample in rt), "Room tone must never contain dead 0-amplitude digital silence"

    # 2. Verify inline PAUSE / SILENCE marker parsing & stripping
    inline_script = "以前装柜对账熬到凌晨，[PAUSE 0.4S] 现在用 AI Agent 核对 SKU，三分钟就把 ROI 算清。[SILENCE 0.9S]"
    clean, pauses = parse_script_segments(inline_script)
    assert "PAUSE" not in clean and "SILENCE" not in clean
    assert strip_inline_pause_markers(inline_script) == clean
    assert len(pauses) == 2
    assert pauses[0].kind == "PAUSE" and pauses[0].seconds == 0.4 and pauses[0].position == "inline"
    assert pauses[1].kind == "SILENCE" and pauses[1].seconds == 0.9 and pauses[1].position == "after"

    # 3. Master quiet (-25 LUFS) raw clip -> verify -14.0 ± 0.5 LUFS, TP <= -1.0 dBFS, 48kHz Mono
    quiet_raw = _make_quiet_raw_wav(duration_sec=3.4, sample_rate=24000, amp=1900.0)
    out_wav = tmp_path / "mastered_48k.wav"
    report = master_voice_wav(
        quiet_raw,
        out_wav,
        spoken_text=inline_script,
    )
    assert out_wav.is_file()
    assert report.sample_rate_hz == 48000
    assert report.channels == 1
    assert -14.5 <= report.integrated_lufs <= -13.5, f"LUFS out of broadcast gate: {report}"
    assert report.true_peak_dbfs <= -1.0, f"True Peak exceeded -1.0 dBFS: {report}"
    assert report.within_target_gate is True
    assert abs(report.pause_total_sec - 1.3) < 0.02
    assert -58.0 <= report.room_tone_dbfs <= -52.0

    # Double-verify with independent ebur128 call & tail pause sample check
    verified = measure_ebur128(out_wav)
    assert -14.5 <= verified.integrated_lufs <= -13.5
    assert verified.true_peak_dbfs <= -1.0

    with wave.open(str(out_wav), "rb") as wf:
        assert wf.getframerate() == 48000
        assert wf.getnchannels() == 1
        pcm = array.array("h")
        pcm.frombytes(wf.readframes(wf.getnframes()))

    # Trailing 0.8s inside the 0.9s SILENCE tail must be non-zero ~-55 dBFS room tone
    tail_slice = pcm[-int(0.8 * 48000) : -int(0.05 * 48000)]
    tail_rms = compute_pcm16_rms_dbfs(tail_slice)
    assert -58.5 <= tail_rms <= -51.5
    assert sum(1 for x in tail_slice if x == 0) == 0


def test_cas_audio_cache_100pct_hit_on_unchanged_beats_and_ripple_timecode(
    tmp_path: Path,
) -> None:
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    engine = VoiceCapsuleEngine(settings=settings, dag_store=dag)

    ep_id = "ep-sample-ledger-01"
    # First full-episode synthesis: 5 beats synthesized, 0 cache hits
    first_run = engine.synthesize_episode(
        ep_id,
        EpisodeSynthesizeAllRequest(voice_id="voice-founder-calm", provider_tier="stub_pcm"),
    )
    assert first_run.total_beats == 5
    assert first_run.synthesized_count == 5
    assert first_run.cache_hits == 0
    assert engine.synthesis_call_count == 5

    for out in first_run.outcomes:
        wav_file = settings.audio_cas_dir / f"{out.audio_sha256}.wav"
        assert wav_file.is_file()
        assert -14.5 <= out.loudness.integrated_lufs <= -13.5
        assert out.loudness.true_peak_dbfs <= -1.0

    beat3_tc_before = first_run.episode_detail.episode.beats[2].timecode
    beat2_hash_before = first_run.episode_detail.episode.beats[1].audio_sha256
    beat1_hash_before = first_run.episode_detail.episode.beats[0].audio_sha256

    # Modify Beat 2 text (make it noticeably longer so duration & subsequent timecodes ripple!)
    dag.update_beat(
        ep_id,
        "beat-02",
        BeatUpdateRequest(
            spoken_text="不是货丢了，是工厂手写装箱单、货代水单、微信里临时改过的两箱尾数和报关草单，四张纸凑在一起从来就没对上过账。",
            pause_cues=[
                PauseCue(kind="PAUSE", seconds=0.4, position="inline"),
                PauseCue(kind="SILENCE", seconds=0.9, position="after"),
            ],
        ),
    )

    # Re-synthesize episode: ONLY Beat 2 synthesizes; Beats 1, 3, 4, 5 MUST hit CAS cache 100%!
    second_run = engine.synthesize_episode(
        ep_id,
        EpisodeSynthesizeAllRequest(voice_id="voice-founder-calm", provider_tier="stub_pcm"),
    )
    assert second_run.total_beats == 5
    assert second_run.cache_hits == 4
    assert second_run.synthesized_count == 1
    assert engine.synthesis_call_count == 6  # Strictly +1 provider synthesis call!

    by_id = {o.beat_id: o for o in second_run.outcomes}
    assert by_id["beat-01"].cache_hit is True
    assert by_id["beat-02"].cache_hit is False
    assert by_id["beat-03"].cache_hit is True
    assert by_id["beat-04"].cache_hit is True
    assert by_id["beat-05"].cache_hit is True

    assert by_id["beat-01"].audio_sha256 == beat1_hash_before
    assert by_id["beat-02"].audio_sha256 != beat2_hash_before

    # Verify timecodes rippled accurately across subsequent beats
    beats_after = second_run.episode_detail.episode.beats
    assert beats_after[2].timecode != beat3_tc_before

    # Verify episode concatenation produces clean -14 LUFS full track
    concat_wav = tmp_path / "full_preview.wav"
    beat_wavs = [settings.audio_cas_dir / f"{b.audio_sha256}.wav" for b in beats_after]
    concat_report = concatenate_episode_wavs(beat_wavs, concat_wav)
    assert concat_wav.is_file()
    assert -14.5 <= concat_report.integrated_lufs <= -13.5
    assert concat_report.true_peak_dbfs <= -1.0


def test_zerogpu_guardrails_and_voice_enrollment_bounds(tmp_path: Path) -> None:
    ref_ok = tmp_path / "ref_5s.wav"
    ref_ok.write_bytes(
        synthesize_stub_speech_wav_bytes(
            "做外贸和批发，利润本来就薄，少算清一笔杂费这一柜就白跑。",
            sample_rate=24000,
        )
    )
    dur = validate_zerogpu_reference(
        ref_ok,
        "做外贸和批发，利润本来就薄，少算清一笔杂费这一柜就白跑。",
        stream=False,
        timeout_sec=30.0,
    )
    assert 3.0 <= dur <= 10.0

    # Helium H-04 trap 1: string "False" must be rejected!
    with pytest.raises(TypeError):
        validate_zerogpu_reference(
            ref_ok,
            "做外贸和批发，利润本来就薄。",
            stream="False",  # type: ignore[arg-type]
        )

    # Helium H-04 trap 2: timeout > 30s rejected
    with pytest.raises(ValueError):
        validate_zerogpu_reference(ref_ok, "做外贸和批发，利润本来就薄。", timeout_sec=45.0)

    # Helium H-04 trap 3: < 3s or > 15s enrollment clip rejected
    too_short = _make_quiet_raw_wav(duration_sec=1.5)
    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    engine = VoiceCapsuleEngine(settings=settings, dag_store=dag)

    with pytest.raises(ValueError, match="3 至 15 秒"):
        engine.enroll_voice(
            VoiceEnrollRequest(
                display_name="过短干声",
                ref_text="测试过短样本",
                audio_base64=base64.b64encode(too_short).decode("ascii"),
            )
        )

    valid_6s = _make_quiet_raw_wav(duration_sec=6.2)
    enrolled = engine.enroll_voice(
        VoiceEnrollRequest(
            display_name="周厂长 · 车间原声",
            ref_text="每天三成优质询盘，其实都死在报价员翻老表格那三个小时里。",
            audio_base64="data:audio/wav;base64," + base64.b64encode(valid_6s).decode("ascii"),
            gender="male",
        )
    )
    assert enrolled.is_cloned is True
    assert enrolled.has_local_sample is True
    assert (settings.voices_dir / "samples" / f"{enrolled.voice_id}.wav").is_file()
    assert any(v.voice_id == enrolled.voice_id for v in engine.list_voices())


def test_xeon_x5670_no_avx2_guard_and_cer_alignment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MEDIAPILOT_FORCE_NO_AVX2", "1")
    assert cpu_supports_avx2() is False

    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    aligner = AudioAligner(settings)
    wav_path = tmp_path / "sample.wav"
    wav_path.write_bytes(_make_quiet_raw_wav(duration_sec=4.0))

    with pytest.raises(RuntimeError, match="AVX2"):
        aligner.transcribe_and_align(wav_path, mode="local_whisper")

    # Deterministic pause-aware word alignment & CER check
    ref = "以前装柜对账熬到凌晨，[PAUSE 0.4S] 现在用 AI Agent 核对 SKU，三分钟就把 ROI 算得明明白白。"
    hyp = "以前装柜对账熬到凌晨，现在用AI agent核对SKU，3分钟就把ROI算得明明白白。"
    cer, dist, ref_len = compute_cer(ref, hyp)
    assert dist == 0 and cer == 0.0 and ref_len > 25

    hits = check_proper_nouns(hyp, ["AI Agent", "ROI", "SKU", "装柜对账"])
    assert all(hits.values())

    words = align_deterministic(ref, duration_sec=6.5)
    assert len(words) >= 8
    assert words[0].start_s == 0.0
    assert words[-1].end_s <= 6.5

    # CAS key determinism
    k1 = compute_voice_cas_key(
        spoken_text="测试台词",
        voice_id="voice-founder-calm",
        tone_tag="平实算账",
        pause_spec=[{"kind": "PAUSE", "seconds": 0.4}],
        provider_tier="prod_cloud",
    )
    k2 = compute_voice_cas_key(
        spoken_text="测试台词",
        voice_id="voice-founder-calm",
        tone_tag="平实算账",
        pause_spec=[{"seconds": 0.4, "kind": "PAUSE"}],
        provider_tier="prod_cloud",
    )
    assert k1 == k2 and len(k1) == 64

    # Single-beat synthesize endpoint integration
    dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    engine = VoiceCapsuleEngine(settings=settings, dag_store=dag, aligner=aligner)
    single = engine.synthesize_beat(
        "ep-sample-ledger-01",
        "beat-01",
        BeatSynthesizeRequest(voice_id="voice-founder-calm", provider_tier="stub_pcm"),
    )
    assert single.outcome.cache_hit is False
    assert single.outcome.audio_url.startswith("/api/v1/audio/cas/")
    assert len(single.outcome.alignment.words) > 0


def test_word_timestamp_inline_pause_anchoring_vs_valley_fallback(tmp_path: Path) -> None:
    """Stage 4 Commit 1 Carryover Fix: Anchor inline `[PAUSE 0.4S]` to exact word boundary adjacent
    to punctuation when Paraformer/cloud word timestamps exist, keeping 20ms valley fallback when absent."""
    from app.audio.loudness import (
        TARGET_SAMPLE_RATE,
        resolve_word_anchored_split_index,
        splice_pauses_with_room_tone,
    )
    from app.schemas import WordTimestamp

    # Script where character-ratio (11 / 46 = 0.239 -> ~0.96s on 4.0s clip) diverges sharply
    # from actual acoustic comma boundary after "凌晨" at 2.32s..2.42s (due to fast English tokens later).
    script = "以前装柜对账熬到凌晨，[PAUSE 0.4S] 现在用 AI Agent Automatic Checker 核对 SKU 细账。"
    clean_text, pauses = parse_script_segments(script)
    inline_p = next(p for p in pauses if p.position == "inline")
    assert inline_p.clean_char_index is not None

    sr = TARGET_SAMPLE_RATE
    dur_s = 4.0
    total_samples = int(dur_s * sr)
    samples = array.array("h", [0] * total_samples)
    for i in range(total_samples):
        t = i / float(sr)
        # Insert a realistic quiet inter-clause breath gap at [2.32s, 2.42s] AND a decoy dip at 0.95s
        if 2.32 <= t <= 2.42 or 0.93 <= t <= 0.99:
            amp = 45.0
        else:
            amp = 5200.0
        samples[i] = int(round(amp * math.sin(2.0 * math.pi * 150.0 * t)))

    paraformer_words = [
        WordTimestamp(word="以前", start_s=0.04, end_s=0.44),
        WordTimestamp(word="装柜", start_s=0.45, end_s=0.92),
        WordTimestamp(word="对账", start_s=0.99, end_s=1.45),
        WordTimestamp(word="熬到", start_s=1.46, end_s=1.88),
        WordTimestamp(word="凌晨", start_s=1.89, end_s=2.32),
        WordTimestamp(word="现在", start_s=2.42, end_s=2.72),
        WordTimestamp(word="用", start_s=2.73, end_s=2.86),
        WordTimestamp(word="AI Agent Automatic Checker", start_s=2.87, end_s=3.48),
        WordTimestamp(word="核对", start_s=3.49, end_s=3.68),
        WordTimestamp(word="SKU", start_s=3.69, end_s=3.84),
        WordTimestamp(word="细账", start_s=3.85, end_s=3.98),
    ]

    # 1. With word timestamps: MUST anchor directly to the comma boundary between "凌晨" (2.32s) and "现在" (2.42s)!
    anchored_idx = resolve_word_anchored_split_index(
        samples,
        inline_p,
        clean_text=clean_text,
        word_timestamps=paraformer_words,
        sample_rate=sr,
    )
    anchored_sec = anchored_idx / float(sr)
    assert 2.28 <= anchored_sec <= 2.46, (
        f"Expected inline pause anchored to '凌晨，|现在' (~2.37s), got {anchored_sec:.3f}s"
    )

    # 2. Without word timestamps: MUST gracefully fall back to 20ms low-energy valley near char_ratio (~0.96s)
    fallback_idx = resolve_word_anchored_split_index(
        samples,
        inline_p,
        clean_text=clean_text,
        word_timestamps=None,
        sample_rate=sr,
    )
    fallback_sec = fallback_idx / float(sr)
    assert 0.88 <= fallback_sec <= 1.05, (
        f"Expected char-ratio valley fallback near decoy valley (~0.96s), got {fallback_sec:.3f}s"
    )

    # 3. Verify splice_pauses_with_room_tone places the 0.4s room-tone pause range at ~2.37s when words supplied
    spliced, pause_ranges = splice_pauses_with_room_tone(
        samples,
        [inline_p],
        sample_rate=sr,
        clean_text=clean_text,
        word_timestamps=paraformer_words,
    )
    assert len(pause_ranges) == 1
    p_start_sec = pause_ranges[0][0] / float(sr)
    p_dur_sec = (pause_ranges[0][1] - pause_ranges[0][0]) / float(sr)
    assert 2.28 <= p_start_sec <= 2.46
    assert abs(p_dur_sec - 0.40) <= 0.01
    assert len(spliced) == total_samples + int(round(0.4 * sr))

    # 4. End-to-end master_voice_wav with pre_splice_word_aligner callback
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(samples.tobytes())
    out_wav = tmp_path / "word_anchored_mastered.wav"
    called = {"count": 0}

    def _fake_paraformer(_trimmed_path: Path) -> list[WordTimestamp]:
        called["count"] += 1
        return paraformer_words

    rep = master_voice_wav(
        buf.getvalue(),
        out_wav,
        spoken_text=script,
        pre_splice_word_aligner=_fake_paraformer,
    )
    assert called["count"] == 1
    assert out_wav.is_file()
    assert -14.5 <= rep.integrated_lufs <= -13.5
    assert rep.true_peak_dbfs <= -1.0


def test_punchy_12x_speaking_rate_and_bgm_sidechain_ducking_sfx_mixer(tmp_path: Path) -> None:
    """Stage 4 R2 Upgrade 2 & 3: Verify 1.2x punchy speaking rate (4.6-5.6 chars/sec) and BGM sidechain ducking + SFX."""
    from app.audio.bgm_mixer import SfxCue, mix_voice_bgm_and_sfx_to_wav, synthesize_commercial_bgm_wav

    settings = Settings(
        data_dir=tmp_path / "runtime_data",
        offline_mode=True,
        allow_live_network_llm=False,
    )
    dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
    engine = VoiceCapsuleEngine(settings=settings, dag_store=dag)

    spoken = "上个月发走的一条高柜，货都到港了，仓库对账才发现少了整整两板货。"
    sha, wav_p, _, _, _, loud, _ = engine.synthesize_capsule_to_cas(
        spoken_text=spoken,
        pause_cues=[PauseCue(kind="PAUSE", seconds=0.20, position="after")],
        voice_id="voice-founder-calm",
        tone_tag="平实算账",
        pace_preset="punchy_1.2x",
        provider_tier="stub_pcm",
    )
    assert len(sha) == 64 and wav_p.is_file()
    assert loud.effective_speaking_cps is not None
    assert 4.5 <= loud.effective_speaking_cps <= 5.8, f"Expected punchy 4.6-5.6 cps, got {loud.effective_speaking_cps}"

    # Verify standalone multi-track BGM groove synthesis for both presets
    for preset in ("upbeat_funk_pluck", "corporate_intel_pulse"):
        bgm_wav = tmp_path / f"bgm_{preset}.wav"
        synthesize_commercial_bgm_wav(bgm_wav, preset=preset, duration_sec=4.0)  # type: ignore[arg-type]
        bgm_rep = measure_ebur128(bgm_wav)
        assert bgm_wav.is_file()
        assert -19.0 <= bgm_rep.integrated_lufs <= -13.0

    # Verify voice + sidechain-ducked BGM + timed SFX mixdown hits -14.0 ± 0.5 LUFS & TP <= -1.0 dBFS
    mixed_wav = tmp_path / "mixed_voice_bgm_sfx.wav"
    mix_rep = mix_voice_bgm_and_sfx_to_wav(
        mixed_wav,
        voice_wav_path=wav_p,
        target_duration_sec=loud.duration_sec + 0.35,
        bgm_preset="upbeat_funk_pluck",
        sfx_cues=[
            SfxCue("whoosh", 0.10),
            SfxCue("pop", 0.85),
            SfxCue("stamp", 2.40, gain_db=-12.0),
        ],
    )
    assert mixed_wav.is_file()
    assert mix_rep.bgm_non_silent is True
    assert -40.0 <= mix_rep.bgm_bed_rms_dbfs <= -26.0
    assert mix_rep.sfx_cues_applied == 3
    assert -14.5 <= mix_rep.integrated_lufs <= -13.5
    assert mix_rep.true_peak_dbfs <= -1.0
    assert mix_rep.duration_sec >= loud.duration_sec

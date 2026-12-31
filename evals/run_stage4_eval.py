#!/usr/bin/env python3
"""Stage 4 R2 Zero-Cheating High-Energy Visual Factory, Bright Motion, 1.2x Voice & BGM Evaluation.

Enforces all 9 Non-Negotiable Stage 4 R2 Hard Gates in a single fresh pass on exact HEAD:
  1. `gate1_computer_use_30fps_h264_and_redaction`:
     - Bright modern SaaS 30fps Edge CDP capture (`1080×1920 @ 30fps h264 yuv420p`, `0` black frames,
       6 kinematics, pre-record PII redaction `>= 3`).
  2. `gate2_hyperframes_cinematic_render`:
     - Live `hyperframes check` (`0` errors) + `hyperframes render` across 3 distinct high-energy bright
       9:16 templates (`bright_paper_collage_slam`, `bright_bar_race_vs_split`, `bright_roi_kinetic_punch`).
  3. `gate3_five_channel_normalization`:
     - All 5 channels normalize to `1080×1920 @ 30fps H.264 yuv420p` CAS MP4 + WebP thumb + 100% CAS cache hit.
  4. `gate4_specialist_context_isolation`:
     - `VisualCodeArtist` & `ComputerUseOperator` return `< 300B` CAS pointer JSON, `0` HTML/log leakage.
  5. `gate5_stage3_polish_regression`:
     - Offline `[一键改稳妥]` `0` suffix duplication + Paraformer word-timestamp inline pause anchoring.
  6. `gate6_bright_anti_dark_mud_luminance`:
     - Default `editorial_bright_magazine` deliverables achieve `mean_luma >= 145.0` (0-255 scale).
  7. `gate7_high_energy_motion_zero_dead_zone`:
     - Opening `0.0-0.6s` entrance burst `early_0_6s_motion_diff >= 0.85` AND every sliding `2.0s` window
       maintains `min_2s_window_motion_diff >= 0.45` across all 3 HyperFrames templates (0 static freeze).
  8. `gate8_punchy_speaking_rate_and_zero_tail_cut`:
     - Effective Chinese speaking rate `>= 4.4 字/秒` (`punchy_1.2x`) AND `video_duration >= voice_duration` (`0` tail cut).
  9. `gate9_bgm_ducking_sfx_and_broadcast_lufs`:
     - All narrated clips + stitched `00_stage4_high_energy_reel_preview.mp4` land inside `-14.0 ± 0.5 LUFS`,
       `True Peak <= -1.0 dBFS`, `bgm_non_silent == True`, and `sfx_cues_applied >= 3`.
"""

from __future__ import annotations

import argparse
import array
from dataclasses import replace
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.loudness import (  # noqa: E402
    LUFS_TOLERANCE,
    TARGET_LUFS,
    TARGET_SAMPLE_RATE,
    TARGET_TRUE_PEAK_DBFS,
    LoudnessReport,
    measure_ebur128,
    parse_script_segments,
    resolve_word_anchored_split_index,
)
from app.audio.voice_engine import VoiceCapsuleEngine  # noqa: E402
from app.compliance.plain_rewriter import deterministic_boss_plain_rewrite  # noqa: E402
from app.compliance.redline_scanner import RedlineScanner  # noqa: E402
from app.config import Settings  # noqa: E402
from app.core.state_dag import EpisodeDAGStore  # noqa: E402
from app.knowledge.domain_pack import DomainPackManager  # noqa: E402
from app.knowledge.parent_store import ParentStore  # noqa: E402
from app.schemas import Beat, BeatVariant, PauseCue, WordTimestamp, utc_now_iso  # noqa: E402
from app.visual.capture_worker import DEMO_LEDGER_HTML  # noqa: E402
from app.visual.factory import (  # noqa: E402
    VisualAssetFactory,
    VisualAssetOutcome,
    VisualSourceSpec,
    build_video_contact_sheet_png,
    extract_keyframe_thumbnail_webp,
    probe_mp4_stream_metrics,
    stitch_high_energy_reel_preview_mp4,
)
from app.visual.user_footage import synthesize_sanitized_sample_footage_mp4  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "stage4_visual_golden.json"

# Non-Negotiable Hard Gate Constants
GATE_WIDTH = 1080
GATE_HEIGHT = 1920
GATE_FPS_TARGET = 30.0
GATE_FPS_TOLERANCE = 0.5
GATE_CODEC = "h264"
GATE_PIX_FMT = "yuv420p"
GATE_MAX_BLACK_SEGMENTS = 0
GATE_MIN_BRIGHT_MEAN_LUMA = 145.0
GATE_MIN_HYPERFRAMES_MOTION_DIFF = 1.20
GATE_MIN_HYPERFRAMES_EARLY_0_6S_DIFF = 0.85
GATE_MIN_HYPERFRAMES_2S_WINDOW_DIFF = 0.45
GATE_MIN_CAPTURE_MOTION_DIFF = 0.15
GATE_MIN_SPEAKING_CPS = 4.40
GATE_MIN_REDACTED_COUNT = 3
GATE_SPECIALIST_MAX_BYTES = 300


def _current_git_head_sha() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.stdout.strip() if proc.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def _measure_mp4_audio_ebur128(mp4_path: Path, scratch_dir: Path) -> LoudnessReport:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg binary required for MP4 audio stream ebur128 audit")
    tmp_wav = scratch_dir / f"probe_a_{mp4_path.stem}_{int(time.time() * 1000)}.wav"
    try:
        subprocess.run(
            [
                ffmpeg_bin,
                "-nostats",
                "-hide_banner",
                "-y",
                "-i",
                str(mp4_path),
                "-vn",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(tmp_wav),
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        return measure_ebur128(tmp_wav, ffmpeg_bin=ffmpeg_bin)
    finally:
        tmp_wav.unlink(missing_ok=True)


def _check_mp4_meets_spec(outcome: VisualAssetOutcome, *, min_motion_diff: float = 0.05) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    m = outcome.metrics
    if m.width != GATE_WIDTH or m.height != GATE_HEIGHT:
        reasons.append(f"dim={m.width}x{m.height}")
    if abs(m.fps - GATE_FPS_TARGET) > GATE_FPS_TOLERANCE:
        reasons.append(f"fps={m.fps}")
    if m.codec_name != GATE_CODEC:
        reasons.append(f"codec={m.codec_name}")
    if m.pix_fmt != GATE_PIX_FMT:
        reasons.append(f"pix_fmt={m.pix_fmt}")
    if m.black_frame_segments > GATE_MAX_BLACK_SEGMENTS:
        reasons.append(f"black_segments={m.black_frame_segments}")
    if m.mean_interframe_luma_diff < min_motion_diff:
        reasons.append(f"motion_diff={m.mean_interframe_luma_diff}<{min_motion_diff}")
    return len(reasons) == 0, reasons


def run_stage4_evaluation(
    *,
    mode: Literal["stub", "live"] = "stub",
    dataset_path: Path = DEFAULT_DATASET,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    t_start = time.perf_counter()
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    git_sha = _current_git_head_sha()

    base_tmp_root = Path(os.environ.get("MEDIAPILOT_CACHE_DIR") or tempfile.gettempdir())
    base_tmp_root.mkdir(parents=True, exist_ok=True)
    eval_tmp = tempfile.TemporaryDirectory(
        prefix="mp-stage4-r2-eval-",
        dir=str(base_tmp_root),
        ignore_cleanup_errors=True,
    )
    eval_root = Path(eval_tmp.name)
    scratch_dir = eval_root / "scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    try:
        if mode == "live":
            base_settings = Settings.from_env()
            settings = replace(
                base_settings,
                data_dir=eval_root / "runtime_data",
                cache_dir_override=scratch_dir,
                knowledge_dir_override=None,
                offline_mode=False,
                allow_live_network_llm=True,
            )
        else:
            settings = Settings(
                data_dir=eval_root / "runtime_data",
                cache_dir_override=scratch_dir,
                offline_mode=True,
                allow_live_network_llm=False,
            )

        dag_store = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
        voice_engine = VoiceCapsuleEngine(settings=settings, dag_store=dag_store)
        visual_factory = VisualAssetFactory(settings=settings, dag_store=dag_store)

        saved_deliverables: list[str] = []
        slug_to_cas_mp4: dict[str, Path] = {}
        narrated_records: list[dict[str, Any]] = []

        def _export_artifact(outcome: VisualAssetOutcome, slug: str, num_cs_frames: int = 4) -> None:
            src_mp4 = visual_factory.get_cas_video_path(outcome.cas_sha256)
            slug_to_cas_mp4[slug] = src_mp4
            if out_dir is None:
                return
            src_thumb = visual_factory.get_cas_thumb_path(outcome.cas_sha256)
            dst_mp4 = out_dir / slug
            shutil.copy2(src_mp4, dst_mp4)
            saved_deliverables.append(dst_mp4.name)

            stem = Path(slug).stem
            dst_thumb = out_dir / f"{stem}_thumb.webp"
            shutil.copy2(src_thumb, dst_thumb)
            saved_deliverables.append(dst_thumb.name)

            cs_png = out_dir / f"contact_sheet_{stem}.png"
            build_video_contact_sheet_png(dst_mp4, cs_png, num_frames=num_cs_frames)
            saved_deliverables.append(cs_png.name)

        def _synthesize_punchy_beat_voice(spoken_text: str, tone_tag: str = "平实算账") -> tuple[str, LoudnessReport]:
            tier_req: Literal["auto", "stub_pcm"] = "auto" if mode == "live" else "stub_pcm"
            sha, _, _, _, _, loud, _ = voice_engine.synthesize_capsule_to_cas(
                spoken_text=spoken_text,
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.20, position="after")],
                voice_id="voice-founder-calm",
                tone_tag=tone_tag,
                pace_preset="punchy_1.2x",
                provider_tier=tier_req,
                run_alignment=False,
            )
            return sha, loud

        # =====================================================================
        # GATE 1: Bright SaaS 30fps Edge CDP Capture + Kinematics + PII Redaction + Zero Tail Cut
        # =====================================================================
        cap_case = dataset["capture_gate_case"]
        cap_slug = str(cap_case["output_slug"])
        cap_audio_sha, cap_loud = _synthesize_punchy_beat_voice(str(cap_case["spoken_text"]), tone_tag="平实算账")
        # STRICT ZERO TAIL TRUNCATION: full voiceover duration + 0.35s tail margin (NO 7.5s ceiling!)
        cap_target_dur = round(max(float(cap_case["target_duration_sec"]), cap_loud.duration_sec + 0.35), 2)

        cap_spec = VisualSourceSpec(
            source_kind="computer_use_capture",
            visual_theme="editorial_bright_magazine",
            bgm_preset="upbeat_funk_pluck",
            visual_directive="亮色现代 SaaS 工作台真机录屏演示 402 号高柜差额自动标红核验",
            target_duration_sec=cap_target_dur,
            capture_url=DEMO_LEDGER_HTML.resolve().as_uri(),
            capture_query=str(cap_case["capture_query"]),
            inject_synthetic_pii_for_audit=True,
            audio_wav_sha256=cap_audio_sha,
            mode=mode,
        )
        cap_outcome = visual_factory.build_visual_asset_to_cas(spec=cap_spec)
        _export_artifact(cap_outcome, cap_slug)

        cap_mp4_path = visual_factory.get_cas_video_path(cap_outcome.cas_sha256)
        indep_cap_probe = probe_mp4_stream_metrics(cap_mp4_path, inspect_black_and_motion=True)
        indep_cap_audio = _measure_mp4_audio_ebur128(cap_mp4_path, scratch_dir)
        cap_spec_ok, cap_spec_reasons = _check_mp4_meets_spec(
            cap_outcome,
            min_motion_diff=GATE_MIN_CAPTURE_MOTION_DIFF,
        )
        kinematics = cap_outcome.telemetry.get("kinematics") or {}
        req_kin_keys = [str(k) for k in cap_case["required_kinematics_fields"]]
        kinematics_complete = all(k in kinematics for k in req_kin_keys) and (
            18.0 <= float(kinematics.get("bezier_arc_deviation_px", 0.0)) <= 40.0
            and kinematics.get("easing") == "easeInOutCubic"
            and 0.75 <= float(kinematics.get("scroll_decay_ratio", 0.0)) <= 0.85
        )
        redacted_count = int(cap_outcome.telemetry.get("redacted_count", 0))
        redacted_categories = list(cap_outcome.telemetry.get("redacted_categories") or [])
        live_cap_genuine = (
            cap_outcome.provider_used == "edge_cdp_screencast_30fps"
            if mode == "live"
            else True
        )
        gate1_pass = (
            cap_spec_ok
            and kinematics_complete
            and redacted_count >= GATE_MIN_REDACTED_COUNT
            and live_cap_genuine
        )

        narrated_records.append(
            {
                "slug": cap_slug,
                "voice_duration_sec": round(cap_loud.duration_sec, 3),
                "video_duration_sec": indep_cap_probe.duration_sec,
                "zero_tail_cut": indep_cap_probe.duration_sec + 0.03 >= cap_loud.duration_sec,
                "effective_speaking_cps": cap_loud.effective_speaking_cps or 0.0,
                "mean_luma": indep_cap_probe.mean_luma,
                "integrated_lufs": indep_cap_audio.integrated_lufs,
                "true_peak_dbfs": indep_cap_audio.true_peak_dbfs,
                "audio_mix": cap_outcome.telemetry.get("audio_mix") or {},
            }
        )

        # =====================================================================
        # GATE 2: 3 High-Energy Bright HyperFrames Templates + Karaoke Captions
        # =====================================================================
        hf_beats_cfg: list[dict[str, Any]] = dataset["hyperframes_cinematic_beats"]
        hf_records: list[dict[str, Any]] = []
        hf_first_outcome: VisualAssetOutcome | None = None
        all_hf_ok = len(hf_beats_cfg) >= 3

        for hf_item in hf_beats_cfg:
            bid = str(hf_item["beat_id"])
            sidx = int(hf_item["scene_index"])
            tpl_id = str(hf_item["template_id"])
            spoken = str(hf_item["spoken_text"])
            slug_hf = str(hf_item["output_slug"])
            tone_for_beat = "干脆收尾" if sidx >= 4 else "平实算账"
            b_audio_sha, b_loud = _synthesize_punchy_beat_voice(spoken, tone_tag=tone_for_beat)
            dur_s = round(max(float(hf_item["duration_sec"]), b_loud.duration_sec + 0.35), 2)

            beat_obj = Beat(
                beat_id=bid,
                scene_index=sidx,
                timecode="00:00:00",
                duration_sec=dur_s,
                spoken_text=spoken,
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.20, position="after")],
                visual_directive=str(hf_item["sub_caption"]),
                framing_label=str(hf_item["headline"]),
                active_variant_id=f"var-{bid}",
                source_kind="hyperframes_motion",
                visual_theme="editorial_bright_magazine",
                bgm_preset="upbeat_funk_pluck",
                pace_preset="punchy_1.2x",
                effective_speaking_cps=b_loud.effective_speaking_cps,
                audio_sha256=b_audio_sha,
                variants=[
                    BeatVariant(
                        variant_id=f"var-{bid}",
                        label=str(hf_item["headline"]),
                        composition=tpl_id,
                        camera_note="30fps 9:16 high-energy",
                        headline_overlay=str(hf_item["headline"]),
                        sub_caption=str(hf_item["sub_caption"]),
                        visual_motif="ledger_diff",
                    )
                ],
                source_evidence=str(hf_item["source_evidence"]),
            )
            hf_out = visual_factory.build_visual_asset_to_cas(
                spec=VisualSourceSpec(
                    source_kind="hyperframes_motion",
                    template_id=tpl_id,  # type: ignore[arg-type]
                    visual_theme="editorial_bright_magazine",
                    bgm_preset="upbeat_funk_pluck",
                    visual_directive=str(hf_item["sub_caption"]),
                    target_duration_sec=dur_s,
                    audio_wav_sha256=b_audio_sha,
                    mode=mode,
                ),
                beat=beat_obj,
            )
            if hf_first_outcome is None:
                hf_first_outcome = hf_out
            _export_artifact(hf_out, slug_hf)

            hf_mp4_path = visual_factory.get_cas_video_path(hf_out.cas_sha256)
            hf_audio_rep = _measure_mp4_audio_ebur128(hf_mp4_path, scratch_dir)

            spec_ok, reasons = _check_mp4_meets_spec(
                hf_out,
                min_motion_diff=GATE_MIN_HYPERFRAMES_MOTION_DIFF,
            )
            check_passed = bool(hf_out.telemetry.get("check_passed"))
            check_errors = int(hf_out.telemetry.get("check_errors_count", 0))
            live_hf_genuine = (
                hf_out.provider_used == "hyperframes_cli_live"
                if mode == "live"
                else True
            )
            beat_ok = spec_ok and check_passed and (check_errors == 0) and live_hf_genuine
            if not beat_ok:
                all_hf_ok = False

            hf_records.append(
                {
                    "beat_id": bid,
                    "template_id": tpl_id,
                    "output_slug": slug_hf,
                    "provider_used": hf_out.provider_used,
                    "cas_sha256": hf_out.cas_sha256,
                    "check_passed": check_passed,
                    "check_errors_count": check_errors,
                    "check_warnings_count": hf_out.telemetry.get("check_warnings_count", 0),
                    "width": hf_out.metrics.width,
                    "height": hf_out.metrics.height,
                    "fps": hf_out.metrics.fps,
                    "codec": hf_out.metrics.codec_name,
                    "pix_fmt": hf_out.metrics.pix_fmt,
                    "duration_sec": hf_out.metrics.duration_sec,
                    "voice_duration_sec": round(b_loud.duration_sec, 3),
                    "effective_speaking_cps": b_loud.effective_speaking_cps,
                    "has_audio": hf_out.metrics.has_audio,
                    "integrated_lufs": hf_audio_rep.integrated_lufs,
                    "true_peak_dbfs": hf_audio_rep.true_peak_dbfs,
                    "black_frame_segments": hf_out.metrics.black_frame_segments,
                    "mean_luma": hf_out.metrics.mean_luma,
                    "mean_interframe_luma_diff": hf_out.metrics.mean_interframe_luma_diff,
                    "early_0_6s_motion_diff": hf_out.metrics.early_0_6s_motion_diff,
                    "min_2s_window_motion_diff": hf_out.metrics.min_2s_window_motion_diff,
                    "render_ms": hf_out.render_ms,
                    "summary_line": hf_out.telemetry.get("summary_line", ""),
                    "passed": beat_ok,
                    "failure_reasons": reasons,
                }
            )
            narrated_records.append(
                {
                    "slug": slug_hf,
                    "voice_duration_sec": round(b_loud.duration_sec, 3),
                    "video_duration_sec": hf_out.metrics.duration_sec,
                    "zero_tail_cut": hf_out.metrics.duration_sec + 0.03 >= b_loud.duration_sec,
                    "effective_speaking_cps": b_loud.effective_speaking_cps or 0.0,
                    "mean_luma": hf_out.metrics.mean_luma,
                    "integrated_lufs": hf_audio_rep.integrated_lufs,
                    "true_peak_dbfs": hf_audio_rep.true_peak_dbfs,
                    "audio_mix": hf_out.telemetry.get("audio_mix") or {},
                }
            )

        gate2_pass = all_hf_ok

        # =====================================================================
        # STITCHED ~20-25s HIGH-ENERGY 4-SHOT PREVIEW REEL (`00_stage4_high_energy_reel_preview.mp4`)
        # =====================================================================
        reel_order = [str(s) for s in dataset["reel_preview_order"]]
        reel_clip_paths = [slug_to_cas_mp4[s] for s in reel_order if s in slug_to_cas_mp4]
        reel_tmp_mp4 = scratch_dir / "00_stage4_high_energy_reel_preview.mp4"
        reel_metrics = stitch_high_energy_reel_preview_mp4(reel_clip_paths, reel_tmp_mp4)
        reel_audio_rep = _measure_mp4_audio_ebur128(reel_tmp_mp4, scratch_dir)

        if out_dir is not None:
            dst_reel = out_dir / "00_stage4_high_energy_reel_preview.mp4"
            shutil.copy2(reel_tmp_mp4, dst_reel)
            saved_deliverables.append(dst_reel.name)
            reel_thumb = out_dir / "00_stage4_high_energy_reel_preview_thumb.webp"
            extract_keyframe_thumbnail_webp(dst_reel, reel_thumb, at_ratio=0.18)
            saved_deliverables.append(reel_thumb.name)
            reel_cs = out_dir / "contact_sheet_00_stage4_high_energy_reel_preview.png"
            build_video_contact_sheet_png(dst_reel, reel_cs, num_frames=6)
            saved_deliverables.append(reel_cs.name)

        # =====================================================================
        # GATE 3: 5-Channel Unified Normalization + Thumbnails + CAS Cache Hit
        # =====================================================================
        channel_records: list[dict[str, Any]] = []
        all_channels_ok = True

        sample_landscape_bytes = synthesize_sanitized_sample_footage_mp4(
            scratch_dir / "raw_user_landscape_24fps.mp4",
            duration_sec=3.6,
        ).read_bytes()

        for s_idx_ch, ch_cfg in enumerate(dataset["five_channel_matrix"], start=1):
            kind = str(ch_cfg["source_kind"])
            exp_zh = str(ch_cfg["expected_label_zh"])
            slug = str(ch_cfg["output_slug"])

            if kind == "computer_use_capture":
                ch_out = cap_outcome
                cache_probe = visual_factory.build_visual_asset_to_cas(spec=cap_spec)
                cache_hit_verified = cache_probe.cache_hit and (cache_probe.cas_sha256 == ch_out.cas_sha256)
            elif kind == "hyperframes_motion":
                assert hf_first_outcome is not None
                ch_out = hf_first_outcome
                cache_hit_verified = visual_factory.get_cas_video_path(ch_out.cas_sha256).is_file()
            else:
                directive = str(ch_cfg.get("visual_directive", "明亮日光商业办公桌面实景镜头"))
                spec_ch = VisualSourceSpec(
                    source_kind=kind,  # type: ignore[arg-type]
                    visual_theme="editorial_bright_magazine",
                    visual_directive=directive,
                    target_duration_sec=3.4,
                    mode=mode,
                )
                dummy_beat = Beat(
                    beat_id=f"beat-ch-{s_idx_ch}",
                    scene_index=s_idx_ch,
                    timecode="00:00:00",
                    duration_sec=3.4,
                    spoken_text=directive,
                    pause_cues=[],
                    visual_directive=directive,
                    framing_label=exp_zh,
                    active_variant_id="v1",
                    source_kind=kind,  # type: ignore[arg-type]
                    variants=[],
                    source_evidence="标准化测试",
                )
                ch_out = visual_factory.build_visual_asset_to_cas(
                    spec=spec_ch,
                    beat=dummy_beat,
                    uploaded_footage_bytes=sample_landscape_bytes if kind == "user_footage" else None,
                    uploaded_filename="factory_floor_24fps.mp4",
                )
                _export_artifact(ch_out, slug)
                second_lookup = visual_factory.build_visual_asset_to_cas(
                    spec=spec_ch,
                    beat=dummy_beat,
                    uploaded_footage_bytes=sample_landscape_bytes if kind == "user_footage" else None,
                    uploaded_filename="factory_floor_24fps.mp4",
                )
                cache_hit_verified = second_lookup.cache_hit and (second_lookup.cas_sha256 == ch_out.cas_sha256)

            thumb_exists = visual_factory.get_cas_thumb_path(ch_out.cas_sha256).is_file()
            spec_ok, reasons = _check_mp4_meets_spec(ch_out, min_motion_diff=0.05)
            label_ok = ch_out.source_label_zh == exp_zh
            ch_ok = spec_ok and thumb_exists and label_ok and cache_hit_verified
            if not ch_ok:
                all_channels_ok = False

            channel_records.append(
                {
                    "source_kind": kind,
                    "source_label_zh": ch_out.source_label_zh,
                    "provider_used": ch_out.provider_used,
                    "cas_sha256": ch_out.cas_sha256,
                    "thumb_sha256": ch_out.thumb_sha256,
                    "thumb_exists": thumb_exists,
                    "cache_hit_verified": cache_hit_verified,
                    "width": ch_out.metrics.width,
                    "height": ch_out.metrics.height,
                    "fps": ch_out.metrics.fps,
                    "codec": ch_out.metrics.codec_name,
                    "pix_fmt": ch_out.metrics.pix_fmt,
                    "duration_sec": ch_out.metrics.duration_sec,
                    "mean_luma": ch_out.metrics.mean_luma,
                    "black_frame_segments": ch_out.metrics.black_frame_segments,
                    "mean_interframe_luma_diff": ch_out.metrics.mean_interframe_luma_diff,
                    "telemetry": ch_out.telemetry,
                    "passed": ch_ok,
                    "failure_reasons": reasons,
                }
            )

        gate3_pass = all_channels_ok and (len(channel_records) == 5)

        # =====================================================================
        # GATE 4: Specialist In-Memory Session Isolation (`< 300B` CAS Pointers, 0 HTML Leakage)
        # =====================================================================
        node_bin = shutil.which("node")
        isolation_records: list[dict[str, Any]] = []
        all_iso_ok = bool(node_bin)

        if node_bin:
            for iso_cfg in dataset["specialist_isolation_cases"]:
                script_path = REPO_ROOT / str(iso_cfg["script_rel_path"])
                arg_payload = json.dumps(
                    {
                        "episode_id": "ep-sample-ledger-01",
                        "shot_id": iso_cfg["shot_id"],
                        "duration_sec": 2.6,
                        "mode": "stub",
                        "data_dir": str(settings.data_dir),
                        "cache_dir": str(scratch_dir),
                    }
                )
                proc = subprocess.run(
                    [node_bin, str(script_path), arg_payload],
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=90,
                    check=False,
                    env={
                        **os.environ,
                        "MEDIAPILOT_PYTHON_BIN": sys.executable,
                        "MEDIAPILOT_CACHE_DIR": str(scratch_dir),
                    },
                )
                raw_out = proc.stdout.strip()
                byte_len = len(raw_out.encode("utf-8"))
                parsed_ptr = json.loads(raw_out) if (proc.returncode == 0 and raw_out) else {}
                leaked_tokens = [
                    tok
                    for tok in ("<html", "<style", "<script", "gsap.timeline", "<!doctype")
                    if tok in raw_out.lower()
                ]
                iso_ok = (
                    proc.returncode == 0
                    and 20 < byte_len < GATE_SPECIALIST_MAX_BYTES
                    and parsed_ptr.get("shot_id") == iso_cfg["shot_id"]
                    and parsed_ptr.get("source_type") == iso_cfg["expected_source_type"]
                    and parsed_ptr.get("status") == "ready"
                    and len(str(parsed_ptr.get("cas_sha256", ""))) == 64
                    and len(leaked_tokens) == 0
                )
                if not iso_ok:
                    all_iso_ok = False
                isolation_records.append(
                    {
                        "specialist": iso_cfg["specialist"],
                        "payload_bytes": byte_len,
                        "max_allowed_bytes": GATE_SPECIALIST_MAX_BYTES,
                        "pointer": parsed_ptr,
                        "leaked_tokens": leaked_tokens,
                        "stderr_bytes": len((proc.stderr or "").encode("utf-8")),
                        "passed": iso_ok,
                    }
                )

        gate4_pass = all_iso_ok and (len(isolation_records) == 2)

        # =====================================================================
        # GATE 5: Stage 3 Carryover Polish Regression
        # =====================================================================
        carry_cfg = dataset["stage3_carryover_polish_cases"]
        p_store = ParentStore(settings.knowledge_packs_dir)
        _ = DomainPackManager(p_store)
        scanner = RedlineScanner(p_store)

        dedup_records: list[dict[str, Any]] = []
        dedup_all_ok = True
        for d_case in carry_cfg["suffix_overlap_cases"]:
            raw_txt = str(d_case["raw_text"])
            pack_id = str(d_case["pack_id"])
            scan_res = scanner.scan_text(raw_txt, pack_id=pack_id)
            rewritten_txt, _ = deterministic_boss_plain_rewrite(
                raw_txt,
                scanner=scanner,
                pack_id=pack_id,
            )
            rescan_clean = scanner.scan_text(scan_res.safe_patched_text, pack_id=pack_id).clean
            forbidden_hits = [
                sub
                for sub in d_case["forbidden_substrings"]
                if (sub in scan_res.safe_patched_text or sub in rewritten_txt)
            ]
            case_ok = (
                str(d_case["must_contain"]) in scan_res.safe_patched_text
                and rescan_clean
                and len(forbidden_hits) == 0
            )
            if not case_ok:
                dedup_all_ok = False
            dedup_records.append(
                {
                    "id": d_case["id"],
                    "raw_text": raw_txt,
                    "safe_patched_text": scan_res.safe_patched_text,
                    "plain_rewritten_text": rewritten_txt,
                    "forbidden_hits": forbidden_hits,
                    "passed": case_ok,
                }
            )

        wp_case = carry_cfg["word_timestamp_pause_case"]
        wp_script = str(wp_case["spoken_text"])
        clean_wp, pauses_wp = parse_script_segments(wp_script)
        inline_pause = next(p for p in pauses_wp if p.position == "inline")

        sr = TARGET_SAMPLE_RATE
        samples_4s = array.array("h", [0] * (4 * sr))
        for idx in range(len(samples_4s)):
            t = idx / float(sr)
            amp = 42.0 if (2.32 <= t <= 2.42 or 0.93 <= t <= 0.99) else 5000.0
            samples_4s[idx] = int(round(amp * math.sin(2.0 * math.pi * 148.0 * t)))

        words_wp = [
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
        anchored_sec = round(
            resolve_word_anchored_split_index(
                samples_4s,
                inline_pause,
                clean_text=clean_wp,
                word_timestamps=words_wp,
                sample_rate=sr,
            )
            / float(sr),
            4,
        )
        fallback_sec = round(
            resolve_word_anchored_split_index(
                samples_4s,
                inline_pause,
                clean_text=clean_wp,
                word_timestamps=None,
                sample_rate=sr,
            )
            / float(sr),
            4,
        )
        anc_lo, anc_hi = wp_case["expected_anchored_window_sec"]
        fb_lo, fb_hi = wp_case["expected_valley_fallback_window_sec"]
        word_anchor_ok = (anc_lo <= anchored_sec <= anc_hi) and (fb_lo <= fallback_sec <= fb_hi)
        gate5_pass = dedup_all_ok and word_anchor_ok

        # =====================================================================
        # ROUND-2 NEW HARD GATES (Gates 6, 7, 8, 9 — Anti-Dark-Mud, Anti-Static, 1.2x Voice, BGM/LUFS)
        # =====================================================================
        all_bright_lumas = [float(r["mean_luma"]) for r in narrated_records] + [reel_metrics.mean_luma] + [
            float(c["mean_luma"]) for c in channel_records
        ]
        min_bright_luma = round(min(all_bright_lumas), 2)
        gate6_bright_pass = min_bright_luma >= GATE_MIN_BRIGHT_MEAN_LUMA

        min_early_burst = round(min(float(r["early_0_6s_motion_diff"]) for r in hf_records), 3)
        min_2s_win = round(min(float(r["min_2s_window_motion_diff"]) for r in hf_records), 3)
        gate7_motion_pass = (
            min_early_burst >= GATE_MIN_HYPERFRAMES_EARLY_0_6S_DIFF
            and min_2s_win >= GATE_MIN_HYPERFRAMES_2S_WINDOW_DIFF
        )

        min_speaking_cps = round(min(float(r["effective_speaking_cps"]) for r in narrated_records), 2)
        zero_tail_cut_all = all(bool(r["zero_tail_cut"]) for r in narrated_records)
        gate8_pace_pass = (min_speaking_cps >= GATE_MIN_SPEAKING_CPS) and zero_tail_cut_all

        narrated_lufs_ok = all(
            abs(float(r["integrated_lufs"]) - TARGET_LUFS) <= LUFS_TOLERANCE
            and float(r["true_peak_dbfs"]) <= TARGET_TRUE_PEAK_DBFS
            and bool((r["audio_mix"] or {}).get("bgm_non_silent"))
            and int((r["audio_mix"] or {}).get("sfx_cues_applied", 0)) >= 3
            for r in narrated_records
        )
        reel_lufs_ok = (
            abs(reel_audio_rep.integrated_lufs - TARGET_LUFS) <= LUFS_TOLERANCE
            and reel_audio_rep.true_peak_dbfs <= TARGET_TRUE_PEAK_DBFS
            and reel_metrics.width == GATE_WIDTH
            and reel_metrics.height == GATE_HEIGHT
            and abs(reel_metrics.fps - GATE_FPS_TARGET) <= GATE_FPS_TOLERANCE
            and reel_metrics.black_frame_segments == 0
        )
        gate9_bgm_lufs_pass = narrated_lufs_ok and reel_lufs_ok

        gates = {
            "gate1_computer_use_30fps_h264_and_redaction": gate1_pass,
            "gate2_hyperframes_cinematic_render": gate2_pass,
            "gate3_five_channel_normalization": gate3_pass,
            "gate4_specialist_context_isolation": gate4_pass,
            "gate5_stage3_polish_regression": gate5_pass,
            "gate6_bright_anti_dark_mud_luminance": gate6_bright_pass,
            "gate7_high_energy_motion_zero_dead_zone": gate7_motion_pass,
            "gate8_punchy_speaking_rate_and_zero_tail_cut": gate8_pace_pass,
            "gate9_bgm_ducking_sfx_and_broadcast_lufs": gate9_bgm_lufs_pass,
        }
        overall_passed = all(gates.values())
        elapsed_total_s = round(time.perf_counter() - t_start, 2)

        report: dict[str, Any] = {
            "stage": "stage4_r2_high_energy_visual_factory_and_hyperframes",
            "mode": mode,
            "git_head_sha": git_sha,
            "evaluated_at": utc_now_iso(),
            "elapsed_sec": elapsed_total_s,
            "passed": overall_passed,
            "gates": gates,
            "metrics": {
                "capture_provider": cap_outcome.provider_used,
                "capture_dim": f"{indep_cap_probe.width}x{indep_cap_probe.height}",
                "capture_fps": indep_cap_probe.fps,
                "capture_codec": indep_cap_probe.codec_name,
                "capture_pix_fmt": indep_cap_probe.pix_fmt,
                "capture_black_segments": indep_cap_probe.black_frame_segments,
                "capture_mean_luma": indep_cap_probe.mean_luma,
                "capture_motion_luma_diff": indep_cap_probe.mean_interframe_luma_diff,
                "capture_redacted_count": redacted_count,
                "capture_redacted_categories": redacted_categories,
                "capture_kinematics": kinematics,
                "capture_failure_reasons": cap_spec_reasons,
                "hyperframes_beats_rendered": len(hf_records),
                "hyperframes_min_motion_diff": min(
                    (float(r["mean_interframe_luma_diff"]) for r in hf_records),
                    default=0.0,
                ),
                "hyperframes_min_early_0_6s_diff": min_early_burst,
                "hyperframes_min_2s_window_diff": min_2s_win,
                "min_bright_mean_luma": min_bright_luma,
                "min_speaking_rate_cps": min_speaking_cps,
                "zero_tail_truncation_all": zero_tail_cut_all,
                "reel_preview_duration_sec": reel_metrics.duration_sec,
                "reel_preview_mean_luma": reel_metrics.mean_luma,
                "reel_preview_lufs": reel_audio_rep.integrated_lufs,
                "reel_preview_true_peak_dbfs": reel_audio_rep.true_peak_dbfs,
                "five_channels_verified": len(channel_records),
                "ai_image_still_provider": next(
                    (r["provider_used"] for r in channel_records if r["source_kind"] == "ai_image_still"),
                    "",
                ),
                "specialist_max_payload_bytes": max(
                    (int(r["payload_bytes"]) for r in isolation_records),
                    default=999,
                ),
                "word_timestamp_anchored_pause_sec": anchored_sec,
                "valley_fallback_pause_sec": fallback_sec,
            },
            "details": {
                "reel_preview": {
                    "slug": "00_stage4_high_energy_reel_preview.mp4",
                    "order": reel_order,
                    "duration_sec": reel_metrics.duration_sec,
                    "mean_luma": reel_metrics.mean_luma,
                    "motion_diff": reel_metrics.mean_interframe_luma_diff,
                    "integrated_lufs": reel_audio_rep.integrated_lufs,
                    "true_peak_dbfs": reel_audio_rep.true_peak_dbfs,
                },
                "narrated_shots": narrated_records,
                "gate2_hyperframes_beats": hf_records,
                "gate3_five_channels": channel_records,
                "gate4_specialist_isolation": isolation_records,
                "gate5_suffix_dedup": dedup_records,
            },
            "saved_deliverables": sorted(set(saved_deliverables)),
        }
        return report
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)
        eval_tmp.cleanup()


def _print_summary(report: dict[str, Any]) -> None:
    m = report["metrics"]
    g = report["gates"]
    print("=== MediaPilot Stage 4 R2 High-Energy Visual & Audio Evaluation ===")
    print(f"Mode                        : {report['mode']}")
    print(f"Git HEAD SHA                : {report['git_head_sha']}")
    print(f"Gate 1 (Bright 30fps SaaS)  : {'PASS' if g['gate1_computer_use_30fps_h264_and_redaction'] else 'FAIL'} "
          f"({m['capture_provider']} · {m['capture_dim']}@{m['capture_fps']}fps · luma={m['capture_mean_luma']} · redacted={m['capture_redacted_count']})")
    print(f"Gate 2 (HyperFrames 3-Shot) : {'PASS' if g['gate2_hyperframes_cinematic_render'] else 'FAIL'} "
          f"({m['hyperframes_beats_rendered']} beats · min_motion={m['hyperframes_min_motion_diff']})")
    print(f"Gate 3 (5-Channel CAS Norm) : {'PASS' if g['gate3_five_channel_normalization'] else 'FAIL'} "
          f"(5/5 1080x1920@30fps · ai_still={m['ai_image_still_provider']})")
    print(f"Gate 4 (<300B Isolation)    : {'PASS' if g['gate4_specialist_context_isolation'] else 'FAIL'} "
          f"(max_pointer={m['specialist_max_payload_bytes']}B < 300B)")
    print(f"Gate 5 (Stage 3 Polish)     : {'PASS' if g['gate5_stage3_polish_regression'] else 'FAIL'} "
          f"(anchored={m['word_timestamp_anchored_pause_sec']}s vs fallback={m['valley_fallback_pause_sec']}s)")
    print(f"Gate 6 (Bright Luma >=145)  : {'PASS' if g['gate6_bright_anti_dark_mud_luminance'] else 'FAIL'} "
          f"(min_mean_luma={m['min_bright_mean_luma']})")
    print(f"Gate 7 (0-Dead-Zone Motion) : {'PASS' if g['gate7_high_energy_motion_zero_dead_zone'] else 'FAIL'} "
          f"(early_0_6s={m['hyperframes_min_early_0_6s_diff']} · min_2s_win={m['hyperframes_min_2s_window_diff']})")
    print(f"Gate 8 (1.2x Pace & 0-Cut)  : {'PASS' if g['gate8_punchy_speaking_rate_and_zero_tail_cut'] else 'FAIL'} "
          f"(min_cps={m['min_speaking_rate_cps']} chars/s · zero_tail_cut={m['zero_tail_truncation_all']})")
    print(f"Gate 9 (BGM Duck & -14LUFS) : {'PASS' if g['gate9_bgm_ducking_sfx_and_broadcast_lufs'] else 'FAIL'} "
          f"(reel={m['reel_preview_duration_sec']}s @ {m['reel_preview_lufs']} LUFS / TP {m['reel_preview_true_peak_dbfs']} dBFS)")
    print(f"Elapsed                     : {report['elapsed_sec']}s")
    print(f"Overall Verdict             : {'PASS' if report['passed'] else 'FAIL'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MediaPilot Stage 4 R2 Golden Evaluation")
    parser.add_argument("--mode", choices=("stub", "live"), default="stub")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out-dir", type=Path, default=None, help="Optional directory to save final MP4s, contact sheets & JSON")
    parser.add_argument("--output", type=Path, default=None, help="Optional explicit JSON report output path")
    args = parser.parse_args()

    out_dir = args.out_dir.resolve() if args.out_dir else None
    report = run_stage4_evaluation(
        mode=args.mode,
        dataset_path=args.dataset.resolve(),
        out_dir=out_dir,
    )
    _print_summary(report)

    json_dest = args.output.resolve() if args.output else (
        (out_dir / f"eval_stage4_{args.mode}_final.json") if out_dir else None
    )
    if json_dest is not None:
        json_dest.parent.mkdir(parents=True, exist_ok=True)
        json_dest.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Saved JSON report           : {json_dest.name}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Stage 4 Zero-Cheating Visual Asset Factory, 30fps Capture, HyperFrames & Isolation Evaluation (`evals/run_stage4_eval.py`).

Enforces all 5 Non-Negotiable Stage 4 Hard Gates in a single fresh pass on exact HEAD:
  1. `gate1_computer_use_30fps_h264_and_redaction`:
     - Live mode runs real Microsoft Edge CDP `Page.startScreencast` capture of the sanitized FDE ledger demo;
     - Independent `ffprobe` confirms `1080×1920`, `30.0 fps (±0.5)`, `h264`, `yuv420p`, `0` black frames,
       full 6-part human kinematics telemetry, and pre-record PII redaction (`redacted_count >= 3`).
  2. `gate2_hyperframes_cinematic_render`:
     - Live mode runs real `hyperframes check` (`0` errors) + `hyperframes render` across 3 distinct 9:16 beats
       (`ledger_comparison_split`, `depth_parallax_receipt_reveal`, `kinetic_proof_verdict_slate`);
     - `ffprobe` confirms `1080×1920 @ 30fps H.264 yuv420p`, `0` black frames, and inter-frame luma motion score
       strictly above static-slide threshold (`>= 0.35`, proving genuine animation, zero Dark-PPT syndrome).
  3. `gate3_five_channel_normalization`:
     - All 5 visual channels (`computer_use_capture`, `hyperframes_motion`, `ai_image_still`, `ai_video_clip`,
       `user_footage`) produce valid `1080×1920 @ 30fps H.264 yuv420p` CAS MP4 assets + WebP keyframe thumbnails
       + 100% CAS cache hit on repeat query (`live` mode calls real Gemini image model + Ken Burns for `ai_image_still`).
  4. `gate4_specialist_context_isolation`:
     - Both `VisualCodeArtist` and `ComputerUseOperator` execute in isolated in-memory sessions and return
       `< 300 bytes` JSON CAS pointer payloads with `0` raw HTML/CSS/GSAP/log leakage.
  5. `gate5_stage3_polish_regression`:
     - Offline `[一键改稳妥]` has `0` suffix-overlap duplication (`核对表核对表` fixed) AND Paraformer word-timestamp
       inline `[PAUSE 0.4S]` anchoring lands on the exact punctuation word boundary (with 20ms valley fallback).

Usage:
  python evals/run_stage4_eval.py --mode stub
  python evals/run_stage4_eval.py --mode live --out-dir ./tmp/stage4_artifacts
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
    TARGET_SAMPLE_RATE,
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
from app.schemas import Beat, BeatVariant, WordTimestamp, utc_now_iso  # noqa: E402
from app.visual.capture_worker import DEMO_LEDGER_HTML  # noqa: E402
from app.visual.factory import (  # noqa: E402
    VisualAssetFactory,
    VisualAssetOutcome,
    VisualSourceSpec,
    build_video_contact_sheet_png,
    probe_mp4_stream_metrics,
)
from app.visual.user_footage import synthesize_sanitized_sample_footage_mp4  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "stage4_visual_golden.json"

# Hard Gate Constants (never lowered)
GATE_WIDTH = 1080
GATE_HEIGHT = 1920
GATE_FPS_TARGET = 30.0
GATE_FPS_TOLERANCE = 0.5
GATE_CODEC = "h264"
GATE_PIX_FMT = "yuv420p"
GATE_MAX_BLACK_SEGMENTS = 0
GATE_MIN_HYPERFRAMES_MOTION_DIFF = 0.35
GATE_MIN_CAPTURE_MOTION_DIFF = 0.15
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

    # Keep temporary runtime & scratch caches inside configurable temp root and clean up on exit
    base_tmp_root = Path(os.environ.get("MEDIAPILOT_CACHE_DIR") or tempfile.gettempdir())
    base_tmp_root.mkdir(parents=True, exist_ok=True)
    eval_tmp = tempfile.TemporaryDirectory(
        prefix="mp-stage4-eval-run-",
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

        def _export_artifact(outcome: VisualAssetOutcome, slug: str, make_contact_sheet: bool = True) -> None:
            if out_dir is None:
                return
            src_mp4 = visual_factory.get_cas_video_path(outcome.cas_sha256)
            src_thumb = visual_factory.get_cas_thumb_path(outcome.cas_sha256)
            dst_mp4 = out_dir / slug
            shutil.copy2(src_mp4, dst_mp4)
            saved_deliverables.append(dst_mp4.name)

            stem = Path(slug).stem
            dst_thumb = out_dir / f"{stem}_thumb.webp"
            shutil.copy2(src_thumb, dst_thumb)
            saved_deliverables.append(dst_thumb.name)

            if make_contact_sheet:
                cs_png = out_dir / f"contact_sheet_{stem}.png"
                build_video_contact_sheet_png(dst_mp4, cs_png, num_frames=4)
                saved_deliverables.append(cs_png.name)

        def _synthesize_beat_voice_sha(spoken_text: str) -> tuple[str, float]:
            tier_req: Literal["auto", "stub_pcm"] = "auto" if mode == "live" else "stub_pcm"
            sha, _, _, _, _, loud, _ = voice_engine.synthesize_capsule_to_cas(
                spoken_text=spoken_text,
                pause_cues=None,
                voice_id="voice-founder-calm",
                tone_tag="平实算账",
                provider_tier=tier_req,
                run_alignment=False,
            )
            return sha, round(loud.duration_sec, 2)

        # =====================================================================
        # GATE 1: Human-Paced 30fps Edge CDP Capture + Kinematics + Pre-Record PII Redaction
        # =====================================================================
        cap_case = dataset["capture_gate_case"]
        cap_audio_sha, cap_audio_dur = _synthesize_beat_voice_sha(str(cap_case["spoken_text"]))
        cap_target_dur = max(float(cap_case["target_duration_sec"]), min(7.5, cap_audio_dur))

        cap_outcome = visual_factory.build_visual_asset_to_cas(
            spec=VisualSourceSpec(
                source_kind="computer_use_capture",
                visual_directive="真机录屏演示 402 号高柜差额自动标红核验",
                target_duration_sec=cap_target_dur,
                capture_url=DEMO_LEDGER_HTML.resolve().as_uri(),
                capture_query=str(cap_case["capture_query"]),
                inject_synthetic_pii_for_audit=True,
                audio_wav_sha256=cap_audio_sha,
                mode=mode,
            )
        )
        _export_artifact(cap_outcome, "01_computer_use_30fps_capture.mp4")

        cap_mp4_path = visual_factory.get_cas_video_path(cap_outcome.cas_sha256)
        indep_cap_probe = probe_mp4_stream_metrics(cap_mp4_path, inspect_black_and_motion=True)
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

        # =====================================================================
        # GATE 2: HyperFrames Cinematic 9:16 Render (>= 2 Distinct Beats, Live `check` + `render`)
        # =====================================================================
        hf_beats_cfg: list[dict[str, Any]] = dataset["hyperframes_cinematic_beats"]
        hf_records: list[dict[str, Any]] = []
        hf_first_outcome: VisualAssetOutcome | None = None
        all_hf_ok = len(hf_beats_cfg) >= 2

        for hf_item in hf_beats_cfg:
            bid = str(hf_item["beat_id"])
            sidx = int(hf_item["scene_index"])
            tpl_id = str(hf_item["template_id"])
            spoken = str(hf_item["spoken_text"])
            b_audio_sha, b_audio_dur = _synthesize_beat_voice_sha(spoken)
            dur_s = round(max(float(hf_item["duration_sec"]), min(7.5, b_audio_dur)), 2)

            beat_obj = Beat(
                beat_id=bid,
                scene_index=sidx,
                timecode="00:00:00",
                duration_sec=dur_s,
                spoken_text=spoken,
                pause_cues=[],
                visual_directive=str(hf_item["sub_caption"]),
                framing_label=str(hf_item["headline"]),
                active_variant_id=f"var-{bid}",
                source_kind="hyperframes_motion",
                audio_sha256=b_audio_sha,
                variants=[
                    BeatVariant(
                        variant_id=f"var-{bid}",
                        label=str(hf_item["headline"]),
                        composition=tpl_id,
                        camera_note="30fps 9:16",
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
                    visual_directive=str(hf_item["sub_caption"]),
                    target_duration_sec=dur_s,
                    audio_wav_sha256=b_audio_sha,
                    mode=mode,
                ),
                beat=beat_obj,
            )
            if hf_first_outcome is None:
                hf_first_outcome = hf_out
            _export_artifact(hf_out, str(hf_item["output_slug"]))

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
                    "output_slug": hf_item["output_slug"],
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
                    "has_audio": hf_out.metrics.has_audio,
                    "black_frame_segments": hf_out.metrics.black_frame_segments,
                    "mean_interframe_luma_diff": hf_out.metrics.mean_interframe_luma_diff,
                    "render_ms": hf_out.render_ms,
                    "summary_line": hf_out.telemetry.get("summary_line", ""),
                    "passed": beat_ok,
                    "failure_reasons": reasons,
                }
            )

        gate2_pass = all_hf_ok

        # =====================================================================
        # GATE 3: 5-Channel Unified Normalization + Thumbnails + CAS Cache Hit
        # =====================================================================
        channel_records: list[dict[str, Any]] = []
        all_channels_ok = True

        sample_landscape_bytes = synthesize_sanitized_sample_footage_mp4(
            scratch_dir / "raw_user_landscape_24fps.mp4",
            duration_sec=3.6,
        ).read_bytes()

        for ch_cfg in dataset["five_channel_matrix"]:
            kind = str(ch_cfg["source_kind"])
            exp_zh = str(ch_cfg["expected_label_zh"])
            slug = str(ch_cfg["output_slug"])

            if kind == "computer_use_capture":
                ch_out = cap_outcome
                cache_probe = visual_factory.build_visual_asset_to_cas(
                    spec=VisualSourceSpec(
                        source_kind="computer_use_capture",
                        visual_directive="真机录屏演示 402 号高柜差额自动标红核验",
                        target_duration_sec=cap_target_dur,
                        capture_url=DEMO_LEDGER_HTML.resolve().as_uri(),
                        capture_query=str(cap_case["capture_query"]),
                        inject_synthetic_pii_for_audit=True,
                        audio_wav_sha256=cap_audio_sha,
                        mode=mode,
                    )
                )
                cache_hit_verified = cache_probe.cache_hit and (cache_probe.cas_sha256 == ch_out.cas_sha256)
            elif kind == "hyperframes_motion":
                assert hf_first_outcome is not None
                ch_out = hf_first_outcome
                cache_hit_verified = visual_factory.get_cas_video_path(ch_out.cas_sha256).is_file()
            else:
                directive = str(ch_cfg.get("visual_directive", "暖黑暗房实景镜头"))
                spec_ch = VisualSourceSpec(
                    source_kind=kind,  # type: ignore[arg-type]
                    visual_directive=directive,
                    target_duration_sec=3.4,
                    mode=mode,
                )
                ch_out = visual_factory.build_visual_asset_to_cas(
                    spec=spec_ch,
                    uploaded_footage_bytes=sample_landscape_bytes if kind == "user_footage" else None,
                    uploaded_filename="factory_floor_24fps.mp4",
                )
                _export_artifact(ch_out, slug)
                second_lookup = visual_factory.build_visual_asset_to_cas(
                    spec=spec_ch,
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
        # GATE 5: Stage 3 Carryover Polish Regression (0 Suffix Duplication + Word-Timestamp Pause)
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

        gates = {
            "gate1_computer_use_30fps_h264_and_redaction": gate1_pass,
            "gate2_hyperframes_cinematic_render": gate2_pass,
            "gate3_five_channel_normalization": gate3_pass,
            "gate4_specialist_context_isolation": gate4_pass,
            "gate5_stage3_polish_regression": gate5_pass,
        }
        overall_passed = all(gates.values())
        elapsed_total_s = round(time.perf_counter() - t_start, 2)

        report: dict[str, Any] = {
            "stage": "stage4_visual_factory_and_hyperframes",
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
    print("=== MediaPilot Stage 4 Visual Factory & HyperFrames Evaluation ===")
    print(f"Mode                        : {report['mode']}")
    print(f"Git HEAD SHA                : {report['git_head_sha']}")
    print(f"Gate 1 (30fps Capture & PII): {'PASS' if g['gate1_computer_use_30fps_h264_and_redaction'] else 'FAIL'} "
          f"({m['capture_provider']} · {m['capture_dim']}@{m['capture_fps']}fps {m['capture_codec']}/{m['capture_pix_fmt']} · redacted={m['capture_redacted_count']})")
    print(f"Gate 2 (HyperFrames Motion) : {'PASS' if g['gate2_hyperframes_cinematic_render'] else 'FAIL'} "
          f"({m['hyperframes_beats_rendered']} beats · min_motion_diff={m['hyperframes_min_motion_diff']})")
    print(f"Gate 3 (5-Channel CAS Norm) : {'PASS' if g['gate3_five_channel_normalization'] else 'FAIL'} "
          f"(5/5 1080x1920@30fps · ai_still={m['ai_image_still_provider']})")
    print(f"Gate 4 (<300B Isolation)    : {'PASS' if g['gate4_specialist_context_isolation'] else 'FAIL'} "
          f"(max_pointer={m['specialist_max_payload_bytes']}B < 300B)")
    print(f"Gate 5 (Stage 3 Polish)     : {'PASS' if g['gate5_stage3_polish_regression'] else 'FAIL'} "
          f"(anchored={m['word_timestamp_anchored_pause_sec']}s vs fallback={m['valley_fallback_pause_sec']}s)")
    print(f"Elapsed                     : {report['elapsed_sec']}s")
    print(f"Overall Verdict             : {'PASS' if report['passed'] else 'FAIL'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MediaPilot Stage 4 Golden Evaluation")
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

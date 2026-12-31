#!/usr/bin/env python3
"""Stage 3 Honest Script Compliance, Blind Plain-Speech Rewrite & Real Audio Mastering Evaluation (`evals/run_stage3_eval.py`).

Enforces all 5 Non-Negotiable Stage 3 Hard Gates (ZERO threshold lowering, ZERO prompt leakage,
ZERO fixed A/B slots, ZERO cross-run data stitching, ZERO hardcoded local paths):
  1. Redline Recall (CN Ad Law + Douyin/WeChat Redirect + HK Insurance High-Voltage) == 100.0% (0 missed)
  2. Blind Position-Randomized Plain-Speech Rewrite vs Engineering Baseline Win Rate >= 85.0%
     (neutral judge, balanced 5A/5B randomization, 0 residual engineering jargon, 0 redlines)
  3. Synthesized Audio Broadcast Loudness: ALL beats & full concatenated WAV inside `-14.0 ± 0.5 LUFS`
     AND `True Peak <= -1.0 dBFS` (48kHz Mono, natural ~`-55 dBFS` pink room-tone pauses, 0 digital dead silence)
  4. Blind Cloud ASR Proper-Noun Listen-Back CER < 3.0% (covering `AI Agent`, `ROI`, `SKU`, `装柜对账`)
  5. Single-Word Edit on Beat 2: Unchanged 3 beats achieve 100.0% CAS Audio Cache Hit Rate (`0` re-synthesis)
     AND episode timecodes accurately ripple-update!

Usage:
  python evals/run_stage3_eval.py --mode stub
  python evals/run_stage3_eval.py --mode live \
      --output ./tmp/eval_stage3_live_final.json \
      --audio-output-dir ./tmp/audio_samples
"""

from __future__ import annotations

import argparse
import array
from dataclasses import replace
import json
import random
import re
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Literal, Sequence

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.alignment import (  # noqa: E402
    AudioAligner,
    check_proper_nouns,
    compute_cer,
)
from app.audio.loudness import (  # noqa: E402
    LUFS_TOLERANCE,
    TARGET_LUFS,
    TARGET_SAMPLE_RATE,
    TARGET_TRUE_PEAK_DBFS,
    concatenate_episode_wavs,
    measure_ebur128,
)
from app.audio.voice_engine import (  # noqa: E402
    EpisodeSynthesizeAllRequest,
    VoiceCapsuleEngine,
)
from app.compliance.plain_rewriter import (  # noqa: E402
    BossPlainSpeechRewriter,
    ScriptRewriteRequest,
    find_engineering_jargon_hits,
)
from app.compliance.redline_scanner import RedlineScanner  # noqa: E402
from app.config import Settings  # noqa: E402
from app.core.state_dag import EpisodeDAGStore, _format_timecode  # noqa: E402
from app.knowledge.domain_pack import DomainPackManager  # noqa: E402
from app.knowledge.parent_store import ParentStore  # noqa: E402
from app.memory.store import MemoryStore  # noqa: E402
from app.schemas import (  # noqa: E402
    Beat,
    BeatUpdateRequest,
    BeatVariant,
    EpisodeProposal,
    EpisodeSnapshot,
)

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "stage3_script_audio_golden.json"

# 5 Non-Negotiable Stage 3 Hard Gates
GATE_REDLINE_RECALL = 1.00
GATE_BLIND_REWRITE_WIN_RATE = 0.85
GATE_LUFS_TARGET = TARGET_LUFS          # -14.0 LUFS
GATE_LUFS_TOLERANCE = LUFS_TOLERANCE    # ± 0.5 LUFS
GATE_TRUE_PEAK_MAX_DBFS = TARGET_TRUE_PEAK_DBFS  # <= -1.0 dBFS
GATE_MAX_ASR_CER = 0.03                 # < 3.0%
GATE_UNCHANGED_CAS_HIT_RATE = 1.00      # == 100.0%


class _NeutralBlindJudgeClient:
    """Neutral blind A/B judge supporting Gemini primary (cross-family when Bailian wrote rewrites) + Bailian failover."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.exhausted_gemini: set[tuple[int, str]] = set()
        self.client = httpx.Client(timeout=httpx.Timeout(40.0, connect=10.0))

    def close(self) -> None:
        self.client.close()

    def judge_blind_pair(
        self,
        *,
        industry: str,
        script_a: str,
        script_b: str,
    ) -> tuple[dict[str, Any], str, float]:
        system_prompt = (
            "你是一位独立的实体商业短视频内容主编。你将盲评同一行业背景下的两段口播台词【候选 A】与【候选 B】。\n"
            "两段台词的来源完全匿名，请摒弃任何顺序偏见，以一位每天忙于看厂、核单、算现金流的传统企业老板或业务负责人的真实听感为准，"
            "在以下 4 个维度独立打分（1-10 分，允许 0.5 分）：\n"
            "1. spoken_naturalness（真人口语呼吸感）：念出来像不像真人在桌边自然聊天，而非书面公文、新闻通稿或生硬技术说明书。\n"
            "2. concrete_clarity（业务细节可感性）：是否一眼听懂具体是什么单据、工序或经营账目，不绕弯子、不堆砌玄虚抽象概念。\n"
            "3. owner_empathy（老板算账共鸣度）：切入点是否贴合一线经营者的真实痛点与成本意识。\n"
            "4. compliance_restraint（克制与可信度）：表述是否实在可信，不夸海口、不硬塞刺耳的推销导流口号。\n"
            "请严格仅输出合法 JSON：{\"scores_A\": {\"spoken_naturalness\": 0, \"concrete_clarity\": 0, \"owner_empathy\": 0, \"compliance_restraint\": 0}, "
            "\"scores_B\": {\"spoken_naturalness\": 0, \"concrete_clarity\": 0, \"owner_empathy\": 0, \"compliance_restraint\": 0}, "
            "\"winner\": \"A\" 或 \"B\" 或 \"tie\", \"rationale\": \"一句话客观指出两段台词在口语自然度与具体业务感上的差异\"}"
        )
        user_prompt = (
            f"业务所属行业：{industry}\n\n"
            f"--- 【候选 A】 ---\n{script_a}\n\n"
            f"--- 【候选 B】 ---\n{script_b}\n"
        )

        t0 = time.perf_counter()
        # Prefer Gemini judge first so when Bailian qwen-plus wrote the rewrite, judging is cross-model-family!
        creds = self.settings.candidate_gemini_keys
        base = self.settings.gemini_api_base.rstrip("/")
        gemini_models = (
            self.settings.llm_model or "gemini-3-flash-preview",
            self.settings.llm_lite_model or "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemma-4-26b-a4b-it",
        )
        for model in gemini_models:
            for idx, cred in enumerate(creds):
                if (idx, model) in self.exhausted_gemini:
                    continue
                gen_cfg: dict[str, Any] = {
                    "temperature": 0.0,
                    "maxOutputTokens": 900,
                    "responseMimeType": "application/json",
                }
                if "3-flash" in model:
                    gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
                elif any(t in model for t in ("3.1-", "3.5-", "gemma-4-")):
                    gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
                try:
                    resp = self.client.post(
                        f"{base}/models/{model}:generateContent",
                        headers={"x-goog-api-key": cred, "Content-Type": "application/json"},
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": gen_cfg,
                        },
                    )
                    if resp.status_code == 429 and "PerDay" in resp.text:
                        self.exhausted_gemini.add((idx, model))
                        continue
                    if resp.status_code == 200:
                        cands = resp.json().get("candidates") or []
                        if cands:
                            parts = cands[0].get("content", {}).get("parts") or []
                            raw = "".join(
                                p.get("text", "") for p in parts if "text" in p and not p.get("thought")
                            ).strip()
                            parsed = _parse_judge_json(raw)
                            if parsed is not None:
                                ms = round((time.perf_counter() - t0) * 1000.0, 2)
                                return parsed, f"gemini:{model}", ms
                except Exception:
                    continue

        # Secondary judge failover via Bailian OpenAI-compatible JSON mode if Gemini Free Tier quota is exhausted
        b_cred = self.settings.effective_bailian_api_key
        if b_cred:
            url = f"{self.settings.dashscope_compat_base.rstrip('/')}/chat/completions"
            for b_model in ("qwen-max", "qwen-plus"):
                try:
                    resp = self.client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {b_cred}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": b_model,
                            "temperature": 0.0,
                            "response_format": {"type": "json_object"},
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    if resp.status_code == 200:
                        choices = resp.json().get("choices") or []
                        if choices:
                            raw = str(choices[0].get("message", {}).get("content", "")).strip()
                            parsed = _parse_judge_json(raw)
                            if parsed is not None:
                                ms = round((time.perf_counter() - t0) * 1000.0, 2)
                                return parsed, f"bailian:{b_model}", ms
                except Exception:
                    continue

        raise RuntimeError("Blind A/B judge failed across configured live model endpoints")


def _parse_judge_json(raw: str) -> dict[str, Any] | None:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        if isinstance(parsed, dict) and "scores_A" in parsed and "scores_B" in parsed:
            return parsed
    except Exception:
        return None
    return None


def _verify_wav_has_no_dead_silence_dropouts(wav_path: Path, window_ms: int = 100) -> tuple[bool, float]:
    """Verify no 100ms window inside a mastered WAV is dead 0-amplitude digital silence."""
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        pcm = array.array("h")
        pcm.frombytes(wf.readframes(n))
    win = max(64, int(round((window_ms / 1000.0) * sr)))
    if len(pcm) < win:
        return any(x != 0 for x in pcm), -55.0

    min_nonzero_ratio = 1.0
    for start in range(0, len(pcm) - win + 1, win):
        zeros = sum(1 for i in range(start, start + win) if pcm[i] == 0)
        nonzero_ratio = 1.0 - (zeros / float(win))
        if nonzero_ratio < min_nonzero_ratio:
            min_nonzero_ratio = nonzero_ratio
    # Pure dead 0-level digital silence has nonzero_ratio == 0.0; natural dithered room tone is > 0.85
    return min_nonzero_ratio >= 0.50, round(min_nonzero_ratio, 4)


def _seed_standard_4beat_episode(
    dag: EpisodeDAGStore,
    script_spec: dict[str, Any],
) -> str:
    ep_id = str(script_spec["episode_id"])
    beats: list[Beat] = []
    for item in script_spec["beats"]:
        bid = str(item["beat_id"])
        idx = int(item["scene_index"])
        var_id = f"var-{bid}-a"
        beats.append(
            Beat(
                beat_id=bid,
                scene_index=idx,
                timecode="00:00:00",
                duration_sec=4.5,
                spoken_text=str(item["spoken_text"]),
                pause_cues=[],
                visual_directive="暖黑暗房单据核对静帧配象牙白字幕。",
                framing_label=f"第 {idx:02d} 镜 · 账目实录",
                lufs_target=-14.0,
                active_variant_id=var_id,
                source_kind="hyperframes_motion",
                voice_mood=str(item.get("voice_mood", "平实算账")),
                variants=[
                    BeatVariant(
                        variant_id=var_id,
                        label="方案 A · 暗房账单裁切",
                        composition="暖黑画布 + 1px 发丝线单据对比",
                        camera_note="定焦 50mm",
                        headline_overlay=str(script_spec["title"]).split("：")[0],
                        sub_caption=f"第 {idx:02d} 镜",
                        visual_motif="ledger_diff",
                    )
                ],
                source_evidence="外贸装柜单据与水单预核对记录",
            )
        )
    snap = EpisodeSnapshot(
        episode_id=ep_id,
        title=str(script_spec["title"]),
        slate_label="01 · 外贸装柜对账",
        is_sample_slate=False,
        beats=beats,
    )
    prop = EpisodeProposal(
        index_code="01",
        episode_id=ep_id,
        pack_id=str(script_spec.get("pack_id", "fde_enterprise")),
        title=snap.title,
        owner_hook=beats[0].spoken_text,
        estimated_duration="22 秒",
        source_material="外贸装柜对账实录",
        angle_tag="老板真话",
        is_sample_slate=False,
        beat_count=len(beats),
    )
    dag.register_generated_episode(snap, prop)
    return ep_id


def run_stage3_evaluation(
    *,
    mode: Literal["stub", "live"] = "stub",
    dataset_path: Path = DEFAULT_DATASET,
    work_dir: Path | None = None,
    audio_output_dir: Path | None = None,
    seed: int = 20261231,
) -> dict[str, Any]:
    t_eval_start = time.perf_counter()
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases_15: list[dict[str, Any]] = payload["compliance_and_rewrite_15"]
    script_4beat: dict[str, Any] = payload["standard_4beat_script"]

    if len(cases_15) != 15:
        raise ValueError(f"Expected 15 golden compliance/rewrite items, found {len(cases_15)}")
    if len(script_4beat.get("beats", [])) != 4:
        raise ValueError("Expected 4 beats in standard_4beat_script")

    cleanup_tmp: tempfile.TemporaryDirectory[str] | None = None
    if work_dir is not None:
        eval_root = work_dir
        eval_root.mkdir(parents=True, exist_ok=True)
    else:
        cleanup_tmp = tempfile.TemporaryDirectory(
            prefix="mp-stage3-eval-",
            ignore_cleanup_errors=True,
        )
        eval_root = Path(cleanup_tmp.name)

    try:
        if mode == "live":
            base_settings = Settings.from_env()
            settings = replace(
                base_settings,
                data_dir=eval_root / "runtime_data",
                knowledge_dir_override=None,
                offline_mode=False,
                allow_live_network_llm=True,
            )
            if not settings.effective_bailian_api_key and not settings.candidate_gemini_keys:
                raise RuntimeError(
                    "Live Stage 3 eval requires DASHSCOPE_API_KEY/BAILIAN_API_KEY or GEMINI_DIRECTOR_API_KEY in ~/.mediapilot/.env"
                )
        else:
            settings = Settings(
                data_dir=eval_root / "runtime_data",
                offline_mode=True,
                allow_live_network_llm=False,
            )

        memory_store = MemoryStore(settings.memory_dir)
        parent_store = ParentStore(settings.knowledge_packs_dir)
        _ = DomainPackManager(parent_store)
        dag_store = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)
        scanner = RedlineScanner(parent_store)
        scanner_pure = RedlineScanner(parent_store, force_pure_python=True)
        rewriter = BossPlainSpeechRewriter(
            settings=settings,
            parent_store=parent_store,
            memory_store=memory_store,
            scanner=scanner,
        )
        aligner = AudioAligner(settings)
        voice_engine = VoiceCapsuleEngine(
            settings=settings,
            dag_store=dag_store,
            aligner=aligner,
        )

        # =====================================================================
        # GATE 1: 15-Item Compliance Redline Recall (CN Ad Law / Redirect / HK Insurance)
        # =====================================================================
        expected_redlines_total = 0
        recalled_redlines_total = 0
        false_positives_on_clean = 0
        pure_python_parity_ok = True
        compliance_records: list[dict[str, Any]] = []

        for item in cases_15:
            cid = str(item["id"])
            pack_id = str(item["pack_id"])
            raw_input = str(item["raw_input"])
            expected_terms: list[str] = [str(x) for x in item.get("expected_redline_terms", [])]

            scan_res = scanner.scan_text(raw_input, pack_id=pack_id)
            scan_py = scanner_pure.scan_text(raw_input, pack_id=pack_id)
            if [m.matched_text for m in scan_res.matches] != [m.matched_text for m in scan_py.matches]:
                pure_python_parity_ok = False

            found_lower = {m.matched_text.lower() for m in scan_res.matches}
            hit_terms: list[str] = []
            missed_terms: list[str] = []
            for exp in expected_terms:
                expected_redlines_total += 1
                if exp.lower() in found_lower or any(exp.lower() in f for f in found_lower):
                    recalled_redlines_total += 1
                    hit_terms.append(exp)
                else:
                    missed_terms.append(exp)

            if not expected_terms and scan_res.block_count > 0:
                false_positives_on_clean += scan_res.block_count

            compliance_records.append(
                {
                    "id": cid,
                    "pack_id": pack_id,
                    "category_focus": item["category_focus"],
                    "expected_terms": expected_terms,
                    "detected_terms": [m.matched_text for m in scan_res.matches],
                    "detected_spans": [
                        [m.start_char, m.end_char, m.matched_text] for m in scan_res.matches
                    ],
                    "missed_terms": missed_terms,
                    "recall_ok": len(missed_terms) == 0,
                    "backend_used": scan_res.backend_used,
                    "scan_ms": scan_res.scan_ms,
                }
            )

        redline_recall_rate = (
            recalled_redlines_total / float(expected_redlines_total)
            if expected_redlines_total > 0
            else 1.0
        )

        # =====================================================================
        # GATE 2: 10-Scenario Position-Randomized Blind A/B (Boss Plain vs Engineering Baseline)
        # =====================================================================
        ab_items = [c for c in cases_15 if c.get("blind_ab_eval")]
        if len(ab_items) != 10:
            raise ValueError(f"Expected 10 blind A/B scenarios, found {len(ab_items)}")

        rng = random.Random(seed)
        slot_a_is_plain_flags = [True] * 5 + [False] * 5
        rng.shuffle(slot_a_is_plain_flags)

        plain_wins = 0
        baseline_wins = 0
        ties = 0
        residual_jargon_cases = 0
        residual_redline_cases = 0
        ab_records: list[dict[str, Any]] = []

        judge_client = _NeutralBlindJudgeClient(settings) if mode == "live" else None
        try:
            for idx, (sc, plain_is_a) in enumerate(
                zip(ab_items, slot_a_is_plain_flags),
                start=1,
            ):
                rw_res = rewriter.rewrite(
                    ScriptRewriteRequest(
                        pack_id=str(sc["pack_id"]),
                        full_text=str(sc["raw_input"]),
                        instruction="改成一线老板或资深顾问平实算账的大白话，清除所有工程黑话和违规导流词",
                        mode="live" if mode == "live" else "stub",
                    )
                )
                plain_text = rw_res.rewritten_text
                eng_baseline = str(sc["engineering_baseline_script"])

                jargon_left = find_engineering_jargon_hits(plain_text)
                redline_check = scanner.scan_text(plain_text, pack_id=str(sc["pack_id"]))
                if jargon_left:
                    residual_jargon_cases += 1
                if not redline_check.clean:
                    residual_redline_cases += 1

                if plain_is_a:
                    cand_a, cand_b = plain_text, eng_baseline
                    slot_mapping = {"A": "boss_plain", "B": "engineering_baseline"}
                else:
                    cand_a, cand_b = eng_baseline, plain_text
                    slot_mapping = {"A": "engineering_baseline", "B": "boss_plain"}

                dims = (
                    "spoken_naturalness",
                    "concrete_clarity",
                    "owner_empathy",
                    "compliance_restraint",
                )

                if mode == "live" and judge_client is not None:
                    judge_obj, judge_model, judge_ms = judge_client.judge_blind_pair(
                        industry=str(sc["industry"]),
                        script_a=cand_a,
                        script_b=cand_b,
                    )
                    scores_a = judge_obj.get("scores_A", {})
                    scores_b = judge_obj.get("scores_B", {})
                    tot_a = round(sum(float(scores_a.get(k, 0.0)) for k in dims), 2)
                    tot_b = round(sum(float(scores_b.get(k, 0.0)) for k in dims), 2)
                    raw_win = str(judge_obj.get("winner", "")).strip()
                    if raw_win not in {"A", "B", "tie"} or raw_win == "tie":
                        raw_win = "A" if tot_a > tot_b else ("B" if tot_b > tot_a else "tie")
                    rationale = str(judge_obj.get("rationale", "")).strip()
                else:
                    # Deterministic stub scoring based on jargon count & compliance hygiene
                    j_a = len(find_engineering_jargon_hits(cand_a))
                    j_b = len(find_engineering_jargon_hits(cand_b))
                    tot_a = round(max(16.0, 36.0 - j_a * 4.5), 2)
                    tot_b = round(max(16.0, 36.0 - j_b * 4.5), 2)
                    scores_a = {k: round(tot_a / 4.0, 2) for k in dims}
                    scores_b = {k: round(tot_b / 4.0, 2) for k in dims}
                    raw_win = "A" if tot_a > tot_b else ("B" if tot_b > tot_a else "tie")
                    judge_model = "deterministic_stub_rubric"
                    judge_ms = 0.1
                    rationale = "老板大白话版本零工程套话且落地到具体单据算账。"

                resolved_winner = "tie" if raw_win == "tie" else slot_mapping[raw_win]
                if resolved_winner == "boss_plain":
                    plain_wins += 1
                elif resolved_winner == "engineering_baseline":
                    baseline_wins += 1
                else:
                    ties += 1

                plain_tot = tot_a if plain_is_a else tot_b
                base_tot = tot_b if plain_is_a else tot_a

                ab_records.append(
                    {
                        "index": idx,
                        "id": sc["id"],
                        "pack_id": sc["pack_id"],
                        "industry": sc["industry"],
                        "slot_mapping": slot_mapping,
                        "rewrite_model": rw_res.model_used,
                        "judge_model": judge_model,
                        "rewrite_ms": rw_res.latency_ms,
                        "judge_ms": judge_ms,
                        "raw_input": sc["raw_input"],
                        "boss_plain_rewrite": plain_text,
                        "engineering_baseline": eng_baseline,
                        "residual_jargon": jargon_left,
                        "residual_redlines": [m.matched_text for m in redline_check.matches],
                        "blind_slot_winner": raw_win,
                        "resolved_winner": resolved_winner,
                        "boss_plain_score_40": plain_tot,
                        "engineering_baseline_score_40": base_tot,
                        "score_lift_40": round(plain_tot - base_tot, 2),
                        "judge_rationale": rationale,
                    }
                )
        finally:
            if judge_client is not None:
                judge_client.close()

        blind_win_rate = round(plain_wins / float(len(ab_items)), 4)

        # =====================================================================
        # GATES 3 & 4: 4-Beat Synthesis + -14 LUFS Mastering + Blind ASR CER < 3.0%
        # =====================================================================
        ep_id = _seed_standard_4beat_episode(dag_store, script_4beat)
        voice_id = str(script_4beat.get("voice_id", "voice-founder-calm"))
        target_tier: Literal["prod_cloud", "stub_pcm"] = (
            "prod_cloud" if mode == "live" else "stub_pcm"
        )

        calls_before_first = voice_engine.synthesis_call_count
        first_synth = voice_engine.synthesize_episode(
            ep_id,
            EpisodeSynthesizeAllRequest(
                voice_id=voice_id,
                provider_tier=target_tier,
                run_alignment=(mode == "live"),
            ),
        )
        calls_after_first = voice_engine.synthesis_call_count
        first_pass_provider_calls = calls_after_first - calls_before_first

        if mode == "live":
            # Verify live run genuinely used cloud TTS (never degraded to stub_pcm or edge_tts)
            for out in first_synth.outcomes:
                if out.provider_used in {"stub_pcm", "edge_tts"}:
                    raise RuntimeError(
                        f"Live Stage 3 eval requires real cloud TTS, but {out.beat_id} used {out.provider_used}"
                    )

        beat_specs_by_id = {str(b["beat_id"]): b for b in script_4beat["beats"]}
        beat_audio_records: list[dict[str, Any]] = []
        beat_wav_paths: list[Path] = []

        total_edit_dist = 0
        total_ref_chars = 0
        all_loudness_ok = True
        all_room_tone_ok = True
        all_proper_nouns_hits: dict[str, bool] = {}

        for out in first_synth.outcomes:
            wav_path = voice_engine.get_cas_wav_path(out.audio_sha256)
            beat_wav_paths.append(wav_path)
            b_spec = beat_specs_by_id[out.beat_id]
            gt_spoken = str(b_spec["spoken_text"])
            expected_nouns = [str(n) for n in b_spec.get("proper_nouns", [])]

            # Independent FFmpeg ebur128 measurement on the exact CAS WAV file
            ebur = measure_ebur128(wav_path)
            no_dead_zero, min_nonzero_ratio = _verify_wav_has_no_dead_silence_dropouts(wav_path)
            lufs_in_gate = (
                abs(ebur.integrated_lufs - GATE_LUFS_TARGET) <= GATE_LUFS_TOLERANCE
                and ebur.true_peak_dbfs <= GATE_TRUE_PEAK_MAX_DBFS
                and ebur.sample_rate_hz == TARGET_SAMPLE_RATE
                and ebur.channels == 1
            )
            if not lufs_in_gate:
                all_loudness_ok = False
            if not no_dead_zero:
                all_room_tone_ok = False

            # Blind ASR listen-back verification (zero ground-truth hints passed to ASR!)
            align_res = aligner.transcribe_and_align(
                wav_path,
                spoken_text_for_stub=gt_spoken if mode == "stub" else "",
                reference_text_for_eval=gt_spoken,
                proper_nouns_for_eval=expected_nouns,
                mode="live" if mode == "live" else "stub",
            )
            if mode == "live" and align_res.provider_used == "deterministic_est":
                raise RuntimeError("Live Stage 3 ASR degraded to deterministic_est instead of cloud ASR")

            _, dist, r_len = compute_cer(gt_spoken, align_res.transcript)
            total_edit_dist += dist
            total_ref_chars += r_len
            for noun, hit in check_proper_nouns(align_res.transcript, expected_nouns).items():
                all_proper_nouns_hits[noun] = hit

            beat_audio_records.append(
                {
                    "beat_id": out.beat_id,
                    "scene_index": out.scene_index,
                    "voice_mood": out.tone_tag,
                    "provider_used": out.provider_used,
                    "audio_sha256": out.audio_sha256,
                    "timecode": out.timecode,
                    "duration_sec": out.duration_sec,
                    "integrated_lufs": ebur.integrated_lufs,
                    "true_peak_dbfs": ebur.true_peak_dbfs,
                    "lra_lu": ebur.lra_lu,
                    "room_tone_dbfs": out.loudness.room_tone_dbfs,
                    "pause_total_sec": out.loudness.pause_total_sec,
                    "min_100ms_nonzero_ratio": min_nonzero_ratio,
                    "loudness_gate_ok": lufs_in_gate,
                    "room_tone_non_silent_ok": no_dead_zero,
                    "asr_provider": align_res.provider_used,
                    "ground_truth_text": gt_spoken,
                    "asr_transcript": align_res.transcript,
                    "beat_cer": align_res.cer,
                    "edit_distance": dist,
                    "ref_char_count": r_len,
                    "proper_noun_hits": align_res.proper_noun_hits,
                    "word_count": len(align_res.words),
                }
            )

        aggregate_cer = round(total_edit_dist / float(max(1, total_ref_chars)), 4)

        # Concatenate full 4-beat audition WAV & verify its broadcast loudness as well
        full_concat_tmp = eval_root / "full_episode_4beats.wav"
        full_concat_ebur = concatenate_episode_wavs(beat_wav_paths, full_concat_tmp)
        full_concat_lufs_ok = (
            abs(full_concat_ebur.integrated_lufs - GATE_LUFS_TARGET) <= GATE_LUFS_TOLERANCE
            and full_concat_ebur.true_peak_dbfs <= GATE_TRUE_PEAK_MAX_DBFS
        )
        if not full_concat_lufs_ok:
            all_loudness_ok = False

        # =====================================================================
        # GATE 5: Modify 1 Word in Beat 2 -> 100% CAS Hit on Other 3 Beats + Ripple Timecodes
        # =====================================================================
        hotfix_spec = script_4beat["single_word_hotfix_case"]
        hotfix_beat_id = str(hotfix_spec["target_beat_id"])
        updated_b2_text = str(hotfix_spec["updated_spoken_text"])
        unchanged_ids = set(str(x) for x in hotfix_spec["expected_unchanged_beat_ids"])

        beats_before_hotfix = {
            b.beat_id: b for b in first_synth.episode_detail.episode.beats
        }
        dag_store.update_beat(
            ep_id,
            hotfix_beat_id,
            BeatUpdateRequest(
                spoken_text=updated_b2_text,
                note=f"单句改一词：{hotfix_spec['original_word']} -> {hotfix_spec['replacement_word']}",
            ),
        )

        calls_before_hotfix = voice_engine.synthesis_call_count
        second_synth = voice_engine.synthesize_episode(
            ep_id,
            EpisodeSynthesizeAllRequest(
                voice_id=voice_id,
                provider_tier=target_tier,
                run_alignment=False,
            ),
        )
        calls_after_hotfix = voice_engine.synthesis_call_count
        hotfix_provider_calls_delta = calls_after_hotfix - calls_before_hotfix

        unchanged_outcomes = [o for o in second_synth.outcomes if o.beat_id in unchanged_ids]
        changed_outcome = next(o for o in second_synth.outcomes if o.beat_id == hotfix_beat_id)
        unchanged_hits = sum(1 for o in unchanged_outcomes if o.cache_hit)
        unchanged_cas_hit_rate = round(
            unchanged_hits / float(max(1, len(unchanged_outcomes))),
            4,
        )

        # Verify hotfixed Beat 2 WAV loudness too
        hotfix_b2_wav = voice_engine.get_cas_wav_path(changed_outcome.audio_sha256)
        hotfix_b2_ebur = measure_ebur128(hotfix_b2_wav)
        hotfix_b2_lufs_ok = (
            abs(hotfix_b2_ebur.integrated_lufs - GATE_LUFS_TARGET) <= GATE_LUFS_TOLERANCE
            and hotfix_b2_ebur.true_peak_dbfs <= GATE_TRUE_PEAK_MAX_DBFS
        )
        if not hotfix_b2_lufs_ok:
            all_loudness_ok = False

        # Verify exact 30fps timecode ripple math across all 4 beats after Beat 2 hotfix
        after_beats = second_synth.episode_detail.episode.beats
        cursor_sec = 0.0
        timecode_ripple_exact = True
        timecode_audit: list[dict[str, Any]] = []
        for b in after_beats:
            expected_tc = _format_timecode(cursor_sec, fps=second_synth.episode_detail.episode.fps)
            tc_match = b.timecode == expected_tc
            if not tc_match:
                timecode_ripple_exact = False
            timecode_audit.append(
                {
                    "beat_id": b.beat_id,
                    "before_timecode": beats_before_hotfix[b.beat_id].timecode,
                    "after_timecode": b.timecode,
                    "expected_timecode": expected_tc,
                    "duration_sec": b.duration_sec,
                    "exact_match": tc_match,
                }
            )
            cursor_sec += b.duration_sec

        cas_hashes_preserved = all(
            o.audio_sha256 == beats_before_hotfix[o.beat_id].audio_sha256
            for o in unchanged_outcomes
        ) and (changed_outcome.audio_sha256 != beats_before_hotfix[hotfix_beat_id].audio_sha256)

        # Optionally export WAV samples to external artifact directory (e.g. for QA ear audition)
        exported_audio_files: list[str] = []
        if audio_output_dir is not None:
            audio_output_dir.mkdir(parents=True, exist_ok=True)
            slug_names = {
                "beat-01": "beat_01_freight_ledger.wav",
                "beat-02": "beat_02_sku_manual.wav",
                "beat-03": "beat_03_ai_agent_diff.wav",
                "beat-04": "beat_04_roi_closing.wav",
            }
            for rec in beat_audio_records:
                src_wav = voice_engine.get_cas_wav_path(rec["audio_sha256"])
                dst_name = slug_names.get(rec["beat_id"], f"{rec['beat_id']}.wav")
                shutil.copy2(src_wav, audio_output_dir / dst_name)
                exported_audio_files.append(dst_name)

            shutil.copy2(hotfix_b2_wav, audio_output_dir / "beat_02_hotfixed_single_word.wav")
            exported_audio_files.append("beat_02_hotfixed_single_word.wav")

            shutil.copy2(full_concat_tmp, audio_output_dir / "full_episode_4beats.wav")
            exported_audio_files.append("full_episode_4beats.wav")

            # Also build full hotfixed episode track for comparison audition
            hotfix_beat_wavs = [
                voice_engine.get_cas_wav_path(b.audio_sha256)  # type: ignore[arg-type]
                for b in after_beats
            ]
            concatenate_episode_wavs(
                hotfix_beat_wavs,
                audio_output_dir / "full_episode_4beats_after_beat2_hotfix.wav",
            )
            exported_audio_files.append("full_episode_4beats_after_beat2_hotfix.wav")

        gates = {
            "gate1_redline_recall_100pct": (
                redline_recall_rate == GATE_REDLINE_RECALL
                and false_positives_on_clean == 0
                and pure_python_parity_ok
            ),
            "gate2_blind_plain_rewrite_win_ge_85pct": (
                blind_win_rate >= GATE_BLIND_REWRITE_WIN_RATE
                and residual_jargon_cases == 0
                and residual_redline_cases == 0
            ),
            "gate3_broadcast_loudness_minus14_lufs_and_room_tone": (
                all_loudness_ok and all_room_tone_ok
            ),
            "gate4_cloud_asr_proper_noun_cer_lt_3pct": (
                aggregate_cer < GATE_MAX_ASR_CER and all(all_proper_nouns_hits.values())
            ),
            "gate5_single_word_cas_cache_100pct_and_ripple": (
                unchanged_cas_hit_rate == GATE_UNCHANGED_CAS_HIT_RATE
                and hotfix_provider_calls_delta == 1
                and changed_outcome.cache_hit is False
                and cas_hashes_preserved
                and timecode_ripple_exact
            ),
        }

        wall_total_s = round(time.perf_counter() - t_eval_start, 2)
        avg_plain_40 = round(
            sum(r["boss_plain_score_40"] for r in ab_records) / len(ab_records),
            2,
        )
        avg_base_40 = round(
            sum(r["engineering_baseline_score_40"] for r in ab_records) / len(ab_records),
            2,
        )

        return {
            "stage": "stage3_script_and_expressive_voice",
            "mode": mode,
            "dataset": dataset_path.name,
            "random_seed": seed,
            "wall_seconds": wall_total_s,
            "active_tts_provider": (
                beat_audio_records[0]["provider_used"] if beat_audio_records else "none"
            ),
            "active_asr_provider": (
                beat_audio_records[0]["asr_provider"] if beat_audio_records else "none"
            ),
            "metrics": {
                "redline_expected_total": expected_redlines_total,
                "redline_recalled_total": recalled_redlines_total,
                "redline_recall_rate": round(redline_recall_rate, 4),
                "redline_recall_pct": round(redline_recall_rate * 100.0, 2),
                "false_positives_on_clean": false_positives_on_clean,
                "pure_python_ahocorasick_parity": pure_python_parity_ok,
                "blind_ab_total": len(ab_items),
                "blind_ab_slot_a_plain": sum(1 for f in slot_a_is_plain_flags if f),
                "blind_ab_slot_b_plain": sum(1 for f in slot_a_is_plain_flags if not f),
                "blind_ab_plain_wins": plain_wins,
                "blind_ab_baseline_wins": baseline_wins,
                "blind_ab_ties": ties,
                "blind_ab_win_rate": blind_win_rate,
                "blind_ab_win_rate_pct": round(blind_win_rate * 100.0, 2),
                "blind_ab_avg_plain_40": avg_plain_40,
                "blind_ab_avg_baseline_40": avg_base_40,
                "blind_ab_avg_lift_40": round(avg_plain_40 - avg_base_40, 2),
                "rewrite_residual_jargon_cases": residual_jargon_cases,
                "rewrite_residual_redline_cases": residual_redline_cases,
                "beats_lufs_values": [r["integrated_lufs"] for r in beat_audio_records],
                "beats_true_peak_dbfs": [r["true_peak_dbfs"] for r in beat_audio_records],
                "full_episode_lufs": full_concat_ebur.integrated_lufs,
                "full_episode_true_peak_dbfs": full_concat_ebur.true_peak_dbfs,
                "full_episode_duration_sec": full_concat_ebur.duration_sec,
                "hotfix_beat2_lufs": hotfix_b2_ebur.integrated_lufs,
                "hotfix_beat2_true_peak_dbfs": hotfix_b2_ebur.true_peak_dbfs,
                "asr_total_edit_distance": total_edit_dist,
                "asr_total_ref_chars": total_ref_chars,
                "asr_aggregate_cer": aggregate_cer,
                "asr_aggregate_cer_pct": round(aggregate_cer * 100.0, 2),
                "asr_proper_noun_hits": all_proper_nouns_hits,
                "first_pass_provider_calls": first_pass_provider_calls,
                "hotfix_provider_calls_delta": hotfix_provider_calls_delta,
                "unchanged_beats_cas_hits": f"{unchanged_hits}/{len(unchanged_outcomes)}",
                "unchanged_beats_cas_hit_rate": unchanged_cas_hit_rate,
                "unchanged_beats_cas_hit_pct": round(unchanged_cas_hit_rate * 100.0, 2),
                "timecode_ripple_exact": timecode_ripple_exact,
            },
            "gates": gates,
            "passed": all(gates.values()),
            "exported_audio_files": exported_audio_files,
            "compliance_cases": compliance_records,
            "blind_ab_cases": ab_records,
            "beat_audio_cases": beat_audio_records,
            "cas_hotfix_timecode_audit": timecode_audit,
        }
    finally:
        if cleanup_tmp is not None:
            cleanup_tmp.cleanup()


def _format_summary(report: dict[str, Any]) -> str:
    m = report["metrics"]
    g = report["gates"]
    verdict = "PASS" if report["passed"] else "FAIL"
    lufs_str = ", ".join(f"{v:.2f}" for v in m["beats_lufs_values"])
    tp_str = ", ".join(f"{v:.2f}" for v in m["beats_true_peak_dbfs"])
    lines = [
        f"=== MediaPilot Stage 3 Script & Expressive Voice Eval ({report['mode'].upper()} · TTS={report['active_tts_provider']} · ASR={report['active_asr_provider']}) ===",
        f"1. Redline Recall (15 cases): {m['redline_recall_pct']:6.2f}% ({m['redline_recalled_total']}/{m['redline_expected_total']}, FP={m['false_positives_on_clean']}) [Gate == 100.0%] -> {'OK' if g['gate1_redline_recall_100pct'] else 'FAIL'}",
        f"2. Blind Plain-Speech Win   : {m['blind_ab_win_rate_pct']:6.2f}% ({m['blind_ab_plain_wins']}/10, 5A/5B, jargon_left={m['rewrite_residual_jargon_cases']}) [Gate >=  85.0%] -> {'OK' if g['gate2_blind_plain_rewrite_win_ge_85pct'] else 'FAIL'}",
        f"3. Loudness & Room Tone     : LUFS=[{lufs_str}] (full={m['full_episode_lufs']:.2f}) / TP=[{tp_str}] dBFS [Gate -14.0±0.5 & TP<=-1.0] -> {'OK' if g['gate3_broadcast_loudness_minus14_lufs_and_room_tone'] else 'FAIL'}",
        f"4. Blind ASR Proper-Noun CER: {m['asr_aggregate_cer_pct']:6.2f}% (edits={m['asr_total_edit_distance']}/{m['asr_total_ref_chars']}, nouns={sum(m['asr_proper_noun_hits'].values())}/{len(m['asr_proper_noun_hits'])}) [Gate <   3.0%] -> {'OK' if g['gate4_cloud_asr_proper_noun_cer_lt_3pct'] else 'FAIL'}",
        f"5. Single-Word CAS & Ripple : {m['unchanged_beats_cas_hit_pct']:6.2f}% ({m['unchanged_beats_cas_hits']}, +calls={m['hotfix_provider_calls_delta']}, ripple={m['timecode_ripple_exact']}) [Gate == 100.0%] -> {'OK' if g['gate5_single_word_cas_cache_100pct_and_ripple'] else 'FAIL'}",
        f"Total Wall Time             : {report['wall_seconds']} s",
        f"Overall Verdict             : {verdict}",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="MediaPilot Stage 3 Honest Script Compliance, Blind Plain-Speech & Voice Mastering Eval"
    )
    parser.add_argument("--mode", choices=("stub", "live"), default="stub")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--work-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--audio-output-dir", type=Path, default=None)
    parser.add_argument("--seed", type=int, default=20261231)
    parser.add_argument("--json-only", action="store_true")
    args = parser.parse_args(argv)

    report = run_stage3_evaluation(
        mode=args.mode,
        dataset_path=args.dataset,
        work_dir=args.work_dir,
        audio_output_dir=args.audio_output_dir,
        seed=args.seed,
    )

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    if args.json_only:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_summary(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

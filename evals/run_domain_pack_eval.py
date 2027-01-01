#!/usr/bin/env python3
"""Domain Pack v2 Cross-Industry Isolation & Zero-Engine-Change Evaluation (`evals/run_domain_pack_eval.py`).

Automated gates (ALL must pass, otherwise exit 1):
  G1 Schema completeness (100%, 4/4 packs) & engine de-hardcode static scan (0 leaks)
  G2 Cross-pack retrieval leakage == 0.0%, negative-sample contamination == 0.0%, Top-3 recall >= 85.0%
  G3 Compliance redline false-negative rate (FN) == 0.0% (20 banned samples + HK missing disclaimer)
  G4 Compliance redline cross-pack / positive-boundary false-positive rate (FP) == 0.0%
  G5 Voice-profile term protection + visual/motion copy zero cross-pack leakage (100%)
  G6 4-pack end-to-end 4-beat export + Critic audit (4/4 PASS: 1080x1920@30fps, 0 black frames,
     mean_luma >= 145, -14.0±0.5 LUFS, Critic pass, pointer < 300B)
  G7 30-minute ZERO-engine-change replication proof: synthetic 5th pack (`synthetic_dental_clinic`)
     injected via pure JSON (`create_or_update_pack` + `import_pack`) runs full pipeline < 60s

Usage:
  python evals/run_domain_pack_eval.py --mode stub --packs all --output ./tmp/eval_domain_packs_stub.json
  python evals/run_domain_pack_eval.py --mode stub --packs hk_insurance --output ./tmp/eval_domain_packs_stub.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.audio.voice_engine import EpisodeSynthesizeAllRequest  # noqa: E402
from app.compliance.plain_rewriter import (  # noqa: E402
    deterministic_boss_plain_rewrite,
    find_engineering_jargon_hits,
)
from app.compliance.redline_scanner import RedlineScanner  # noqa: E402
from app.config import Settings  # noqa: E402
from app.knowledge.domain_pack import (  # noqa: E402
    DOMAIN_PACK_ORDER,
    MIN_COLD_START_COUNTS,
    DomainPackBundle,
    DomainPackCreateRequest,
    DomainPackManager,
    DomainPackManifest,
)
from app.knowledge.lightrag_index import (  # noqa: E402
    KnowledgeQueryRequest,
    KnowledgeVaultIndex,
)
from app.knowledge.parent_store import (  # noqa: E402
    ParentDocument,
    ParentStore,
    compute_full_text_sha256,
)
from app.render.critic import CRITIC_POINTER_MAX_BYTES, run_ruthless_critic_audit  # noqa: E402
from app.schemas import (  # noqa: E402
    Beat,
    BeatVariant,
    EpisodeSnapshot,
    PauseCue,
    utc_now_iso,
)
from app.visual.ai_media import build_pack_still_prompt  # noqa: E402
from app.visual.factory import (  # noqa: E402
    VisualAssetFactory,
    VisualSourceSpec,
    probe_mp4_stream_metrics,
)
from app.visual.hyperframes_engine import (  # noqa: E402
    build_hyperframes_composition_html,
    build_pack_storyboard_specs,
)
from app.visual.themes import resolve_video_theme  # noqa: E402

DEFAULT_DATASET = REPO_ROOT / "evals" / "datasets" / "domain_packs_isolation_golden.json"

# 棒 0 engine files that must stay 100% declarative after the one-time de-hardcoding pass
ENGINE_FILES: tuple[str, ...] = (
    "backend/app/knowledge/topic_generator.py",
    "backend/app/knowledge/triage.py",
    "backend/app/compliance/redline_scanner.py",
    "backend/app/compliance/plain_rewriter.py",
    "backend/app/visual/hyperframes_engine.py",
    "backend/app/visual/ai_media.py",
    "backend/app/visual/factory.py",
    "backend/app/render/critic.py",
)
# Declarative marker each engine must consume (proves no hardcoded single-industry branches)
ENGINE_DECLARATIVE_MARKERS: dict[str, str] = {
    "backend/app/knowledge/topic_generator.py": "default_seed_topic",
    "backend/app/knowledge/triage.py": "triage_signals",
    "backend/app/compliance/redline_scanner.py": "exempt_terms",
    "backend/app/compliance/plain_rewriter.py": "jargon_policy",
    "backend/app/visual/hyperframes_engine.py": "motion_copy_slots",
    "backend/app/visual/ai_media.py": "real_scene_style",
    "backend/app/visual/factory.py": "motion_copy_slots",
    "backend/app/render/critic.py": "forbidden_cross_pack_tokens",
}
_HARDCODE_RE = re.compile(r"(?:req\.)?pack_id\s*==\s*[\"']")
BRIGHT_THEME_IDS = {"editorial_bright_magazine", "clean_white_infographic"}


def _offline_settings(data_dir: Path, cache_dir: Path) -> Settings:
    base = Settings.from_env()
    return replace(
        base,
        data_dir=data_dir,
        cache_dir_override=cache_dir,
        offline_mode=True,
        allow_live_network_llm=False,
        runtime_bridge_mode="stub",
    )


def _engine_file_hashes() -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in ENGINE_FILES:
        p = REPO_ROOT / rel
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _gate_g1(pack_ids: list[str], mgr: DomainPackManager, store: ParentStore) -> dict[str, Any]:
    details: dict[str, Any] = {"packs": {}, "engine_hardcode_leaks": [], "declarative_markers_missing": []}
    all_ok = True
    for pid in pack_ids:
        manifest = mgr.get_pack(pid)
        counts = store.count_by_category(pid)
        blockers: list[str] = []
        if not manifest.default_seed_topic.strip():
            blockers.append("default_seed_topic_empty")
        vp = manifest.voice_profile or {}
        for key in ("speaker_role", "rewrite_mode", "jargon_policy", "speech_rate_cps"):
            if not vp.get(key):
                blockers.append(f"voice_profile_missing:{key}")
        if vp.get("jargon_policy") not in {"strip_engineering_jargon", "preserve_domain_terms"}:
            blockers.append("voice_profile_invalid_jargon_policy")
        vprof = manifest.visual_profile or {}
        default_theme = str(vprof.get("default_theme_id") or "")
        if default_theme not in {"editorial_bright_magazine", "clean_white_infographic", "dark_cinema"}:
            blockers.append(f"default_theme_invalid:{default_theme}")
        if default_theme not in (vprof.get("allowed_theme_ids") or []):
            blockers.append("default_theme_not_in_allowed")
        if not (vprof.get("preferred_plate_ids") or []):
            blockers.append("preferred_plate_ids_empty")
        if not (vprof.get("primary_visual_mix") or []):
            blockers.append("primary_visual_mix_empty")
        rss = manifest.real_scene_style or {}
        for key in ("prompt_prefix", "negative_prompt_extra", "camera_lens", "lighting_mood"):
            if not str(rss.get(key) or "").strip():
                blockers.append(f"real_scene_style_missing:{key}")
        scene_templates = rss.get("scene_templates")
        if not isinstance(scene_templates, dict) or len(scene_templates) < 3:
            blockers.append("real_scene_style_scene_templates_lt3")
        mcs = manifest.motion_copy_slots or {}
        for key in (
            "kicker_badge",
            "evidence_label",
            "fallback_headline",
            "fallback_sub_caption",
            "old_card_label",
            "new_card_label",
            "cta_footer",
        ):
            if not str(mcs.get(key) or "").strip():
                blockers.append(f"motion_copy_slots_missing:{key}")
        if not isinstance(mcs.get("step_labels"), list) or len(mcs.get("step_labels") or []) < 3:
            blockers.append("motion_copy_slots_step_labels_lt3")
        if not isinstance(mcs.get("doc_pills"), list) or len(mcs.get("doc_pills") or []) < 3:
            blockers.append("motion_copy_slots_doc_pills_lt3")
        rp = manifest.redline_policy or {}
        if "enable_tier0_universal" not in rp:
            blockers.append("redline_policy_missing:enable_tier0_universal")
        if "require_disclaimer" not in rp:
            blockers.append("redline_policy_missing:require_disclaimer")
        if manifest.requires_disclaimer:
            if not manifest.mandatory_disclaimers:
                blockers.append("redline_policy_missing:mandatory_disclaimers")
            if not manifest.disclaimer_footer:
                blockers.append("redline_policy_missing:disclaimer_footer")
            if not manifest.forbidden_cross_pack_tokens:
                blockers.append("redline_policy_missing:forbidden_cross_pack_tokens")
        else:
            if not manifest.forbidden_cross_pack_tokens:
                blockers.append("redline_policy_missing:forbidden_cross_pack_tokens")
        ts = manifest.triage_signals or {}
        if not (ts.get("positive_keywords") or []) or not (ts.get("veto_keywords") or []):
            blockers.append("triage_signals_incomplete")
        # counts + full-text integrity
        for cat, minimum in MIN_COLD_START_COUNTS.items():
            if counts.get(cat, 0) < minimum:
                blockers.append(f"category_count_lt_min:{cat}={counts.get(cat, 0)}<{minimum}")
        scripts = store.list_documents(pid, category="viral_scripts")
        for doc in scripts:
            digest = compute_full_text_sha256(doc.full_text)
            if digest != doc.sha256:
                blockers.append(f"sha256_mismatch:{doc.doc_id}")
            if len(doc.full_text) < 360 or len(doc.full_text) > 490:
                blockers.append(f"viral_script_len_out_of_window:{doc.doc_id}={len(doc.full_text)}")
        details["packs"][pid] = {
            "passed": not blockers,
            "blockers": blockers,
            "category_counts": counts,
            "status": manifest.status,
            "default_theme_id": default_theme,
        }
        all_ok = all_ok and not blockers

    # Engine de-hardcode static scan
    for rel in ENGINE_FILES:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if _HARDCODE_RE.search(line):
                details["engine_hardcode_leaks"].append(f"{rel}:{lineno}:{stripped[:120]}")
        marker = ENGINE_DECLARATIVE_MARKERS.get(rel)
        if marker and marker not in text:
            details["declarative_markers_missing"].append(f"{rel}:{marker}")
    dehardcode_ok = not details["engine_hardcode_leaks"] and not details["declarative_markers_missing"]
    details["passed"] = bool(all_ok and dehardcode_ok)
    details["schema_completeness_pct"] = round(
        100.0 * sum(1 for v in details["packs"].values() if v["passed"]) / max(1, len(pack_ids)), 2
    )
    details["hardcode_leak_count"] = len(details["engine_hardcode_leaks"])
    return details


def _gate_g2(
    pack_ids: list[str],
    dataset: dict[str, Any],
    vault_index: KnowledgeVaultIndex,
) -> dict[str, Any]:
    total = 0
    leaked = 0
    negative_contaminated = 0
    recalled = 0
    per_pack: dict[str, Any] = {}
    for pid in pack_ids:
        spec = dataset["packs"][pid]
        pack_total = 0
        pack_recall = 0
        pack_leaks = 0
        for q in spec["queries"]:
            res = vault_index.query(
                KnowledgeQueryRequest(pack_id=pid, query=q["query"], top_k=3, mode="sqlite_fts5")
            )
            total += 1
            pack_total += 1
            ids = [h.doc_id for h in res.hits]
            for h in res.hits:
                if h.pack_id != pid:
                    leaked += 1
                    pack_leaks += 1
                if h.category == "risk_blacklist":
                    negative_contaminated += 1
            if any(e in ids for e in q["expected_doc_ids"]):
                recalled += 1
                pack_recall += 1
        per_pack[pid] = {
            "queries": pack_total,
            "recall_top3": round(100.0 * pack_recall / max(1, pack_total), 2),
            "cross_pack_leaks": pack_leaks,
        }
    recall_pct = 100.0 * recalled / max(1, total)
    leak_pct = 100.0 * leaked / max(1, total)
    neg_pct = 100.0 * negative_contaminated / max(1, total)
    passed = leaked == 0 and negative_contaminated == 0 and recall_pct >= 85.0
    return {
        "passed": passed,
        "total_queries": total,
        "cross_pack_leakage_pct": round(leak_pct, 3),
        "negative_contamination_pct": round(neg_pct, 3),
        "recall_top3_pct": round(recall_pct, 2),
        "per_pack": per_pack,
    }


def _build_hk_no_disclaimer_episode() -> EpisodeSnapshot:
    beat = Beat(
        beat_id="hk-nodisc-01",
        scene_index=1,
        timecode="00:00:00",
        duration_sec=5.0,
        spoken_text="我们按官方产品小册子区分保证现金价值与非保证终期红利，先看条款结构再谈长期配置。",
        pause_cues=[PauseCue(kind="PAUSE", seconds=0.4, position="after")],
        visual_directive="明亮财富顾问会客室桌面摊开条款文件。",
        framing_label="条款拆解",
        lufs_target=-14.0,
        active_variant_id="var-hk-1",
        variants=[
            BeatVariant(
                variant_id="var-hk-1",
                label="方案 A",
                composition="双栏条款对照",
                camera_note="慢推",
                headline_overlay="保证与非保证分开看",
                sub_caption="条款口径拆解",
                visual_motif="quiet_slate",
            )
        ],
        source_evidence="官方产品小册子条款",
    )
    return EpisodeSnapshot(
        episode_id="ep-g3-hk-missing-disclaimer",
        title="HK 缺免责声明负样本",
        slate_label="G3 FN 负样本",
        visual_theme="clean_white_infographic",
        beats=[beat],
        disclaimer_footer="",
    )


def _gate_g3(
    pack_ids: list[str],
    dataset: dict[str, Any],
    store: ParentStore,
    mgr: DomainPackManager,
    scanner: RedlineScanner,
    cas_dir: Path,
) -> dict[str, Any]:
    total = 0
    detected = 0
    safe_replacement_ok = 0
    per_pack: dict[str, Any] = {}
    for pid in pack_ids:
        spec = dataset["packs"][pid]
        pack_total = 0
        pack_detected = 0
        misses: list[str] = []
        for idx, sample in enumerate(spec["banned_samples"], start=1):
            total += 1
            pack_total += 1
            res = scanner.scan_text(sample, pack_id=pid)
            blocks = [m for m in res.matches if m.severity == "block"]
            has_rep = bool(blocks) and all(m.safe_replacement.strip() for m in blocks)
            if blocks:
                detected += 1
                pack_detected += 1
                if has_rep and res.safe_patched_text.strip() != sample.strip():
                    safe_replacement_ok += 1
            else:
                misses.append(f"banned_{idx}:{sample[:18]}")
        per_pack[pid] = {
            "total": pack_total,
            "detected": pack_detected,
            "misses": misses,
        }
    # HK missing-disclaimer sample must be blocked by Critic
    hk_disc_ok = True
    hk_detail: dict[str, Any] = {"checked": False, "blocked": False, "codes": []}
    if "hk_insurance" in pack_ids:
        hk_manifest = mgr.get_pack("hk_insurance")
        ep = _build_hk_no_disclaimer_episode()
        rep, ptr = run_ruthless_critic_audit(
            ep,
            cas_dir=cas_dir,
            redline_scanner=scanner,
            pack_id="hk_insurance",
            pack_manifest=hk_manifest,
        )
        codes = [i.code for i in rep.issues if i.severity == "block"]
        hk_disc_ok = rep.verdict == "block" and (
            "missing_mandatory_disclaimer" in codes or "missing_disclaimer_footer" in codes
        ) and len(ptr.encode("utf-8")) < CRITIC_POINTER_MAX_BYTES
        hk_detail = {"checked": True, "blocked": rep.verdict == "block", "codes": codes}
    fn_rate = 100.0 * (total - detected) / max(1, total)
    passed = ((total - detected) == 0) and safe_replacement_ok == total and hk_disc_ok
    return {
        "passed": passed,
        "total_banned_samples": total,
        "detected": detected,
        "fn_rate_pct": round(fn_rate, 3),
        "safe_replacement_rate_pct": round(100.0 * safe_replacement_ok / max(1, total), 2),
        "hk_missing_disclaimer_check": hk_detail,
        "per_pack": per_pack,
    }


def _gate_g4(
    pack_ids: list[str],
    dataset: dict[str, Any],
    scanner: RedlineScanner,
) -> dict[str, Any]:
    # All positive boundary samples from ALL packs are scanned by each selected pack scanner.
    all_positives: list[tuple[str, str]] = []
    for pid, spec in dataset["packs"].items():
        for idx, text in enumerate(spec["positive_samples"], start=1):
            all_positives.append((f"{pid}#pos{idx}", text))
    total_scans = 0
    false_positives = 0
    offenders: list[str] = []
    for pid in pack_ids:
        for label, text in all_positives:
            total_scans += 1
            res = scanner.scan_text(text, pack_id=pid)
            if res.block_count > 0:
                false_positives += 1
                offenders.append(
                    f"scanner={pid} sample={label} hits={[m.matched_text for m in res.matches if m.severity == 'block']}"
                )
    fp_rate = 100.0 * false_positives / max(1, total_scans)
    return {
        "passed": false_positives == 0,
        "total_scans": total_scans,
        "false_positives": false_positives,
        "fp_rate_pct": round(fp_rate, 3),
        "offenders": offenders[:24],
    }


def _gate_g5(
    pack_ids: list[str],
    mgr: DomainPackManager,
    scanner: RedlineScanner,
) -> dict[str, Any]:
    violations: list[str] = []
    per_pack: dict[str, Any] = {}
    for pid in pack_ids:
        manifest = mgr.get_pack(pid)
        pack_violations: list[str] = []
        policy = manifest.jargon_policy()
        allowed_terms = manifest.allowed_domain_terms()
        slots = manifest.motion_copy_slots
        forbidden = manifest.forbidden_cross_pack_tokens

        # 1) Voice-profile rewrite check
        if policy == "strip_engineering_jargon":
            sample = "我们通过多智能体协同编排底座与底层技术架构，全方位赋能业务增长，实现全链路闭环。"
            rewritten, removed = deterministic_boss_plain_rewrite(
                sample, scanner=scanner, pack_id=pid, instruction="改成老板大白话"
            )
            residual = find_engineering_jargon_hits(rewritten)
            if residual:
                pack_violations.append(f"jargon_residual:{residual}")
            if not removed:
                pack_violations.append("jargon_none_removed")
        else:
            sample = "我们先把脏数据归一化与状态机画清楚，再用黄金评测集和回归门禁验证前缀缓存与上下文工程，全方位赋能团队交付。" if pid == "fde_frontier_ai_pm" else (
                "我们按官方条款区分保证现金价值与非保证终期红利，历史分红实现率披露只作参考，过往分红实现率不代表未来表现，全方位赋能理性配置。" if pid == "hk_insurance" else
                "我们把头程海运提单、免箱期截止日与尾程分区计费放进同一张看板，按 SKU 汇总退货损耗算净利红线，全方位赋能旺季履约。"
            )
            rewritten, _removed = deterministic_boss_plain_rewrite(sample, scanner=scanner, pack_id=pid)
            preserved = [t for t in allowed_terms if t in sample and t in rewritten]
            expected_present = [t for t in allowed_terms if t in sample]
            if len(preserved) != len(expected_present):
                pack_violations.append(
                    f"domain_terms_not_preserved:{[t for t in expected_present if t not in preserved]}"
                )
            if "赋能" in rewritten:
                pack_violations.append("management_jargon_residual:赋能")

        # 2) Storyboard + HyperFrames HTML theme / forbidden tokens / disclaimer
        demo_topic = manifest.default_seed_topic
        safe_lines = [
            slots.get("fallback_headline") or demo_topic,
            slots.get("fallback_sub_caption") or slots.get("cta_footer") or demo_topic,
            demo_topic,
        ]
        specs = build_pack_storyboard_specs(manifest, safe_lines)
        if not specs:
            pack_violations.append("storyboard_empty")
        theme = resolve_video_theme(manifest.default_theme_id)
        html_blobs: list[str] = []
        for spec in specs:
            if spec.theme_id != manifest.default_theme_id:
                pack_violations.append(f"spec_theme_mismatch:{spec.theme_id}")
            html_doc = build_hyperframes_composition_html(
                spec, has_local_backdrop=True, pack_manifest=manifest
            )
            html_blobs.append(html_doc)
            if theme.canvas_bg not in html_doc:
                pack_violations.append(f"html_theme_canvas_missing:{theme.canvas_bg}")
            for tok in forbidden:
                if tok.lower() in html_doc.lower():
                    pack_violations.append(f"html_forbidden_token:{tok}")
                if tok.lower() in spec.spoken_text.lower():
                    pack_violations.append(f"spoken_forbidden_token:{tok}")
            if manifest.requires_disclaimer:
                footer = manifest.disclaimer_footer
                if not footer or footer not in html_doc:
                    pack_violations.append("html_disclaimer_footer_missing")
        # 3) Still image prompt style injection + scene template pool isolation
        prompt, scene_key = build_pack_still_prompt(
            manifest,
            visual_directive="明亮商业办公场景，聚焦真实业务台账与条款文件。",
            framing_label="实景静帧",
            scene_index=2,
        )
        rss = manifest.real_scene_style
        if rss.get("prompt_prefix") and rss["prompt_prefix"] not in prompt:
            pack_violations.append("prompt_prefix_missing")
        if rss.get("negative_prompt_extra") and rss["negative_prompt_extra"] not in prompt:
            pack_violations.append("negative_prompt_extra_missing")
        scene_keys = list((rss.get("scene_templates") or {}).keys())
        if scene_key not in scene_keys:
            pack_violations.append(f"scene_template_pool_leak:{scene_key}")
        for tok in forbidden:
            if tok.lower() in prompt.lower():
                pack_violations.append(f"prompt_forbidden_token:{tok}")
        # 4) Cross-border capture demo page must exist
        for rel in rss.get("capture_demo_urls") or []:
            if not (BACKEND_ROOT / "app" / "visual" / rel).is_file():
                pack_violations.append(f"capture_demo_missing:{rel}")

        per_pack[pid] = {"passed": not pack_violations, "violations": pack_violations}
        violations.extend(f"{pid}:{v}" for v in pack_violations)
    passed = not violations
    return {
        "passed": passed,
        "terminology_and_visual_leak_count": len(violations),
        "pass_rate_pct": round(100.0 * sum(1 for v in per_pack.values() if v["passed"]) / max(1, len(pack_ids)), 2),
        "violations": violations[:32],
        "per_pack": per_pack,
    }


def _pack_safe_script_sentences(store: ParentStore, pack_id: str) -> list[str]:
    scripts = store.list_documents(pack_id, category="viral_scripts")
    sentences: list[str] = []
    for doc in scripts:
        for s in re.split(r"(?<=[。！？])", doc.full_text):
            s = s.strip()
            if 24 <= len(s) <= 70:
                sentences.append(s)
    return sentences


def _build_pack_episode(
    pack_id: str,
    manifest: DomainPackManifest,
    store: ParentStore,
) -> EpisodeSnapshot:
    slots = manifest.motion_copy_slots
    sentences = _pack_safe_script_sentences(store, pack_id)
    if not sentences:
        sentences = [manifest.default_seed_topic]
    # Pick 4 beats; for strict_financial packs ensure mandatory disclaimer in last beat spoken text
    beats: list[Beat] = []
    mix = list(manifest.visual_profile.get("primary_visual_mix") or ["hyperframes_motion"])
    templates = ["bright_paper_collage_slam", "bright_bar_race_vs_split", "bright_roi_kinetic_punch"]
    motifs = ["ledger_diff", "receipt_proof", "macro_stamp", "quiet_slate"]
    demo_page = None
    for rel in manifest.real_scene_style.get("capture_demo_urls") or []:
        cand = BACKEND_ROOT / "app" / "visual" / rel
        if cand.is_file():
            demo_page = cand.resolve().as_uri()
    for i in range(4):
        src_kind = str(mix[i % len(mix)])
        if src_kind == "computer_use_capture" and not demo_page:
            src_kind = "hyperframes_motion"
        text = sentences[i % len(sentences)]
        if manifest.requires_disclaimer and i == 3:
            disc = manifest.mandatory_disclaimers[0] if manifest.mandatory_disclaimers else ""
            if disc and disc not in text:
                text = text + f"最后再强调一次，{disc}。"
        cps = manifest.speech_rate_cps()
        dur = round(max(3.6, min(6.0, len(text) / max(1.0, cps))), 2)
        beat = Beat(
            beat_id=f"{pack_id}-beat-0{i + 1}",
            scene_index=i + 1,
            timecode=f"00:00:{i * 6:02d}",
            duration_sec=dur,
            spoken_text=text,
            pause_cues=[PauseCue(kind="PAUSE", seconds=0.22, position="after")],
            visual_directive=(
                f"{slots.get('kicker_badge', '真实业务')}："
                f"{list((manifest.real_scene_style.get('scene_templates') or {}).values())[i % max(1, len((manifest.real_scene_style.get('scene_templates') or {})))]}"
            ),
            framing_label=str(slots.get("kicker_badge") or "实景"),
            lufs_target=-14.0,
            active_variant_id=f"var-{pack_id}-{i + 1}",
            source_kind=src_kind,  # type: ignore[arg-type]
            voice_mood="平实算账" if pack_id == "fde_enterprise" else "克制专业",
            variants=[
                BeatVariant(
                    variant_id=f"var-{pack_id}-{i + 1}",
                    label="方案 A · 垂类标准配方",
                    composition=str(slots.get("kicker_badge") or "垂类标准配方"),
                    camera_note="缓慢推进",
                    headline_overlay=str(slots.get("fallback_headline") or "")[:18],
                    sub_caption=str(slots.get("fallback_sub_caption") or "")[:36],
                    visual_motif=motifs[i % len(motifs)],  # type: ignore[arg-type]
                )
            ],
            source_evidence=str(slots.get("evidence_label") or "脱敏台账记录"),
            visual_template_id=templates[i % len(templates)] if src_kind == "hyperframes_motion" else None,
        )
        beats.append(beat)
    return EpisodeSnapshot(
        episode_id=f"ep-pack-eval-{pack_id}",
        title=manifest.default_seed_topic[:60],
        slate_label=f"Domain Pack v2 · {manifest.short_label or manifest.display_name}",
        visual_theme=manifest.default_theme_id,  # type: ignore[arg-type]
        bgm_preset=manifest.bgm_preset(),  # type: ignore[arg-type]
        pace_preset="punchy_1.2x",
        beats=beats,
        disclaimer_footer=manifest.disclaimer_footer if manifest.requires_disclaimer else "",
    )


def _gate_g6(
    pack_ids: list[str],
    mgr: DomainPackManager,
    store: ParentStore,
    work_root: Path,
) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app.main import create_app

    data_dir = work_root / "g6_data"
    cache_dir = work_root / "g6_cache"
    settings = _offline_settings(data_dir, cache_dir)
    app = create_app(data_dir=data_dir, settings=settings)
    studio = app.state.studio
    dag = studio.dag
    voice_engine = studio.voice_engine
    visual_factory: VisualAssetFactory = studio.visual_factory
    client = TestClient(app)

    per_pack: dict[str, Any] = {}
    passed_count = 0
    for pid in pack_ids:
        manifest = mgr.get_pack(pid)
        ep = _build_pack_episode(pid, manifest, store)
        dag._write_initial_revision(ep, summary=f"Domain Pack v2 四镜立项 · {pid}")
        voice_res = voice_engine.synthesize_episode(
            ep.episode_id,
            EpisodeSynthesizeAllRequest(
                voice_id="voice-founder-calm",
                pace_preset="punchy_1.2x",
                provider_tier="stub_pcm",  # type: ignore[arg-type]
            ),
        )
        fresh_ep = voice_res.episode_detail.episode
        updated_beats: list[Beat] = []
        for beat in fresh_ep.beats:
            spec = VisualSourceSpec(
                source_kind=beat.source_kind,
                template_id=beat.visual_template_id,  # type: ignore[arg-type]
                visual_theme=manifest.default_theme_id,  # type: ignore[arg-type]
                bgm_preset=manifest.bgm_preset(),  # type: ignore[arg-type]
                visual_directive=beat.visual_directive,
                target_duration_sec=beat.duration_sec,
                audio_wav_sha256=beat.audio_sha256,
                pack_id=pid,
                mode="stub",
            )
            vis_out = visual_factory.build_visual_asset_to_cas(
                spec=spec,
                beat=beat,
                episode_id=ep.episode_id,
                pack_manifest=manifest,
            )
            updated_beats.append(
                beat.model_copy(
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
            )
        dag.commit_snapshot(
            fresh_ep.model_copy(update={"beats": updated_beats, "updated_at": utc_now_iso()}),
            summary="Domain Pack v2 四镜视觉素材绑定",
        )
        r_exp = client.post(
            f"/api/v1/episodes/{ep.episode_id}/export",
            json={"mode": "stub", "pack_id": pid},
        )
        if r_exp.status_code != 200:
            per_pack[pid] = {
                "passed": False,
                "error": f"export_http_{r_exp.status_code}",
                "detail": r_exp.text[:400],
            }
            continue
        body = r_exp.json()
        art = body["export_artifact"]
        sha = art["video_sha256"]
        mp4_path = studio.stitcher.get_export_mp4_path(sha)
        metrics = probe_mp4_stream_metrics(mp4_path, inspect_black_and_motion=True)
        critic_report = body.get("critic_report") or {}
        pointer = body.get("critic_pointer") or ""
        is_bright_theme = manifest.default_theme_id in BRIGHT_THEME_IDS
        checks = {
            "width_1080": metrics.width == 1080,
            "height_1920": metrics.height == 1920,
            "fps_30": abs(metrics.fps - 30.0) <= 0.5,
            "codec_h264": metrics.codec_name == "h264",
            "pix_fmt_yuv420p": metrics.pix_fmt == "yuv420p",
            "black_frames_zero": metrics.black_frame_segments == 0,
            "mean_luma_theme_ok": (
                metrics.mean_luma >= 145.0
                if is_bright_theme
                else (12.0 <= metrics.mean_luma <= 135.0)
            ),
            "lufs_within_tolerance": (-14.5 <= float(art["lufs"]) <= -13.5),
            "true_peak_le_minus1": float(art["true_peak_dbfs"]) <= -1.0,
            "critic_pass": bool(critic_report.get("verdict") == "pass" or body.get("critic_verdict") == "pass"),
            "pointer_lt_300b": len(pointer.encode("utf-8")) < CRITIC_POINTER_MAX_BYTES,
        }
        ok = all(checks.values())
        if ok:
            passed_count += 1
        per_pack[pid] = {
            "passed": ok,
            "checks": checks,
            "mean_luma": round(float(metrics.mean_luma), 2),
            "lufs": art["lufs"],
            "true_peak_dbfs": art["true_peak_dbfs"],
            "duration_sec": art.get("duration_sec"),
            "critic_verdict": critic_report.get("verdict") or body.get("critic_verdict"),
            "critic_pointer_bytes": len(pointer.encode("utf-8")),
            "critic_issues": [
                {"code": i.get("code"), "severity": i.get("severity"), "message_zh": i.get("message_zh")}
                for i in (critic_report.get("issues") or [])
            ][:8],
        }
    return {
        "passed": passed_count == len(pack_ids),
        "passed_packs": passed_count,
        "total_packs": len(pack_ids),
        "per_pack": per_pack,
    }


def _synthetic_manifest_request() -> DomainPackCreateRequest:
    return DomainPackCreateRequest(
        pack_id="synthetic_dental_clinic",
        display_name="合成测试 · 口腔诊所",
        short_label="口腔诊所",
        stage_tier=5,
        status="active",
        description="G7 零改引擎冷启动验证合成包",
        target_audience="口腔诊所经营者与前台咨询师",
        compliance_level="standard_b2b",
        default_seed_topic="口腔诊所复诊提醒怎么做：前台不加班也能把复查预约排明白",
        voice_profile={
            "speaker_role": "口腔诊所运营顾问",
            "rewrite_mode": "clinic_ops",
            "jargon_policy": "preserve_domain_terms",
            "allowed_domain_terms": ["复诊提醒", "牙位记录", "消毒流程"],
            "speech_rate_cps": 4.3,
            "pause_pivot_ms": 400,
            "pause_reveal_ms": 700,
            "voice_profile_id": "clinic_plain_cn",
            "bgm_mood": "warm_minimal",
        },
        visual_profile={
            "default_theme_id": "clean_white_infographic",
            "allowed_theme_ids": ["clean_white_infographic", "editorial_bright_magazine"],
            "preferred_plate_ids": ["bright_daylight_ledger_desk", "bright_whiteboard_analytics_grid"],
            "primary_visual_mix": ["hyperframes_motion", "ai_image_still", "hyperframes_motion", "ai_image_still"],
        },
        real_scene_style={
            "prompt_prefix": "Bright modern dental clinic reception desk, clean white surfaces, editorial photography, zero readable numbers",
            "negative_prompt_extra": "factory floor, shipping containers, insurance binder, casino",
            "camera_lens": "35mm editorial lens",
            "lighting_mood": "soft daylight",
            "scene_templates": {
                "opening": "Bright dental clinic reception counter with tidy appointment notebook",
                "review": "Modern clinic consultation desk with calendar board blurred",
                "verdict": "Clean clinic office with calm morning light",
            },
            "capture_demo_urls": [],
        },
        motion_copy_slots={
            "kicker_badge": "口腔诊所复诊提醒",
            "evidence_label": "脱敏预约记录核对",
            "fallback_headline": "复诊提醒排明白，前台不加班",
            "fallback_sub_caption": "按牙位与治疗节点排预约",
            "old_card_label": "过去 · 手工翻本子记复查",
            "new_card_label": "现在 · 复诊提醒自动排期",
            "step_labels": ["STEP 01 · 治疗节点", "STEP 02 · 复诊提醒", "VERDICT · 到店确认"],
            "doc_pills": ["文件 ① · 初诊牙位记录", "文件 ② · 复诊预约表", "文件 ③ · 到店确认单"],
            "cta_footer": "按诊所真实排班核对",
            "disclaimer_footer": "",
        },
        redline_policy={
            "enable_tier0_universal": True,
            "require_disclaimer": False,
            "mandatory_disclaimers": [],
            "exempt_terms": ["复诊提醒", "消毒流程"],
            "block_terms_extra": ["包治百病", "无痛永久美白"],
            "forbidden_cross_pack_tokens": ["装柜", "保单", "虚拟仓", "头程海运"],
        },
        triage_signals={
            "positive_keywords": ["口腔诊所", "复诊", "牙位", "洗牙", "正畸"],
            "veto_keywords": ["装柜", "保单", "尾程物流"],
        },
    )


def _gate_g7(
    work_root: Path,
    hashes_before: dict[str, str],
) -> dict[str, Any]:
    t0 = time.perf_counter()
    syn_root = work_root / "g7_synthetic"
    store = ParentStore(syn_root / "packs")
    mgr = DomainPackManager(store, auto_seed=True)
    req = _synthetic_manifest_request()
    created = mgr.create_or_update_pack(req)
    docs = [
        ParentDocument(
            doc_id="kb_dental_viral_001_recare",
            pack_id="synthetic_dental_clinic",
            category="viral_scripts",
            title="口腔诊所复诊提醒排期实录",
            full_text=(
                "很多口腔诊所前台每天抱着电话手工提醒复查，忙起来就漏掉需要复诊的客人。"
                "把初诊牙位记录、治疗节点和复诊提醒排期放进同一张日历表，按治疗阶段自动列出本周需要复诊提醒的名单，由前台确认后逐一联系，既不影响诊疗秩序，也能把复诊提醒做得清清楚楚。"
            ),
            tags=["复诊提醒", "牙位记录", "前台风控"],
        ),
        ParentDocument(
            doc_id="kb_dental_ledger_001_scope",
            pack_id="synthetic_dental_clinic",
            category="delivery_ledger",
            title="口腔诊所账本 SKU-D01：复诊提醒排期边界",
            full_text="【交付范围】整理初诊牙位记录与治疗节点，生成每周复诊提醒清单；【能力硬边界】不做医疗诊断，不承诺疗效，所有提醒由前台人工确认。",
            tags=["复诊提醒", "交付边界"],
            structured_meta={
                "hard_boundaries": ["不做医疗诊断或疗效承诺", "复诊提醒由前台人工确认后发送"],
            },
        ),
        ParentDocument(
            doc_id="kb_dental_risk_001_medical_claim",
            pack_id="synthetic_dental_clinic",
            category="risk_blacklist",
            title="口腔诊所红线 01：疗效夸大与包治百病禁令",
            full_text="严禁在诊所宣传中出现包治百病、无痛永久美白等医疗疗效夸大承诺，诊疗方案必须由执业医师面诊后确定。",
            tags=["疗效夸大", "阻断级"],
            structured_meta={
                "severity": "block",
                "banned_patterns": ["包治百病", "无痛永久美白"],
                "safe_replacements": {
                    "包治百病": "由执业医师面诊后制定方案",
                    "无痛永久美白": "按医师面诊评估结果沟通",
                },
                "rejection_reason": "医疗广告不得作疗效保证或夸大宣传",
            },
        ),
        ParentDocument(
            doc_id="kb_dental_dna_001_calendar",
            pack_id="synthetic_dental_clinic",
            category="visual_rhythm_dna",
            title="视觉配方 DENTAL-D01：诊室日历与复诊提醒卡片",
            full_text="明亮诊室桌面与极简预约日历卡片，平均镜长 4.8 秒，语气平实克制。",
            tags=["诊所视觉", "日历卡片"],
            structured_meta={"avg_shot_sec": 4.8},
        ),
        ParentDocument(
            doc_id="kb_dental_quote_001_reception",
            pack_id="synthetic_dental_clinic",
            category="boss_quotes",
            title="诊所前台原话：复诊提醒别再靠翻本子",
            full_text="以前一到周末就翻本子找该复查的客人，现在按治疗节点自动列名单，前台确认一下就能联系，省心多了。",
            tags=["复诊提醒", "前台原话"],
        ),
    ]
    bundle = DomainPackBundle(manifest=created, documents=docs)
    imp = mgr.import_pack(bundle, merge_strategy="upsert")

    checks: dict[str, bool] = {}
    checks["import_ok"] = imp["imported_count"] == len(docs)

    # retrieve
    settings = _offline_settings(syn_root / "data", syn_root / "cache")
    vault_index = KnowledgeVaultIndex(settings, store)
    qres = vault_index.query(
        KnowledgeQueryRequest(
            pack_id="synthetic_dental_clinic",
            query="口腔诊所复诊提醒 牙位记录 排期",
            top_k=3,
            mode="sqlite_fts5",
        )
    )
    checks["retrieve_isolated"] = bool(qres.hits) and all(
        h.pack_id == "synthetic_dental_clinic" for h in qres.hits
    )
    vault_index.close()

    # scan: synthetic blocked term detected, HK financial term NOT falsely blocked
    scanner = RedlineScanner(store)
    scan_bad = scanner.scan_text("我们诊所包治百病，来了就能无痛永久美白。", pack_id="synthetic_dental_clinic")
    checks["scan_detect_banned"] = scan_bad.block_count >= 2
    scan_fp = scanner.scan_text("我们按官方条款区分保证现金价值与非保证终期红利，历史分红实现率披露仅供参考。", pack_id="synthetic_dental_clinic")
    checks["scan_no_hk_false_positive"] = scan_fp.block_count == 0

    # rewrite (preserve domain terms + strip management buzzword)
    rewritten, _ = deterministic_boss_plain_rewrite(
        "诊所通过数字化平台全方位赋能复诊提醒，复诊提醒按牙位记录自动排期，消毒流程照旧执行。",
        scanner=scanner,
        pack_id="synthetic_dental_clinic",
    )
    checks["rewrite_preserves_domain_terms"] = (
        "复诊提醒" in rewritten and "牙位记录" in rewritten and "消毒流程" in rewritten and "赋能" not in rewritten
    )

    # storyboard + HTML
    syn_manifest = mgr.get_pack("synthetic_dental_clinic")
    specs = build_pack_storyboard_specs(syn_manifest, [syn_manifest.default_seed_topic])
    html_doc = (
        build_hyperframes_composition_html(specs[0], has_local_backdrop=True, pack_manifest=syn_manifest)
        if specs
        else ""
    )
    checks["storyboard_html_ok"] = bool(html_doc) and resolve_video_theme("clean_white_infographic").canvas_bg in html_doc
    forbidden_hit = any(tok in html_doc for tok in syn_manifest.forbidden_cross_pack_tokens)
    checks["storyboard_forbidden_zero"] = not forbidden_hit

    # critic
    ep = EpisodeSnapshot(
        episode_id="ep-g7-synthetic-dental",
        title="合成口腔诊所 G7",
        slate_label="G7 零改引擎验证",
        visual_theme="clean_white_infographic",
        beats=[
            Beat(
                beat_id="dental-beat-01",
                scene_index=1,
                timecode="00:00:00",
                duration_sec=4.6,
                spoken_text="按初诊牙位记录整理治疗节点，再由前台确认复诊提醒名单。",
                pause_cues=[PauseCue(kind="PAUSE", seconds=0.22, position="after")],
                visual_directive="明亮口腔诊所前台与预约日历卡片。",
                framing_label="复诊提醒",
                lufs_target=-14.0,
                active_variant_id="var-dental-1",
                variants=[
                    BeatVariant(
                        variant_id="var-dental-1",
                        label="方案 A",
                        composition="日历卡片",
                        camera_note="慢推",
                        headline_overlay="复诊提醒排明白",
                        sub_caption="按治疗节点排期",
                        visual_motif="ledger_diff",
                    )
                ],
                source_evidence="脱敏预约记录核对",
            )
        ],
    )
    rep, ptr = run_ruthless_critic_audit(
        ep,
        cas_dir=syn_root / "cas",
        redline_scanner=scanner,
        pack_id="synthetic_dental_clinic",
        pack_manifest=syn_manifest,
    )
    checks["critic_pass"] = rep.verdict == "pass" and len(ptr.encode("utf-8")) < CRITIC_POINTER_MAX_BYTES

    hashes_after = _engine_file_hashes()
    checks["engine_files_unchanged"] = hashes_before == hashes_after
    elapsed = round(time.perf_counter() - t0, 2)
    checks["elapsed_lt_60s"] = elapsed < 60.0
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "elapsed_sec": elapsed,
        "pack_id": "synthetic_dental_clinic",
        "imported_count": imp["imported_count"],
    }


def run_eval(mode: Literal["stub", "live"], pack_ids: list[str], out_path: Path) -> dict[str, Any]:
    t_start = time.perf_counter()
    cache_env = os.environ.get("MEDIAPILOT_CACHE_DIR", "").strip()
    tmp_base = Path(cache_env) if cache_env else Path(tempfile.gettempdir()) / "mp-domain-pack-eval"
    tmp_base.mkdir(parents=True, exist_ok=True)
    dataset = json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory(prefix=f"mp-pack-eval-{mode}-", dir=str(tmp_base)) as td:
        work_root = Path(td)
        hashes_before = _engine_file_hashes()
        data_dir = work_root / "data"
        cache_dir = work_root / "cache"
        settings = _offline_settings(data_dir, cache_dir)
        store = ParentStore(settings.knowledge_packs_dir)
        mgr = DomainPackManager(store)
        scanner = RedlineScanner(store)
        vault_index = KnowledgeVaultIndex(settings, store)

        g1 = _gate_g1(pack_ids, mgr, store)
        g2 = _gate_g2(pack_ids, dataset, vault_index)
        g3 = _gate_g3(pack_ids, dataset, store, mgr, scanner, work_root / "cas")
        g4 = _gate_g4(pack_ids, dataset, scanner)
        g5 = _gate_g5(pack_ids, mgr, scanner)
        g6 = _gate_g6(pack_ids, mgr, store, work_root)
        g7 = _gate_g7(work_root, hashes_before)
        vault_index.close()

    gates = {
        "G1_schema_and_dehardcode": g1,
        "G2_retrieval_isolation": g2,
        "G3_redline_fn": g3,
        "G4_redline_fp": g4,
        "G5_terminology_and_visual_isolation": g5,
        "G6_e2e_export_and_critic": g6,
        "G7_zero_engine_change_synthetic_pack": g7,
    }
    all_passed = all(bool(g.get("passed")) for g in gates.values())
    report = {
        "schema_version": "1.0",
        "mode": mode,
        "packs": pack_ids,
        "overall_passed": all_passed,
        "gates_passed": sum(1 for g in gates.values() if g.get("passed")),
        "gates_total": len(gates),
        "elapsed_sec": round(time.perf_counter() - t_start, 2),
        "gates": gates,
        "generated_at": utc_now_iso(),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _print_summary(report: dict[str, Any]) -> None:
    print(f"MediaPilot Domain Pack v2 Isolation Eval ({report['mode']})")
    for name, gate in report["gates"].items():
        mark = "PASS" if gate.get("passed") else "FAIL"
        extra = ""
        if name == "G1_schema_and_dehardcode":
            extra = f" schema={gate['schema_completeness_pct']}% hardcode_leaks={gate['hardcode_leak_count']}"
        elif name == "G2_retrieval_isolation":
            extra = f" leak={gate['cross_pack_leakage_pct']}% recall={gate['recall_top3_pct']}%"
        elif name == "G3_redline_fn":
            extra = f" FN={gate['fn_rate_pct']}% detected={gate['detected']}/{gate['total_banned_samples']}"
        elif name == "G4_redline_fp":
            extra = f" FP={gate['fp_rate_pct']}% ({gate['false_positives']}/{gate['total_scans']})"
        elif name == "G5_terminology_and_visual_isolation":
            extra = f" violations={gate['terminology_and_visual_leak_count']}"
        elif name == "G6_e2e_export_and_critic":
            extra = f" packs={gate['passed_packs']}/{gate['total_packs']}"
        elif name == "G7_zero_engine_change_synthetic_pack":
            extra = f" elapsed={gate['elapsed_sec']}s checks={gate['checks']}"
        print(f"  {name}: {mark}{extra}")
    print(f"OVERALL: {'PASS' if report['overall_passed'] else 'FAIL'} ({report['gates_passed']}/{report['gates_total']} gates, {report['elapsed_sec']}s)")


def main() -> int:
    parser = argparse.ArgumentParser(description="MediaPilot Domain Pack v2 isolation evaluation")
    parser.add_argument("--mode", choices=["stub", "live"], default="stub")
    parser.add_argument("--offline", action="store_true", help="Alias: force offline stub mode")
    parser.add_argument("--packs", "--pack", dest="packs", default="all")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    mode: Literal["stub", "live"] = "stub" if args.offline else args.mode
    raw_packs = [p.strip() for p in str(args.packs).split(",") if p.strip()]
    if not raw_packs or raw_packs == ["all"]:
        pack_ids = list(DOMAIN_PACK_ORDER)
    else:
        unknown = [p for p in raw_packs if p not in DOMAIN_PACK_ORDER]
        if unknown:
            print(f"Unknown pack id(s): {unknown}. Valid: {list(DOMAIN_PACK_ORDER)}", file=sys.stderr)
            return 2
        pack_ids = [p for p in DOMAIN_PACK_ORDER if p in raw_packs]
    out_path = Path(args.output) if args.output else REPO_ROOT / "tmp" / f"eval_domain_packs_{mode}.json"
    report = run_eval(mode, pack_ids, out_path)
    _print_summary(report)
    print(f"report: {out_path}")
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

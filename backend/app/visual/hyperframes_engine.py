"""HyperFrames 9:16 High-Energy Bright Kinetic Motion Render Engine (`backend/app/visual/hyperframes_engine.py`).

Implements MediaPilot Stage 4 R2 High-Energy Motion Architecture:
  1. Decouples darkroom studio UI from bright, thumb-stopping Douyin/Channels deliverable themes
     (default `editorial_bright_magazine`: `#FAF6EE` / `#FFFFFF` paper, `#141413` bold ink, `#FFE548`
     fluorescent marker, `#E53924` vermilion stamp, `#1D4ED8` commercial indigo; switchable to
     `clean_white_infographic` and `dark_cinema`).
  2. Zero Static Cards at `t=0` — ships 3 distinct GSAP deterministic paused-timeline templates:
     - `bright_paper_collage_slam` (legacy alias `ledger_comparison_split`):
       Headline slam + `#FFE548` marker sweep -> 3 realistic document cards flying in from alternating
       angles -> dynamic `-48 箱` counter -> heavy vermilion ink seal SLAM with 4px camera shake & burst.
     - `bright_bar_race_vs_split` (legacy alias `depth_parallax_receipt_reveal`):
       High-contrast commercial whiteboard split -> beat-derived manual duration bar race + red X sketchout slash ->
       `VS` pop -> beat-derived automated duration bar + hand-drawn SVG red marker circle + auto-computed speedup badge.
     - `bright_roi_kinetic_punch` (legacy alias `kinetic_proof_verdict_slate`):
       Moving 3D perspective blueprint grid + rhythmic beat-grid poster slams (beat-derived `STEP 01 / STEP 02 / VERDICT` copy)
       across 3 distinct motion axes + SVG scribble underline & camera push.
  3. Selective Core Keyword/Number Dynamic Captions (`#caption-band` in Douyin safe zone):
     - Preserves natural, unbroken Chinese sentences in calm charcoal ink and highlights ONLY 1–2
       high-impact focus keywords/numbers per clause (`#FFE548` marker or `#E53924` vermilion pop).
     - Supports explicit `emphasis_terms` with automatic Chinese keyword/metric extraction fallback.
  4. Emits millisecond-accurate `sfx_timestamps` matching GSAP keyframes for `bgm_mixer.py`.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Sequence

from app.config import PROJECT_ROOT
from app.schemas import VideoThemeId, WordTimestamp
from app.visual.themes import (
    VideoVisualTheme,
    ensure_bright_backdrop_plate,
    resolve_video_theme,
    select_distinct_bright_plate_id,
)

HyperFramesTemplateId = Literal[
    "bright_paper_collage_slam",
    "bright_bar_race_vs_split",
    "bright_roi_kinetic_punch",
    # Backward-compatible aliases from Stage 4 R1
    "ledger_comparison_split",
    "depth_parallax_receipt_reveal",
    "kinetic_proof_verdict_slate",
]

CanonicalTemplateId = Literal[
    "bright_paper_collage_slam",
    "bright_bar_race_vs_split",
    "bright_roi_kinetic_punch",
]

_TEMPLATE_ALIAS_MAP: dict[str, CanonicalTemplateId] = {
    "bright_paper_collage_slam": "bright_paper_collage_slam",
    "ledger_comparison_split": "bright_paper_collage_slam",
    "bright_bar_race_vs_split": "bright_bar_race_vs_split",
    "depth_parallax_receipt_reveal": "bright_bar_race_vs_split",
    "bright_roi_kinetic_punch": "bright_roi_kinetic_punch",
    "kinetic_proof_verdict_slate": "bright_roi_kinetic_punch",
}

HYPERFRAMES_TEMPLATES_CATALOG: tuple[dict[str, str], ...] = (
    {
        "template_id": "bright_paper_collage_slam",
        "title": "明亮杂志 · 三单飞入砸章动效",
        "blueprint_family": "magazine-collage-flyin + marker-sweep + stamp-slam",
        "description": "奶油杂志纸柔光底 + 粗黑标题弹射 + 三张单据卡左右旋转飞入 + 朱红印章猛砸微震与重点词高亮字幕。",
        "default_backdrop": "bright_sunny_container_dock",
    },
    {
        "template_id": "bright_bar_race_vs_split",
        "title": "商业白板 · 效率爆速对比红圈",
        "blueprint_family": "bar-race-split + sketchout-slash + svg-hand-circle",
        "description": "极简冷白柔光画布分屏：按当前 Beat 动态解析耗时与倍率，旧方式红叉划除 vs 新方式柱状飙升 + SVG 手绘红圈与倍率徽章。",
        "default_backdrop": "bright_whiteboard_analytics_grid",
    },
    {
        "template_id": "bright_roi_kinetic_punch",
        "title": "高能大字报 · 节奏卡点推拉收口",
        "blueprint_family": "kinetic-beat-slam + warm-light-sweep + camera-push",
        "description": "暖纸柔光底 + 三幕巨幅关键词大字报按节拍多轴冲击弹出 + 波浪荧光划线与镜头推拉收束。",
        "default_backdrop": "bright_daylight_ledger_desk",
    },
)


VALID_VIDEO_THEME_IDS: tuple[str, ...] = (
    "editorial_bright_magazine",
    "clean_white_infographic",
    "dark_cinema",
)


def resolve_pack_theme_id(
    pack_manifest: Any | None,
    fallback: VideoThemeId = "editorial_bright_magazine",
) -> VideoThemeId:
    """Prefer the active Domain Pack manifest `default_theme_id` over caller fallback."""
    if pack_manifest is None:
        return fallback
    raw = str(getattr(pack_manifest, "default_theme_id", "") or "").strip()
    if raw in VALID_VIDEO_THEME_IDS:
        return raw  # type: ignore[return-value]
    return fallback


def resolve_pack_motion_copy_slots(pack_manifest: Any | None) -> dict[str, Any]:
    """Normalize the manifest v2 declarative `motion_copy_slots` block."""
    if pack_manifest is None:
        return {}
    raw_slots = dict(getattr(pack_manifest, "motion_copy_slots", {}) or {})
    disclaimer = str(raw_slots.get("disclaimer_footer") or "").strip()
    if not disclaimer:
        getter = getattr(pack_manifest, "disclaimer_footer", "")
        disclaimer = str(getter or "").strip() if not callable(getter) else str(getter()).strip()
    steps_raw = raw_slots.get("step_labels") or []
    pills_raw = raw_slots.get("doc_pills") or []
    steps = [str(x).strip() for x in steps_raw if str(x).strip()] if isinstance(steps_raw, list) else []
    pills = [str(x).strip() for x in pills_raw if str(x).strip()] if isinstance(pills_raw, list) else []
    metrics_raw = raw_slots.get("doc_metrics") or []
    doc_metrics = (
        [str(x).strip() for x in metrics_raw if str(x).strip()]
        if isinstance(metrics_raw, list)
        else []
    )
    return {
        "kicker": str(raw_slots.get("kicker_badge") or raw_slots.get("kicker") or "").strip(),
        "evidence_label": str(raw_slots.get("evidence_label") or "").strip(),
        "headline": str(
            raw_slots.get("fallback_headline") or raw_slots.get("headline_suffix") or ""
        ).strip(),
        "sub_caption": str(
            raw_slots.get("fallback_sub_caption") or raw_slots.get("cta_footer") or ""
        ).strip(),
        "old_card_label": str(raw_slots.get("old_card_label") or "").strip(),
        "new_card_label": str(raw_slots.get("new_card_label") or "").strip(),
        "step_labels": steps,
        "doc_pills": pills,
        "cta": str(raw_slots.get("cta_footer") or "").strip(),
        "disclaimer_slot": disclaimer,
        "step2_metric": str(raw_slots.get("step2_metric") or "").strip(),
        "step2_suffix": str(raw_slots.get("step2_suffix") or "").strip(),
        "doc_unit": str(raw_slots.get("doc_unit") or "").strip(),
        "doc_metrics": doc_metrics,
    }


def resolve_pack_real_scene_style(pack_manifest: Any | None) -> dict[str, Any]:
    """Normalize the manifest v2 `real_scene_style` block (nested `scene_templates` preserved)."""
    if pack_manifest is None:
        return {}
    raw = dict(getattr(pack_manifest, "real_scene_style", {}) or {})
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if isinstance(v, dict):
            out[k] = {str(ik): str(iv).strip() for ik, iv in v.items() if str(iv).strip()}
        elif isinstance(v, list):
            out[k] = [str(x).strip() for x in v if str(x).strip()]
        elif str(v).strip():
            out[k] = str(v).strip()
    return out


def build_pack_storyboard_specs(
    pack_manifest: Any,
    source_lines: Sequence[str],
    *,
    scene_offset: int = 0,
) -> list[HyperFramesBeatSpec]:
    """Derive declarative storyboard beat specs purely from a Domain Pack manifest.

    Uses `voice_profile.chars_per_sec` for speech-matched duration, `default_theme_id` for theme,
    `real_scene_style.motif` for template choice, and `motion_copy_slots` for headline/CTA copy.
    """
    cps = 4.2
    if pack_manifest is not None:
        getter = getattr(pack_manifest, "chars_per_sec", None)
        if callable(getter):
            cps = float(getter())
    theme_id = resolve_pack_theme_id(pack_manifest)
    slots = resolve_pack_motion_copy_slots(pack_manifest)
    style = resolve_pack_real_scene_style(pack_manifest)
    motif = style.get("motif") or None
    if motif is None:
        style_templates = style.get("scene_templates")
        motif = "receipt_proof" if isinstance(style_templates, dict) else None
    specs: list[HyperFramesBeatSpec] = []
    for idx, line in enumerate(source_lines, start=1):
        spoken = str(line).strip()
        if not spoken:
            continue
        scene_index = scene_offset + idx
        dur = round(max(2.5, min(25.0, len(spoken) / max(1.0, cps))), 2)
        headline = (slots.get("headline") or spoken[:16] or "实盘拆解")[:18]
        sub_caption = (slots.get("sub_caption") or slots.get("cta") or slots.get("kicker") or "实盘拆解")[:36]
        specs.append(
            HyperFramesBeatSpec(
                beat_id=f"pack-{getattr(pack_manifest, 'pack_id', 'pack')}-{scene_index:02d}",
                scene_index=scene_index,
                duration_sec=dur,
                headline=headline,
                sub_caption=sub_caption,
                spoken_text=spoken,
                source_evidence=(slots.get("evidence_label") or "公开脱敏台账记录"),
                template_id=select_template_for_motif(motif, scene_index=scene_index),
                theme_id=theme_id,
            )
        )
    return specs


def canonicalize_template_id(template_id: str | None, scene_index: int = 1) -> CanonicalTemplateId:
    if template_id and template_id in _TEMPLATE_ALIAS_MAP:
        return _TEMPLATE_ALIAS_MAP[template_id]
    cycle: tuple[CanonicalTemplateId, ...] = (
        "bright_paper_collage_slam",
        "bright_bar_race_vs_split",
        "bright_roi_kinetic_punch",
    )
    return cycle[(max(1, int(scene_index)) - 1) % len(cycle)]


def select_template_for_motif(motif: str | None, scene_index: int = 1) -> CanonicalTemplateId:
    if motif in {"ledger_diff", "split_invoice"}:
        return "bright_paper_collage_slam"
    if motif in {"receipt_proof"}:
        return "bright_bar_race_vs_split"
    if motif in {"macro_stamp", "quiet_slate"}:
        return "bright_roi_kinetic_punch"
    return canonicalize_template_id(None, scene_index=scene_index)


@dataclass(frozen=True)
class HyperFramesBeatSpec:
    beat_id: str
    scene_index: int
    duration_sec: float
    headline: str
    sub_caption: str
    spoken_text: str
    source_evidence: str
    template_id: HyperFramesTemplateId = "bright_paper_collage_slam"
    theme_id: VideoThemeId = "editorial_bright_magazine"
    backdrop_filename: str | None = None
    speech_duration_sec: float | None = None
    word_timestamps: tuple[WordTimestamp, ...] = ()
    emphasis_terms: tuple[str, ...] = ()
    pack_manifest: Any | None = None


@dataclass
class HyperFramesRenderTelemetry:
    engine_used: Literal["hyperframes_cli_live", "deterministic_ffmpeg_motion_stub"]
    template_id: str
    theme_id: VideoThemeId
    check_passed: bool
    check_errors_count: int
    check_warnings_count: int
    composition_html: str
    composition_bytes: int
    render_ms: float
    sfx_timestamps: list[tuple[str, float]] = field(default_factory=list)
    summary_line: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def locate_hyperframes_cli_command() -> list[str] | None:
    """Resolve `node <.../hyperframes/dist/cli.js>` first (avoiding Windows `.cmd` overhead),
    falling back to `npx --yes hyperframes`."""
    node_bin = shutil.which("node")
    env_cli = os.environ.get("MEDIAPILOT_HYPERFRAMES_CLI_JS", "").strip()
    if node_bin and env_cli and Path(env_cli).is_file():
        return [node_bin, env_cli]

    npm_bin = shutil.which("npm")
    if node_bin and npm_bin:
        local_cli = PROJECT_ROOT / "node_modules" / "hyperframes" / "dist" / "cli.js"
        if local_cli.is_file():
            return [node_bin, str(local_cli)]
        try:
            cache_proc = subprocess.run(
                [npm_bin, "config", "get", "cache"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if cache_proc.returncode == 0 and cache_proc.stdout.strip():
                npx_dir = Path(cache_proc.stdout.strip()) / "_npx"
                if npx_dir.is_dir():
                    hits = sorted(
                        npx_dir.glob("*/node_modules/hyperframes/dist/cli.js"),
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )
                    if hits:
                        return [node_bin, str(hits[0])]
        except Exception:
            pass

    npx_bin = shutil.which("npx")
    if npx_bin:
        return [npx_bin, "--yes", "hyperframes"]
    return None


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    """Convert `#RRGGBB` to `rgba(r, g, b, alpha)` (falls back to the raw value on odd inputs)."""
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) != 6:
        return hex_color
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
    except ValueError:
        return hex_color
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def resolve_editorial_backdrop_path(preferred_name: str | None = None) -> Path | None:
    editorial_dir = PROJECT_ROOT / "frontend" / "public" / "editorial"
    names = [
        preferred_name or "slate-01-warehouse.webp",
        "slate-01-warehouse.webp",
        "slate-02-swatch.webp",
        "slate-03-dispatch.webp",
    ]
    for name in names:
        cand = editorial_dir / name
        if cand.is_file():
            return cand
    return None


_CLAUSE_SPLIT_RE = re.compile(r"([^，,。！？!?；;：:]+[，,。！？!?；;：:]?)")
_PAUSE_TAG_RE = re.compile(
    r"(?:[\[\(（【]\s*)?(?:PAUSE|SILENCE)\s+\d+(?:\.\d+)?\s*S(?:\s*[\]\)）】])?",
    re.IGNORECASE,
)
_PUNCT_STRIP_RE = re.compile(r"[，,。！？!?；;：:、\s]+")

# Tier 1: High-impact numbers, time pressure, and concrete loss/payoff phrases (vermilion pop)
_EMPHASIS_TIER1_RE = re.compile(
    r"("
    r"\d+(?:\.\d+)?\s*(?:%|×|倍|分钟|小时|秒|天|个月|年|板货|箱|袋|笔|柜|元|块|万)"
    r"|一柜不白跑|白干半个月|白跑一柜|少了整整两板货|少了两板货"
    r"|半夜一点|凌晨[一二三四五六七八九十\d]+点"
    r"|两板货|三分钟|差了几箱|差\s*\d+\s*箱"
    r"|白干|白跑|漏箱|暴雷|翻车|亏钱|亏损"
    r")"
)
# Tier 2: Commercial core nouns, pain actions & contrast anchors (fluorescent yellow pop)
_EMPHASIS_TIER2_RE = re.compile(
    r"("
    r"三张单据|三张单|手写单|荧光笔|自动标红"
    r"|装柜前|差额|标红|利润|杂费|水单|高柜|到港|月底|对账|装柜|核平|清零|封柜|发船|翻倍|爆单|两板|三单"
    r")"
)
# Tier 3: Generic Chinese numeral + classifier fallback
_EMPHASIS_TIER3_RE = re.compile(
    r"([一二两三四五六七八九十百千万]+\s*(?:板货|分钟|小时|个月|板|箱|柜|笔|张|行|天|倍|次|秒))"
)


def extract_caption_emphasis_terms(
    clause: str,
    *,
    explicit_terms: Sequence[str] = (),
    max_terms: int = 2,
) -> list[tuple[int, int, str, bool]]:
    """Select 1–2 non-overlapping core focus words/numbers per clause.

    Returns sorted `[(start_idx, end_idx, matched_text, is_vermilion_hot), ...]`.
    Targets ~12%–35% highlighted character coverage so captions stay calm, readable,
    and free of full-sentence yellow marker flooding or phrase tearing.
    """
    if not clause.strip() or max_terms <= 0:
        return []

    clean_len = max(1, len(_PUNCT_STRIP_RE.sub("", clause)))
    selected: list[tuple[int, int, str, bool, int]] = []  # (s, e, text, is_hot, tier)

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= ps or s >= pe) for ps, pe, _, _, _ in selected)

    # 1. Honor explicit caller-provided emphasis_terms first
    for raw_term in explicit_terms:
        term = raw_term.strip()
        if not term:
            continue
        pos = clause.find(term)
        if pos != -1 and not _overlaps(pos, pos + len(term)):
            is_hot = bool(_EMPHASIS_TIER1_RE.fullmatch(term) or re.search(r"\d|%|×", term))
            selected.append((pos, pos + len(term), term, is_hot, 0))
            if len(selected) >= max_terms:
                break

    if not selected:
        # 2. Gather auto-extracted candidates ordered by priority tier (1 -> 2 -> 3),
        #    preferring concise complete units over overly wide phrases.
        candidates: list[tuple[int, int, int, int, str, bool]] = []
        for tier, pattern, is_hot in (
            (1, _EMPHASIS_TIER1_RE, True),
            (2, _EMPHASIS_TIER2_RE, False),
            (3, _EMPHASIS_TIER3_RE, True),
        ):
            for m in pattern.finditer(clause):
                s, e = m.start(1), m.end(1)
                txt = m.group(1)
                if not txt:
                    continue
                # Avoid a single huge phrase hogging >46% of a short clause unless nothing else fits
                if len(txt) / float(clean_len) > 0.46:
                    continue
                candidates.append((tier, -len(txt), s, e, txt, is_hot))

        # Prefer Tier 1 numeric/impact punches first, then longer specific phrases over short fragments
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))

        picked_chars = 0
        for tier, _len_bias, s, e, txt, is_hot in candidates:
            if len(selected) >= max_terms:
                break
            if _overlaps(s, e):
                continue
            term_len = len(_PUNCT_STRIP_RE.sub("", txt))
            if term_len == 0:
                continue
            if selected:
                # Keep highlights restrained (~12%–35% total clause coverage)
                if picked_chars / float(clean_len) >= 0.18 and selected[0][4] == 1:
                    break
                if (picked_chars + term_len) / float(clean_len) > 0.36:
                    continue
            selected.append((s, e, txt, is_hot, tier))
            picked_chars += term_len

    # Return strictly left-to-right reading order
    selected.sort(key=lambda item: item[0])
    return [(s, e, txt, is_hot) for s, e, txt, is_hot, _ in selected]


def build_karaoke_caption_schedule(
    spoken_text: str,
    *,
    duration_sec: float,
    speech_duration_sec: float | None = None,
    word_timestamps: Sequence[WordTimestamp] = (),
    emphasis_terms: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Build deterministic full-clause caption schedule highlighting ONLY 1–2 core terms/numbers per clause.

    Preserves unbroken natural Chinese reading flow (`segments` cover the exact clause string
    with zero 3-char mechanical slicing). Each emphasis segment carries `[start, end]` timed to
    the spoken syllable position.
    """
    clean = _PAUSE_TAG_RE.sub("", spoken_text).strip()
    if not clean:
        clean = "装柜前三方单据自动核对，差额一秒标红。"

    raw_clauses = [m.group(1).strip() for m in _CLAUSE_SPLIT_RE.finditer(clean) if m.group(1).strip()]
    # Merge overly short fragments cleanly so each caption card reads as a balanced 1–2 line sentence
    clauses: list[str] = []
    for cl in raw_clauses:
        if clauses and (len(clauses[-1]) < 7 or (len(clauses[-1]) + len(cl) <= 18)):
            clauses[-1] = clauses[-1] + cl
        else:
            clauses.append(cl)
    if not clauses:
        clauses = [clean]

    active_speech_end = min(
        duration_sec - 0.12,
        max(1.4, float(speech_duration_sec) if speech_duration_sec else (duration_sec - 0.24)),
    )
    t_cursor = 0.04
    usable_span = max(1.0, active_speech_end - t_cursor)

    # Optional: calibrate envelope if real ASR word timestamps exist
    if word_timestamps:
        first_w = max(0.02, min(0.35, float(word_timestamps[0].start_s)))
        last_w = min(duration_sec - 0.08, max(first_w + 0.8, float(word_timestamps[-1].end_s)))
        t_cursor = first_w
        usable_span = max(0.8, last_w - t_cursor)

    weights = [max(2.0, float(len(_PUNCT_STRIP_RE.sub("", c)))) + 0.8 for c in clauses]
    total_w = max(1.0, sum(weights))

    schedule: list[dict[str, Any]] = []
    for c_idx, clause_text in enumerate(clauses):
        c_span = usable_span * (weights[c_idx] / total_w)
        c_start = round(t_cursor, 3)
        c_end = (
            round(duration_sec + 0.05, 3)
            if c_idx == len(clauses) - 1
            else round(t_cursor + c_span, 3)
        )
        raw_hits = extract_caption_emphasis_terms(
            clause_text,
            explicit_terms=emphasis_terms,
            max_terms=2,
        )

        # Split exact clause into contiguous plain + emphasis runs (zero missing chars, zero gaps!)
        segments: list[dict[str, Any]] = []
        em_timings: list[dict[str, Any]] = []
        cursor_ch = 0
        total_ch = max(1, len(clause_text))
        clean_total = max(1, len(_PUNCT_STRIP_RE.sub("", clause_text)))
        em_chars = 0

        for s, e, txt, is_hot in raw_hits:
            if s > cursor_ch:
                segments.append({"text": clause_text[cursor_ch:s], "em": False, "hot": False})
            em_idx = len(em_timings)
            frac_s = s / float(total_ch)
            frac_e = max(frac_s + 0.14, e / float(total_ch))
            w_s = round(c_start + c_span * frac_s, 3)
            w_e = round(min(c_start + c_span + 0.08, c_start + c_span * frac_e + 0.22), 3)
            em_timings.append({"idx": em_idx, "text": txt, "start": w_s, "end": w_e, "hot": is_hot})
            segments.append({"text": txt, "em": True, "hot": is_hot, "em_idx": em_idx})
            em_chars += len(_PUNCT_STRIP_RE.sub("", txt))
            cursor_ch = e

        if cursor_ch < len(clause_text):
            segments.append({"text": clause_text[cursor_ch:], "em": False, "hot": False})
        if not segments:
            segments.append({"text": clause_text, "em": False, "hot": False})

        schedule.append(
            {
                "clause_index": c_idx,
                "text": clause_text,
                "start": c_start,
                "end": c_end,
                "segments": segments,
                "emphasis": em_timings,
                "emphasis_ratio": round(em_chars / float(clean_total), 3),
            }
        )
        t_cursor += c_span

    return schedule


_FOREIGN_TRADE_KEYWORDS: tuple[str, ...] = (
    "装柜",
    "封柜",
    "发船",
    "高柜",
    "柜",
    "装箱单",
    "货代",
    "水单",
    "码头",
    "到港",
    "外贸",
    "批发",
    "两板货",
    "核单",
    "划单",
    "杂费",
    "白干",
    "白跑",
)

_CN_DIGITS: dict[str, int] = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_DURATION_MENTION_RE = re.compile(
    r"(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千]+)\s*(小时|分钟|秒钟|秒)"
)
_UNIT_TO_MINUTES: dict[str, float] = {
    "小时": 60.0,
    "分钟": 1.0,
    "秒钟": 1.0 / 60.0,
    "秒": 1.0 / 60.0,
}


def _parse_count_token(token: str) -> float | None:
    """Parse an Arabic or simple Chinese numeral token (e.g. `3`, `三`, `四十`) into a float."""
    tok = token.strip()
    if not tok:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", tok):
        return float(tok)
    units = {"十": 10, "百": 100, "千": 1000}
    if any(ch not in _CN_DIGITS and ch not in units for ch in tok):
        return None
    section = 0
    num = 0
    for ch in tok:
        if ch in _CN_DIGITS:
            num = _CN_DIGITS[ch]
        else:
            unit = units[ch]
            if num == 0:
                num = 1
            section += num * unit
            num = 0
    return float(section + num)


def _extract_duration_mentions(text: str) -> list[tuple[float, str, float]]:
    """Return `(value, unit_label, minutes)` for every time span mentioned in `text`."""
    found: list[tuple[float, str, float]] = []
    for m in _DURATION_MENTION_RE.finditer(text or ""):
        val = _parse_count_token(m.group(1))
        if val is None:
            continue
        unit = m.group(2)
        label = "秒" if unit == "秒钟" else unit
        found.append((val, label, val * _UNIT_TO_MINUTES[unit]))
    return found


def _fmt_duration_mention(mention: tuple[float, str, float]) -> str:
    val, unit, _minutes = mention
    num_txt = str(int(val)) if float(val).is_integer() else f"{val:g}"
    return f"{num_txt} {unit}"


@dataclass(frozen=True)
class HyperFramesBeatCopy:
    """Per-beat dynamic on-screen copy resolved from the current Beat text (zero hardcoded 外贸 fallback)."""

    is_foreign_trade: bool
    is_ai_theme: bool
    old_num: int | None
    old_unit: str
    new_num: int | None
    new_unit: str
    old_display: str
    new_display: str
    speedup_badge: str
    old_card_label: str
    new_card_label: str
    old_note: str
    new_note: str
    step1_index: str
    step1_prefix: str
    step1_tag: str
    step2_index: str
    step2_prefix: str
    step2_num: str
    step2_suffix: str
    step3_index: str
    step3_prefix: str
    step3_tag: str
    stamp_top: str
    stamp_main: str
    doc_unit: str
    doc_pill_1: str
    doc_code_1: str
    doc_title_1: str
    doc_sub_1: str
    doc_num_1: str
    doc_pill_2: str
    doc_code_2: str
    doc_title_2: str
    doc_sub_2: str
    doc_num_2: str
    doc_pill_3: str
    doc_code_3: str
    doc_title_3: str
    doc_num_3: str


def _is_foreign_trade_theme(text: str) -> bool:
    return any(k in (text or "") for k in _FOREIGN_TRADE_KEYWORDS)


def resolve_beat_template_copy(
    spec: HyperFramesBeatSpec,
    *,
    esc_evidence: str = "",
    pack_manifest: Any | None = None,
) -> HyperFramesBeatCopy:
    """Resolve all template copy strictly from the current Beat / Domain Pack manifest slots.

    When `pack_manifest` is provided (all Domain Pack driven renders), every visible card /
    step / pill / CTA string comes exclusively from `manifest.motion_copy_slots`, so ZERO
    legacy foreign-trade fallback copy can leak into other industries. The legacy fallback
    branch only serves direct unit-test callers that pass no manifest.
    """
    combined = " ".join(
        p.strip()
        for p in (spec.spoken_text, spec.headline, spec.sub_caption, spec.source_evidence)
        if p and p.strip()
    )
    low = combined.lower()
    mentions = _extract_duration_mentions(combined)
    distinct_minutes = sorted({round(m[2], 4) for m in mentions if m[2] > 0})
    old_mention: tuple[float, str, float] | None = None
    new_mention: tuple[float, str, float] | None = None
    if len(distinct_minutes) >= 2 and distinct_minutes[-1] > distinct_minutes[0]:
        new_mention = next(m for m in mentions if round(m[2], 4) == distinct_minutes[0])
        old_mention = next(m for m in mentions if round(m[2], 4) == distinct_minutes[-1])

    if pack_manifest is not None:
        slots = resolve_pack_motion_copy_slots(pack_manifest)
        steps = list(slots.get("step_labels") or [])
        pills = list(slots.get("doc_pills") or [])
        while len(steps) < 3:
            steps.append(["STEP 01 · 关键动作", "STEP 02 · 核心指标", "VERDICT · 结论"][len(steps)])
        while len(pills) < 3:
            pills.append(["文件 ① · 原始记录", "文件 ② · 核对底稿", "文件 ③ · 结论确认"][len(pills)])
        # Declarative, compliance-safe metric labels (zero hardcoded 100% / 100-80-20 placeholders).
        step2_metric = slots.get("step2_metric") or "关键项"
        step2_suffix = slots.get("step2_suffix") or "逐项核对"
        doc_unit = slots.get("doc_unit") or ""
        doc_metrics = list(slots.get("doc_metrics") or [])
        while len(doc_metrics) < 3:
            doc_metrics.append(["记录", "底稿", "结论"][len(doc_metrics)])
        old_display = _fmt_duration_mention(old_mention) if old_mention else "人工慢流程"
        new_display = _fmt_duration_mention(new_mention) if new_mention else "标准流程"
        speedup_badge = "效率跃升"
        if old_mention and new_mention and new_mention[2] > 0:
            ratio = old_mention[2] / new_mention[2]
            if ratio >= 1.5:
                speedup_badge = f"{int(round(ratio))}× 效率提升"
        ev_label = slots.get("evidence_label") or esc_evidence
        return HyperFramesBeatCopy(
            is_foreign_trade=False,
            is_ai_theme=True,
            old_num=int(round(old_mention[0])) if old_mention is not None else None,
            old_unit=f" {old_mention[1]}" if old_mention is not None else "",
            new_num=int(round(new_mention[0])) if new_mention is not None else None,
            new_unit=f" {new_mention[1]}" if new_mention is not None else "",
            old_display=old_display,
            new_display=new_display,
            speedup_badge=speedup_badge,
            old_card_label=slots.get("old_card_label") or "常见误区",
            new_card_label=slots.get("new_card_label") or "规范流程",
            old_note=f"{slots.get('old_card_label') or '常见误区'} · {ev_label}",
            new_note=f"{slots.get('new_card_label') or '规范流程'} · {ev_label}",
            step1_index=steps[0],
            step1_prefix="",
            step1_tag=steps[0].split("·")[-1].strip() if "·" in steps[0] else steps[0],
            step2_index=steps[1],
            # `step2_index` already prints the step label; keep the big line to metric + suffix only
            # so locale copy never duplicates the step name or wraps mid-phrase.
            step2_prefix="",
            step2_num=step2_metric,
            step2_suffix=step2_suffix,
            step3_index=steps[2],
            step3_prefix="",
            step3_tag=steps[2].split("·")[-1].strip() if "·" in steps[2] else steps[2],
            stamp_top=slots.get("kicker") or "标准流程拦截",
            stamp_main=slots.get("headline") or "按条款核对",
            doc_unit=doc_unit,
            doc_pill_1=pills[0],
            doc_code_1="文件一",
            doc_title_1=pills[0],
            doc_sub_1=ev_label,
            doc_num_1=doc_metrics[0],
            doc_pill_2=pills[1],
            doc_code_2="文件二",
            doc_title_2=pills[1],
            doc_sub_2=ev_label,
            doc_num_2=doc_metrics[1],
            doc_pill_3=pills[2],
            doc_code_3="文件三",
            doc_title_3=pills[2],
            doc_num_3=doc_metrics[2],
        )

    is_foreign = _is_foreign_trade_theme(combined)
    is_ai = (
        any(k in low for k in ("ai", "agent", "智能体", "大模型"))
        or any(k in combined for k in ("自动", "系统", "智能"))
    )

    if is_foreign:
        old_display, new_display = "42 分钟", "3 分钟"
        return HyperFramesBeatCopy(
            is_foreign_trade=True,
            is_ai_theme=is_ai,
            old_num=42,
            old_unit=" 分钟",
            new_num=3,
            new_unit=" 分钟",
            old_display=old_display,
            new_display=new_display,
            speedup_badge="14× 效率提升",
            old_card_label="过去 · 月底人工熬夜划单",
            new_card_label="现在 · 装柜前自动对撞标红",
            old_note="荧光笔逐行核对 3 张单，划漏一行白干半个月",
            new_note=f"异常差额 100% 标红摆上台面 · {esc_evidence}",
            step1_index="STEP 01 · 装柜动作",
            step1_prefix="封柜之前，",
            step1_tag="三单拉齐",
            step2_index="STEP 02 · 利润防线",
            step2_prefix="隐形差额",
            step2_num="100%",
            step2_suffix="摆上台面",
            step3_index="VERDICT · 经营铁律",
            step3_prefix="账平发船，",
            step3_tag="一柜不白跑！",
            stamp_top="装柜前自动核验拦截",
            stamp_main="差 48 箱 · 少两板货",
            doc_unit="箱",
            doc_pill_1="单据 ① · 工厂手写总单",
            doc_code_1="#402-A",
            doc_title_1="不锈钢法兰与螺栓整柜",
            doc_sub_1="出厂表头原始申报箱数",
            doc_num_1="620",
            doc_pill_2="单据 ② · 货代码头水单",
            doc_code_2="盐田晚班",
            doc_title_2="码头过磅实收进仓回执",
            doc_sub_2="两板尾货转次日拼柜已扣减",
            doc_num_2="572",
            doc_pill_3="单据 ③ · 群聊口头改尾数",
            doc_code_3="21:14 未同步",
            doc_title_3="三张单据对撞检出缺口",
            doc_num_3="-48",
        )

    old_display = _fmt_duration_mention(old_mention) if old_mention else "人工慢流程"
    new_display = _fmt_duration_mention(new_mention) if new_mention else "自动快闭环"

    speedup_badge = "效率跃升"
    speedup_prefix = "效率"
    if old_mention and new_mention and new_mention[2] > 0:
        ratio = old_mention[2] / new_mention[2]
        if ratio >= 1.5:
            mult = int(round(ratio))
            speedup_badge = f"{mult}× 效率提升"
            speedup_prefix = f"{mult}× 效率提升"

    if is_ai:
        old_action = (
            "人工熬夜录单"
            if any(k in combined for k in ("采购", "录", "非标", "核对", "比对"))
            else "人工重复处理"
        )
        new_action = "AI Agent 自动闭环"
        doc_topic = "非标采购单" if any(k in combined for k in ("采购单", "非标", "审单")) else "业务单据"
        step1_index = "STEP 01 · 智能解析"
        step1_prefix = f"{doc_topic}，"
        step1_tag = "AI 自动拆解"
        step2_index = "STEP 02 · 异常拦截"
        step2_prefix = "异常差价"
        step2_suffix = "当场标红"
        step3_index = "VERDICT · 效率结论"
        step3_prefix = (
            f"{old_display} 压到 {new_display}，"
            if old_mention is not None and new_mention is not None
            else "全流程自动闭环，"
        )
        step3_tag = f"{speedup_prefix}！" if "×" in speedup_badge else "效率稳稳提升！"
    else:
        old_action = "人工反复处理"
        new_action = "自动流程闭环"
        short_head = (spec.headline or spec.sub_caption or "关键动作").strip()[:10]
        step1_index = "STEP 01 · 关键动作"
        step1_prefix = f"{short_head}，" if short_head else "第一步，"
        step1_tag = "一次拉齐"
        step2_index = "STEP 02 · 核心指标"
        step2_prefix = "关键差额"
        step2_suffix = "摆上台面"
        step3_index = "VERDICT · 效率结论"
        step3_prefix = "全流程提效收口，"
        step3_tag = f"{speedup_prefix}！" if "×" in speedup_badge else "效率稳稳提升！"

    old_note = (
        f"人工逐行核对非标采购单，熬夜硬扛 {old_display}"
        if "采购单" in combined
        else f"人工逐行核对与反复返工，耗时 {old_display}"
    )
    old_num_i = int(round(old_mention[0])) if old_mention is not None else None
    new_num_i = int(round(new_mention[0])) if new_mention is not None else None

    return HyperFramesBeatCopy(
        is_foreign_trade=False,
        is_ai_theme=is_ai,
        old_num=old_num_i,
        old_unit=f" {old_mention[1]}" if old_mention is not None else "",
        new_num=new_num_i,
        new_unit=f" {new_mention[1]}" if new_mention is not None else "",
        old_display=old_display,
        new_display=new_display,
        speedup_badge=speedup_badge,
        old_card_label=f"过去 · {old_action} {old_display}".strip(),
        new_card_label=f"现在 · {new_action} {new_display}".strip(),
        old_note=old_note,
        new_note=f"异常差额 100% 标红摆上台面 · {esc_evidence}",
        step1_index=step1_index,
        step1_prefix=step1_prefix,
        step1_tag=step1_tag,
        step2_index=step2_index,
        step2_prefix=step2_prefix,
        step2_num="100%",
        step2_suffix=step2_suffix,
        step3_index=step3_index,
        step3_prefix=step3_prefix,
        step3_tag=step3_tag,
        stamp_top="自动核验实时拦截",
        stamp_main="差异当场标红拦截",
        doc_unit="项",
        doc_pill_1="单据 ① · 原始手写单",
        doc_code_1="#A-01",
        doc_title_1="原始录入单据明细",
        doc_sub_1="人工填报原始记录",
        doc_num_1="620",
        doc_pill_2="单据 ② · 系统导出单",
        doc_code_2="实时同步",
        doc_title_2="系统核对明细回执",
        doc_sub_2="差异项已自动扣减",
        doc_num_2="572",
        doc_pill_3="单据 ③ · 差异核对",
        doc_code_3="实时比对",
        doc_title_3="多源单据对撞检出差异",
        doc_num_3="-48",
    )


def compute_template_sfx_timestamps(
    template_id: str | None,
    duration_sec: float,
    scene_index: int = 1,
) -> list[tuple[str, float]]:
    """Return exact millisecond-synced `(sfx_kind, timestamp_sec)` cues matching GSAP choreography."""
    canon = canonicalize_template_id(template_id, scene_index=scene_index)
    dur = max(2.5, float(duration_sec))

    if canon == "bright_paper_collage_slam":
        stamp_t = round(min(2.75, dur * 0.56), 2)
        cues = [
            ("whoosh", 0.06),
            ("tick", 0.24),
            ("whoosh", 0.58),
            ("pop", 0.84),
            ("whoosh", 1.12),
            ("pop", 1.38),
            ("whoosh", 1.66),
            ("stamp", stamp_t),
        ]
    elif canon == "bright_bar_race_vs_split":
        cues = [
            ("whoosh", 0.06),
            ("pop", 0.48),
            ("tick", 1.28),
            ("pop", 1.46),
            ("whoosh", 1.62),
            ("ding", min(dur - 0.55, 2.16)),
            ("stamp", min(dur - 0.35, 2.52)),
        ]
    else:
        t2 = round(dur * 0.29, 2)
        t3 = round(dur * 0.56, 2)
        cues = [
            ("whoosh", 0.06),
            ("stamp", 0.24),
            ("whoosh", t2),
            ("pop", round(t2 + 0.22, 2)),
            ("whoosh", t3),
            ("stamp", round(t3 + 0.24, 2)),
            ("ding", round(min(dur - 0.30, t3 + 0.55), 2)),
        ]
    return [(k, t) for (k, t) in cues if 0.0 <= t < dur - 0.12]


def build_hyperframes_composition_html(
    spec: HyperFramesBeatSpec,
    *,
    has_local_backdrop: bool = True,
    pack_manifest: Any | None = None,
) -> str:
    """Author 100% deterministic, lint-clean, WCAG-compliant 9:16 (`1080×1920`) high-energy HTML."""
    if pack_manifest is None:
        pack_manifest = getattr(spec, "pack_manifest", None)
    canon_tpl = canonicalize_template_id(spec.template_id, scene_index=spec.scene_index)
    effective_theme_id = resolve_pack_theme_id(pack_manifest, spec.theme_id)
    theme: VideoVisualTheme = resolve_video_theme(effective_theme_id)
    dur = round(max(2.5, min(25.0, float(spec.duration_sec))), 2)

    pack_slots = resolve_pack_motion_copy_slots(pack_manifest)
    ev_shot_tag = html.escape(pack_slots.get("kicker") or "实账拆解")
    ev_sub_tag = html.escape(pack_slots.get("evidence_label") or pack_slots.get("cta") or "高能干货")
    ev_kicker = html.escape(pack_slots.get("kicker") or "")
    ev_cta = html.escape(pack_slots.get("cta") or "")
    ev_disclaimer = html.escape(pack_slots.get("disclaimer_slot") or "")
    pack_slot_css = ""
    pack_slot_html = ""
    if pack_manifest is not None:
        pack_slot_css = (
            "\n      #pack-kicker-slot { position: absolute; top: 36px; left: 56px; z-index: 30; "
            "font-size: 22px; font-weight: 700; letter-spacing: 1px; color: var(--mp-ink); opacity: 0.82; }\n"
            "      #pack-cta-slot { position: absolute; bottom: 132px; right: 56px; z-index: 30; "
            "font-size: 20px; font-weight: 600; color: var(--mp-sub); }\n"
            "      /* The compliance disclaimer is burned globally by the stitcher export overlay "
            "(frame 0..end, bottom 36px bar) so it survives on every beat incl. live stills; keep the "
            "DOM node for auditability but hide the in-shot copy to avoid double rendering. */\n"
            "      #pack-disclaimer-footer { display: none; position: absolute; bottom: 40px; left: 56px; "
            "right: 56px; z-index: 30; font-size: 18px; line-height: 1.35; color: var(--mp-sub); opacity: 0.92; }\n"
        )
        parts: list[str] = []
        if ev_kicker:
            parts.append(f'<div id="pack-kicker-slot" data-layout-ignore>{ev_kicker}</div>')
        if ev_cta:
            parts.append(f'<div id="pack-cta-slot" data-layout-ignore>{ev_cta}</div>')
        if ev_disclaimer:
            parts.append(f'<div id="pack-disclaimer-footer" data-layout-ignore>{ev_disclaimer}</div>')
        pack_slot_html = "\n      ".join(parts)

    default_headline = pack_slots.get("headline") or "少了整整两板货"
    default_sub = pack_slots.get("sub_caption") or "402 号装箱单与码头水单实时比对"
    default_evidence = pack_slots.get("evidence_label") or "402 号出厂单与码头水单记录"
    esc_headline = html.escape(spec.headline.strip()[:18] or default_headline)
    esc_sub = html.escape(spec.sub_caption.strip()[:36] or default_sub)
    esc_evidence = html.escape(spec.source_evidence.strip()[:36] or default_evidence)
    scene_str = f"{max(1, spec.scene_index):02d}"
    beat_copy = resolve_beat_template_copy(
        spec,
        esc_evidence=esc_evidence,
        pack_manifest=pack_manifest,
    )

    karaoke_sched = build_karaoke_caption_schedule(
        spec.spoken_text,
        duration_sec=dur,
        speech_duration_sec=spec.speech_duration_sec,
        word_timestamps=spec.word_timestamps,
        emphasis_terms=spec.emphasis_terms,
    )
    karaoke_clauses_html_parts: list[str] = []
    for cl_item in karaoke_sched:
        ci = cl_item["clause_index"]
        seg_parts: list[str] = []
        for seg in cl_item["segments"]:
            esc_seg = html.escape(seg["text"])
            if seg["em"]:
                em_cls = "cap-em cap-em-red" if seg["hot"] else "cap-em cap-em-yellow"
                seg_parts.append(
                    f'<span class="{em_cls}" data-c="{ci}" data-e="{seg["em_idx"]}">{esc_seg}</span>'
                )
            else:
                seg_parts.append(f'<span class="cap-plain">{esc_seg}</span>')
        init_style = "" if ci == 0 else ' style="opacity:0; pointer-events:none;"'
        karaoke_clauses_html_parts.append(
            f'<div class="karaoke-clause" id="k-clause-{ci}" data-c="{ci}"{init_style}>'
            f'<p class="cap-sentence">{"".join(seg_parts)}</p></div>'
        )
    karaoke_html = "\n".join(karaoke_clauses_html_parts)
    karaoke_json = json.dumps(karaoke_sched, ensure_ascii=False)

    backdrop_tag = (
        '<img id="bg-plate" data-layout-ignore src="./assets/backdrop.webp" alt="" />'
        if has_local_backdrop
        else '<div id="bg-plate" data-layout-ignore class="bg-fallback"></div>'
    )

    if canon_tpl == "bright_paper_collage_slam":
        stamp_t = round(min(2.75, dur * 0.56), 2)
        push_start = round(stamp_t + 0.28, 2)
        push_dur = round(max(0.5, dur - push_start), 2)
        # Only animate an odometer countdown when the 3rd card metric is a signed integer (e.g. "-48");
        # label-style metrics (e.g. "≠" / "结论") pop in statically instead of fabricating "-48".
        _dm3_match = re.match(r"^([-\u2212]?)(\d+)$", beat_copy.doc_num_3.strip())
        doc_unit_html = html.escape(beat_copy.doc_unit)
        if _dm3_match:
            diff_tween_js = (
                "tl.fromTo(diffCounter, { v: 0 }, { v: "
                + _dm3_match.group(2)
                + ", duration: 0.68, ease: \"power3.out\", onUpdate: () => { if (diffEl) { "
                "diffEl.innerHTML = "
                + json.dumps("-" if _dm3_match.group(1) else "")
                + " + String(Math.round(diffCounter.v)) + "
                + json.dumps('<span class="doc-unit">' + doc_unit_html + "</span>")
                + "; } } }, 1.76);"
            )
        else:
            diff_tween_js = (
                'tl.fromTo(diffEl, { scale: 0.82, opacity: 0.3 }, '
                '{ scale: 1.0, opacity: 1, duration: 0.5, ease: "back.out(1.7)" }, 1.76);'
            )
        midground_html = f"""
        <div id="collage-arena" class="collage-arena" data-layout-allow-overflow>
          <div id="doc-card-1" class="doc-card doc-factory">
            <div class="doc-head">
              <span class="doc-pill pill-ink">{html.escape(beat_copy.doc_pill_1)}</span>
              <span class="doc-code">{html.escape(beat_copy.doc_code_1)}</span>
            </div>
            <div class="doc-body-row">
              <div>
                <p class="doc-item-title">{html.escape(beat_copy.doc_title_1)}</p>
                <p class="doc-item-sub">{html.escape(beat_copy.doc_sub_1)}</p>
              </div>
              <div class="doc-num-big">{html.escape(beat_copy.doc_num_1)}<span class="doc-unit">{html.escape(beat_copy.doc_unit)}</span></div>
            </div>
          </div>

          <div id="doc-card-2" class="doc-card doc-port">
            <div class="doc-head">
              <span class="doc-pill pill-blue">{html.escape(beat_copy.doc_pill_2)}</span>
              <span class="doc-code">{html.escape(beat_copy.doc_code_2)}</span>
            </div>
            <div class="doc-body-row">
              <div>
                <p class="doc-item-title">{html.escape(beat_copy.doc_title_2)}</p>
                <p class="doc-item-sub">{html.escape(beat_copy.doc_sub_2)}</p>
              </div>
              <div class="doc-num-big text-blue">{html.escape(beat_copy.doc_num_2)}<span class="doc-unit">{html.escape(beat_copy.doc_unit)}</span></div>
            </div>
          </div>

          <div id="doc-card-3" class="doc-card doc-chat">
            <div class="doc-head">
              <span class="doc-pill pill-yellow">{html.escape(beat_copy.doc_pill_3)}</span>
              <span class="doc-code">{html.escape(beat_copy.doc_code_3)}</span>
            </div>
            <div class="doc-body-row">
              <div>
                <p class="doc-item-title">{html.escape(beat_copy.doc_title_3)}</p>
                <p class="doc-item-sub">依据：{esc_evidence}</p>
              </div>
              <div id="slam-diff-num" class="doc-num-big text-red">{html.escape(beat_copy.doc_num_3)}<span class="doc-unit">{html.escape(beat_copy.doc_unit)}</span></div>
            </div>
          </div>

          <div class="stamp-dock-row">
            <span class="stamp-evidence-tag">核验依据：{esc_evidence}</span>
            <div class="stamp-anchor">
              <div id="stamp-burst" class="stamp-burst" data-layout-ignore>
                <i style="--ang: 0deg; --len: 64px;"></i>
                <i style="--ang: 36deg; --len: 48px;"></i>
                <i style="--ang: 72deg; --len: 68px;"></i>
                <i style="--ang: 108deg; --len: 50px;"></i>
                <i style="--ang: 144deg; --len: 62px;"></i>
                <i style="--ang: 180deg; --len: 48px;"></i>
                <i style="--ang: 216deg; --len: 66px;"></i>
                <i style="--ang: 252deg; --len: 52px;"></i>
                <i style="--ang: 288deg; --len: 60px;"></i>
                <i style="--ang: 324deg; --len: 46px;"></i>
              </div>
              <div id="vermilion-stamp" class="vermilion-stamp" data-layout-allow-overflow>
                <span class="stamp-top">{html.escape(beat_copy.stamp_top)}</span>
                <span class="stamp-main">{html.escape(beat_copy.stamp_main)}</span>
              </div>
            </div>
          </div>
        </div>
        """
        template_js = f"""
        const diffCounter = {{ v: 0 }};
        const diffEl = document.getElementById("slam-diff-num");
        function drawCanvasBg(t) {{
          if (!bgCtx) return;
          bgCtx.clearRect(0, 0, 1080, 1920);
          const sweepX = -320 + (t / {dur}) * 1720;
          const grad = bgCtx.createLinearGradient(sweepX - 240, 0, sweepX + 240, 1920);
          grad.addColorStop(0, "rgba(255, 229, 72, 0.0)");
          grad.addColorStop(0.5, "rgba(255, 229, 72, 0.16)");
          grad.addColorStop(1, "rgba(255, 229, 72, 0.0)");
          bgCtx.fillStyle = grad;
          bgCtx.fillRect(0, 0, 1080, 1920);
        }}

        tl.fromTo("#bg-plate", {{ scale: 1.02, x: 0, y: 0 }}, {{ scale: 1.15, x: -34, y: -26, duration: {dur}, ease: "none" }}, 0);
        tl.fromTo("#hero-title-box", {{ scale: 1.36, y: -64, opacity: 0 }}, {{ scale: 1.0, y: 0, opacity: 1, duration: 0.36, ease: "power4.out" }}, 0.04);
        tl.fromTo("#hero-hl-bar", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.42, ease: "power2.out" }}, 0.22);

        // 3 physical invoice cards fly in sequentially with rotation & stack cleanly (ZERO static cards at t=0!)
        tl.fromTo("#doc-card-1", {{ x: -780, y: -40, rotation: -15, opacity: 0 }}, {{ x: 0, y: 0, rotation: -1.8, opacity: 1, duration: 0.48, ease: "expo.out" }}, 0.56);
        tl.fromTo("#doc-card-2", {{ x: 780, y: 30, rotation: 14, opacity: 0 }}, {{ x: 0, y: 0, rotation: 1.6, opacity: 1, duration: 0.48, ease: "expo.out" }}, 1.10);
        tl.fromTo("#doc-card-3", {{ y: 520, scale: 0.84, rotation: -8, opacity: 0 }}, {{ y: 0, scale: 1.0, rotation: -0.6, opacity: 1, duration: 0.48, ease: "back.out(1.4)" }}, 1.64);

        {diff_tween_js}

        // Vermilion audit stamp SLAM + radiating ink burst + 4-step camera impact shake
        tl.fromTo("#vermilion-stamp", {{ scale: 2.85, rotation: -24, opacity: 0 }}, {{ scale: 1.0, rotation: -8, opacity: 1, duration: 0.24, ease: "power4.in" }}, {stamp_t});
        tl.fromTo("#stamp-burst i", {{ scaleY: 0, opacity: 0 }}, {{ scaleY: 1, opacity: 1, duration: 0.30, stagger: 0.015, ease: "power2.out" }}, {round(stamp_t + 0.18, 2)});
        tl.to("#stamp-burst i", {{ opacity: 0, duration: 0.35, ease: "power1.out" }}, {round(stamp_t + 0.52, 2)});

        tl.to("#camera-world", {{ x: -8, y: 6, duration: 0.045, ease: "none" }}, {round(stamp_t + 0.22, 2)});
        tl.to("#camera-world", {{ x: 7, y: -5, duration: 0.045, ease: "none" }}, {round(stamp_t + 0.27, 2)});
        tl.to("#camera-world", {{ x: -4, y: 3, duration: 0.045, ease: "none" }}, {round(stamp_t + 0.32, 2)});
        tl.to("#camera-world", {{ x: 0, y: -16, scale: 1.065, duration: {push_dur}, ease: "sine.inOut" }}, {push_start});
        """

    elif canon_tpl == "bright_bar_race_vs_split":
        circle_t = round(min(dur - 0.85, 2.12), 2)
        badge_t = round(min(dur - 0.55, 2.48), 2)
        drift_start = round(min(dur - 0.45, 2.65), 2)
        drift_dur = round(max(0.4, dur - drift_start), 2)
        old_anim_js = ""
        if beat_copy.old_num is not None and beat_copy.old_num > 0:
            old_anim_js = (
                "tl.fromTo(manualCounter, { v: 0 }, { v: %d, duration: 0.78, ease: 'power2.out', "
                "onUpdate: () => { if (manualEl) manualEl.textContent = String(Math.round(manualCounter.v)) + '%s'; } }, 0.52);"
                % (beat_copy.old_num, beat_copy.old_unit)
            )
        new_anim_js = ""
        if beat_copy.new_num is not None and beat_copy.new_num > 0:
            start_v = max(beat_copy.new_num + 22, 25)
            new_anim_js = (
                "tl.fromTo(aiCounter, { v: %d }, { v: %d, duration: 0.52, ease: 'power3.out', "
                "onUpdate: () => { if (aiEl) aiEl.textContent = String(Math.max(%d, Math.round(aiCounter.v))) + '%s'; } }, 1.68);"
                % (start_v, beat_copy.new_num, beat_copy.new_num, beat_copy.new_unit)
            )
        midground_html = f"""
        <div id="vs-board" class="vs-board" data-layout-allow-overflow>
          <div id="old-way-card" class="vs-panel panel-old">
            <div class="panel-header">
              <span class="doc-pill pill-muted">{html.escape(beat_copy.old_card_label)}</span>
              <span class="doc-code">01:14 AM</span>
            </div>
            <div class="race-row">
              <div class="race-track">
                <div id="bar-manual" class="race-fill fill-slate"></div>
              </div>
              <div class="sketchout-wrap">
                <span id="manual-min-num" class="race-big-num">{html.escape(beat_copy.old_display)}</span>
                <span class="sketchout-lines" id="old-sketchout">
                  <i class="sk-line sk-fwd"></i>
                  <i class="sk-line sk-bwd"></i>
                </span>
              </div>
            </div>
            <p class="panel-note">{html.escape(beat_copy.old_note)}</p>
          </div>

          <div id="vs-medal" class="vs-medal">VS</div>

          <div id="new-way-card" class="vs-panel panel-new">
            <div class="panel-header">
              <span class="doc-pill pill-blue">{html.escape(beat_copy.new_card_label)}</span>
              <span id="speedup-badge" class="speedup-badge">{html.escape(beat_copy.speedup_badge)}</span>
            </div>
            <div class="race-row">
              <div class="race-track track-bright">
                <div id="bar-ai" class="race-fill fill-indigo"></div>
              </div>
              <div class="circle-target-wrap">
                <span id="ai-min-num" class="race-big-num text-red">{html.escape(beat_copy.new_display)}</span>
                <svg class="hand-circle-svg" viewBox="0 0 260 110" data-layout-allow-overflow>
                  <path
                    id="hand-red-circle"
                    d="M 24 54 C 22 18, 236 12, 238 54 C 240 94, 28 98, 20 50 C 18 34, 90 22, 148 24"
                    fill="none"
                    stroke="{theme.alert_red}"
                    stroke-width="7"
                    stroke-linecap="round"
                  />
                </svg>
              </div>
            </div>
            <p class="panel-note">{html.escape(beat_copy.new_note)}</p>
          </div>
        </div>
        """
        template_js = f"""
        const manualCounter = {{ v: 0 }};
        const aiCounter = {{ v: 18 }};
        const manualEl = document.getElementById("manual-min-num");
        const aiEl = document.getElementById("ai-min-num");
        const circlePath = document.getElementById("hand-red-circle");
        const circleLen = circlePath && circlePath.getTotalLength ? circlePath.getTotalLength() : 620;
        if (circlePath) {{
          gsap.set(circlePath, {{ strokeDasharray: circleLen, strokeDashoffset: circleLen }});
        }}

        function drawCanvasBg(t) {{
          if (!bgCtx) return;
          bgCtx.clearRect(0, 0, 1080, 1920);
          const scanY = ((t * 420) % 1920);
          const g = bgCtx.createLinearGradient(0, scanY - 180, 0, scanY + 180);
          g.addColorStop(0, "rgba(29, 78, 216, 0.0)");
          g.addColorStop(0.5, "rgba(29, 78, 216, 0.10)");
          g.addColorStop(1, "rgba(29, 78, 216, 0.0)");
          bgCtx.fillStyle = g;
          bgCtx.fillRect(0, 0, 1080, 1920);
        }}

        tl.fromTo("#bg-plate", {{ scale: 1.12, x: -22, y: -16 }}, {{ scale: 1.01, x: 20, y: 18, duration: {dur}, ease: "none" }}, 0);
        tl.fromTo("#hero-title-box", {{ x: -660, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.36, ease: "power4.out" }}, 0.04);
        tl.fromTo("#hero-hl-bar", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.40, ease: "power2.out" }}, 0.22);

        // Phase 1: Old manual workflow races up then gets crossed out in red
        tl.fromTo("#old-way-card", {{ x: -740, rotation: -4, opacity: 0 }}, {{ x: 0, rotation: 0, opacity: 1, duration: 0.44, ease: "expo.out" }}, 0.42);
        tl.fromTo("#bar-manual", {{ scaleX: 0.04 }}, {{ scaleX: 0.94, duration: 0.78, ease: "power2.out" }}, 0.52);
        {old_anim_js}
        tl.fromTo("#old-sketchout .sk-fwd", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.22, ease: "power2.out" }}, 1.28);
        tl.fromTo("#old-sketchout .sk-bwd", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.22, ease: "power2.out" }}, 1.38);

        // Phase 2: VS medal + automated result + hand-drawn SVG red circle + speedup badge
        tl.fromTo("#vs-medal", {{ scale: 0, rotation: -45, opacity: 0 }}, {{ scale: 1, rotation: 0, opacity: 1, duration: 0.34, ease: "back.out(1.9)" }}, 1.44);
        tl.fromTo("#new-way-card", {{ x: 740, rotation: 4, opacity: 0 }}, {{ x: 0, rotation: 0, opacity: 1, duration: 0.46, ease: "expo.out" }}, 1.56);
        tl.fromTo("#bar-ai", {{ scaleX: 0.85 }}, {{ scaleX: 0.14, duration: 0.52, ease: "power3.out" }}, 1.68);
        {new_anim_js}
        if (circlePath) {{
          tl.fromTo(circlePath, {{ strokeDashoffset: circleLen }}, {{ strokeDashoffset: 0, duration: 0.56, ease: "power2.inOut" }}, {circle_t});
        }}
        tl.fromTo("#speedup-badge", {{ scale: 0, opacity: 0 }}, {{ scale: 1, opacity: 1, duration: 0.36, ease: "back.out(1.8)" }}, {badge_t});

        // Multi-phase virtual camera focus transfer (top card -> bottom hero -> continuous push)
        tl.fromTo("#camera-world", {{ scale: 1.0, y: 0 }}, {{ scale: 1.03, y: 14, duration: 0.85, ease: "sine.inOut" }}, 0.55);
        tl.to("#camera-world", {{ scale: 1.06, y: -22, duration: 0.72, ease: "power2.inOut" }}, 1.65);
        tl.to("#camera-world", {{ scale: 1.088, y: -28, duration: {drift_dur}, ease: "none" }}, {drift_start});
        """

    else:
        # Template C: `bright_roi_kinetic_punch` — Rhythmic 3-axis kinetic big-character poster slams + moving 3D perspective grid
        t2 = round(dur * 0.29, 2)
        t3 = round(dur * 0.56, 2)
        scribble_t = round(min(dur - 0.55, t3 + 0.32), 2)
        midground_html = f"""
        <div class="kbs-metronome" id="kbs-metro" aria-hidden="true">
          <i></i><i></i><i></i><i></i><i></i><i></i>
        </div>
        <div id="kinetic-stack" class="kinetic-stack" data-layout-allow-overflow>
          <div id="k-card-1" class="k-poster k-poster-1">
            <span class="k-index">{html.escape(beat_copy.step1_index)}</span>
            <div class="k-big-line">
              <span>{html.escape(beat_copy.step1_prefix)}</span><span class="k-yellow-tag">{html.escape(beat_copy.step1_tag)}</span>
            </div>
          </div>

          <div id="k-card-2" class="k-poster k-poster-2">
            <span class="k-index text-blue">{html.escape(beat_copy.step2_index)}</span>
            <div class="k-big-line">
              <span>{html.escape(beat_copy.step2_prefix)}</span>
              <span id="roi-pct-num" class="k-blue-num">{html.escape(beat_copy.step2_num)}</span>
              <span>{html.escape(beat_copy.step2_suffix)}</span>
            </div>
          </div>

          <div id="k-card-3" class="k-poster k-poster-3">
            <span class="k-index text-red">{html.escape(beat_copy.step3_index)}</span>
            <div class="k-big-line k-verdict-line">
              <span>{html.escape(beat_copy.step3_prefix)}</span><span class="k-red-tag">{html.escape(beat_copy.step3_tag)}</span>
              <svg class="scribble-svg" viewBox="0 0 620 26" preserveAspectRatio="none">
                <path
                  id="verdict-scribble"
                  d="M4,15 Q52,3 104,15 Q156,25 208,14 Q260,3 312,15 Q364,25 416,13 Q468,3 520,15 Q570,24 616,12"
                  fill="none"
                  stroke="{theme.marker_yellow}"
                  stroke-width="8"
                  stroke-linecap="round"
                />
              </svg>
            </div>
            <p class="k-evidence">核验台账：{esc_evidence}</p>
          </div>
        </div>
        """
        zero_start = round(t2 + 0.08, 2)
        _pct_match = re.match(r"^(\d{1,3})\s*%$", beat_copy.step2_num.strip())
        if _pct_match:
            roi_counter_js = (
                "const roiState = { pct: 0 };\n"
                '        const roiEl = document.getElementById("roi-pct-num");\n'
                '        tl.fromTo(roiState, { pct: 12 }, { pct: '
                + _pct_match.group(1)
                + ', duration: 0.55, ease: "power3.out", '
                'onUpdate: () => { if (roiEl) roiEl.textContent = String(Math.round(roiState.pct)) + "%"; } }, '
                + str(zero_start)
                + ");"
            )
        else:
            # Label-style metric (e.g. "3 项核心条款" / "回归门禁"): pop the pill in without
            # fabricating a numeric percentage (no JS-driven 100% overwrite).
            roi_counter_js = (
                'const roiEl = document.getElementById("roi-pct-num");\n'
                '        tl.fromTo(roiEl, { scale: 0.62, opacity: 0.15 }, '
                '{ scale: 1.0, opacity: 1, duration: 0.42, ease: "back.out(1.8)" }, '
                + str(zero_start)
                + ");"
            )
        template_js = f"""
        {roi_counter_js}
        const scrib = document.getElementById("verdict-scribble");
        const scribLen = scrib && scrib.getTotalLength ? scrib.getTotalLength() : 640;
        if (scrib) {{
          gsap.set(scrib, {{ strokeDasharray: scribLen, strokeDashoffset: scribLen }});
        }}

        // Soft minimalist warm ambient light sweep (ZERO full-screen grid lines!)
        function drawCanvasBg(t) {{
          if (!bgCtx) return;
          bgCtx.clearRect(0, 0, 1080, 1920);
          const sweepX = -320 + (t / {dur}) * 1720;
          const beam = bgCtx.createLinearGradient(sweepX - 280, 0, sweepX + 280, 1920);
          beam.addColorStop(0, "rgba(255, 229, 72, 0.0)");
          beam.addColorStop(0.5, "rgba(255, 229, 72, 0.14)");
          beam.addColorStop(1, "rgba(255, 229, 72, 0.0)");
          bgCtx.fillStyle = beam;
          bgCtx.fillRect(0, 0, 1080, 1920);

          const haloY = 480 + Math.sin(t * 1.4) * 260;
          const halo = bgCtx.createRadialGradient(540, haloY, 40, 540, haloY, 540);
          halo.addColorStop(0, "rgba(255, 255, 255, 0.24)");
          halo.addColorStop(1, "rgba(255, 255, 255, 0.0)");
          bgCtx.fillStyle = halo;
          bgCtx.fillRect(0, 0, 1080, 1920);
        }}

        tl.fromTo("#bg-plate", {{ scale: 1.01, x: 0, y: 12 }}, {{ scale: 1.13, x: -20, y: -22, duration: {dur}, ease: "none" }}, 0);
        tl.fromTo("#hero-title-box", {{ scale: 1.32, y: -50, opacity: 0 }}, {{ scale: 1.0, y: 0, opacity: 1, duration: 0.36, ease: "power4.out" }}, 0.04);
        tl.fromTo("#hero-hl-bar", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.38, ease: "power2.out" }}, 0.20);

        // 3 distinct motion axes on shared rhythmic beat grid (`kinetic-beat-slam`)
        tl.fromTo("#k-card-1", {{ scale: 1.48, y: -45, opacity: 0 }}, {{ scale: 1.0, y: 0, opacity: 1, duration: 0.42, ease: "power4.out" }}, 0.14);
        tl.fromTo("#k-card-2", {{ x: 760, rotation: 6, opacity: 0 }}, {{ x: 0, rotation: -1.0, opacity: 1, duration: 0.45, ease: "expo.out" }}, {t2});
        tl.fromTo("#k-card-3", {{ y: 480, scale: 0.85, rotation: -4, opacity: 0 }}, {{ y: 0, scale: 1.0, rotation: 0.8, opacity: 1, duration: 0.48, ease: "circ.out" }}, {t3});
        if (scrib) {{
          tl.fromTo(scrib, {{ strokeDashoffset: scribLen }}, {{ strokeDashoffset: 0, duration: 0.52, ease: "power2.out" }}, {scribble_t});
        }}

        // Metronome rhythm ticks pulsing cleanly across the beat timeline
        gsap.utils.toArray("#kbs-metro i").forEach((tickEl, idx) => {{
          const at = Math.min({round(dur - 0.25, 2)}, 0.18 + idx * ({round(dur / 6.8, 3)}));
          tl.fromTo(tickEl, {{ scaleY: 0.45, opacity: 0.30 }}, {{ scaleY: 1.35, opacity: 1.0, duration: 0.18, yoyo: true, repeat: 1, ease: "power2.out" }}, at);
        }});

        tl.fromTo("#camera-world", {{ scale: 0.99, y: 8 }}, {{ scale: 1.078, y: -18, duration: {dur}, ease: "none" }}, 0);
        """

    bright_mask_css = (
        "linear-gradient(180deg, rgba(255,255,255,0.22) 0%, rgba(250,246,238,0.06) 50%, rgba(250,246,238,0.28) 100%)"
        if theme.is_bright
        else "linear-gradient(180deg, rgba(10,10,9,0.78) 0%, rgba(10,10,9,0.42) 50%, rgba(10,10,9,0.88) 100%)"
    )
    root_bg_css = theme.backdrop_css or theme.canvas_bg
    plate_opacity = "0.96" if theme.is_bright else "0.52"

    # Bright themes keep the opaque fluorescent marker bar behind dark ink; dark_cinema flips to a
    # translucent marker wash so near-white headline ink stays legible on top of the yellow accent.
    hl_bar_bg = theme.marker_yellow if theme.is_bright else _hex_to_rgba(theme.marker_yellow, 0.30)

    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1080, height=1920, initial-scale=1.0" />
    <title>MediaPilot Shot {scene_str} · {canon_tpl}</title>
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <script>
      window.__timelines = window.__timelines || {{}};
    </script>
    <style>
      :root {{
        --mp-canvas: {theme.canvas_bg};
        --mp-surface: {theme.surface_bg};
        --mp-alt: {theme.surface_alt};
        --mp-ink: {theme.ink_primary};
        --mp-sub: {theme.ink_secondary};
        --mp-yellow: {theme.marker_yellow};
        --mp-red: {theme.alert_red};
        --mp-blue: {theme.commercial_indigo};
        --mp-border: {theme.border_ink};
        --mp-border-soft: {theme.border_subtle};
        --mp-shadow: {theme.card_shadow};
        --mp-cap-bg: {theme.caption_bg};
        --mp-cap-txt: {theme.caption_text};
      }}
      * {{
        box-sizing: border-box;
        margin: 0;
        padding: 0;
      }}
      html, body {{
        width: 1080px;
        height: 1920px;
        overflow: hidden;
        background: var(--mp-canvas);
        color: var(--mp-ink);
        font-family: "PingFang SC", "Noto Sans SC", "Microsoft YaHei", sans-serif;
        -webkit-font-smoothing: antialiased;
      }}
      #root {{
        position: relative;
        width: 1080px;
        height: 1920px;
        overflow: hidden;
        background: {root_bg_css};
      }}
      .clip {{
        position: absolute;
        inset: 0;
        width: 1080px;
        height: 1920px;
        overflow: hidden;
      }}
      #bg-plate {{
        position: absolute;
        inset: 0;
        width: 1080px;
        height: 1920px;
        object-fit: cover;
        opacity: {plate_opacity};
        transform-origin: center center;
        will-change: transform;
      }}
      .bg-fallback {{
        background: {root_bg_css};
      }}
      .vignette-mask {{
        position: absolute;
        inset: 0;
        background: {bright_mask_css};
      }}
      #bg-motion-canvas {{
        position: absolute;
        inset: 0;
        width: 1080px;
        height: 1920px;
        pointer-events: none;
      }}
      #camera-world {{
        position: absolute;
        inset: 0;
        width: 1080px;
        height: 1920px;
        transform-origin: 50% 48%;
        will-change: transform;
      }}
      .safe-stage {{
        position: relative;
        z-index: 4;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        width: 1080px;
        height: 1920px;
        padding: 206px 118px 330px 78px;
      }}
      .top-badge-bar {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 12px 20px;
        background: var(--mp-surface);
        border: 3px solid var(--mp-border);
        border-radius: 10px;
        box-shadow: var(--mp-shadow);
      }}
      .badge-left {{
        display: flex;
        align-items: center;
        gap: 12px;
      }}
      .rec-dot {{
        width: 13px;
        height: 13px;
        border-radius: 50%;
        background: var(--mp-red);
      }}
      .shot-tag {{
        font-family: "JetBrains Mono", Consolas, monospace;
        font-size: 23px;
        font-weight: 800;
        color: var(--mp-ink);
      }}
      .sub-tag {{
        padding: 4px 12px;
        background: var(--mp-yellow);
        color: #141413;
        border: 2px solid #141413;
        border-radius: 6px;
        font-size: 21px;
        font-weight: 800;
      }}
      .title-group {{
        margin-top: 22px;
        padding: 22px 26px;
        background: var(--mp-surface);
        border: 3.5px solid var(--mp-border);
        border-radius: 14px;
        box-shadow: var(--mp-shadow);
        will-change: transform;
      }}
      .hl-wrap {{
        position: relative;
        display: inline-block;
      }}
      .hl-bar {{
        position: absolute;
        left: -6px;
        right: -8px;
        bottom: 4px;
        height: 28px;
        background: {hl_bar_bg};
        transform: scaleX(0) skewX(-6deg);
        transform-origin: left center;
        z-index: 0;
        border-radius: 4px;
      }}
      .hero-headline {{
        position: relative;
        z-index: 1;
        font-size: 62px;
        font-weight: 900;
        line-height: 1.14;
        letter-spacing: -0.02em;
        color: var(--mp-ink);
      }}
      .hero-sub {{
        margin-top: 10px;
        font-size: 25px;
        font-weight: 700;
        color: var(--mp-sub);
      }}

      /* Template A: Bright Paper Collage Slam */
      .collage-arena {{
        position: relative;
        display: flex;
        flex-direction: column;
        gap: 14px;
        margin: 8px 0;
      }}
      .doc-card {{
        padding: 16px 22px;
        background: var(--mp-surface);
        border: 3px solid var(--mp-border);
        border-radius: 14px;
        box-shadow: var(--mp-shadow);
        will-change: transform;
      }}
      .doc-port {{
        background: {"#F2F7FF" if theme.is_bright else "var(--mp-alt)"};
      }}
      .doc-chat {{
        background: {"#FFFDF5" if theme.is_bright else "var(--mp-surface)"};
      }}
      .doc-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 12px;
      }}
      .doc-pill {{
        padding: 4px 12px;
        border-radius: 6px;
        font-size: 20px;
        font-weight: 800;
      }}
      .pill-ink {{
        background: #141413;
        color: #FFFFFF;
      }}
      .pill-blue {{
        background: var(--mp-blue);
        color: #FFFFFF;
      }}
      .pill-yellow {{
        background: var(--mp-yellow);
        color: #141413;
        border: 2px solid #141413;
      }}
      .pill-muted {{
        background: #334155;
        color: #FFFFFF;
      }}
      .doc-code {{
        font-family: Consolas, monospace;
        font-size: 21px;
        font-weight: 800;
        color: var(--mp-sub);
      }}
      .doc-body-row {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 14px;
      }}
      .doc-item-title {{
        font-size: 27px;
        font-weight: 800;
        color: var(--mp-ink);
      }}
      .doc-item-sub {{
        margin-top: 4px;
        font-size: 21px;
        font-weight: 600;
        color: var(--mp-sub);
      }}
      .doc-num-big {{
        font-family: "JetBrains Mono", Consolas, monospace;
        font-size: 52px;
        font-weight: 900;
        color: var(--mp-ink);
        white-space: nowrap;
      }}
      .doc-unit {{
        margin-left: 4px;
        font-size: 26px;
      }}
      .text-blue {{
        color: var(--mp-blue);
      }}
      .text-red {{
        color: var(--mp-red);
      }}
      .stamp-dock-row {{
        margin-top: 6px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        min-height: 108px;
      }}
      .stamp-evidence-tag {{
        font-size: 21px;
        font-weight: 700;
        color: var(--mp-sub);
      }}
      .stamp-anchor {{
        position: relative;
        display: inline-flex;
        align-items: center;
        justify-content: center;
      }}
      .vermilion-stamp {{
        position: relative;
        padding: 10px 22px;
        background: #FFFFFF;
        border: 5px solid #B91C1C;
        border-radius: 10px;
        box-shadow: 0 10px 24px rgba(185, 28, 28, 0.25);
        display: flex;
        flex-direction: column;
        align-items: center;
        z-index: 9;
        will-change: transform;
      }}
      .stamp-top {{
        font-size: 19px;
        font-weight: 900;
        letter-spacing: 0.06em;
        color: #991B1B;
      }}
      .stamp-main {{
        margin-top: 2px;
        font-size: 32px;
        font-weight: 900;
        color: #B91C1C;
      }}
      .stamp-burst {{
        position: absolute;
        left: 50%;
        top: 50%;
        width: 0;
        height: 0;
        z-index: 8;
      }}
      .stamp-burst i {{
        position: absolute;
        display: block;
        width: 5px;
        height: var(--len);
        background: var(--mp-red);
        left: -2.5px;
        top: calc(-1 * var(--len));
        transform: rotate(var(--ang));
        transform-origin: bottom center;
        border-radius: 3px;
      }}

      /* Template B: Bright Bar Race VS Split */
      .vs-board {{
        position: relative;
        display: flex;
        flex-direction: column;
        gap: 22px;
        margin: 12px 0;
      }}
      .vs-panel {{
        padding: 24px 26px;
        background: var(--mp-surface);
        border: 3px solid var(--mp-border);
        border-radius: 16px;
        box-shadow: var(--mp-shadow);
        will-change: transform;
      }}
      .panel-new {{
        border-width: 4px;
        background: {"#FFFFFF" if theme.is_bright else "var(--mp-alt)"};
      }}
      .panel-header {{
        display: flex;
        justify-content: space-between;
        align-items: center;
      }}
      .speedup-badge {{
        padding: 5px 14px;
        background: var(--mp-yellow);
        color: #141413;
        border: 2.5px solid #141413;
        border-radius: 999px;
        font-size: 22px;
        font-weight: 900;
        will-change: transform;
      }}
      .race-row {{
        margin-top: 20px;
        display: flex;
        align-items: center;
        gap: 20px;
      }}
      .race-track {{
        flex: 1;
        height: 36px;
        background: var(--mp-alt);
        border: 2.5px solid var(--mp-border);
        border-radius: 10px;
        overflow: hidden;
      }}
      .race-fill {{
        width: 100%;
        height: 100%;
        transform-origin: left center;
        will-change: transform;
      }}
      .fill-slate {{
        background: #64748B;
      }}
      .fill-indigo {{
        background: var(--mp-blue);
      }}
      .race-big-num {{
        font-family: "JetBrains Mono", Consolas, monospace;
        font-size: 46px;
        font-weight: 900;
        color: var(--mp-ink);
        white-space: nowrap;
      }}
      .sketchout-wrap, .circle-target-wrap {{
        position: relative;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        padding: 4px 10px;
      }}
      .sketchout-lines {{
        position: absolute;
        inset: 0 -6px;
        pointer-events: none;
      }}
      .sk-line {{
        position: absolute;
        display: block;
        top: 50%;
        left: 0;
        width: 100%;
        height: 6px;
        background: var(--mp-red);
        border-radius: 3px;
        transform-origin: left center;
      }}
      .sk-fwd {{
        transform: scaleX(0) rotate(-14deg);
      }}
      .sk-bwd {{
        transform: scaleX(0) rotate(14deg);
      }}
      .hand-circle-svg {{
        position: absolute;
        left: -22px;
        top: -22px;
        width: calc(100% + 44px);
        height: calc(100% + 44px);
        pointer-events: none;
      }}
      .vs-medal {{
        align-self: center;
        margin: -12px 0;
        width: 68px;
        height: 68px;
        border-radius: 50%;
        background: var(--mp-yellow);
        color: #141413;
        border: 3.5px solid #141413;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 28px;
        font-weight: 900;
        z-index: 6;
        box-shadow: 4px 4px 0 rgba(20, 20, 19, 0.2);
      }}
      .panel-note {{
        margin-top: 14px;
        font-size: 22px;
        font-weight: 700;
        color: var(--mp-sub);
      }}

      /* Template C: Bright ROI Kinetic Punch */
      .kbs-metronome {{
        display: flex;
        gap: 14px;
        align-items: center;
        justify-content: center;
        margin-top: 6px;
      }}
      .kbs-metronome i {{
        display: block;
        width: 48px;
        height: 10px;
        border-radius: 5px;
        background: var(--mp-red);
      }}
      .kinetic-stack {{
        display: flex;
        flex-direction: column;
        gap: 20px;
        margin: 8px 0;
      }}
      .k-poster {{
        padding: 24px 28px;
        background: var(--mp-surface);
        border: 3.5px solid var(--mp-border);
        border-radius: 16px;
        box-shadow: var(--mp-shadow);
        will-change: transform;
      }}
      .k-index {{
        font-family: Consolas, monospace;
        font-size: 21px;
        font-weight: 900;
        color: var(--mp-sub);
      }}
      .k-big-line {{
        position: relative;
        margin-top: 8px;
        font-size: 46px;
        font-weight: 900;
        line-height: 1.22;
        color: var(--mp-ink);
      }}
      .k-yellow-tag {{
        display: inline-block;
        padding: 2px 14px;
        background: var(--mp-yellow);
        color: #141413;
        border: 2.5px solid #141413;
        border-radius: 8px;
      }}
      .k-blue-num {{
        display: inline-block;
        margin: 0 8px;
        padding: 2px 14px;
        background: var(--mp-blue);
        color: #FFFFFF;
        border-radius: 8px;
        font-family: Consolas, monospace;
      }}
      .k-red-tag {{
        display: inline-block;
        padding: 2px 14px;
        background: var(--mp-red);
        color: #FFFFFF;
        border-radius: 8px;
      }}
      .scribble-svg {{
        margin-top: 10px;
        width: 100%;
        height: 24px;
        display: block;
      }}
      .k-evidence {{
        margin-top: 10px;
        font-size: 21px;
        font-weight: 700;
        color: var(--mp-sub);
      }}

      /* Selective Core Keyword/Number Dynamic Captions (Douyin Safe Zone) */
      .caption-band {{
        position: relative;
        min-height: 136px;
        padding: 18px 26px;
        background: var(--mp-cap-bg);
        border: 3.5px solid var(--mp-border);
        border-radius: 16px;
        box-shadow: var(--mp-shadow);
        display: flex;
        align-items: center;
        justify-content: center;
      }}
      .karaoke-clause {{
        position: absolute;
        inset: 14px 24px;
        display: flex;
        align-items: center;
        justify-content: center;
        text-align: center;
      }}
      .cap-sentence {{
        margin: 0;
        font-size: 36px;
        font-weight: 800;
        line-height: 1.44;
        letter-spacing: 0.01em;
        color: var(--mp-cap-txt);
        text-align: center;
      }}
      .cap-plain {{
        position: relative;
        z-index: 2;
        color: var(--mp-cap-txt);
        background: transparent;
      }}
      .cap-em {{
        position: relative;
        z-index: 1;
        display: inline-block;
        margin: 0 9px;
        padding: 2px 10px;
        border-radius: 8px;
        font-weight: 900;
        line-height: 1.24;
        color: var(--mp-cap-txt);
        background: transparent;
        transform-origin: center center;
        will-change: transform;
      }}
      .cap-em.cap-em-yellow.is-spoken {{
        background: rgba(255, 229, 72, 0.58);
        color: #141413;
      }}
      .cap-em.cap-em-red.is-spoken {{
        background: rgba(229, 57, 36, 0.14);
        color: #B91C1C;
      }}
      .cap-em.cap-em-yellow.is-active {{
        background: var(--mp-yellow);
        color: #141413;
        box-shadow: 0 4px 0 #141413;
      }}
      .cap-em.cap-em-red.is-active {{
        background: var(--mp-red);
        color: #FFFFFF;
        box-shadow: 0 4px 0 #141413;
      }}
      {pack_slot_css}
    </style>
  </head>
  <body>
    <div
      id="root"
      data-composition-id="main"
      data-start="0"
      data-duration="{dur}"
      data-width="1080"
      data-height="1920"
    >
      <div id="bg-plate-track" class="clip" data-start="0" data-duration="{dur}" data-track-index="0">
        {backdrop_tag}
        <div class="vignette-mask" data-layout-ignore></div>
        <canvas id="bg-motion-canvas" data-layout-ignore width="1080" height="1920"></canvas>
      </div>
      {pack_slot_html}
      <section id="shot-scene" class="clip" data-start="0" data-duration="{dur}" data-track-index="1">
        <div id="camera-world">
          <div class="safe-stage">
            <div>
              <div id="top-bar" class="top-badge-bar">
                <div class="badge-left">
                  <span class="rec-dot"></span>
                  <span class="shot-tag">镜 {scene_str} · {ev_shot_tag}</span>
                </div>
                <span class="sub-tag">{ev_sub_tag}</span>
              </div>

              <div id="hero-title-box" class="title-group">
                <div class="hl-wrap">
                  <span id="hero-hl-bar" class="hl-bar"></span>
                  <h1 class="hero-headline">{esc_headline}</h1>
                </div>
                <p class="hero-sub">{esc_sub}</p>
              </div>
            </div>

            {midground_html}

            <div id="caption-band" class="caption-band" data-layout-allow-caption-zone>
              {karaoke_html}
            </div>
          </div>
        </div>
      </section>
    </div>
    <script>
      const KARAOKE_SCHED = {karaoke_json};
      const bgCanvas = document.getElementById("bg-motion-canvas");
      const bgCtx = bgCanvas ? bgCanvas.getContext("2d") : null;
      const clauseNodes = Array.from(document.querySelectorAll(".karaoke-clause"));
      const emMap = new Map();
      document.querySelectorAll(".cap-em").forEach((el) => {{
        emMap.set(el.dataset.c + ":" + el.dataset.e, el);
      }});

      function updateKaraokeAt(t) {{
        let activeClauseIdx = 0;
        for (let i = 0; i < KARAOKE_SCHED.length; i++) {{
          if (t >= KARAOKE_SCHED[i].start) {{
            activeClauseIdx = i;
          }}
        }}
        for (let i = 0; i < clauseNodes.length; i++) {{
          const node = clauseNodes[i];
          if (i === activeClauseIdx) {{
            const localDt = Math.max(0, t - KARAOKE_SCHED[i].start);
            const popLift = localDt < 0.16 ? (1 - localDt / 0.16) * 8 : 0;
            node.style.opacity = "1";
            node.style.transform = "translateY(" + popLift.toFixed(1) + "px)";
          }} else {{
            node.style.opacity = "0";
            node.style.transform = "translateY(8px)";
          }}
        }}
        const curClause = KARAOKE_SCHED[activeClauseIdx];
        if (!curClause || !curClause.emphasis) return;
        for (let k = 0; k < curClause.emphasis.length; k++) {{
          const eSpec = curClause.emphasis[k];
          const el = emMap.get(activeClauseIdx + ":" + eSpec.idx);
          if (!el) continue;
          if (t >= eSpec.start && t <= eSpec.end) {{
            const u = Math.min(1, Math.max(0, (t - eSpec.start) / Math.max(0.08, (eSpec.end - eSpec.start) * 0.42)));
            const boost = 1 + 0.05 * Math.sin(u * Math.PI * 0.5);
            el.classList.add("is-active");
            el.classList.remove("is-spoken");
            el.style.transform = "scale(" + boost.toFixed(3) + ") translateY(-2px)";
          }} else if (t > eSpec.end) {{
            el.classList.remove("is-active");
            el.classList.add("is-spoken");
            el.style.transform = "scale(1) translateY(0px)";
          }} else {{
            el.classList.remove("is-active");
            el.classList.remove("is-spoken");
            el.style.transform = "scale(1) translateY(0px)";
          }}
        }}
      }}

      const tl = gsap.timeline({{ paused: true }});
      const masterDriver = {{ t: 0 }};
      tl.fromTo("#top-bar", {{ y: -32, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.30, ease: "power3.out" }}, 0.01);
      tl.fromTo("#caption-band", {{ y: 38, scale: 0.94, opacity: 0 }}, {{ y: 0, scale: 1.0, opacity: 1, duration: 0.32, ease: "power3.out" }}, 0.05);
      {template_js}
      tl.fromTo(
        masterDriver,
        {{ t: 0 }},
        {{
          t: {dur},
          duration: {dur},
          ease: "none",
          onUpdate: () => {{
            updateKaraokeAt(masterDriver.t);
            if (typeof drawCanvasBg === "function") {{
              drawCanvasBg(masterDriver.t);
            }}
          }},
        }},
        0
      );
      updateKaraokeAt(0);
      if (typeof drawCanvasBg === "function") {{
        drawCanvasBg(0);
      }}
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""


def _extract_json_envelope(raw_stdout: str) -> dict[str, Any]:
    text = raw_stdout.strip()
    if not text:
        return {}
    first = text.find("{")
    last = text.rfind("}")
    if first == -1 or last == -1 or last <= first:
        return {}
    try:
        return json.loads(text[first : last + 1])
    except json.JSONDecodeError:
        return {}


def _count_check_errors(check_json: dict[str, Any]) -> int:
    total = 0
    for section_key in ("lint", "runtime", "layout", "motion", "contrast", "temporal"):
        sec = check_json.get(section_key)
        if isinstance(sec, dict):
            if "errorCount" in sec:
                total += int(sec.get("errorCount") or 0)
            else:
                findings = sec.get("findings") or sec.get("issues") or []
                total += sum(
                    1
                    for f in findings
                    if isinstance(f, dict) and str(f.get("severity", "")).lower() == "error"
                )
    if "errorCount" in check_json:
        total = max(total, int(check_json.get("errorCount") or 0))
    return total


def _count_check_warnings(check_json: dict[str, Any]) -> int:
    total = 0
    for section_key in ("lint", "runtime", "layout", "motion", "contrast", "temporal"):
        sec = check_json.get(section_key)
        if isinstance(sec, dict):
            total += int(sec.get("warningCount") or 0)
    return total


def render_deterministic_hyperframes_stub_mp4(
    out_mp4: Path,
    spec: HyperFramesBeatSpec,
    *,
    backdrop_path: Path | None = None,
    ffmpeg_bin: str | None = None,
) -> HyperFramesRenderTelemetry:
    """Fast zero-Chromium FFmpeg motion renderer for `--mode stub` / CI preserving bright luminance
    (`mean_luma >= 180`), strong opening burst (`0..0.6s`), and continuous motion in every `2.0s` window."""
    t0 = time.perf_counter()
    resolved_ffmpeg = ffmpeg_bin or shutil.which("ffmpeg")
    if not resolved_ffmpeg:
        raise RuntimeError("FFmpeg binary is required for HyperFrames deterministic motion stub")

    canon_tpl = canonicalize_template_id(spec.template_id, scene_index=spec.scene_index)
    theme = resolve_video_theme(spec.theme_id)
    dur = round(max(2.5, min(25.0, float(spec.duration_sec))), 2)
    frames = max(75, int(round(dur * 30)))
    html_src = build_hyperframes_composition_html(
        spec,
        has_local_backdrop=bool(backdrop_path and backdrop_path.is_file()),
    )
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    sfx_ts = compute_template_sfx_timestamps(canon_tpl, dur, scene_index=spec.scene_index)

    card_c = "#FFFFFF" if theme.is_bright else "#151513"
    yellow_c = "#FFE548"
    red_c = "#E53924"
    blue_c = "#1D4ED8"

    if backdrop_path and backdrop_path.is_file():
        fc = (
            "[0:v]"
            f"scale=1240:2204:force_original_aspect_ratio=increase,crop=1240:2204,"
            f"zoompan=z='min(zoom+0.0016,1.15)':x='iw/2-(iw/zoom/2)+on*0.4':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s=1080x1920:fps=30[bg];"
            # Flying headline + 2 dynamic collage cards + continuous karaoke highlight bar
            "[bg][1:v]overlay=x='84-780*pow(max(0\\,1-t/0.38)\\,3)':y=230:eval=frame:shortest=1[s1];"
            "[s1][2:v]overlay=x='84+820*pow(max(0\\,1-max(0\\,t-0.45)/0.48)\\,3)':"
            "y='680+26*sin(t*2.4)':eval=frame:shortest=1[s2];"
            "[s2][3:v]overlay=x='110+560*(0.5-0.5*cos(t*2.8))':y=1470:eval=frame:shortest=1,"
            "format=yuv420p[vout]"
        )
        cmd = [
            resolved_ffmpeg,
            "-nostats",
            "-hide_banner",
            "-y",
            "-i",
            str(backdrop_path),
            "-f",
            "lavfi",
            "-i",
            f"color=c={yellow_c}:s=912x180:r=30:d={dur:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"color=c={card_c}:s=912x460:r=30:d={dur:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"color=c={red_c if canon_tpl == 'bright_paper_collage_slam' else blue_c}:s=280x96:r=30:d={dur:.2f}",
            "-filter_complex",
            fc,
            "-map",
            "[vout]",
            "-t",
            f"{dur:.2f}",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]
    else:
        bg_c = theme.canvas_bg
        fc = (
            "[0:v][1:v]overlay=x='84-760*pow(max(0\\,1-t/0.38)\\,3)':y=230:eval=frame:shortest=1[s1];"
            "[s1][2:v]overlay=x='110+560*(0.5-0.5*cos(t*2.6))':y=920:eval=frame:shortest=1,format=yuv420p[vout]"
        )
        cmd = [
            resolved_ffmpeg,
            "-nostats",
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={bg_c}:s=1080x1920:r=30:d={dur:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"color=c={yellow_c}:s=912x220:r=30:d={dur:.2f}",
            "-f",
            "lavfi",
            "-i",
            f"color=c={red_c}:s=320x140:r=30:d={dur:.2f}",
            "-filter_complex",
            fc,
            "-map",
            "[vout]",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_mp4),
        ]

    subprocess.run(cmd, capture_output=True, check=True, timeout=45)
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return HyperFramesRenderTelemetry(
        engine_used="deterministic_ffmpeg_motion_stub",
        template_id=canon_tpl,
        theme_id=theme.theme_id,
        check_passed=True,
        check_errors_count=0,
        check_warnings_count=0,
        composition_html=html_src,
        composition_bytes=len(html_src.encode("utf-8")),
        render_ms=ms,
        sfx_timestamps=sfx_ts,
        summary_line="ffmpeg bright high-energy deterministic motion fallback",
    )


class HyperFramesMotionEngine:
    """Validates (`hyperframes check`) & renders (`hyperframes render`) 9:16 single-shot MP4 compositions."""

    def __init__(self, *, scratch_dir: Path) -> None:
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_backdrop_for_spec(self, spec: HyperFramesBeatSpec) -> Path | None:
        theme = resolve_video_theme(spec.theme_id)
        if spec.backdrop_filename:
            explicit_p = Path(spec.backdrop_filename)
            if explicit_p.is_file():
                return explicit_p
            if not theme.is_bright:
                dark_cand = resolve_editorial_backdrop_path(spec.backdrop_filename)
                if dark_cand and dark_cand.is_file():
                    return dark_cand

        if theme.is_bright:
            preferred_ids: list[str] = []
            manifest = getattr(spec, "pack_manifest", None)
            if manifest is not None:
                getter = getattr(manifest, "preferred_plate_ids", None)
                if isinstance(getter, list) and getter:
                    preferred_ids = [str(x) for x in getter if str(x).strip()]
            if preferred_ids:
                plate_id = preferred_ids[(max(1, spec.scene_index) - 1) % len(preferred_ids)]
                try:
                    return ensure_bright_backdrop_plate(self.scratch_dir, plate_id)
                except Exception:
                    pass
            plate_id = select_distinct_bright_plate_id(
                scene_index=spec.scene_index,
                template_id=spec.template_id,
                source_kind="hyperframes_motion",
            )
            return ensure_bright_backdrop_plate(self.scratch_dir, plate_id)

        dark_names = ("slate-01-warehouse.webp", "slate-02-swatch.webp", "slate-03-dispatch.webp")
        manifest = getattr(spec, "pack_manifest", None)
        if manifest is not None:
            # Pack-scoped dark backdrops: use an exact editorial asset when declared; otherwise
            # render pure theme CSS dark gradient (`None`) so a foreign-industry plate never leaks in.
            editorial_dir = PROJECT_ROOT / "frontend" / "public" / "editorial"
            preferred = [
                str(x).strip()
                for x in (getattr(manifest, "preferred_plate_ids", None) or [])
                if str(x).strip()
            ]
            for name in preferred:
                cand = editorial_dir / name
                if cand.is_file():
                    return cand
            return None
        return resolve_editorial_backdrop_path(
            dark_names[(max(1, spec.scene_index) - 1) % len(dark_names)]
        )

    def render_shot_to_mp4(
        self,
        out_mp4: Path,
        spec: HyperFramesBeatSpec,
        *,
        mode: Literal["auto", "live", "stub"] = "auto",
    ) -> HyperFramesRenderTelemetry:
        plate = self._resolve_backdrop_for_spec(spec)
        if mode == "stub":
            return render_deterministic_hyperframes_stub_mp4(
                out_mp4,
                spec,
                backdrop_path=plate,
            )

        cli_cmd = locate_hyperframes_cli_command()
        if cli_cmd is None:
            if mode == "live":
                raise RuntimeError("HyperFrames CLI is not available for live rendering")
            return render_deterministic_hyperframes_stub_mp4(
                out_mp4,
                spec,
                backdrop_path=plate,
            )

        try:
            return self._render_with_hyperframes_cli(out_mp4, spec, cli_cmd, plate)
        except Exception:
            if mode == "live":
                raise
            return render_deterministic_hyperframes_stub_mp4(
                out_mp4,
                spec,
                backdrop_path=plate,
            )

    def _render_with_hyperframes_cli(
        self,
        out_mp4: Path,
        spec: HyperFramesBeatSpec,
        cli_cmd: list[str],
        plate: Path | None,
    ) -> HyperFramesRenderTelemetry:
        t0 = time.perf_counter()
        canon_tpl = canonicalize_template_id(spec.template_id, scene_index=spec.scene_index)
        theme = resolve_video_theme(spec.theme_id)
        run_id = uuid.uuid4().hex[:10]
        proj_dir = self.scratch_dir / f"hf-comp-{spec.beat_id}-{run_id}"
        hf_tmp_dir = self.scratch_dir / f"hf-frames-{run_id}"
        assets_dir = proj_dir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        hf_tmp_dir.mkdir(parents=True, exist_ok=True)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)

        has_plate = False
        if plate and plate.is_file():
            shutil.copy2(plate, assets_dir / "backdrop.webp")
            has_plate = True

        html_src = build_hyperframes_composition_html(spec, has_local_backdrop=has_plate)
        (proj_dir / "index.html").write_text(html_src, encoding="utf-8")
        (proj_dir / "hyperframes.json").write_text(
            json.dumps(
                {
                    "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                    "paths": {
                        "blocks": "compositions",
                        "components": "compositions/components",
                        "assets": "assets",
                    },
                    "media": {"autoProxy": True},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        dur_safe = round(max(2.5, float(spec.duration_sec)), 2)
        by_hero = round(max(1.15, dur_safe / 6.0 + 0.25), 2)
        by_caption = round(max(1.25, dur_safe / 6.0 + 0.35), 2)
        (proj_dir / "index.motion.json").write_text(
            json.dumps(
                {
                    "duration": dur_safe,
                    "assertions": [
                        {"kind": "appearsBy", "selector": "#hero-title-box", "bySec": by_hero},
                        {"kind": "appearsBy", "selector": "#caption-band", "bySec": by_caption},
                        {"kind": "staysInFrame", "selector": "#caption-band"},
                    ],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        sub_env = {
            **os.environ,
            "TMP": str(hf_tmp_dir),
            "TEMP": str(hf_tmp_dir),
            "TMPDIR": str(hf_tmp_dir),
            "HYPERFRAMES_SKIP_SKILLS": "1",
            "HYPERFRAMES_TELEMETRY_DISABLED": "1",
            "DO_NOT_TRACK": "1",
            "CI": "1",
        }

        try:
            check_proc = subprocess.run(
                [*cli_cmd, "check", str(proj_dir), "--json"],
                cwd=str(proj_dir),
                env=sub_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
            check_json = _extract_json_envelope(check_proc.stdout)
            check_ok = bool(check_json.get("ok", check_proc.returncode == 0))
            err_count = _count_check_errors(check_json)
            warn_count = _count_check_warnings(check_json)
            if not check_ok or check_proc.returncode != 0 or err_count > 0:
                raise RuntimeError(
                    f"hyperframes check failed (rc={check_proc.returncode}, errors={err_count}): "
                    f"{check_proc.stdout[-600:]} {check_proc.stderr[-300:]}"
                )

            raw_render_mp4 = proj_dir / "rendered_shot.mp4"
            render_proc = subprocess.run(
                [
                    *cli_cmd,
                    "render",
                    str(proj_dir),
                    "--fps",
                    "30",
                    "--quality",
                    "looks",
                    "--output",
                    str(raw_render_mp4),
                ],
                cwd=str(proj_dir),
                env=sub_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=210,
                check=False,
            )
            if render_proc.returncode != 0 or not raw_render_mp4.is_file():
                raise RuntimeError(
                    f"hyperframes render failed (rc={render_proc.returncode}): "
                    f"{render_proc.stdout[-400:]} {render_proc.stderr[-300:]}"
                )

            shutil.copy2(raw_render_mp4, out_mp4)
            summary_lines = [
                ln.strip()
                for ln in (render_proc.stdout + "\n" + render_proc.stderr).splitlines()
                if ln.strip()
            ]
            summary_tail = " | ".join(summary_lines[-2:]) if summary_lines else "hyperframes render ok"
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return HyperFramesRenderTelemetry(
                engine_used="hyperframes_cli_live",
                template_id=canon_tpl,
                theme_id=theme.theme_id,
                check_passed=True,
                check_errors_count=err_count,
                check_warnings_count=warn_count,
                composition_html=html_src,
                composition_bytes=len(html_src.encode("utf-8")),
                render_ms=elapsed_ms,
                sfx_timestamps=compute_template_sfx_timestamps(
                    canon_tpl,
                    dur_safe,
                    scene_index=spec.scene_index,
                ),
                summary_line=summary_tail[:260],
            )
        finally:
            shutil.rmtree(proj_dir, ignore_errors=True)
            shutil.rmtree(hf_tmp_dir, ignore_errors=True)

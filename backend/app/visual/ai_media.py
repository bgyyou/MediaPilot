"""Semantic AI Still Image (DashScope Wanx Priority) + Ken Burns + Minimal Highlight Caption Cards
& Pluggable AI Video Clip Adapters (`backend/app/visual/ai_media.py`).

Priority chain for `ai_image_still`:
  1. **Alibaba Cloud DashScope Wanx (`dashscope_wanx`)** — when `DASHSCOPE_API_KEY` /
     `BAILIAN_API_KEY` is configured and live mode is enabled (Beijing endpoint async T2I,
     verified `wanx2.1-t2i-turbo` at `720*1280`).
  2. **Gemini Image Models (`gemini_image`)** — active non-deprecated successors
     (`gemini-nano-banana-3`, `gemini-nano-banana-2.1`, `gemini-3.1-flash-image`, ...).
  3. **Offline / Stub Bright Editorial Plate Fallback** — zero outbound network requests in
     `--mode stub` or CI offline mode.

Every generated or fallback still image is animated with smooth sub-pixel `1080×1920 @ 30fps H.264`
Ken Burns motion AND overlaid with Stage 4 R2.5 minimal bottom keyword-highlight caption cards
(calm full-clause Chinese text highlighting ONLY 1–2 focus words/numbers per clause).
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Sequence

import httpx
from PIL import Image, ImageDraw, ImageFont

from app.config import Settings
from app.schemas import VideoThemeId, WordTimestamp
from app.visual.hyperframes_engine import (
    build_karaoke_caption_schedule,
    resolve_editorial_backdrop_path,
    resolve_pack_real_scene_style,
    resolve_pack_theme_id,
)
from app.visual.themes import (
    ensure_bright_backdrop_plate,
    resolve_video_theme,
    select_distinct_bright_plate_id,
)

# DashScope Wanx Beijing async text-to-image endpoint & verified models (in priority order)
_DASHSCOPE_T2I_MODELS: tuple[str, ...] = (
    "wanx2.1-t2i-turbo",
    "wan2.2-t2i-flash",
)

# Ordered active Gemini multimodal image models (Helium H-07)
_PREFERRED_GEMINI_IMAGE_MODELS: tuple[str, ...] = (
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image",
    "gemini-3-pro-image-preview",
    "nano-banana-pro-preview",
    "gemini-3.1-flash-lite-image",
)

_FONT_CANDIDATES_BOLD: tuple[str, ...] = (
    r"C:\Windows\Fonts\Noto Sans SC Bold (TrueType).otf",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\NotoSansSC-Regular.ttf",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)

_FONT_CANDIDATES_REGULAR: tuple[str, ...] = (
    r"C:\Windows\Fonts\Noto Sans SC Medium (TrueType).otf",
    r"C:\Windows\Fonts\NotoSansSC-Regular.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)

_PAUSE_CLEAN_RE = re.compile(
    r"(?:[\[\(（【]\s*)?(?:PAUSE|SILENCE)\s+\d+(?:\.\d+)?\s*S(?:\s*[\]\)）】])?",
    re.IGNORECASE,
)


WANX_BASE_NEGATIVE_PROMPT = (
    "text, watermark, logo, letters, numbers, lowres, blurry, deformed, cartoon, illustration"
)


def compose_wanx_negative_prompt(pack_manifest: Any | None) -> str:
    """Compose the mandatory DashScope Wanx `negative_prompt` (pack extra + universal base)."""
    extra = ""
    if pack_manifest is not None:
        extra = str(resolve_pack_real_scene_style(pack_manifest).get("negative_prompt_extra") or "").strip()
    seen: set[str] = set()
    tokens: list[str] = []
    for part in (extra, WANX_BASE_NEGATIVE_PROMPT):
        for raw_tok in part.split(","):
            tok = raw_tok.strip()
            if tok and tok.lower() not in seen:
                seen.add(tok.lower())
                tokens.append(tok)
    return ", ".join(tokens)


def build_wanx_request_payload(
    model: str,
    prompt: str,
    negative_prompt: str = "",
    *,
    size: str = "720*1280",
) -> dict[str, Any]:
    """Build the DashScope Wanx T2I synthesis payload, always forwarding `negative_prompt`."""
    image_input: dict[str, Any] = {"prompt": prompt}
    neg = (negative_prompt or "").strip()
    if neg:
        image_input["negative_prompt"] = neg
    return {
        "model": model,
        "input": image_input,
        "parameters": {"size": size, "n": 1, "prompt_extend": False},
    }


@dataclass
class AIMediaOutcome:
    provider_used: str
    model_used: str
    used_live_genai: bool
    budget_guarded: bool
    elapsed_ms: float
    raw_still_bytes: bytes | None = None
    raw_still_ext: str = ".png"
    discovered_models: list[str] | None = None
    live_attempt_status: str = "not_attempted"
    provider: str = "offline_fallback"
    model: str = ""
    prompt_summary: str = ""
    negative_prompt_summary: str = ""
    fallback_used: bool = True
    scene_template: str = ""


def build_pack_still_prompt(
    pack_manifest: Any | None,
    visual_directive: str,
    framing_label: str = "",
    *,
    scene_index: int = 1,
    exclude_scene_keys: Sequence[str] = (),
) -> tuple[str, str]:
    """Compose a pack-scoped still prompt + scene template key using `real_scene_style`."""
    if pack_manifest is None:
        return "", ""
    style = resolve_pack_real_scene_style(pack_manifest)
    prefix = str(style.get("prompt_prefix") or "").strip()
    negative = str(style.get("negative_prompt_extra") or "").strip()
    lens = str(style.get("camera_lens") or "").strip()
    mood = str(style.get("lighting_mood") or "").strip()
    templates = style.get("scene_templates") if isinstance(style.get("scene_templates"), dict) else {}
    ordered_keys = list(templates.keys())
    usable = [k for k in ordered_keys if k not in set(exclude_scene_keys)] or ordered_keys
    scene_key = usable[(max(1, int(scene_index)) - 1) % len(usable)] if usable else ""
    scene_desc = str(templates.get(scene_key) or "").strip()
    parts = [
        x
        for x in (
            prefix,
            scene_desc,
            f"Lens: {lens}" if lens else "",
            f"Lighting: {mood}" if mood else "",
            f"Subject: {visual_directive.strip()}" if visual_directive.strip() else "",
            f"Framing: {framing_label.strip()}" if framing_label.strip() else "",
            f"Avoid: {negative}" if negative else "",
        )
        if x
    ]
    return ". ".join(parts), scene_key


def _load_cjk_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _FONT_CANDIDATES_BOLD if bold else _FONT_CANDIDATES_REGULAR
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def build_a24_editorial_still_prompt(
    visual_directive: str,
    framing_label: str = "",
    *,
    is_bright: bool = True,
    spoken_text: str = "",
    exclude_scene_keys: Sequence[str] = (),
) -> str:
    """Build a semantic editorial commercial photograph prompt anchored to the beat's spoken text."""
    _scene_key, scene_desc, is_night = resolve_editorial_scene_template(
        visual_directive,
        framing_label,
        spoken_text=spoken_text,
        exclude_scene_keys=exclude_scene_keys,
    )
    return _compose_editorial_still_prompt(scene_desc, is_night=is_night, is_bright=is_bright)


_NIGHT_LIGHTING_KEYWORDS: tuple[str, ...] = ("晚上", "熬夜", "半夜", "加班", "深夜", "凌晨", "夜里", "通宵")

_NIGHT_LIGHTING_CONSTRAINT: str = (
    "Strict NIGHTTIME indoor lighting: deep blue night sky visible outside the window, warm local desk lamp "
    "illumination as the key light, soft warm ambient fill so the interior remains clearly visible, "
    "absolutely NO bright daylight, NO sunny window, NO midday sunlight, NO daytime exposure"
)

_PROFIT_SCENE_KEYWORDS: tuple[str, ...] = (
    "利润",
    "经营",
    "省出",
    "效率",
    "团队",
    "老板",
    "算账",
    "月省",
    "回报",
    "复盘",
    "收尾",
    "收口",
)
_FACTORY_SCENE_KEYWORDS: tuple[str, ...] = ("工厂", "车间", "工人", "打样", "产线")
_WAREHOUSE_SCENE_KEYWORDS: tuple[str, ...] = ("仓库", "装柜", "高柜", "码头", "装箱单", "货代")
_AI_SCENE_KEYWORDS: tuple[str, ...] = ("ai", "agent", "自动", "系统", "异常", "工单", "工作台")

_SCENE_TEMPLATE_DESCS: dict[str, str] = {
    "night_paper_order_desk": (
        "Modern Chinese enterprise office desk at night with stacked paper purchase order forms, folders, "
        "a pen and a sleek open laptop, lit by a warm local desk lamp, large window revealing a deep blue "
        "night city skyline, candid realistic commercial documentary scene"
    ),
    "night_team_office_wide": (
        "Quiet modern office interior at night, wide shot of two procurement and finance colleagues working "
        "overtime at tidy desks under warm desk lamps, deep blue night skyline through the window, "
        "candid realistic commercial documentary scene"
    ),
    "profit_review_dashboard": (
        "Bright modern founder studio office and tidy corporate business review room, a large clean wall "
        "digital dashboard screen showing abstract minimal blue and white charts (unreadable blurred details), "
        "a relaxed smiling team of two colleagues wrapping up work beside a clean desk with a closed laptop "
        "and lush green plant by morning window blinds, ZERO paper stacks, calm prosperous commercial "
        "editorial photography"
    ),
    "factory_floor_inspection": (
        "Clean bright modern manufacturing factory floor with engineers and workers inspecting "
        "quality samples and neatly arranged industrial parts alongside a digital tablet, "
        "realistic commercial magazine photography"
    ),
    "warehouse_logistics_bay": (
        "Sunlit modern logistics warehouse bay with neatly palletized export shipping cartons "
        "and a clean tablet inspection station, crisp realistic commercial photography"
    ),
    "ai_ops_control_desk": (
        "Sleek bright modern operations control office desk with a frameless aluminum monitor "
        "showing abstract minimal blue and white geometric charts (unreadable blurred details), "
        "sunlight pouring through window blinds, crisp editorial business photography"
    ),
    "modern_bright_workspace": "Modern bright commercial workspace editorial scene",
}

# Ordered dedup fallback chain per primary scene template: two stills in the same episode can
# never land on the same scene template (adjacent or non-adjacent).
_SCENE_DEDUP_FALLBACKS: dict[str, tuple[str, ...]] = {
    "night_paper_order_desk": (
        "night_paper_order_desk",
        "night_team_office_wide",
        "ai_ops_control_desk",
        "profit_review_dashboard",
    ),
    "night_team_office_wide": (
        "night_team_office_wide",
        "night_paper_order_desk",
        "ai_ops_control_desk",
        "profit_review_dashboard",
    ),
    "profit_review_dashboard": (
        "profit_review_dashboard",
        "ai_ops_control_desk",
        "warehouse_logistics_bay",
        "modern_bright_workspace",
    ),
    "factory_floor_inspection": (
        "factory_floor_inspection",
        "warehouse_logistics_bay",
        "ai_ops_control_desk",
        "modern_bright_workspace",
    ),
    "warehouse_logistics_bay": (
        "warehouse_logistics_bay",
        "factory_floor_inspection",
        "ai_ops_control_desk",
        "modern_bright_workspace",
    ),
    "ai_ops_control_desk": (
        "ai_ops_control_desk",
        "profit_review_dashboard",
        "warehouse_logistics_bay",
        "modern_bright_workspace",
    ),
    "modern_bright_workspace": (
        "modern_bright_workspace",
        "ai_ops_control_desk",
        "warehouse_logistics_bay",
        "factory_floor_inspection",
    ),
}


def resolve_editorial_scene_template(
    visual_directive: str,
    framing_label: str = "",
    *,
    spoken_text: str = "",
    exclude_scene_keys: Sequence[str] = (),
) -> tuple[str, str, bool]:
    """Route the current Beat to a concrete scene template with night/day + dedup constraints.

    Returns `(scene_template_key, scene_desc, is_night)`.
    Priority: profit/business review > night overtime > factory > warehouse > AI ops > generic.
    """
    combined = " ".join(
        p.strip() for p in (spoken_text, visual_directive, framing_label) if p and p.strip()
    )
    low = combined.lower()
    is_night = any(k in combined for k in _NIGHT_LIGHTING_KEYWORDS)

    if any(k in combined for k in _PROFIT_SCENE_KEYWORDS):
        primary = "profit_review_dashboard"
    elif is_night:
        if any(k in combined for k in ("单", "采购", "录", "纸质", "核对", "账")):
            primary = "night_paper_order_desk"
        else:
            primary = "night_team_office_wide"
    elif any(k in combined for k in _FACTORY_SCENE_KEYWORDS):
        primary = "factory_floor_inspection"
    elif any(k in combined for k in _WAREHOUSE_SCENE_KEYWORDS):
        primary = "warehouse_logistics_bay"
    elif any(k in low for k in _AI_SCENE_KEYWORDS):
        primary = "ai_ops_control_desk"
    else:
        primary = "modern_bright_workspace"

    excluded = {str(k).strip() for k in exclude_scene_keys if str(k).strip()}
    chosen = primary
    for cand in _SCENE_DEDUP_FALLBACKS[primary]:
        if cand not in excluded:
            chosen = cand
            break
    desc = _SCENE_TEMPLATE_DESCS[chosen]
    if chosen == "modern_bright_workspace":
        hint = _PAUSE_CLEAN_RE.sub("", visual_directive or framing_label or "modern bright workspace").strip()
        desc = f"{desc} inspired by: {hint[:120]}"
    return chosen, desc, is_night


def _compose_editorial_still_prompt(scene_desc: str, *, is_night: bool, is_bright: bool) -> str:
    if is_night:
        return (
            "Cinematic realistic commercial documentary photograph, vertical 9:16 portrait composition, "
            "moody yet well-exposed night interior scene. "
            f"{scene_desc}. {_NIGHT_LIGHTING_CONSTRAINT}. "
            "Clean balanced composition, shallow depth of field, rich realistic textures, "
            "strictly ZERO text, ZERO Chinese characters, ZERO English letters, ZERO numbers, "
            "ZERO logos, ZERO watermarks."
        )
    if is_bright:
        return (
            f"High-key bright sunlit commercial magazine photograph, vertical 9:16 portrait composition. "
            f"{scene_desc}. Warm natural daylight, clean balanced composition, shallow depth of field, "
            f"rich realistic textures, strictly ZERO text, ZERO Chinese characters, ZERO English letters, "
            f"ZERO numbers, ZERO logos, ZERO watermarks."
        )
    return (
        f"A24 independent documentary cinema still photograph, vertical 9:16 portrait composition. "
        f"{scene_desc}. Warm directional tungsten key light, deep warm obsidian (#0A0A09) shadows, "
        f"subtle 35mm Kodak Vision3 film grain, shallow depth of field, strictly ZERO text, "
        f"ZERO letters, ZERO numbers, ZERO watermarks, ZERO neon colors."
    )


def _summarize_prompt(spoken_text: str, visual_directive: str, model_hint: str) -> str:
    clean_spoken = _PAUSE_CLEAN_RE.sub("", spoken_text or "").strip()
    base = clean_spoken[:42] or (visual_directive or "").strip()[:42] or "commercial editorial scene"
    return f"[{model_hint}] {base}"


def _render_caption_clause_png(
    segments: Sequence[dict[str, Any]],
    out_png: Path,
    *,
    is_bright: bool = True,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Render a transparent 1080×1920 RGBA PNG overlay with a clean bottom caption card
    and ONLY 1–2 selectively highlighted focus keywords/numbers (Stage 4 R2.5 style)."""
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    font_size = 44
    font_reg = _load_cjk_font(font_size, bold=False)
    font_bold = _load_cjk_font(font_size, bold=True)

    # Expand segments into styled character tokens so wrapping keeps word pills clean
    tokens: list[tuple[str, bool, bool]] = []  # (text_chunk, is_em, is_hot)
    for seg in segments:
        txt = str(seg.get("text", ""))
        if not txt:
            continue
        is_em = bool(seg.get("em", False))
        is_hot = bool(seg.get("hot", False))
        if is_em:
            tokens.append((txt, True, is_hot))
        else:
            for ch in txt:
                tokens.append((ch, False, False))

    max_line_w = 830
    lines: list[list[tuple[str, bool, bool]]] = [[]]
    cur_w = 0.0

    def _measure_tok(t_txt: str, is_em: bool) -> float:
        fnt = font_bold if is_em else font_reg
        bbox = draw.textbbox((0, 0), t_txt, font=fnt)
        w = float(max(0, bbox[2] - bbox[0]))
        return w + (18.0 if is_em else 0.0)

    for tok in tokens:
        tw = _measure_tok(tok[0], tok[1])
        if lines[-1] and (cur_w + tw > max_line_w):
            lines.append([tok])
            cur_w = tw
        else:
            lines[-1].append(tok)
            cur_w += tw

    # Cap at 3 lines gracefully
    lines = lines[:3]
    line_h = 68
    pad_x = 42
    pad_y = 26

    line_widths = [sum(_measure_tok(t[0], t[1]) for t in ln) for ln in lines]
    card_w = int(min(960, max(360, max(line_widths, default=200) + pad_x * 2)))
    card_h = int(len(lines) * line_h + pad_y * 2)
    card_x0 = (width - card_w) // 2
    card_y0 = 1485 - (card_h // 2)  # Safe bottom zone above Douyin/Channels UI chrome
    card_x1 = card_x0 + card_w
    card_y1 = card_y0 + card_h

    if is_bright:
        shadow_fill = (20, 20, 19, 42)
        card_fill = (255, 255, 255, 240)
        border_col = (20, 20, 19, 215)
        plain_ink = (20, 20, 19, 255)
        border_w = 3
    else:
        shadow_fill = (0, 0, 0, 110)
        card_fill = (18, 18, 16, 232)
        border_col = (244, 241, 234, 108)
        plain_ink = (244, 241, 234, 255)
        border_w = 2

    # Subtle tactile drop shadow + rounded editorial card
    draw.rounded_rectangle(
        (card_x0 + 6, card_y0 + 7, card_x1 + 6, card_y1 + 7),
        radius=20,
        fill=shadow_fill,
    )
    draw.rounded_rectangle(
        (card_x0, card_y0, card_x1, card_y1),
        radius=20,
        fill=card_fill,
        outline=border_col,
        width=border_w,
    )

    # Render each line centered with crisp keyword pill highlights
    for l_idx, ln in enumerate(lines):
        lw = line_widths[l_idx]
        x_cursor = (width - lw) / 2.0
        y_top = card_y0 + pad_y + l_idx * line_h
        for t_txt, is_em, is_hot in ln:
            fnt = font_bold if is_em else font_reg
            bbox = draw.textbbox((0, 0), t_txt, font=fnt)
            glyph_w = float(max(0, bbox[2] - bbox[0]))
            glyph_h = float(max(0, bbox[3] - bbox[1]))
            y_draw = y_top + (line_h - glyph_h) / 2.0 - bbox[1] - 2
            if is_em:
                pill_fill = (229, 57, 36, 255) if is_hot else (255, 229, 72, 255)
                txt_fill = (255, 255, 255, 255) if is_hot else (20, 20, 19, 255)
                px0 = x_cursor + 2
                px1 = x_cursor + glyph_w + 16
                py0 = y_top + 6
                py1 = y_top + line_h - 6
                draw.rounded_rectangle((px0, py0, px1, py1), radius=10, fill=pill_fill)
                draw.text((x_cursor + 9, y_draw), t_txt, font=fnt, fill=txt_fill)
                x_cursor += glyph_w + 18.0
            else:
                draw.text((x_cursor, y_draw), t_txt, font=fnt, fill=plain_ink)
                x_cursor += glyph_w

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png, format="PNG")
    return out_png


def render_ken_burns_from_still(
    still_path: Path,
    out_mp4: Path,
    *,
    duration_sec: float = 4.2,
    zoom_direction: Literal["in", "out"] = "in",
    is_bright: bool = True,
    spoken_text: str = "",
    word_timestamps: Sequence[WordTimestamp] = (),
    ffmpeg_bin: str | None = None,
) -> None:
    """Render a smooth 1080x1920 @ 30fps H.264 (yuv420p) Ken Burns move from a still image,
    optionally compositing Stage 4 R2.5 selective keyword-highlight caption cards."""
    resolved_ffmpeg = ffmpeg_bin or shutil.which("ffmpeg")
    if not resolved_ffmpeg:
        raise RuntimeError("FFmpeg binary is required for Ken Burns 30fps H.264 rendering")

    dur = round(max(2.0, min(30.0, float(duration_sec))), 2)
    frames = max(60, int(round(dur * 30)))
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    if zoom_direction == "out":
        z_expr = "if(eq(on,1),1.14,max(1.01,zoom-0.0013))"
    else:
        z_expr = "min(zoom+0.0013,1.14)"

    grade_eq = (
        "curves=all='0/0.08 0.48/0.58 1/1',eq=contrast=1.03:brightness=0.02:saturation=1.06"
        if is_bright
        else "eq=contrast=1.03:brightness=-0.02:saturation=0.90"
    )
    base_vf = (
        f"scale=2160:3840:force_original_aspect_ratio=increase,"
        f"crop=2160:3840,"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)+on*0.30':y='ih/2-(ih/zoom/2)':"
        f"d={frames}:s=1080x1920:fps=30,"
        f"{grade_eq}"
    )

    clean_spoken = _PAUSE_CLEAN_RE.sub("", spoken_text or "").strip()
    overlay_files: list[tuple[Path, float, float]] = []
    tmp_dir: Path | None = None

    try:
        if clean_spoken:
            schedule = build_karaoke_caption_schedule(
                clean_spoken,
                duration_sec=dur,
                word_timestamps=word_timestamps,
            )
            tmp_dir = out_mp4.parent / f".cap_ov_{int(time.time() * 1000)}_{os.getpid()}"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            for idx, item in enumerate(schedule):
                png_p = tmp_dir / f"cap_{idx:02d}.png"
                _render_caption_clause_png(
                    item["segments"],
                    png_p,
                    is_bright=is_bright,
                )
                overlay_files.append((png_p, float(item["start"]), float(item["end"])))

        if not overlay_files:
            subprocess.run(
                [
                    resolved_ffmpeg,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(still_path),
                    "-vf",
                    f"{base_vf},format=yuv420p",
                    "-t",
                    f"{dur:.2f}",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(out_mp4),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
            return

        inputs = ["-i", str(still_path)]
        for png_p, _, _ in overlay_files:
            inputs.extend(["-i", str(png_p)])

        fc_parts = [f"[0:v]{base_vf}[v0]"]
        prev_label = "v0"
        for idx, (_png_p, st, ed) in enumerate(overlay_files, start=1):
            nxt_label = f"v{idx}"
            fc_parts.append(
                f"[{prev_label}][{idx}:v]overlay=0:0:enable='between(t,{st:.3f},{ed:.3f})'[{nxt_label}]"
            )
            prev_label = nxt_label
        fc_parts.append(f"[{prev_label}]format=yuv420p[vout]")

        subprocess.run(
            [
                resolved_ffmpeg,
                "-nostats",
                "-hide_banner",
                "-y",
                *inputs,
                "-filter_complex",
                ";".join(fc_parts),
                "-map",
                "[vout]",
                "-t",
                f"{dur:.2f}",
                "-r",
                "30",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_mp4),
            ],
            capture_output=True,
            check=True,
            timeout=90,
        )
    finally:
        if tmp_dir is not None and tmp_dir.is_dir():
            shutil.rmtree(tmp_dir, ignore_errors=True)


class GeminiImageStillEngine:
    """Semantic real-world image generation engine (`ai_image_still`).

    Priority:
      1. DashScope Wanx (`dashscope_wanx`, `wanx2.1-t2i-turbo`) when live + key configured
      2. Gemini active image models (`gemini_image`)
      3. High-key bright editorial plate fallback (zero outbound network in stub/offline CI)
    """

    def __init__(self, settings: Settings, *, scratch_dir: Path) -> None:
        self.settings = settings
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)
        self._discovered_models: list[str] | None = None
        self._scene_history: dict[str, list[str]] = {}

    def _resolve_dashscope_key(self) -> str:
        # Prefer explicit DASHSCOPE_API_KEY env var if set, else Settings.effective_bailian_api_key
        raw = os.environ.get("DASHSCOPE_API_KEY", "").strip()
        if raw and raw.lower() not in {"placeholder", "your_key_here", "dummy"}:
            return raw
        return self.settings.effective_bailian_api_key

    def _generate_still_via_dashscope_wanx(
        self,
        prompt: str,
        *,
        size: str = "720*1280",
        negative_prompt: str = "",
    ) -> tuple[bytes, str, str]:
        cred = self._resolve_dashscope_key()
        if not cred:
            raise RuntimeError("DASHSCOPE_API_KEY is not configured")

        base = self.settings.dashscope_http_base.rstrip("/")
        synth_url = f"{base}/services/aigc/text2image/image-synthesis"
        headers = {
            "Authorization": f"Bearer {cred}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        }
        last_err = "no dashscope wanx model succeeded"

        with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
            for model in _DASHSCOPE_T2I_MODELS:
                try:
                    resp = client.post(
                        synth_url,
                        headers=headers,
                        json=build_wanx_request_payload(
                            model, prompt, negative_prompt, size=size
                        ),
                    )
                except Exception as exc:
                    last_err = f"{model}:{type(exc).__name__}"
                    continue

                if resp.status_code != 200:
                    last_err = f"{model}:HTTP_{resp.status_code}"
                    continue

                body = resp.json()
                task_id = str((body.get("output") or {}).get("task_id") or "").strip()
                if not task_id:
                    last_err = f"{model}:missing_task_id"
                    continue

                poll_url = f"{base}/tasks/{task_id}"
                for _attempt in range(36):
                    time.sleep(1.8)
                    try:
                        pr = client.get(poll_url, headers={"Authorization": f"Bearer {cred}"})
                    except Exception:
                        continue
                    if pr.status_code != 200:
                        continue
                    pb = pr.json()
                    output = pb.get("output") or {}
                    status = str(output.get("task_status") or "").upper()
                    if status == "SUCCEEDED":
                        results = output.get("results") or []
                        img_url = str(results[0].get("url") or "").strip() if results else ""
                        if not img_url:
                            last_err = f"{model}:empty_result_url"
                            break
                        ir = client.get(img_url)
                        if ir.status_code == 200 and len(ir.content) > 2048:
                            ct = ir.headers.get("content-type", "image/png").lower()
                            ext = ".jpg" if ("jpeg" in ct or "jpg" in ct) else (".webp" if "webp" in ct else ".png")
                            return ir.content, ext, model
                        last_err = f"{model}:download_http_{ir.status_code}"
                        break
                    if status in {"FAILED", "CANCELED", "UNKNOWN"}:
                        last_err = f"{model}:{status}"
                        break
                else:
                    last_err = f"{model}:poll_timeout"

        raise RuntimeError(f"DashScope Wanx T2I failed ({last_err})")

    def discover_active_image_models(self) -> list[str]:
        """Query `/v1beta/models` once to rank live non-deprecated Gemini image models."""
        if self._discovered_models is not None:
            return list(self._discovered_models)

        creds = self.settings.candidate_gemini_keys
        if not creds:
            self._discovered_models = list(_PREFERRED_GEMINI_IMAGE_MODELS)
            return list(self._discovered_models)

        base = self.settings.gemini_api_base.rstrip("/")
        available: set[str] = set()
        try:
            with httpx.Client(timeout=12.0) as client:
                resp = client.get(
                    f"{base}/models?pageSize=200",
                    headers={"x-goog-api-key": creds[0]},
                )
                if resp.status_code == 200:
                    for item in resp.json().get("models", []):
                        name = str(item.get("name", "")).removeprefix("models/")
                        methods = item.get("supportedGenerationMethods") or []
                        if "generateContent" in methods and (
                            "image" in name.lower() or "banana" in name.lower()
                        ):
                            available.add(name)
        except Exception:
            pass

        if not available:
            self._discovered_models = list(_PREFERRED_GEMINI_IMAGE_MODELS)
            return list(self._discovered_models)

        ranked: list[str] = [m for m in _PREFERRED_GEMINI_IMAGE_MODELS if m in available]
        for extra in sorted(available):
            if extra == "gemini-2.5-flash-image" and ranked:
                continue
            if extra not in ranked:
                ranked.append(extra)
        self._discovered_models = ranked or list(_PREFERRED_GEMINI_IMAGE_MODELS)
        return list(self._discovered_models)

    def _generate_still_via_gemini(self, prompt: str) -> tuple[bytes, str, str]:
        creds = self.settings.candidate_gemini_keys
        if not creds:
            raise RuntimeError("GEMINI_DIRECTOR_API_KEY is not configured")

        base = self.settings.gemini_api_base.rstrip("/")
        models = self.discover_active_image_models()
        last_err = "no active gemini image model succeeded"

        with httpx.Client(timeout=httpx.Timeout(35.0, connect=8.0)) as client:
            for model in models[:3]:
                for cred in creds[:1]:
                    for modalities in (["TEXT", "IMAGE"], ["IMAGE"]):
                        payload: dict[str, Any] = {
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {"responseModalities": modalities},
                        }
                        try:
                            resp = client.post(
                                f"{base}/models/{model}:generateContent",
                                headers={
                                    "x-goog-api-key": cred,
                                    "Content-Type": "application/json",
                                },
                                json=payload,
                            )
                        except Exception as exc:
                            last_err = f"{model}:{type(exc).__name__}"
                            break

                        if resp.status_code == 400 and modalities == ["TEXT", "IMAGE"]:
                            continue
                        if resp.status_code != 200:
                            last_err = f"{model}:HTTP_{resp.status_code}"
                            break

                        cands = resp.json().get("candidates") or []
                        for cand in cands:
                            for part in cand.get("content", {}).get("parts") or []:
                                inline = part.get("inlineData") or part.get("inline_data")
                                if inline and inline.get("data"):
                                    img_bytes = base64.b64decode(inline["data"])
                                    mime = str(inline.get("mimeType") or inline.get("mime_type") or "image/png").lower()
                                    ext = (
                                        ".webp"
                                        if "webp" in mime
                                        else (".jpg" if "jpeg" in mime or "jpg" in mime else ".png")
                                    )
                                    if len(img_bytes) > 512:
                                        return img_bytes, ext, model
                        last_err = f"{model}:no_inline_image"
                        break

        raise RuntimeError(f"Gemini image generation failed ({last_err})")

    def render_still_clip_to_mp4(
        self,
        out_mp4: Path,
        *,
        visual_directive: str,
        framing_label: str = "",
        spoken_text: str = "",
        word_timestamps: Sequence[WordTimestamp] = (),
        duration_sec: float = 4.2,
        scene_index: int = 1,
        theme_id: VideoThemeId = "editorial_bright_magazine",
        mode: Literal["auto", "live", "stub"] = "auto",
        exclude_scene_keys: Sequence[str] = (),
        scene_scope_id: str = "",
        pack_manifest: Any | None = None,
    ) -> AIMediaOutcome:
        t0 = time.perf_counter()
        theme = resolve_video_theme(resolve_pack_theme_id(pack_manifest, theme_id))
        pack_scene_style = resolve_pack_real_scene_style(pack_manifest)
        preferred_plate_override = str(
            (pack_scene_style.get("backdrop_plate") or "")
            or (
                pack_manifest.preferred_plate_ids[0]
                if (pack_manifest is not None and getattr(pack_manifest, "preferred_plate_ids", None))
                else ""
            )
        )
        use_live = mode == "live" or (
            mode == "auto"
            and self.settings.allow_live_network_llm
            and not self.settings.offline_mode
        )

        zoom_dir: Literal["in", "out"] = "out" if (scene_index % 2 == 0) else "in"
        discovered: list[str] = []
        live_status = "offline_or_stub"
        scope_history = self._scene_history.get(scene_scope_id, []) if scene_scope_id else []
        effective_excludes = list(dict.fromkeys([*exclude_scene_keys, *scope_history]))
        scene_template_key, _scene_desc, _is_night = resolve_editorial_scene_template(
            visual_directive,
            framing_label,
            spoken_text=spoken_text,
            exclude_scene_keys=effective_excludes,
        )
        if scene_scope_id:
            self._scene_history.setdefault(scene_scope_id, []).append(scene_template_key)
        prompt = build_a24_editorial_still_prompt(
            visual_directive,
            framing_label,
            is_bright=theme.is_bright,
            spoken_text=spoken_text,
            exclude_scene_keys=effective_excludes,
        )
        if pack_manifest is not None:
            pack_prompt, pack_scene_key = build_pack_still_prompt(
                pack_manifest,
                visual_directive,
                framing_label,
                scene_index=scene_index,
                exclude_scene_keys=effective_excludes,
            )
            if pack_prompt:
                prompt = pack_prompt
                if pack_scene_key:
                    scene_template_key = pack_scene_key

        wanx_negative_prompt = compose_wanx_negative_prompt(pack_manifest)
        if use_live:
            # 1. Priority: Alibaba Cloud DashScope Wanx (Beijing endpoint)
            if self._resolve_dashscope_key():
                try:
                    img_bytes, ext, model_used = self._generate_still_via_dashscope_wanx(
                        prompt, negative_prompt=wanx_negative_prompt
                    )
                    tmp_img = self.scratch_dir / f"wanx-still-{int(time.time() * 1000)}{ext}"
                    try:
                        tmp_img.write_bytes(img_bytes)
                        render_ken_burns_from_still(
                            tmp_img,
                            out_mp4,
                            duration_sec=duration_sec,
                            zoom_direction=zoom_dir,
                            is_bright=theme.is_bright,
                            spoken_text=spoken_text,
                            word_timestamps=word_timestamps,
                        )
                    finally:
                        tmp_img.unlink(missing_ok=True)
                    ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    return AIMediaOutcome(
                        provider_used=f"dashscope_wanx:{model_used}+ffmpeg_ken_burns",
                        model_used=model_used,
                        used_live_genai=True,
                        budget_guarded=False,
                        elapsed_ms=ms,
                        raw_still_bytes=img_bytes,
                        raw_still_ext=ext,
                        live_attempt_status="succeeded_dashscope_wanx",
                        provider="dashscope_wanx",
                        model=model_used,
                        prompt_summary=_summarize_prompt(spoken_text, visual_directive, model_used),
                        negative_prompt_summary=wanx_negative_prompt,
                        fallback_used=False,
                        scene_template=scene_template_key,
                    )
                except Exception as exc:
                    live_status = f"wanx_err:{exc}"

            # 2. Secondary fallback: Gemini active image models
            if self.settings.candidate_gemini_keys:
                discovered = self.discover_active_image_models()
                try:
                    img_bytes, ext, model_used = self._generate_still_via_gemini(prompt)
                    tmp_img = self.scratch_dir / f"gemini-still-{int(time.time() * 1000)}{ext}"
                    try:
                        tmp_img.write_bytes(img_bytes)
                        render_ken_burns_from_still(
                            tmp_img,
                            out_mp4,
                            duration_sec=duration_sec,
                            zoom_direction=zoom_dir,
                            is_bright=theme.is_bright,
                            spoken_text=spoken_text,
                            word_timestamps=word_timestamps,
                        )
                    finally:
                        tmp_img.unlink(missing_ok=True)
                    ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    return AIMediaOutcome(
                        provider_used=f"gemini:{model_used}+ffmpeg_ken_burns",
                        model_used=model_used,
                        used_live_genai=True,
                        budget_guarded=False,
                        elapsed_ms=ms,
                        raw_still_bytes=img_bytes,
                        raw_still_ext=ext,
                        discovered_models=discovered,
                        live_attempt_status="succeeded_gemini_fallback",
                        provider="gemini_image",
                        model=model_used,
                        prompt_summary=_summarize_prompt(spoken_text, visual_directive, model_used),
                        fallback_used=True,
                        scene_template=scene_template_key,
                    )
                except Exception as exc:
                    live_status = f"{live_status}|gemini_err:{exc}"

        # 3. Offline / stub high-key bright editorial plate fallback (zero outbound network)
        if theme.is_bright:
            plate_id = (
                preferred_plate_override
                if preferred_plate_override
                else select_distinct_bright_plate_id(
                    scene_index=scene_index,
                    source_kind="ai_image_still",
                )
            )
            try:
                chosen_plate: Path | None = ensure_bright_backdrop_plate(self.scratch_dir, plate_id)
            except Exception:
                chosen_plate = ensure_bright_backdrop_plate(self.scratch_dir, "bright_daylight_ledger_desk")
            prov_name = "bright_editorial_plate+ffmpeg_ken_burns"
            provider_id = "offline_editorial_plate"
        else:
            chosen_plate = None
            editorial_dir = self.settings.project_root / "frontend" / "public" / "editorial"
            if preferred_plate_override:
                exact = editorial_dir / preferred_plate_override
                if exact.is_file():
                    chosen_plate = exact
            if chosen_plate is None:
                fallback_names = (
                    "slate-02-swatch.webp",
                    "slate-03-dispatch.webp",
                    "slate-01-warehouse.webp",
                )
                chosen_plate = resolve_editorial_backdrop_path(
                    fallback_names[(max(1, scene_index) - 1) % len(fallback_names)]
                )
            prov_name = "editorial_plate_fallback+ffmpeg_ken_burns"
            provider_id = "offline_editorial_plate"

        if chosen_plate is None or not chosen_plate.is_file():
            raise FileNotFoundError("Editorial backdrop plate missing for Ken Burns fallback")

        render_ken_burns_from_still(
            chosen_plate,
            out_mp4,
            duration_sec=duration_sec,
            zoom_direction=zoom_dir,
            is_bright=theme.is_bright,
            spoken_text=spoken_text,
            word_timestamps=word_timestamps,
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return AIMediaOutcome(
            provider_used=prov_name,
            model_used=chosen_plate.name,
            used_live_genai=False,
            budget_guarded=False,
            elapsed_ms=ms,
            discovered_models=discovered or None,
            live_attempt_status=live_status,
            provider=provider_id,
            model=chosen_plate.name,
            prompt_summary=_summarize_prompt(spoken_text, visual_directive, chosen_plate.name),
            fallback_used=True,
            scene_template=scene_template_key,
        )


SemanticImageStillEngine = GeminiImageStillEngine


class PluggableVideoClipAdapter(ABC):
    """Pluggable external AI B-roll video adapter contract (`Veo 3.1` / `Seedance 2.0`)."""

    adapter_id: str

    @abstractmethod
    def generate_clip(self, prompt: str, out_mp4: Path, *, duration_sec: float = 4.0) -> AIMediaOutcome:
        """Produce a raw video clip or raise if paid budget guard blocks execution."""


class BudgetGuardedAIVideoEngine:
    """`ai_video_clip` channel enforcing strict paid-quota budget guard + deterministic A24 B-roll fallback."""

    def __init__(self, settings: Settings, *, scratch_dir: Path) -> None:
        self.settings = settings
        self.scratch_dir = scratch_dir
        self.scratch_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_paid_video_quota_unlocked() -> bool:
        raw = os.environ.get("MEDIAPILOT_ALLOW_PAID_VIDEO_GEN", "0").strip().lower()
        return raw in {"1", "true", "yes", "on"}

    def render_video_clip_to_mp4(
        self,
        out_mp4: Path,
        *,
        visual_directive: str,
        duration_sec: float = 4.0,
        scene_index: int = 1,
        theme_id: VideoThemeId = "editorial_bright_magazine",
        preferred_adapter: Literal["veo_3_1", "seedance_2_0", "auto"] = "auto",
        pack_manifest: Any | None = None,
    ) -> AIMediaOutcome:
        """Enforce zero paid video quota spend during automated runs while producing valid 1080x1920@30fps H.264."""
        _ = visual_directive
        t0 = time.perf_counter()
        theme = resolve_video_theme(resolve_pack_theme_id(pack_manifest, theme_id))
        pack_scene_style = resolve_pack_real_scene_style(pack_manifest)
        preferred_plate_override = str(pack_scene_style.get("backdrop_plate") or "")
        if not preferred_plate_override and pack_manifest is not None and getattr(pack_manifest, "preferred_plate_ids", None):
            preferred_plate_override = pack_manifest.preferred_plate_ids[0]
        adapter_tag = "veo_3_1_lite" if preferred_adapter in {"auto", "veo_3_1"} else "seedance_2_0_mini"

        if theme.is_bright:
            try:
                plate: Path | None = ensure_bright_backdrop_plate(
                    self.scratch_dir,
                    preferred_plate_override or "bright_factory_packaging_daylight",
                )
            except Exception:
                plate = ensure_bright_backdrop_plate(
                    self.scratch_dir,
                    "bright_factory_packaging_daylight",
                )
            eq_str = "eq=contrast=1.04:brightness=0.01:saturation=1.05"
        else:
            fallback_names = (
                "slate-03-dispatch.webp",
                "slate-01-warehouse.webp",
                "slate-02-swatch.webp",
            )
            plate = resolve_editorial_backdrop_path(
                preferred_plate_override
                or fallback_names[(max(1, scene_index) - 1) % len(fallback_names)]
            )
            eq_str = "eq=contrast=1.05:brightness=-0.03:saturation=0.88"

        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("FFmpeg binary is required for ai_video_clip normalization")

        dur = round(max(2.0, min(25.0, float(duration_sec))), 2)
        frames = max(60, int(round(dur * 30)))
        out_mp4.parent.mkdir(parents=True, exist_ok=True)

        if plate and plate.is_file():
            vf = (
                f"scale=2400:3840:force_original_aspect_ratio=increase,"
                f"crop=2400:3840,"
                f"zoompan=z='1.10':x='min(iw-(iw/zoom)\\,on*2.8)':y='ih/2-(ih/zoom/2)':"
                f"d={frames}:s=1080x1920:fps=30,"
                f"{eq_str},"
                f"format=yuv420p"
            )
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-i",
                    str(plate),
                    "-vf",
                    vf,
                    "-t",
                    f"{dur:.2f}",
                    "-r",
                    "30",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(out_mp4),
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
        else:
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-nostats",
                    "-hide_banner",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=#0A0A09:s=1080x1920:r=30:d={dur:.2f}",
                    "-vf",
                    "drawbox=x='100+t*90':y=760:w=360:h=400:color=#181715@1.0:t=fill,format=yuv420p",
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
                    str(out_mp4),
                ],
                capture_output=True,
                check=True,
                timeout=45,
            )

        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return AIMediaOutcome(
            provider_used=f"{adapter_tag}_budget_guarded_broll",
            model_used=adapter_tag,
            used_live_genai=False,
            budget_guarded=not self.is_paid_video_quota_unlocked(),
            elapsed_ms=ms,
            provider=adapter_tag,
            model=adapter_tag,
            prompt_summary=f"[{adapter_tag}] budget-guarded b-roll",
            fallback_used=True,
        )

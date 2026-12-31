"""Video Visual Theme Registry & High-Key Bright Editorial Backdrop Generator (`backend/app/visual/themes.py`).

Decouples MediaPilot's own A24 darkroom studio workspace UI (`#0A0A09`) from the exported short-video
deliverable visual theme! Short-form business videos on Douyin / Channels default to
`editorial_bright_magazine` (`明亮杂志`: `#FAF6EE` / `#FFFFFF` bright paper, `#141413` bold ink,
`#FFE548` fluorescent yellow highlighter, `#E53924` vermilion stamp, `#1D4ED8` commercial indigo).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter

from app.schemas import VideoThemeId

BrightPlateId = Literal[
    "bright_sunny_container_dock",
    "bright_whiteboard_analytics_grid",
    "bright_daylight_ledger_desk",
    "bright_factory_packaging_daylight",
]


@dataclass(frozen=True)
class VideoVisualTheme:
    theme_id: VideoThemeId
    label_zh: str
    description: str
    is_bright: bool
    canvas_bg: str
    surface_bg: str
    surface_alt: str
    ink_primary: str
    ink_secondary: str
    marker_yellow: str
    alert_red: str
    commercial_indigo: str
    border_ink: str
    border_subtle: str
    card_shadow: str
    caption_bg: str
    caption_text: str
    caption_active_bg: str
    caption_active_text: str
    backdrop_css: str = ""


VIDEO_THEMES: dict[VideoThemeId, VideoVisualTheme] = {
    "editorial_bright_magazine": VideoVisualTheme(
        theme_id="editorial_bright_magazine",
        label_zh="明亮杂志",
        description="高明度奶油杂志纸柔光底、粗黑杂志排版、荧光黄重点词高亮与朱红印章撞色。",
        is_bright=True,
        canvas_bg="#FAF6EE",
        surface_bg="#FFFFFF",
        surface_alt="#F3EDE0",
        ink_primary="#141413",
        ink_secondary="#4A4843",
        marker_yellow="#FFE548",
        alert_red="#E53924",
        commercial_indigo="#1D4ED8",
        border_ink="#141413",
        border_subtle="rgba(20, 20, 19, 0.16)",
        card_shadow="8px 8px 0px rgba(20, 20, 19, 0.10)",
        caption_bg="rgba(255, 255, 255, 0.96)",
        caption_text="#141413",
        caption_active_bg="#FFE548",
        caption_active_text="#141413",
        backdrop_css=(
            "radial-gradient(circle at 18% 12%, rgba(255, 240, 202, 0.56) 0%, transparent 48%), "
            "radial-gradient(circle at 86% 80%, rgba(224, 236, 252, 0.38) 0%, transparent 52%), "
            "linear-gradient(162deg, #FDFBF7 0%, #FAF6EE 54%, #F4ECE0 100%)"
        ),
    ),
    "clean_white_infographic": VideoVisualTheme(
        theme_id="clean_white_infographic",
        label_zh="商业白板",
        description="极简冷白高对比柔光画布、亮蓝数据图表与荧光红圈批注。",
        is_bright=True,
        canvas_bg="#F4F7FB",
        surface_bg="#FFFFFF",
        surface_alt="#E9EFF8",
        ink_primary="#0F172A",
        ink_secondary="#475569",
        marker_yellow="#FFE548",
        alert_red="#E53924",
        commercial_indigo="#1D4ED8",
        border_ink="#0F172A",
        border_subtle="rgba(15, 23, 42, 0.14)",
        card_shadow="0px 14px 32px rgba(15, 23, 42, 0.10)",
        caption_bg="rgba(255, 255, 255, 0.96)",
        caption_text="#0F172A",
        caption_active_bg="#FFE548",
        caption_active_text="#0F172A",
        backdrop_css=(
            "radial-gradient(circle at 84% 12%, rgba(219, 234, 254, 0.60) 0%, transparent 46%), "
            "radial-gradient(circle at 14% 88%, rgba(226, 232, 240, 0.48) 0%, transparent 50%), "
            "linear-gradient(165deg, #FFFFFF 0%, #F4F7FB 56%, #EDF2F9 100%)"
        ),
    ),
    "dark_cinema": VideoVisualTheme(
        theme_id="dark_cinema",
        label_zh="暗房质感",
        description="可选深色纪实影调，适合夜间静谧独白题材。",
        is_bright=False,
        canvas_bg="#0A0A09",
        surface_bg="#151513",
        surface_alt="#1E1D1A",
        ink_primary="#F2EFE9",
        ink_secondary="#A8A39A",
        marker_yellow="#FACC15",
        alert_red="#D9381E",
        commercial_indigo="#3B82F6",
        border_ink="rgba(242, 239, 233, 0.36)",
        border_subtle="rgba(242, 239, 233, 0.16)",
        card_shadow="0px 16px 36px rgba(0, 0, 0, 0.55)",
        caption_bg="rgba(18, 18, 16, 0.95)",
        caption_text="#F2EFE9",
        caption_active_bg="#FFE548",
        caption_active_text="#141413",
        backdrop_css="linear-gradient(180deg, #11100E 0%, #0A0A09 100%)",
    ),
}


def resolve_video_theme(theme_id: str | None) -> VideoVisualTheme:
    cleaned = (theme_id or "editorial_bright_magazine").strip()
    if cleaned in VIDEO_THEMES:
        return VIDEO_THEMES[cleaned]  # type: ignore[index]
    return VIDEO_THEMES["editorial_bright_magazine"]


def list_video_themes() -> list[dict[str, object]]:
    return [
        {
            "theme_id": t.theme_id,
            "label_zh": t.label_zh,
            "description": t.description,
            "is_bright": t.is_bright,
            "canvas_bg": t.canvas_bg,
        }
        for t in VIDEO_THEMES.values()
    ]


def select_distinct_bright_plate_id(
    scene_index: int = 1,
    template_id: str | None = None,
    source_kind: str = "hyperframes_motion",
) -> BrightPlateId:
    """Ensure adjacent scenes NEVER collide on the same background visual asset."""
    if template_id in {"bright_paper_collage_slam", "ledger_comparison_split"}:
        return "bright_sunny_container_dock"
    if template_id in {"bright_bar_race_vs_split", "depth_parallax_receipt_reveal"}:
        return "bright_whiteboard_analytics_grid"
    if template_id in {"bright_roi_kinetic_punch", "kinetic_proof_verdict_slate"}:
        return "bright_daylight_ledger_desk"
    if source_kind in {"ai_video_clip", "user_footage"}:
        return "bright_factory_packaging_daylight"

    ordered: tuple[BrightPlateId, ...] = (
        "bright_sunny_container_dock",
        "bright_daylight_ledger_desk",
        "bright_whiteboard_analytics_grid",
        "bright_factory_packaging_daylight",
    )
    return ordered[(max(1, int(scene_index)) - 1) % len(ordered)]


def ensure_bright_backdrop_plate(
    scratch_dir: Path,
    plate_id: BrightPlateId,
    *,
    width: int = 1080,
    height: int = 1920,
) -> Path:
    """Render and cache a clean, grid-free, high-luminance (`mean_luma >= 210`) minimalist editorial plate."""
    plates_dir = scratch_dir / "bright_plates_v3"
    plates_dir.mkdir(parents=True, exist_ok=True)
    out_path = plates_dir / f"{plate_id}.webp"
    if out_path.is_file() and out_path.stat().st_size > 1024:
        return out_path

    if plate_id == "bright_sunny_container_dock":
        base_rgb = (250, 246, 238)  # #FAF6EE warm cream magazine paper
    elif plate_id == "bright_whiteboard_analytics_grid":
        base_rgb = (245, 248, 253)  # #F5F8FD minimalist cool white soft canvas
    elif plate_id == "bright_daylight_ledger_desk":
        base_rgb = (250, 245, 236)  # #FAF5EC sunlit ivory editorial paper
    else:
        base_rgb = (248, 243, 234)  # #F8F3EA warm sunlit warehouse bay

    img = Image.new("RGB", (width, height), base_rgb)
    # 1. Soft vertical paper gradient (zero grid lines, subtle premium tonal depth)
    top_tint = (254, 252, 248) if plate_id != "bright_whiteboard_analytics_grid" else (255, 255, 255)
    bot_tint = (242, 235, 222) if plate_id != "bright_whiteboard_analytics_grid" else (235, 241, 250)
    grad_draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / float(max(1, height - 1))
        r = int(round(top_tint[0] + (bot_tint[0] - top_tint[0]) * t))
        g = int(round(top_tint[1] + (bot_tint[1] - top_tint[1]) * t))
        b = int(round(top_tint[2] + (bot_tint[2] - top_tint[2]) * t))
        grad_draw.line([(0, y), (width, y)], fill=(r, g, b))

    # 2. Restrained ambient diffused light halos (clean business-magazine cover aesthetic)
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow)
    if plate_id == "bright_sunny_container_dock":
        g_draw.ellipse((-220, -160, 740, 760), fill=(255, 236, 189, 105))
        g_draw.ellipse((460, 960, 1340, 1980), fill=(219, 234, 254, 92))
        g_draw.ellipse((140, 560, 960, 1360), fill=(255, 250, 235, 80))
    elif plate_id == "bright_whiteboard_analytics_grid":
        g_draw.ellipse((320, -220, 1320, 760), fill=(219, 234, 254, 125))
        g_draw.ellipse((-260, 1040, 740, 2020), fill=(224, 231, 255, 88))
        g_draw.ellipse((200, 620, 1060, 1460), fill=(255, 255, 255, 115))
    elif plate_id == "bright_daylight_ledger_desk":
        g_draw.ellipse((-180, -80, 820, 900), fill=(254, 240, 199, 112))
        g_draw.ellipse((340, 960, 1320, 1960), fill=(253, 230, 206, 94))
        g_draw.ellipse((180, 520, 940, 1280), fill=(255, 253, 248, 120))
    else:
        # Sunlit modern fulfillment / packaging station (for Ken Burns B-roll & user footage)
        g_draw.polygon([(0, 0), (540, 0), (960, 1920), (180, 1920)], fill=(255, 252, 240, 115))
        boxes = [
            (110, 980, 460, 1290, (236, 216, 186, 225), (196, 168, 130, 235)),
            (475, 1040, 815, 1290, (241, 224, 197, 225), (198, 172, 136, 235)),
            (240, 710, 610, 980, (244, 229, 204, 225), (202, 175, 138, 235)),
            (630, 810, 950, 1290, (231, 210, 179, 225), (190, 162, 124, 235)),
        ]
        for x0, y0, x1, y1, fill_c, out_c in boxes:
            g_draw.rectangle((x0, y0, x1, y1), fill=fill_c, outline=out_c, width=4)
            mid_x = (x0 + x1) // 2
            g_draw.rectangle((mid_x - 28, y0, mid_x + 28, y0 + 58), fill=(252, 245, 230, 220))
        g_draw.rectangle((80, 1292, 980, 1346), fill=(214, 184, 142, 235), outline=(176, 146, 106, 240), width=4)
        for px in (130, 490, 850):
            g_draw.rectangle((px, 1346, px + 95, 1396), fill=(196, 164, 122, 235))

    soft_glow = glow.filter(ImageFilter.GaussianBlur(radius=64 if plate_id != "bright_factory_packaging_daylight" else 1.2))
    composed = Image.alpha_composite(img.convert("RGBA"), soft_glow)

    # 3. Ultra-subtle diagonal sunlight sheen (strictly ZERO full-screen grid lines)
    beam_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(beam_layer)
    bdraw.polygon(
        [(-180, 0), (140, 0), (760, height), (440, height)],
        fill=(255, 255, 255, 42),
    )
    bdraw.polygon(
        [(460, 0), (680, 0), (1260, height), (1040, height)],
        fill=(255, 255, 255, 26),
    )
    composed = Image.alpha_composite(composed, beam_layer.filter(ImageFilter.GaussianBlur(radius=38)))

    final_rgb = composed.convert("RGB")
    final_rgb.save(out_path, format="WEBP", quality=92)
    return out_path

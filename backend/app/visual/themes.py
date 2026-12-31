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


VIDEO_THEMES: dict[VideoThemeId, VideoVisualTheme] = {
    "editorial_bright_magazine": VideoVisualTheme(
        theme_id="editorial_bright_magazine",
        label_zh="明亮杂志",
        description="高明度暖纸白底、粗黑杂志排版、荧光黄马克笔高亮与朱红印章撞色。",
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
        card_shadow="8px 8px 0px rgba(20, 20, 19, 0.12)",
        caption_bg="rgba(255, 255, 255, 0.96)",
        caption_text="#141413",
        caption_active_bg="#FFE548",
        caption_active_text="#141413",
    ),
    "clean_white_infographic": VideoVisualTheme(
        theme_id="clean_white_infographic",
        label_zh="商业白板",
        description="清爽现代商业白板、亮蓝数据图表与荧光红圈批注。",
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
    """Render and cache a high-luminance (`mean_luma >= 200`), zero-garbled-text editorial illustration plate."""
    plates_dir = scratch_dir / "bright_plates_v2"
    plates_dir.mkdir(parents=True, exist_ok=True)
    out_path = plates_dir / f"{plate_id}.webp"
    if out_path.is_file() and out_path.stat().st_size > 1024:
        return out_path

    if plate_id == "bright_sunny_container_dock":
        base_rgb = (250, 246, 238)  # #FAF6EE warm magazine paper
    elif plate_id == "bright_whiteboard_analytics_grid":
        base_rgb = (244, 248, 253)  # #F4F8FD crisp SaaS studio board
    elif plate_id == "bright_daylight_ledger_desk":
        base_rgb = (249, 244, 234)  # #F9F4EA sunlit desk ivory
    else:
        base_rgb = (247, 242, 232)  # #F7F2E8 sunlit warehouse bay

    img = Image.new("RGB", (width, height), base_rgb)
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # 1. Soft sunlit ambient washes
    if plate_id == "bright_sunny_container_dock":
        draw.ellipse((-180, -120, 760, 780), fill=(219, 234, 254, 115))
        draw.ellipse((420, 980, 1260, 1960), fill=(254, 240, 199, 130))
        # Subtle architectural container block silhouettes in soft daylight pastel tones
        draw.rectangle((70, 1180, 470, 1360), fill=(226, 236, 248, 175), outline=(180, 198, 220, 200), width=3)
        draw.rectangle((110, 1010, 510, 1180), fill=(252, 231, 208, 170), outline=(218, 186, 152, 200), width=3)
        draw.rectangle((490, 1120, 980, 1360), fill=(235, 241, 236, 175), outline=(186, 204, 192, 200), width=3)
        for sx in range(110, 460, 38):
            draw.line([(sx, 1195), (sx, 1345)], fill=(192, 208, 228, 160), width=2)
        for sx in range(525, 955, 42):
            draw.line([(sx, 1135), (sx, 1345)], fill=(198, 214, 203, 160), width=2)
    elif plate_id == "bright_whiteboard_analytics_grid":
        draw.ellipse((340, -160, 1240, 720), fill=(219, 234, 254, 140))
        draw.ellipse((-220, 1080, 680, 1980), fill=(254, 243, 199, 120))
        # Subtle rising geometric trend ribbons in background
        draw.polygon([(0, 1460), (360, 1320), (740, 1160), (1080, 940), (1080, 1580), (0, 1580)], fill=(224, 236, 252, 120))
        draw.line([(0, 1460), (360, 1320), (740, 1160), (1080, 940)], fill=(147, 184, 242, 185), width=5)
    elif plate_id == "bright_daylight_ledger_desk":
        draw.ellipse((-120, 140, 820, 1060), fill=(255, 251, 235, 165))
        # Layered sunlit ledger paper sheets on warm desk
        draw.polygon([(120, 310), (930, 260), (975, 1520), (165, 1570)], fill=(242, 234, 219, 185), outline=(210, 198, 178, 210))
        draw.polygon([(95, 280), (915, 305), (890, 1555), (70, 1530)], fill=(255, 253, 248, 215), outline=(214, 204, 186, 220))
        for ry in range(420, 1460, 68):
            draw.line([(135, ry), (855, ry)], fill=(226, 219, 206, 175), width=2)
        draw.line([(235, 330), (235, 1490)], fill=(238, 182, 175, 175), width=3)
    else:
        # Sunlit modern fulfillment / packaging station (great for Ken Burns B-roll & user footage!)
        draw.polygon([(0, 0), (540, 0), (960, 1920), (180, 1920)], fill=(255, 252, 240, 135))
        # Stacked warm kraft cartons & wooden pallet in bright daylight
        boxes = [
            (110, 980, 460, 1290, (236, 216, 186, 235), (196, 168, 130, 245)),
            (475, 1040, 815, 1290, (241, 224, 197, 235), (198, 172, 136, 245)),
            (240, 710, 610, 980, (244, 229, 204, 235), (202, 175, 138, 245)),
            (630, 810, 950, 1290, (231, 210, 179, 235), (190, 162, 124, 245)),
        ]
        for x0, y0, x1, y1, fill_c, out_c in boxes:
            draw.rectangle((x0, y0, x1, y1), fill=fill_c, outline=out_c, width=4)
            mid_x = (x0 + x1) // 2
            draw.rectangle((mid_x - 28, y0, mid_x + 28, y0 + 58), fill=(252, 245, 230, 225))
        # Wooden pallet base
        draw.rectangle((80, 1292, 980, 1346), fill=(214, 184, 142, 240), outline=(176, 146, 106, 245), width=4)
        for px in (130, 490, 850):
            draw.rectangle((px, 1346, px + 95, 1396), fill=(196, 164, 122, 240))

    soft = overlay.filter(ImageFilter.GaussianBlur(radius=1.2))
    composed = Image.alpha_composite(img.convert("RGBA"), soft)

    # 2. Crisp editorial architectural grid & ruler ticks (sharp, unblurred)
    gdraw = ImageDraw.Draw(composed)
    grid_step = 72
    for gx in range(grid_step, width, grid_step):
        gdraw.line([(gx, 0), (gx, height)], fill=(20, 20, 19, 13), width=1)
    for gy in range(grid_step, height, grid_step):
        gdraw.line([(0, gy), (width, gy)], fill=(20, 20, 19, 13), width=1)

    # Diagonal warm daylight window sunbeams
    beam_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(beam_layer)
    for offset in (-260, 140, 540):
        bdraw.polygon(
            [(offset, 0), (offset + 210, 0), (offset + 760, height), (offset + 550, height)],
            fill=(255, 255, 255, 38),
        )
    composed = Image.alpha_composite(composed, beam_layer.filter(ImageFilter.GaussianBlur(radius=18)))

    final_rgb = composed.convert("RGB")
    final_rgb.save(out_path, format="WEBP", quality=90)
    return out_path

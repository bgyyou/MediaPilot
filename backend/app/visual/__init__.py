"""Stage 4 Unified 5-Channel Visual Asset Factory Package (`backend/app/visual/`)."""

from app.visual.factory import (
    VISUAL_CHANNEL_LABELS_ZH,
    BeatVisualRenderRequest,
    BeatVisualRenderResponse,
    UserFootageUploadRequest,
    VideoProbeMetrics,
    VisualAssetFactory,
    VisualAssetOutcome,
    VisualChannelInfo,
    VisualChannelKind,
    VisualForkProposeRequest,
    VisualForkProposeResponse,
    VisualSourceSpec,
    build_video_contact_sheet_png,
    list_visual_channels,
    probe_mp4_stream_metrics,
)

__all__ = [
    "VISUAL_CHANNEL_LABELS_ZH",
    "BeatVisualRenderRequest",
    "BeatVisualRenderResponse",
    "UserFootageUploadRequest",
    "VideoProbeMetrics",
    "VisualAssetFactory",
    "VisualAssetOutcome",
    "VisualChannelInfo",
    "VisualChannelKind",
    "VisualForkProposeRequest",
    "VisualForkProposeResponse",
    "VisualSourceSpec",
    "build_video_contact_sheet_png",
    "list_visual_channels",
    "probe_mp4_stream_metrics",
]

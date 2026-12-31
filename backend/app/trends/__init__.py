"""MediaPilot 5-Platform Dual-Channel Trend Discovery Adapters."""

from app.trends.adapters import (
    PLATFORM_HUMAN_NAMES,
    TARGET_PLATFORMS,
    DouyinDualChannelAdapter,
    PlatformChannelStatus,
    PlatformTrendAdapter,
    RedditOAuthAdapter,
    TargetPlatform,
    TrendAdapterRegistry,
    TrendFetchRequest,
    TrendItem,
    TrendTranscriptSegment,
    WeixinChannelsDualChannelAdapter,
    XDualChannelAdapter,
    XiaohongshuDualChannelAdapter,
)

__all__ = [
    "DouyinDualChannelAdapter",
    "PLATFORM_HUMAN_NAMES",
    "PlatformChannelStatus",
    "PlatformTrendAdapter",
    "RedditOAuthAdapter",
    "TARGET_PLATFORMS",
    "TargetPlatform",
    "TrendAdapterRegistry",
    "TrendFetchRequest",
    "TrendItem",
    "TrendTranscriptSegment",
    "WeixinChannelsDualChannelAdapter",
    "XDualChannelAdapter",
    "XiaohongshuDualChannelAdapter",
]

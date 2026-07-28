"""兼容 facade：视频剪辑实现已按职责迁移到 backend.services.video_edit。"""
from backend.services.video_edit import (
    VideoEditConfig,
    VideoEditService,
    cleanup_old_video_edit_files,
)

__all__ = ["VideoEditConfig", "VideoEditService", "cleanup_old_video_edit_files"]

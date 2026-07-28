"""兼容 facade：视频剪辑实现已按职责迁移到 backend.services.video_edit。"""
from backend.config.database import SessionLocal
from backend.repository.video_edit_repo import VideoEditRepository
from backend.services.video_edit import (
    VideoEditConfig,
    VideoEditService,
    cleanup_old_video_edit_files,
)

__all__ = [
    "SessionLocal",
    "VideoEditConfig",
    "VideoEditRepository",
    "VideoEditService",
    "cleanup_old_video_edit_files",
]

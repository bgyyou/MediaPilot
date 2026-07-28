import logging
import os
from sqlalchemy.orm import Session
from backend.models.database.tables import VideoEditTaskTable

logger = logging.getLogger(__name__)

def cleanup_old_video_edit_files(db: Session, days: int = 7) -> int:
    """清理过期剪辑任务的磁盘文件（源视频/成片/预览/字幕/分段音频）。

    任务记录保留（历史可查），文件删除后下载/预览端点如实 404。
    返回删除的文件数。
    """
    from datetime import datetime, timedelta
    cutoff = datetime.utcnow() - timedelta(days=days)
    old_tasks = db.query(VideoEditTaskTable).filter(
        VideoEditTaskTable.created_at < cutoff
    ).all()
    removed = 0
    for t in old_tasks:
        for attr in ("source_video_path", "output_video_path", "preview_video_path", "subtitle_path"):
            path = getattr(t, attr, None)
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                    removed += 1
                except OSError as e:
                    logger.warning(f"清理文件失败 {path}: {e}")
            # 源文件保留路径（可能与其它任务共享），产物路径清空
            if attr != "source_video_path":
                setattr(t, attr, None)
    db.commit()
    if removed:
        logger.info(f"剪辑任务磁盘清理：删除 {removed} 个过期文件（{len(old_tasks)} 个任务）")
    return removed

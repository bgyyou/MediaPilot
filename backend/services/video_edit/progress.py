from typing import Any, Dict, List, Optional, Tuple

from backend.models.schemas.response import VideoEditResponse, VideoEditSegment

class ProgressMixin:
    def _build_response(self, task: Any) -> VideoEditResponse:
        kept = None
        if task.kept_segments:
            # v5：保留段带上文字（从词时间戳聚合），前端不再显示「（无文字）」
            kept = []
            for s, e in task.kept_segments:
                text = self._words_text_in_range(task.word_timestamps, s, e) if task.word_timestamps else ""
                kept.append(VideoEditSegment(start=s, end=e, text=text or None))
        removed = None
        if task.removed_segments:
            removed = [
                VideoEditSegment(
                    start=seg.get("start", 0),
                    end=seg.get("end", 0),
                    text=seg.get("text"),
                    reason=seg.get("reason"),
                )
                for seg in task.removed_segments
            ]
        # llm_reasoning 里附带的降质告警透出
        warnings = None
        if isinstance(task.llm_reasoning, dict):
            warnings = task.llm_reasoning.get("warnings")
        elif isinstance(task.llm_reasoning, list):
            for item in task.llm_reasoning:
                if isinstance(item, dict) and item.get("warnings"):
                    warnings = item["warnings"]
                    break
        return VideoEditResponse(
            task_id=task.task_id,
            status=task.status,
            source_video_name=task.source_video_name,
            transcript=task.transcript if task.status == "completed" else None,
            kept_segments=kept,
            removed_segments=removed,
            output_video_path=task.output_video_path if task.status == "completed" else None,
            preview_video_path=task.preview_video_path if task.status == "completed" else None,
            preview_size_bytes=task.preview_size_bytes if task.status == "completed" else None,
            subtitle_path=task.subtitle_path,
            subtitle_format=task.subtitle_format,
            original_duration=task.original_duration,
            final_duration=task.final_duration,
            error=task.error,
            progress=task.progress,
            stage=task.stage,
            warnings=warnings,
        )

    @staticmethod
    def _words_text_in_range(word_timestamps: List[List[Any]], start: float, end: float) -> str:
        """聚合时间范围内所有词的文本（保留段补文字用）"""
        words = [
            w[0] for w in (word_timestamps or [])
            if float(w[1]) >= start - 0.05 and float(w[2]) <= end + 0.05
        ]
        return "".join(words).strip()

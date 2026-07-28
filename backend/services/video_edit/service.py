"""AI 视频剪辑服务编排层。"""
import asyncio
import logging
import os
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.config.database import SessionLocal
from backend.core.media_processor import MediaProcessor
from backend.core.transcribe_engine import TranscribeEngineManager
from backend.models.database.tables import VideoEditTaskTable
from backend.models.domain.content import ContentType
from backend.models.domain.content_library import ContentCreate
from backend.models.schemas.response import VideoEditReapplyRequest, VideoEditResponse
from backend.repository.video_edit_repo import VideoEditRepository

from .config import VideoEditConfig
from .ffmpeg import FfmpegMixin
from .llmjudge import LlmJudgeMixin
from .progress import ProgressMixin
from .segmentdetect import SegmentDetectMixin
from .subtitle import SubtitleMixin
from .transcribe import TranscribeMixin

logger = logging.getLogger(__name__)
_EDIT_MAX_CONCURRENT = int(os.getenv("VIDEO_EDIT_MAX_CONCURRENT", "1"))
_EDIT_SEMAPHORE = asyncio.Semaphore(_EDIT_MAX_CONCURRENT)

class VideoEditService(TranscribeMixin, SegmentDetectMixin, LlmJudgeMixin, FfmpegMixin, SubtitleMixin, ProgressMixin):
    """视频剪辑服务。"""
    def __init__(
        self,
        upload_dir: str,
        db_session: Session,
        transcribe_engine: Optional[TranscribeEngineManager] = None,
        subtitle_format: str = "srt",
        config: Optional[VideoEditConfig] = None,
    ):
        self.upload_dir = upload_dir
        self.db = db_session
        self.subtitle_format = subtitle_format
        self.transcribe_engine = transcribe_engine
        self.media_processor = MediaProcessor(upload_dir, transcribe_engine)
        self.repo = VideoEditRepository(db_session)
        self.config = config or VideoEditConfig()

    # ==================== 入口 ====================

    async def upload_and_process(
        self,
        file_content: bytes,
        filename: str,
        user_id: int,
        edit_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, str]:
        """上传视频，异步处理。edit_config 可选 strength 或完整 config dict。"""
        task_id = str(uuid.uuid4())

        # 解析配置
        cfg = VideoEditConfig.from_params(
            strength=edit_config.get("strength") if isinstance(edit_config, dict) else "medium",
            config_override=edit_config if isinstance(edit_config, dict) else None,
        )

        self.repo.create_task(
            task_id=task_id,
            source_video_path="",
            user_id=user_id,
            source_video_name=filename,
            edit_config=edit_config,
        )

        file_path = self.media_processor.save_uploaded_file(file_content, filename)
        from backend.models.database.tables import VideoEditTaskTable
        task = self.db.query(VideoEditTaskTable).filter(
            VideoEditTaskTable.task_id == task_id
        ).first()
        if task:
            task.source_video_path = file_path
            self.db.commit()

        asyncio.create_task(
            self._process_video_edit_bg(task_id, file_path, user_id, cfg)
        )
        return {"task_id": task_id, "status": "processing"}

    async def _process_video_edit_bg(
        self, task_id: str, video_path: str, user_id: int, cfg: VideoEditConfig
    ):
        db = SessionLocal()
        try:
            repo = VideoEditRepository(db)
            # 并发上限：Whisper/FFmpeg 重资源，超限任务如实排队
            repo.update_status(task_id, "pending", stage="queued", progress=0)
            async with _EDIT_SEMAPHORE:
                repo.update_status(task_id, "processing", stage="transcribing", progress=5)
                try:
                    await self._do_edit_pipeline(task_id, video_path, repo, user_id, cfg)
                    logger.info(f"视频剪辑任务完成: {task_id}")

                    # B2: 成功完成后自动入库到 content_library
                    # 从 edit_config 提取 hot_topic 元数据（如果有）
                    try:
                        task_row = db.query(VideoEditTaskTable).filter(
                            VideoEditTaskTable.task_id == task_id
                        ).first()
                        if task_row:
                            edit_cfg = task_row.edit_config or {}
                            from backend.services.content_library_service import content_library_service
                            content_library_service.create_content(
                                db,
                                user_id=user_id,
                                content_in=ContentCreate(
                                    content_type=ContentType.VIDEO_EDIT,
                                    content_id=task_id,
                                    title=task_row.source_video_name or task_id,
                                    summary=(
                                        f"原始 {task_row.original_duration:.0f}s → 剪辑后 {task_row.final_duration:.0f}s"
                                        if task_row.original_duration and task_row.final_duration
                                        else f"视频剪辑 {task_id}"
                                    ),
                                    hot_topic_id=edit_cfg.get("hot_topic_id"),
                                    hot_topic_title=edit_cfg.get("hot_topic_title"),
                                    hot_topic_source=edit_cfg.get("hot_topic_source"),
                                    mode=None,
                                    persona=None,
                                    platform=None,
                                    style=(edit_cfg.get("strength") or "").lower() or None,
                                )
                            )
                            logger.info(f"视频剪辑入库 content_library 成功: {task_id}")
                    except Exception as e:
                        # 入库失败不影响主流程（与 copywriting / shoot_script 一致）
                        logger.warning(f"视频剪辑入库 content_library 失败: {e}")
                except Exception as e:
                    logger.error(f"视频剪辑任务失败 {task_id}: {e}", exc_info=True)
                    repo.update_status(task_id, "failed", error=str(e)[:1000])
                    # 失败退费：上传时预扣的 video_edit 配额原路退回
                    try:
                        from backend.services.auth_service_typed import auth_service
                        auth_service.refund_quota(db, user_id, "video_edit")
                        logger.info(f"任务失败已退费: {task_id} user={user_id}")
                    except Exception as refund_err:
                        logger.error(f"失败退费异常: {refund_err}")
        finally:
            db.close()

    async def _do_edit_pipeline(
        self,
        task_id: str,
        video_path: str,
        repo: VideoEditRepository,
        user_id: int,
        cfg: VideoEditConfig,
    ) -> Dict[str, Any]:
        """剪辑主流程（三层删减）"""
        self.config = cfg  # 运行时使用配置
        warnings: List[str] = []  # 降质告警（LLM 批次失败等），随结果透出

        # 1. 提取音频
        audio_path = self.media_processor.extract_audio_from_video(video_path)
        if not audio_path:
            raise RuntimeError("无法从视频中提取音频，文件可能损坏或音轨缺失")

        # 2. Whisper 转写
        transcribe_result = self._transcribe_with_words(audio_path)
        transcript = transcribe_result.get("transcript", "")
        word_timestamps = transcribe_result.get("word_timestamps") or []

        if not word_timestamps:
            raise RuntimeError("转写未返回逐字时间戳，无法继续剪辑")

        # 容器真实时长（ffprobe），而不是最后一个词的结束时间
        original_duration = await asyncio.to_thread(self._probe_duration, video_path)
        if not original_duration:
            original_duration = float(word_timestamps[-1][2])
            warnings.append("无法读取容器时长，原始时长按转写末尾估算")

        repo.update_status(
            task_id,
            "processing",
            transcript=transcript,
            word_timestamps=word_timestamps,
            original_duration=original_duration,
            stage="analyzing",
            progress=40,
        )

        # =================================================================
        # 第0层：音频级死沉默检测（Whisper 未转写的空白区域）
        # =================================================================
        dead_silence_removed: List[Dict[str, Any]] = []
        if cfg.pause_threshold > 0:
            # ffmpeg silencedetect（真实音频能量）+ 转写覆盖推断，取并集
            audio_silences = await asyncio.to_thread(
                self._detect_silence_ffmpeg, audio_path, cfg
            )
            dead_silence_removed = self._detect_dead_silence(
                word_timestamps, original_duration, cfg, audio_silences
            )
            logger.info(f"检测到 {len(dead_silence_removed)} 段死沉默: {[(r['start'], r['end']) for r in dead_silence_removed]}")

        # =================================================================
        # 第1层：句子级删除
        # =================================================================
        sentences = self._split_sentences(word_timestamps)
        if not sentences:
            raise RuntimeError("未能从转写结果中切出任何句子")

        delete_ids, llm_reasoning = await self._sentence_level_detection(sentences, cfg)

        kept_segments, removed_segments = self._convert_to_segments(sentences, delete_ids)

        if not kept_segments:
            raise RuntimeError("所有内容都被删除，没有可保留的片段")

        # =================================================================
        # 第2层：停顿修剪
        # =================================================================
        if cfg.pause_threshold > 0:
            kept_segments, pause_removed = self._trim_silences(kept_segments)
            removed_segments.extend(pause_removed)
            removed_segments.extend(dead_silence_removed)
            # 从 kept_segments 中精确剔除死沉默时间区域
            kept_segments = self._subtract_removed_from_kept(kept_segments, dead_silence_removed)

        # =================================================================
        # 第3层：词级精细删除
        # =================================================================
        if cfg.filler_level != "off" or cfg.stutter_level > 0 or cfg.llm_mode != "off":
            kept_segments, word_removed = await self._word_level_detection(
                kept_segments, word_timestamps, cfg
            )
            removed_segments.extend(word_removed)

        if not kept_segments:
            raise RuntimeError("词级别精细删减后没有可保留片段")

        # =================================================================
        # 段间留间隙（可选）
        # =================================================================
        if cfg.segment_gap > 0:
            kept_segments = self._apply_segment_gap(kept_segments)

        # =================================================================
        # 切点保护：首尾外扩 cut_padding 防"吃字"，相邻 < merge_gap 合并防碎切
        # =================================================================
        kept_segments = self._pad_and_merge_segments(kept_segments, original_duration, cfg)

        # =================================================================
        # FFmpeg 单次转码剪切拼接（含 20ms 边缘淡入淡出防爆音）
        # =================================================================
        repo.update_status(task_id, "processing", stage="cutting", progress=70)
        output_filename = f"edited_{task_id}.mp4"
        output_video_path = os.path.join(self.upload_dir, output_filename)
        cut_ok = await asyncio.to_thread(
            self._ffmpeg_cut_single_pass, video_path, kept_segments, output_video_path
        )
        if not cut_ok:
            raise RuntimeError("FFmpeg 剪切拼接失败")

        # =================================================================
        # 360p 预览生成（v3 改造：避免用户白下载不满意的视频）
        # =================================================================
        preview_dir = os.path.join(self.upload_dir, "preview")
        os.makedirs(preview_dir, exist_ok=True)
        preview_filename = f"preview_{task_id}.mp4"
        preview_video_path = os.path.join(preview_dir, preview_filename)
        preview_ok = await asyncio.to_thread(
            self._ffmpeg_make_preview, output_video_path, preview_video_path
        )
        preview_size = None
        if preview_ok:
            try:
                preview_size = os.path.getsize(preview_video_path)
            except OSError:
                pass
        else:
            logger.warning(f"Preview 生成失败: {task_id}，主任务仍 completed")
            preview_video_path = None

        # =================================================================
        # 字幕生成
        # =================================================================
        subtitle_filename = f"subtitle_{task_id}.{self.subtitle_format}"
        subtitle_path = os.path.join(self.upload_dir, subtitle_filename)
        srt_ok = await asyncio.to_thread(
            self._generate_subtitle,
            word_timestamps, kept_segments, subtitle_path, self.subtitle_format
        )
        if not srt_ok:
            logger.warning(f"字幕生成失败: {task_id}")

        final_duration = sum(end - start for start, end in kept_segments)

        # 降质告警随结果透出（前端展示"N 段分析失败，已保守保留"）
        if warnings:
            llm_reasoning = dict(llm_reasoning or {})
            llm_reasoning["warnings"] = warnings

        repo.update_status(
            task_id,
            "completed",
            kept_segments=[[s, e] for s, e in kept_segments],
            removed_segments=removed_segments,
            llm_reasoning=llm_reasoning,
            output_video_path=output_video_path,
            preview_video_path=preview_video_path,
            preview_size_bytes=preview_size,
            subtitle_path=subtitle_path if srt_ok else None,
            subtitle_format=self.subtitle_format if srt_ok else None,
            final_duration=final_duration,
            progress=100,
            stage="done",
        )
        return {"status": "completed"}
    async def get_result(self, task_id: str, user_id: int) -> VideoEditResponse:
        task = self.repo.get_by_task_id(task_id)
        if not task:
            raise ValueError(f"任务 {task_id} 不存在")
        if task.user_id != user_id:
            raise ValueError("无权访问该任务")
        return self._build_response(task)
    def task_exists(self, task_id: str) -> bool:
        return self.repo.task_exists(task_id)

    def get_task_owned_by(self, task_id: str, user_id: int) -> Optional[Any]:
        task = self.repo.get_by_task_id(task_id)
        if task and task.user_id == user_id:
            return task
        return None

    # ==================== B3: 用户微调 segments 重新生成 ====================

    async def reapply_segments(
        self,
        task_id: str,
        user_id: int,
        request: VideoEditReapplyRequest,
    ) -> Dict[str, Any]:
        """
        B3: 用户微调 kept_segments 后重新生成视频/字幕/预览。

        流程：
        1. 校验 task 所有权 + status == completed + kept_segments 合法性
        2. 取 task.word_timestamps + task.source_video_path
        3. 重新跑 ffmpeg cut + subtitle + preview
        4. 推断新的 removed_segments（基于 kept_segments 反推）
        5. update_status 更新 DB

        不重新跑转写 + LLM（用户已经看过 AI 决策，现在是自己微调）。
        不再扣配额（属于同一任务的微调，不是新任务）。
        """
        task = self.repo.get_by_task_id(task_id)
        if not task:
            raise ValueError(f"任务 {task_id} 不存在")
        if task.user_id != user_id:
            raise ValueError("无权访问该任务")
        if task.status != "completed":
            raise ValueError(f"任务未完成，当前状态: {task.status}，无法微调")

        new_kept = self._validate_and_normalize_kept(
            request.kept_segments,
            original_duration=task.original_duration or 0.0,
        )

        source_video_path = task.source_video_path
        if not source_video_path or not os.path.isfile(source_video_path):
            raise ValueError("源视频文件已丢失，无法重新生成")

        word_timestamps = task.word_timestamps or []
        if not word_timestamps:
            raise ValueError("任务缺少转写结果，无法重新生成字幕")

        # ===== 重新生成视频 =====
        output_filename = f"edited_{task_id}.mp4"
        output_video_path = os.path.join(self.upload_dir, output_filename)
        cut_ok = await asyncio.to_thread(
            self._ffmpeg_cut_concat, source_video_path, new_kept, output_video_path
        )
        if not cut_ok:
            raise RuntimeError("FFmpeg 剪切拼接失败")

        # ===== 重新生成预览 =====
        preview_dir = os.path.join(self.upload_dir, "preview")
        os.makedirs(preview_dir, exist_ok=True)
        preview_filename = f"preview_{task_id}.mp4"
        preview_video_path = os.path.join(preview_dir, preview_filename)
        preview_ok = await asyncio.to_thread(
            self._ffmpeg_make_preview, output_video_path, preview_video_path
        )
        preview_size = None
        if preview_ok:
            try:
                preview_size = os.path.getsize(preview_video_path)
            except OSError:
                pass
        else:
            logger.warning(f"Preview 生成失败: {task_id}，主任务仍 completed")
            preview_video_path = task.preview_video_path  # 兜底：保留旧的 preview

        # ===== 重新生成字幕 =====
        subtitle_filename = f"subtitle_{task_id}.{self.subtitle_format}"
        subtitle_path = os.path.join(self.upload_dir, subtitle_filename)
        srt_ok = await asyncio.to_thread(
            self._generate_subtitle,
            word_timestamps, new_kept, subtitle_path, self.subtitle_format
        )
        if not srt_ok:
            logger.warning(f"字幕生成失败: {task_id}")
            subtitle_path = task.subtitle_path  # 兜底

        # ===== 推断 removed_segments =====
        removed_segments = self._infer_removed_segments(
            new_kept,
            original_duration=task.original_duration or 0.0,
            original_removed=task.removed_segments or [],
        )

        final_duration = sum(end - start for start, end in new_kept)

        # ===== 更新 DB =====
        self.repo.update_status(
            task_id,
            "completed",
            kept_segments=[[s, e] for s, e in new_kept],
            removed_segments=removed_segments,
            output_video_path=output_video_path,
            preview_video_path=preview_video_path,
            preview_size_bytes=preview_size,
            subtitle_path=subtitle_path if srt_ok else task.subtitle_path,
            subtitle_format=self.subtitle_format if srt_ok else task.subtitle_format,
            final_duration=final_duration,
        )

        logger.info(
            f"B3 reapply 完成: {task_id}, kept={len(new_kept)}, "
            f"removed={len(removed_segments)}, final={final_duration:.1f}s"
        )

        return {
            "task_id": task_id,
            "kept_segments": [[s, e] for s, e in new_kept],
            "removed_segments": removed_segments,
            "final_duration": final_duration,
            "status": "completed",
        }

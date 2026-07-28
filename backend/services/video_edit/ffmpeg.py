from typing import Any, Dict, List, Optional, Tuple
import asyncio
import logging
import os
import subprocess

from .config import VideoEditConfig

logger = logging.getLogger(__name__)

class FfmpegMixin:
    def _ffmpeg_make_preview(
        self,
        input_video: str,
        output_video: str,
        timeout: int = 180,
    ) -> bool:
        """生成 360p 低码率预览视频（v3 改造）

        规格：min(640, iw) 等比缩放（横屏 640x360 / 竖屏 360x640）
        CRF 28 + b:v 600kbps + aac 64k + faststart（边下边播关键）
        10min 视频 ≈ 50MB，可在浏览器秒开 + seek
        """
        cmd = [
            "ffmpeg", "-y",
            "-i", input_video,
            "-vf", "scale='min(640,iw)':'-2',scale='trunc(iw/2)*2':'trunc(ih/2)*2'",
            "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "28",
            "-b:v", "600k",
            "-maxrate", "800k",
            "-bufsize", "1200k",
            "-c:a", "aac", "-b:a", "64k",
            "-movflags", "+faststart",
            output_video,
        ]
        try:
            result = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout
            )
            if result.returncode != 0:
                err = result.stderr.decode(errors='ignore')[:500]
                logger.error(f"Preview FFmpeg 失败: {err}")
                return False
            return True
        except subprocess.TimeoutExpired:
            logger.error(f"Preview FFmpeg 超时: {input_video}")
            return False
        except Exception as e:
            logger.error(f"Preview FFmpeg 异常: {e}", exc_info=True)
            return False

    def _ffmpeg_cut_concat(
        self,
        input_video: str,
        kept_segments: List[Tuple[float, float]],
        output_video: str,
    ) -> bool:
        """兼容包装：旧名保留（reapply 路径在用），实际走单次转码"""
        return self._ffmpeg_cut_single_pass(input_video, kept_segments, output_video)

    def _ffmpeg_cut_single_pass(
        self,
        input_video: str,
        kept_segments: List[Tuple[float, float]],
        output_video: str,
    ) -> bool:
        """FFmpeg 单次转码剪切拼接（filter_complex trim + concat）。

        相比旧的"逐段转码 + concat 再转码"：
        - 只转码一次，消除两代画质损失（CRF 20 保质量）
        - 每段首尾 20ms 音频淡入淡出，拼接处防爆音
        - 无临时分段文件，速度更快
        """
        if not kept_segments:
            return False

        filter_parts = []
        concat_inputs = []
        for idx, (start, end) in enumerate(kept_segments):
            dur = max(end - start, 0.02)
            fade_out_st = max(dur - 0.02, 0)
            filter_parts.append(
                f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{idx}]"
            )
            filter_parts.append(
                f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d=0.02,afade=t=out:st={fade_out_st:.3f}:d=0.02[a{idx}]"
            )
            concat_inputs.append(f"[v{idx}][a{idx}]")

        n = len(kept_segments)
        if n == 1:
            map_args = ["-map", "[v0]", "-map", "[a0]"]
            filter_graph = ";".join(filter_parts)
        else:
            filter_graph = ";".join(filter_parts) + (
                ";" + "".join(concat_inputs) + f"concat=n={n}:v=1:a=1[outv][outa]"
            )
            map_args = ["-map", "[outv]", "-map", "[outa]"]

        cmd = [
            "ffmpeg", "-y",
            "-i", input_video,
            "-filter_complex", filter_graph,
            *map_args,
            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac",
            "-movflags", "+faststart",
            output_video,
        ]
        try:
            result = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=900
            )
            if result.returncode != 0:
                err = result.stderr.decode(errors='ignore')[:500]
                logger.error(f"FFmpeg 单次转码剪切失败: {err}")
                return False
            return True
        except subprocess.TimeoutExpired:
            logger.error(f"FFmpeg 剪切超时: {input_video}")
            return False
        except Exception as e:
            logger.error(f"FFmpeg 处理异常: {e}", exc_info=True)
            return False

    # ==================== 容器探测 & 切点保护 ====================

    def _probe_duration(self, video_path: str) -> Optional[float]:
        """ffprobe 读容器真实时长（秒），失败返回 None"""
        try:
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", video_path],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30,
            )
            return float(result.stdout.decode().strip())
        except Exception as e:
            logger.warning(f"ffprobe 读时长失败 {video_path}: {e}")
            return None

    def _pad_and_merge_segments(
        self,
        segments: List[Tuple[float, float]],
        duration: float,
        cfg: VideoEditConfig,
    ) -> List[Tuple[float, float]]:
        """切点保护：首尾外扩 cfg.cut_padding（防吃字）+ 相邻 < cfg.merge_gap 合并（防碎切）。

        外扩后段与段可能重叠，统一做一遍排序+重叠/邻近合并。
        """
        if not segments:
            return segments
        padded = [
            (max(0.0, s - cfg.cut_padding), min(duration, e + cfg.cut_padding))
            for s, e in segments
        ]
        padded.sort()
        merged = [list(padded[0])]
        for s, e in padded[1:]:
            last = merged[-1]
            if s <= last[1] + cfg.merge_gap:
                last[1] = max(last[1], e)
            else:
                merged.append([s, e])
        return [(s, e) for s, e in merged]
    def _validate_and_normalize_kept(
        self,
        kept_segments: List[List[float]],
        original_duration: float,
    ) -> List[Tuple[float, float]]:
        """校验用户传的 kept_segments：合法 → 排序 → 去重叠 → 转 tuple"""
        if not kept_segments:
            raise ValueError("kept_segments 不能为空")

        normalized: List[Tuple[float, float]] = []
        for i, seg in enumerate(kept_segments):
            if not isinstance(seg, (list, tuple)) or len(seg) != 2:
                raise ValueError(f"第 {i+1} 项格式错误，应为 [start, end]")
            try:
                start = float(seg[0])
                end = float(seg[1])
            except (TypeError, ValueError):
                raise ValueError(f"第 {i+1} 项的 start/end 不是数字")
            if start < 0 or end <= start:
                raise ValueError(f"第 {i+1} 项无效：start={start}, end={end}（end 必须 > start >= 0）")
            if original_duration > 0 and end > original_duration + 0.5:
                raise ValueError(
                    f"第 {i+1} 项 end={end} 超过原视频时长 {original_duration:.1f}s"
                )
            normalized.append((start, end))

        # 按 start 排序 + 合并相邻/重叠
        normalized.sort(key=lambda x: x[0])
        merged: List[Tuple[float, float]] = [normalized[0]]
        for s, e in normalized[1:]:
            prev_s, prev_e = merged[-1]
            if s <= prev_e + 0.05:  # 极近视为相邻
                merged[-1] = (prev_s, max(prev_e, e))
            else:
                merged.append((s, e))

        # 过滤太短的段
        merged = [(s, e) for s, e in merged if e - s >= 0.1]
        if not merged:
            raise ValueError("所有 segment 都不足 0.1s，请保留更长的片段")

        return merged

    def _infer_removed_segments(
        self,
        new_kept: List[Tuple[float, float]],
        original_duration: float,
        original_removed: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        根据新的 kept 反推 removed 区间。

        逻辑：把 [0, original_duration] 中不在 kept 内的所有区间合并为 removed。
        reason 字段：尽量复用原始 removed 的 reason（如还在区间内），否则标 "用户微调"。
        """
        if original_duration <= 0:
            return []

        # 构建 not-kept 区间列表
        gaps: List[Tuple[float, float]] = []
        cursor = 0.0
        for s, e in new_kept:
            if s > cursor:
                gaps.append((cursor, s))
            cursor = max(cursor, e)
        if cursor < original_duration:
            gaps.append((cursor, original_duration))

        # 为每个 gap 匹配 reason
        removed: List[Dict[str, Any]] = []
        for g_start, g_end in gaps:
            # 找落在 [g_start, g_end] 内的原始 removed（取首个匹配的 reason）
            matched_reason: Optional[str] = None
            for orig in original_removed:
                o_start = orig.get("start", 0)
                o_end = orig.get("end", 0)
                if o_start >= g_start and o_end <= g_end + 0.05:
                    matched_reason = orig.get("reason")
                    break
            removed.append({
                "start": round(g_start, 3),
                "end": round(g_end, 3),
                "text": "",
                "reason": matched_reason or "用户微调",
            })

        return removed
    async def extract_segment_audio(self, task: Any, start: float, end: float) -> Optional[str]:
        """按需切出任务源视频某段的音频（逐段试听用），带磁盘缓存。

        Returns: 生成的 m4a 路径；源文件缺失/切失败返回 None
        """
        src = task.source_video_path
        if start < 0 or end <= start or end - start > 60:
            raise ValueError("片段时长非法（0 < 时长 ≤ 60s）")
        if not src or not os.path.isfile(src):
            return None

        seg_dir = os.path.join(self.upload_dir, "segments")
        os.makedirs(seg_dir, exist_ok=True)
        out_path = os.path.join(seg_dir, f"{task.task_id}_{start:.2f}_{end:.2f}.m4a")
        if os.path.isfile(out_path):
            return out_path

        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
            "-i", src,
            "-vn", "-c:a", "aac", "-b:a", "96k",
            out_path,
        ]
        ok = await asyncio.to_thread(
            lambda: subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=60).returncode == 0
        )
        return out_path if ok and os.path.isfile(out_path) else None

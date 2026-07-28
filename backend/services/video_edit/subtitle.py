from typing import Any, Dict, List, Optional, Tuple
import logging

from .config import SRT_MAX_CHARS, SRT_MAX_DURATION

logger = logging.getLogger(__name__)

class SubtitleMixin:
    def _generate_subtitle(
        self,
        word_timestamps: List[List[Any]],
        kept_segments: List[Tuple[float, float]],
        output_path: str,
        fmt: str = "srt",
    ) -> bool:
        """生成 SRT 字幕（时间戳重映射到剪辑后时间轴，与成片严格同步）"""
        # 时间重映射：原始时间 → 剪辑后时间（按保留段累计偏移）
        offsets = []
        acc = 0.0
        for seg_s, seg_e in kept_segments:
            offsets.append((seg_s, seg_e, acc))
            acc += seg_e - seg_s

        def remap(t: float) -> Optional[float]:
            for seg_s, seg_e, seg_acc in offsets:
                if seg_s <= t <= seg_e:
                    return seg_acc + (t - seg_s)
            return None

        kept_words: List[List[Any]] = []
        for entry in word_timestamps:
            _, start, end = entry[0], float(entry[1]), float(entry[2])
            for seg_s, seg_e in kept_segments:
                if start >= seg_s and end <= seg_e:
                    kept_words.append(entry)
                    break

        if not kept_words:
            return False

        chunks = self._chunk_words_for_subtitle(kept_words)

        def fmt_time(sec: float) -> str:
            sec = max(0.0, sec)
            h = int(sec // 3600)
            m = int((sec % 3600) // 60)
            s = int(sec % 60)
            ms = int((sec % 1) * 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

        try:
            with open(output_path, "w", encoding="utf-8") as f:
                seq = 0
                for chunk in chunks:
                    start = remap(float(chunk[0][1]))
                    end = remap(float(chunk[-1][2]))
                    # 词恰好落在被切掉的边界（padding 区）时跳过该块
                    if start is None or end is None:
                        continue
                    text = "".join(w[0] for w in chunk).strip()
                    if not text:
                        continue
                    seq += 1
                    f.write(f"{seq}\n")
                    f.write(f"{fmt_time(start)} --> {fmt_time(end)}\n")
                    f.write(f"{text}\n\n")
            return seq > 0
        except Exception as e:
            logger.error(f"字幕生成失败: {e}")
            return False

    def _chunk_words_for_subtitle(
        self, words: List[List[Any]]
    ) -> List[List[List[Any]]]:
        """按 SRT_MAX_DURATION 和 SRT_MAX_CHARS 切字幕块"""
        chunks: List[List[List[Any]]] = []
        current: List[List[Any]] = []
        current_text = ""
        SENT_PUNCT = set("。！？.!?;；,，")

        for entry in words:
            word = entry[0]
            if not current:
                current.append(entry)
                current_text = word
                continue

            duration = float(entry[2]) - float(current[0][1])
            need_split = (
                duration > SRT_MAX_DURATION
                or len(current_text) >= SRT_MAX_CHARS
                or any(p in word for p in SENT_PUNCT)
            )
            if need_split:
                chunks.append(current)
                current = [entry]
                current_text = word
            else:
                current.append(entry)
                current_text += word

        if current:
            chunks.append(current)
        return chunks

from typing import Any, Dict, List, Optional, Tuple
import logging
import os
import re
import subprocess

from .config import (AGGRESSIVE_EXTRA_WORDS, ALL_FILLER_WORDS, CORE_FILLER_WORDS, EDGE_OPENING_WORDS, SEGMENT_MERGE_GAP, VideoEditConfig)

logger = logging.getLogger(__name__)

class SegmentDetectMixin:
    async def _sentence_level_detection(
        self, sentences: List[Dict[str, Any]], cfg: VideoEditConfig
    ) -> Tuple[List[int], List[Dict[str, Any]]]:
        """
        句子级删除检测：规则识别 + LLM 辅助判断。
        返回：(delete_ids, llm_reasoning)
        """
        delete_ids: List[int] = []
        reasoning: List[Dict[str, Any]] = []

        # ---- 规则层：filler 句、口吃、无效开头/结尾 ----
        # llm_mode=primary 时规则不先行删除（全部交给 LLM 判断，LLM 是主决策）；
        # auxiliary 时规则先删明显的，LLM 只复核剩余的。
        if cfg.llm_mode != "primary":
            for s in sentences:
                reason = self._sentence_filler_reason(s, cfg)
                if reason:
                    delete_ids.append(s["id"])
                    reasoning.append({
                        "batch_start_id": s["id"],
                        "batch_end_id": s["id"],
                        "delete_ids": [s["id"]],
                        "reasons": {str(s["id"]): reason},
                        "source": "rule",
                    })

        # ---- 语义重说检测（说错重说）----
        # 相邻句子文本高度相似（≥阈值）→ 前一句视为"说错了重说"候选删除。
        # 与逐字重复的口吃不同：这里抓的是换词重述（"今天讲三个方法…今天分享三个技巧"）。
        # retake_threshold=0 时关闭（conservative 档不做，避免误删真内容）。
        if cfg.retake_threshold > 0:
            retake_ids, retake_reasons = self._detect_retakes(sentences, cfg.retake_threshold)
            for rid in retake_ids:
                if rid not in delete_ids:
                    delete_ids.append(rid)
                    reasoning.append({
                        "batch_start_id": rid,
                        "batch_end_id": rid,
                        "delete_ids": [rid],
                        "reasons": {str(rid): retake_reasons[rid]},
                        "source": "retake",
                    })

        # ---- LLM 辅助判断 ----
        if cfg.llm_mode != "off":
            remaining = [s for s in sentences if s["id"] not in delete_ids]
            llm_ids, llm_r = await self._llm_detect_invalid_sentences(remaining, cfg)
            delete_ids.extend(llm_ids)
            reasoning.extend(llm_r)

        return sorted(set(delete_ids)), reasoning

    def _detect_retakes(
        self, sentences: List[Dict[str, Any]], threshold: float = 0.7
    ) -> Tuple[List[int], Dict[int, str]]:
        """语义重说检测：相邻句 SequenceMatcher 相似度 ≥ threshold → 前句候选删除。

        只比较相邻对（重说通常紧跟），跳过后续仍相似的误伤（保留最后一遍）。
        """
        from difflib import SequenceMatcher
        delete_ids: List[int] = []
        reasons: Dict[int, str] = {}

        def _norm(t: str) -> str:
            return (t or "").strip().rstrip("。！？.!?;；,，").replace(" ", "")

        for i in range(len(sentences) - 1):
            cur, nxt = sentences[i], sentences[i + 1]
            a, b = _norm(cur["text"]), _norm(nxt["text"])
            # 太短的句子不做相似度判断（"好的"/"嗯"这类误判率高）
            if len(a) < 6 or len(b) < 6:
                continue
            ratio = SequenceMatcher(None, a, b).ratio()
            if ratio >= threshold:
                delete_ids.append(cur["id"])
                reasons[cur["id"]] = f"疑似重说（与下一句相似度 {ratio:.0%}）"
        return delete_ids, reasons

    def _sentence_filler_reason(self, s: Dict[str, Any], cfg: VideoEditConfig) -> Optional[str]:
        """判断句子是否为 filler，是则返回原因。"""
        text = s["text"].strip().rstrip("。！？.!?;；,，")
        if not text:
            return None

        duration = s["end"] - s["start"]
        char_count = len(text)

        # ---- 语气词水平判断 ----
        if cfg.filler_level == "minimal":
            # 只删纯语气词（核心集）
            if text in CORE_FILLER_WORDS:
                return f"语气词（{text}）"
        elif cfg.filler_level in ("normal", "aggressive"):
            # 核心 + 扩展 filler
            if text in ALL_FILLER_WORDS:
                return f"语气词/填充词（{text}）"
            # aggressive 额外：句中短 filler 单独成句时也删
            if cfg.filler_level == "aggressive" and text in AGGRESSIVE_EXTRA_WORDS:
                return f"填充词（{text}）"

        # ---- 口吃重复判断 ----
        if cfg.stutter_level > 0:
            # 连续重复检测
            if char_count >= 2 and len(set(text)) == 1:
                return f"口吃重复（{text}）"
            # 两字词重复：检测 "那个那个" 模式
            if char_count >= 4:
                half = char_count // 2
                if text[:half] == text[half:] and len(set(text[:half])) <= 2:
                    return f"口吃重复（{text}）"

        # ---- 无效开头判断 ----
        if cfg.edge_level != "off":
            if self._is_invalid_opening(s):
                if cfg.edge_level == "normal" or (cfg.edge_level == "conservative" and duration < 1.0):
                    return f"无效开头（{text}）"

        # ---- 无效结尾判断 ----
        if cfg.edge_level == "normal":
            if self._is_invalid_closing(s):
                return f"无效结尾（{text}）"

        return None

    def _is_invalid_opening(self, s: Dict[str, Any]) -> bool:
        """判断是否为无效开头句：开头位置 + 短句 + 以 filler 词开头"""
        if s["start"] > 5.0:
            return False  # 不在开头
        text = s["text"].strip().rstrip("。！？.!?;；,，")
        if len(text) > 8:
            return False  # 太长，一般不是开场语气
        # 以 filler 词开头
        if text[:2] in CORE_FILLER_WORDS or text[:2] in {"那个", "就是", "然后"}:
            return True
        # 以边缘词开头
        if text in EDGE_OPENING_WORDS or any(text.startswith(w) for w in {"好", "那", "嗯", "哈"}):
            if len(text) < 5:
                return True
        return False

    def _is_invalid_closing(self, s: Dict[str, Any]) -> bool:
        """判断是否为无效结尾句：结尾位置 + 短句 + filler"""
        text = s["text"].strip().rstrip("。！？.!?;；,，")
        if len(text) > 10:
            return False
        # 以谢谢/拜拜/再见/好的 结尾
        if text in {"好", "谢谢", "感谢", "拜拜", "再见", "各位", "好的", "okay", "ok"}:
            return True
        return False
    def _detect_silence_ffmpeg(
        self,
        audio_path: str,
        cfg: VideoEditConfig,
    ) -> List[Dict[str, Any]]:
        """ffmpeg silencedetect 真实音频静音检测（-35dB 阈值）。

        与转写覆盖推断互补：笑声/音乐/轻语有声音但不构成"沉默"，不会被误杀；
        真正的静音段（忘词、离场、设备未关）被精确框出。
        """
        if not audio_path or not os.path.isfile(audio_path):
            return []
        min_d = max(cfg.pause_threshold, 0.5)
        cmd = [
            "ffmpeg", "-i", audio_path,
            "-af", f"silencedetect=noise={cfg.silence_noise_db}dB:d={min_d}",
            "-f", "null", "-",
        ]
        try:
            result = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300,
            )
            output = result.stderr.decode(errors="ignore")
        except Exception as e:
            logger.warning(f"silencedetect 执行失败: {e}")
            return []

        silences = []
        current_start = None
        for line in output.splitlines():
            m_start = re.search(r"silence_start:\s*([\d.]+)", line)
            m_end = re.search(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)", line)
            if m_start:
                current_start = float(m_start.group(1))
            elif m_end and current_start is not None:
                end = float(m_end.group(1))
                dur = float(m_end.group(2))
                silences.append({
                    "start": current_start,
                    "end": end,
                    "text": "（静音）",
                    "reason": f"音频静音 {dur:.1f}s",
                })
                current_start = None
        logger.info(f"silencedetect 检出 {len(silences)} 段音频静音")
        return silences

    def _detect_dead_silence(
        self,
        word_timestamps: List[List[Any]],
        original_duration: float,
        cfg: VideoEditConfig,
        audio_silences: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """
        检测 Whisper 未转写的空白区域（死沉默），并与 ffmpeg 音频静音检测取并集。
        思路：word_timestamps 覆盖的时间轴如果有 gap >= pause_threshold，
        说明这段时间 Whisper 没识别出任何词（静音或噪音），应该删除。
        """
        removed: List[Dict[str, Any]] = []
        if not word_timestamps:
            return removed

        # 构建已覆盖时间区间（合并相邻/重叠的词）
        covered: List[Tuple[float, float]] = []
        for w in word_timestamps:
            w_start, w_end = float(w[1]), float(w[2])
            if covered and w_start <= covered[-1][1] + 0.1:
                # 重叠或极近，合并
                covered[-1] = (covered[-1][0], max(covered[-1][1], w_end))
            else:
                covered.append((w_start, w_end))

        threshold = cfg.pause_threshold
        if threshold <= 0:
            return removed

        # 检查首部沉默
        first_start = covered[0][0] if covered else 0
        if first_start >= threshold:
            removed.append({
                "start": 0.0,
                "end": first_start,
                "text": "（沉默）",
                "reason": f"首部死沉默 {first_start:.1f}s",
            })

        # 检查词之间的大间隙
        for i in range(len(covered) - 1):
            gap_start = covered[i][1]
            gap_end = covered[i + 1][0]
            gap = gap_end - gap_start
            if gap >= threshold:
                removed.append({
                    "start": gap_start,
                    "end": gap_end,
                    "text": "（沉默）",
                    "reason": f"死沉默 {gap:.1f}s",
                })

        # 检查尾部沉默
        last_end = covered[-1][1] if covered else original_duration
        tail_silence = original_duration - last_end
        if tail_silence >= threshold:
            removed.append({
                "start": last_end,
                "end": original_duration,
                "text": "（沉默）",
                "reason": f"尾部死沉默 {tail_silence:.1f}s",
            })

        # 与 ffmpeg 音频静音检测取并集（重叠区间合并，避免重复删除）
        if audio_silences:
            removed.extend(audio_silences)
            removed = self._merge_interval_dicts(removed)

        return removed

    @staticmethod
    def _merge_interval_dicts(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """按 start 排序后合并重叠/相邻的删除区间"""
        if not items:
            return items
        sorted_items = sorted(items, key=lambda x: x["start"])
        merged = [dict(sorted_items[0])]
        for item in sorted_items[1:]:
            last = merged[-1]
            if item["start"] <= last["end"] + 0.05:
                last["end"] = max(last["end"], item["end"])
            else:
                merged.append(dict(item))
        return merged

    def _subtract_removed_from_kept(
        self,
        kept_segments: List[Tuple[float, float]],
        removed_list: List[Dict[str, Any]],
    ) -> List[Tuple[float, float]]:
        """
        从 kept_segments 中精确剔除 removed 时间区域。
        用于死沉默检测后：从句子级结果中挖掉 Whisper 未转写的空白区域。
        """
        if not removed_list:
            return kept_segments

        # 将 removed 转为区间
        removed_ranges = sorted([(r["start"], r["end"]) for r in removed_list], key=lambda x: x[0])
        result: List[Tuple[float, float]] = []

        for seg_start, seg_end in kept_segments:
            # 从当前段中剔除所有与之重叠的 removed 区间
            remaining_start = seg_start
            for r_start, r_end in removed_ranges:
                if r_end <= remaining_start:
                    # removed 在当前段左侧，不影响
                    continue
                if r_start >= seg_end:
                    # removed 在当前段右侧，停止处理此 removed
                    break
                # removed 与当前段有重叠
                if r_start > remaining_start:
                    # 保留左侧部分
                    result.append((remaining_start, r_start))
                # 从 remaining_start 开始裁掉 removed 区域
                remaining_start = max(remaining_start, r_end)
            # 处理剩余的右侧部分
            if remaining_start < seg_end:
                result.append((remaining_start, seg_end))

        return result

    # ==================== 第2层：停顿修剪 ====================

    def _trim_silences(
        self, kept_segments: List[Tuple[float, float]]
    ) -> Tuple[List[Tuple[float, float]], List[Dict[str, Any]]]:
        """修剪保留段之间的死停顿，压缩到 0.3s"""
        SILENCE_KEEP = 0.3
        threshold = self.config.pause_threshold

        if len(kept_segments) < 2 or threshold <= 0:
            return kept_segments, []

        trimmed: List[Tuple[float, float]] = [kept_segments[0]]
        removed: List[Dict[str, Any]] = []

        for i in range(1, len(kept_segments)):
            prev_start, prev_end = trimmed[-1]
            cur_start, cur_end = kept_segments[i]
            gap = cur_start - prev_end

            if gap > threshold:
                new_start = prev_end + SILENCE_KEEP
                removed.append({
                    "start": new_start,
                    "end": cur_start,
                    "text": "(死停顿)",
                    "reason": f"修剪 {gap:.1f}s 死停顿（>{threshold}s）",
                })
                trimmed.append((new_start, cur_end))
            else:
                trimmed.append((cur_start, cur_end))

        return trimmed, removed

    def _apply_segment_gap(
        self, kept_segments: List[Tuple[float, float]]
    ) -> List[Tuple[float, float]]:
        """在相邻保留段之间留出间隙（向后延伸前段 + 向前偏移后段）"""
        gap = self.config.segment_gap
        if len(kept_segments) < 2 or gap <= 0:
            return kept_segments

        result = [kept_segments[0]]
        for i in range(1, len(kept_segments)):
            prev_s, prev_e = result[-1]
            cur_s, cur_e = kept_segments[i]
            # 前段末尾延 gap，后段起始推 gap
            new_prev_e = prev_e + gap
            new_cur_s = cur_s - gap
            if new_cur_s > new_prev_e:  # 确保不重叠
                result[-1] = (prev_s, new_prev_e)
                result.append((new_cur_s, cur_e))
            else:
                result.append((cur_s, cur_e))
        return result
    def _split_sentences(
        self, word_timestamps: List[List[Any]]
    ) -> List[Dict[str, Any]]:
        """
        按标点 + 停顿 + 单句字数限制切句。
        触发切句的条件（满足任一）：
        1. 标点（。！？.!?;；,，）
        2. 停顿 > sentence_silence_gap
        3. 当前句字数 > sentence_max_chars
        """
        SENTENCE_PUNCT = set("。！？.!?;；,，")
        sentences = []
        current_words: List[List[Any]] = []
        sentence_id = 1
        last_word_end: Optional[float] = None

        def flush():
            nonlocal sentence_id, current_words
            if current_words:
                sentences.append(self._build_sentence(sentence_id, current_words))
                sentence_id += 1
                current_words = []

        for entry in word_timestamps:
            word, start, end = entry[0], float(entry[1]), float(entry[2])
            has_punct = any(p in word for p in SENTENCE_PUNCT) or word in ["\n", "\r\n"]
            long_silence = (
                last_word_end is not None
                and (start - last_word_end) > self.config.sentence_silence_gap
            )
            current_text_len = sum(len(w[0]) for w in current_words) + len(word)
            too_long = current_text_len > self.config.sentence_max_chars

            if has_punct:
                current_words.append(entry)
                flush()
                last_word_end = end
                continue
            elif current_words and (long_silence or too_long):
                flush()

            current_words.append(entry)
            last_word_end = end

        if current_words:
            flush()

        return sentences

    def _build_sentence(
        self, sentence_id: int, words: List[List[Any]]
    ) -> Dict[str, Any]:
        text = "".join(w[0] for w in words).strip()
        return {
            "id": sentence_id,
            "text": text,
            "start": float(words[0][1]),
            "end": float(words[-1][2]),
            "words": words,
        }

    # ==================== 片段转换 ====================

    def _convert_to_segments(
        self,
        sentences: List[Dict[str, Any]],
        delete_ids: List[int],
    ) -> Tuple[List[Tuple[float, float]], List[Dict[str, Any]]]:
        """
        把句子级删除结果转成 kept/removed 片段。
        相邻同状态（kept/removed）段合并，跨 0.2s 以上停顿时断开。
        """
        if not sentences:
            return [], []

        delete_set = set(delete_ids)

        # 构建 (start, end, state) 段
        segments: List[Tuple[float, float, str]] = []
        for s in sentences:
            state = "removed" if s["id"] in delete_set else "kept"
            if segments and segments[-1][2] == state:
                _, prev_end, _ = segments[-1]
                if s["start"] - prev_end < 0.2:  # 时间连续才合并
                    segments[-1] = (segments[-1][0], s["end"], state)
                    continue
            segments.append((s["start"], s["end"], state))

        kept: List[Tuple[float, float]] = []
        removed_ranges: List[Tuple[float, float]] = []
        for s, e, st in segments:
            if st == "kept":
                kept.append((s, e))
            else:
                removed_ranges.append((s, e))

        # 合并 removed 相邻段
        removed_segments: List[Dict[str, Any]] = []
        for s, e in removed_ranges:
            if removed_segments and (s - removed_segments[-1]["end"]) <= SEGMENT_MERGE_GAP:
                removed_segments[-1]["end"] = e
            else:
                removed_segments.append({
                    "start": s, "end": e, "text": "",
                    "reason": "句子级删除",
                })

        kept = [(s, e) for s, e in kept if e - s >= 0.1]
        return kept, removed_segments

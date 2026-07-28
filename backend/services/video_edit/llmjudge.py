from typing import Any, Dict, List, Optional, Tuple
import json
import logging
import re

from backend.core.ai_service import ai_manager
from .config import AGGRESSIVE_EXTRA_WORDS, ALL_FILLER_WORDS, CORE_FILLER_WORDS, LLM_BATCH_SIZE, LLM_CONTEXT_TAIL, VideoEditConfig

logger = logging.getLogger(__name__)

class LlmJudgeMixin:
    async def _word_level_detection(
        self,
        kept_segments: List[Tuple[float, float]],
        word_timestamps: List[List[Any]],
        cfg: VideoEditConfig,
    ) -> Tuple[List[Tuple[float, float]], List[Dict[str, Any]]]:
        """词级精细删除检测"""
        if not kept_segments or not word_timestamps:
            return kept_segments, []

        all_removed: List[Dict[str, Any]] = []

        for seg_start, seg_end in kept_segments:
            seg_words = [
                (i, w) for i, w in enumerate(word_timestamps)
                if float(w[1]) >= seg_start and float(w[2]) <= seg_end
            ]
            if not seg_words:
                continue

            seg_duration = seg_end - seg_start
            if seg_duration < 0.5 or len(seg_words) < 3:
                continue

            # 规则层：词级别 filler + 口吃
            rule_removed = self._word_filler_rule(seg_words)
            all_removed.extend(rule_removed)

            # LLM 层（auxiliary / primary）
            if cfg.llm_mode in ("auxiliary", "primary"):
                try:
                    llm_removed = await self._llm_identify_word_fillers(seg_words)
                    all_removed.extend(llm_removed)
                except Exception as e:
                    logger.warning(f"词级 LLM 判断失败: {e}")

        if not all_removed:
            return kept_segments, []

        # 合并相邻被删词（间隔 < 0.2s 视为连续）
        all_removed.sort(key=lambda x: x["start"])
        merged: List[Dict[str, Any]] = []
        for r in all_removed:
            if merged and r["start"] - merged[-1]["end"] < 0.2:
                merged[-1]["end"] = r["end"]
                merged[-1]["text"] += r["text"]
            else:
                merged.append({**r})

        # 计算新的保留段
        new_kept = self._split_kept_by_removed(kept_segments, merged)
        return new_kept, merged

    def _word_filler_rule(
        self, seg_words: List[Tuple[int, List[Any]]]
    ) -> List[Dict[str, Any]]:
        """词级规则 filler 检测"""
        removed: List[Dict[str, Any]] = []
        cfg = self.config
        prev_word: Optional[str] = None
        repeat_count = 0

        for i, (global_idx, w) in enumerate(seg_words):
            word = w[0]
            w_start, w_end = float(w[1]), float(w[2])

            # 口吃重复
            if cfg.stutter_level > 0:
                if word == prev_word and len(word) <= 3:
                    repeat_count += 1
                    if repeat_count >= cfg.stutter_level:
                        removed.append({
                            "start": w_start,
                            "end": w_end,
                            "text": word,
                            "reason": "口吃重复",
                        })
                else:
                    repeat_count = 1

            # Filler 词
            if cfg.filler_level == "minimal":
                if word in CORE_FILLER_WORDS:
                    removed.append({
                        "start": w_start,
                        "end": w_end,
                        "text": word,
                        "reason": f"语气词（{word}）",
                    })
            elif cfg.filler_level == "normal":
                if word in ALL_FILLER_WORDS:
                    removed.append({
                        "start": w_start,
                        "end": w_end,
                        "text": word,
                        "reason": f"填充词（{word}）",
                    })
            elif cfg.filler_level == "aggressive":
                # aggressive：ALL_FILLER_WORDS + AGGRESSIVE_EXTRA_WORDS
                # 额外逻辑：短词（1-2字）夹在两个长词之间 → 视为 filler 停顿
                if word in ALL_FILLER_WORDS or word in AGGRESSIVE_EXTRA_WORDS:
                    removed.append({
                        "start": w_start,
                        "end": w_end,
                        "text": word,
                        "reason": f"填充词（{word}）",
                    })
                # 检测句中短 filler：在两个较长的实词之间
                if len(word) <= 2 and len(word) > 0:
                    prev_w = seg_words[i - 1][1][0] if i > 0 else ""
                    next_w = seg_words[i + 1][1][0] if i < len(seg_words) - 1 else ""
                    if (len(prev_w) > 2 and len(next_w) > 2 and
                            word in {"嗯", "啊", "呃", "哦", "哎", "唉", "欸", "嗐", "啧", "喔", "噢", "诶", "哼", "这个", "那个", "然后", "就是"}):
                        removed.append({
                            "start": w_start,
                            "end": w_end,
                            "text": word,
                            "reason": f"句中填充（{word}）",
                        })

            prev_word = word

        return removed

    async def _llm_identify_word_fillers(
        self, seg_words: List[Tuple[int, List[Any]]]
    ) -> List[Dict[str, Any]]:
        """让 LLM 识别一段词中的 filler 词"""
        word_list = [
            {
                "idx": global_idx,
                "word": w[0],
                "start": round(float(w[1]), 2),
                "end": round(float(w[2]), 2),
            }
            for global_idx, w in seg_words
        ]

        prompt = f"""你是口播视频剪辑专家。以下是一段连续口播词的列表（按时间顺序）。

你的任务是找出其中应该删除的词。删除标准：
- 语气词：嗯、啊、呃、哦、哎、唉、欸、哈、嗨
- 气口音/呼吸声/杂声：嗐、啧、喔、噢、诶、哼、嗯哼、咳、咳咳、嘶、呼
- 口头禅/无意义填充：那个、就是、然后（单独作停顿使用时）、其实、反正
- 口吃重复：连续出现 2 次以上的相同单字

注意：
- 有实际意义的词不要删（如"然后"在句中作连词、"那个"在句中作代词、"哈"在"哈尔滨"这类词中）
- 只删真正无意义的填充词和杂声，宁可漏删也不要误删有信息量的词
- 如果整段都很自然流畅，返回空列表

词列表：
{json.dumps(word_list, ensure_ascii=False, indent=2)}

请直接返回 JSON（不要 markdown 代码块），格式：
{{"remove_indices": [3, 7, 12]}}
（返回需要删除的词的 idx 列表）
"""
        raw = await ai_manager.generate(prompt, max_tokens=500)
        result = self._parse_llm_json(raw)
        indices = result.get("remove_indices", [])
        valid_global_indices = {idx for idx, _ in seg_words}
        to_remove = [int(x) for x in indices if int(x) in valid_global_indices]

        idx_map = {global_idx: wd for global_idx, wd in seg_words}
        removed: List[Dict[str, Any]] = []
        for global_idx in to_remove:
            if global_idx not in idx_map:
                continue
            w = idx_map[global_idx]
            removed.append({
                "start": round(float(w[1]), 3),
                "end": round(float(w[2]), 3),
                "text": w[0],
                "reason": "LLM 识别为 filler",
            })
        return removed

    def _split_kept_by_removed(
        self,
        kept_segments: List[Tuple[float, float]],
        removed_word_segments: List[Dict[str, Any]],
    ) -> List[Tuple[float, float]]:
        """根据被删词的时间段，重新切保留段"""
        if not removed_word_segments:
            return kept_segments

        removed_ranges = [(r["start"], r["end"]) for r in removed_word_segments]
        removed_ranges.sort()

        new_kept: List[Tuple[float, float]] = []
        for seg_start, seg_end in kept_segments:
            cursor = seg_start
            for r_start, r_end in removed_ranges:
                if r_end <= seg_start or r_start >= seg_end:
                    continue
                if r_start > cursor:
                    new_kept.append((cursor, r_start))
                cursor = max(cursor, r_end)
            if cursor < seg_end:
                new_kept.append((cursor, seg_end))

        return [(s, e) for s, e in new_kept if e - s >= 0.1]

    # ==================== LLM 句子级判断 ====================

    async def _llm_detect_invalid_sentences(
        self, sentences: List[Dict[str, Any]], cfg: VideoEditConfig
    ) -> Tuple[List[int], List[Dict[str, Any]]]:
        """分批调用 LLM 判断句子删除"""
        all_delete_ids: List[int] = []
        reasoning: List[Dict[str, Any]] = []

        i = 0
        while i < len(sentences):
            batch = sentences[i: i + LLM_BATCH_SIZE]
            context = sentences[max(0, i - LLM_CONTEXT_TAIL): i]
            try:
                delete_ids, batch_reason = await self._llm_judge_batch(batch, context, cfg)
                all_delete_ids.extend(delete_ids)
                reasoning.append({
                    "batch_start_id": batch[0]["id"],
                    "batch_end_id": batch[-1]["id"],
                    "delete_ids": delete_ids,
                    "reasons": batch_reason,
                    "source": "llm",
                })
            except Exception as e:
                logger.error(f"LLM 判断失败: {e}")
                reasoning.append({
                    "batch_start_id": batch[0]["id"],
                    "batch_end_id": batch[-1]["id"],
                    "error": str(e)[:200],
                    "delete_ids": [],
                })
            i += LLM_BATCH_SIZE

        return sorted(set(all_delete_ids)), reasoning

    async def _llm_judge_batch(
        self,
        batch: List[Dict[str, Any]],
        context: List[Dict[str, Any]],
        cfg: VideoEditConfig,
    ) -> Tuple[List[int], Dict[int, str]]:
        """让 LLM 判断一批句子"""
        sentences_payload = [
            {
                "id": s["id"],
                "text": s["text"],
                "start": round(s["start"], 2),
                "end": round(s["end"], 2),
                "duration": round(s["end"] - s["start"], 2),
                "char_count": len(s["text"]),
            }
            for s in batch
        ]
        context_payload = [{"id": s["id"], "text": s["text"]} for s in context]

        # aggressive 模式：prompt 更激进，temperature 更高
        is_aggressive = cfg.llm_mode == "primary"
        tone = "**严格删除**" if is_aggressive else "**建议删除**"

        prompt = f"""你是口播视频剪辑专家。以下是视频转写后按停顿切出的短句列表（每条带 ID、时间戳、字数）。

请判断哪些句子应该删除（耗时且无信息量）。

{tone}的情况：
- 只有 1-3 个字、单独成句的（如 "嗯。"、"啊。"、"那个。"、"就是。"、"好吧。"）
- 气口音/呼吸声/叹气单独成句的（如 "嗐。"、"啧。"、"唉。"、"咳。"）
- 明显卡壳/重复（如 "那个那个"、"对对对"、"我我"）
- 长停顿后的开场词（如长停顿后单独一个 "好"、"那"）
- 思考犹豫词（如 "怎么说呢"、"你知道吧"、"说实话"）

**不要删除**的情况（宁可漏删，不可误删）：
- 包含实质内容词（动词、名词、形容词）的句子
- 衔接词单独出现（"然后"、"所以"、"因为"用作逻辑连接）
- 上下文衔接片段
- 语义完整的例子、类比、口头禅式表达（"你懂的"在正式讲解中可能是风格而非废话）

**判断策略**：
- aggressive 模式：宁可误删，不可漏删。1-5 字且语义单薄 → 倾向删除；含实质内容 → 永远保留
- normal 模式：1-3 字且语义独立 → 倾向删除；含实质内容 → 永远保留

{('【上下文片段（不要删）】' + chr(10) + json.dumps(context_payload, ensure_ascii=False, indent=2)) if context_payload else ''}

【待判断句子】
{json.dumps(sentences_payload, ensure_ascii=False, indent=2)}

请直接返回 JSON：
{{
  "delete_ids": [3, 7, 12],
  "reasons": {{"3": "语气词", "7": "卡壳重复"}}
}}
"""
        # aggressive 模式用更高 temperature，让模型更"大胆"
        temperature = 0.7 if is_aggressive else 0.3
        raw = await ai_manager.generate(prompt, max_tokens=2000, temperature=temperature)
        result = self._parse_llm_json(raw)
        delete_ids = result.get("delete_ids", [])
        valid_ids = {s["id"] for s in batch}
        delete_ids = [int(x) for x in delete_ids if int(x) in valid_ids]
        reasons = {int(k): str(v) for k, v in result.get("reasons", {}).items()}
        return delete_ids, reasons

    def _parse_llm_json(self, raw: str) -> Dict[str, Any]:
        """从 LLM 输出提取 JSON"""
        text = raw.strip()
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        if m:
            text = m.group(1)
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            text = m.group(0)
        try:
            return json.loads(text)
        except Exception as e:
            logger.warning(f"LLM JSON 解析失败: {e}")
            return {"delete_ids": [], "reasons": {}}

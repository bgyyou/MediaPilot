from typing import Any, Dict, List, Optional, Tuple



class TranscribeMixin:
    def _transcribe_with_words(self, audio_path: str) -> Dict[str, Any]:
        """
        使用 Whisper 转写音频，返回带逐字时间戳的结果。

        数据真实性原则：transcribe_engine 不可用时直接抛 RuntimeError，
        不再降级到 media_processor 的 mock（假逐字稿 + 假时间戳会让下游
        ffmpeg 剪切 + 字幕生成出现错位）。
        """
        if not self.transcribe_engine or not self.transcribe_engine.is_available:
            raise RuntimeError(
                "转写引擎不可用：AI 剪辑必须依赖真实逐字稿 + 时间戳，"
                "mock 数据会导致剪切错位。请检查 Whisper / 火山引擎配置。"
            )
        # model/language 在底层引擎（WhisperLocalEngine）上，不在 Manager 上
        inner = getattr(self.transcribe_engine, "engine", None)
        model = getattr(inner, "model_name", None) or "base"
        language = getattr(inner, "language", None) or "zh"
        return self.transcribe_engine.transcribe(
            audio_path,
            word_timestamps=True,
            model=model,
            language=language,
        )

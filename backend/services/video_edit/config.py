from dataclasses import dataclass
from typing import Any, Dict, Optional, Set

# =============================================================================
# 删减配置
# =============================================================================

@dataclass
class VideoEditConfig:
    """
    视频剪辑配置，控制各维度删减行为。

    Attributes:
        filler_level: 语气词删减  off/minimal/normal
        stutter_level: 口吃重复处理  off/2（连续2次触发）
        pause_threshold: 停顿修剪阈值（秒），0=关闭
        edge_level: 无效开头/结尾处理  off/conservative/normal
        llm_mode: LLM 辅助模式  off/auxiliary/primary
        sentence_silence_gap: 切句时的停顿阈值（秒）
        segment_gap: 保留段之间的最小间隙（秒），0=不留间隙
        sentence_max_chars: 单句最大字符数（触发强制切分）
    """
    filler_level: str = "normal"       # off / minimal / normal / aggressive
    stutter_level: int = 0             # 0=关闭, 2=连续2次触发
    pause_threshold: float = 1.5      # 秒，0=关闭
    edge_level: str = "off"           # off / conservative / normal
    llm_mode: str = "auxiliary"       # off / auxiliary / primary
    sentence_silence_gap: float = 0.5
    segment_gap: float = 0.0          # 0=不留间隙（直接拼接）
    sentence_max_chars: int = 30
    # aggressive 专属：句中更短的 filler 词阈值
    intra_sentence_filler_min_len: int = 2  # 句中国际判 filler 的最小词长
    # 切点保护（秒）：每个保留段首尾各外扩，避免 Whisper 词时间戳误差导致"吃字"
    cut_padding: float = 0.12
    # 相邻保留段间隔小于该值（秒）时合并，避免过密碎切
    merge_gap: float = 0.3
    # 语义重说检测相似度阈值（0=关闭；conservative 关闭，medium 0.75，aggressive 0.7）
    retake_threshold: float = 0.75
    # ffmpeg silencedetect 噪音阈值（dB 越小越保守，轻声说话不会被误判为静音）
    silence_noise_db: int = -40

    @classmethod
    def from_params(
        cls,
        strength: str = "medium",
        config_override: Optional[Dict[str, Any]] = None,
    ) -> "VideoEditConfig":
        """从预设 strength 或自定义 config 生成配置对象。"""
        presets = {
            "conservative": cls(
                filler_level="minimal",
                stutter_level=0,
                pause_threshold=2.0,
                edge_level="off",
                llm_mode="auxiliary",
                retake_threshold=0.0,      # 轻柔档不做语义重说检测（避免误删真内容）
                silence_noise_db=-42,      # 更保守的静音判定
            ),
            "medium": cls(
                filler_level="normal",
                stutter_level=2,
                pause_threshold=1.5,
                edge_level="off",
                llm_mode="auxiliary",
                retake_threshold=0.75,
                silence_noise_db=-40,
            ),
            "aggressive": cls(
                filler_level="aggressive",
                stutter_level=2,
                pause_threshold=1.0,
                edge_level="normal",
                llm_mode="primary",
                retake_threshold=0.7,
                silence_noise_db=-35,
            ),
        }
        cfg = presets.get(strength, presets["medium"])
        if config_override:
            for k, v in config_override.items():
                if hasattr(cfg, k) and v is not None:
                    setattr(cfg, k, v)
        return cfg


# =============================================================================
# Filler 词库（分层）
# =============================================================================

# 语气词：最核心的纯填充音
CORE_FILLER_WORDS: Set[str] = {"嗯", "啊", "呃", "哦", "哎", "唉", "欸", "嗯嗯", "啊啊", "呃呃"}

# 气口音/呼吸声/杂声词：Whisper 常把这些转写成单字，纯噪音无信息
BREATH_SOUND_WORDS: Set[str] = {
    "嗐", "啧", "喔", "噢", "诶", "哼", "嗯哼", "咳", "咳咳", "嘶", "呼", "哈", "嘿",
}

# 扩展 filler 词：单独成句时无信息量
EXTENDED_FILLER_PHRASES: Set[str] = {
    "那个", "就是", "然后", "其实", "反正", "是的", "对的",
    "好吧", "算了", "就是说", "反正就是", "那个那个",
    "好吧好吧", "等等等等", "对对对",
    "好吧", "哈", "哈喽", "嗨", "喂",
    "这个", "那个", "的话", "的话", "然后呢",
}

# 句末语气词（单独成句时倾向删）
SENTENCE_END_FILLERS: Set[str] = {
    "的吧", "呀", "嘛", "咧", "哦", "哈", "呢",
}

# 合并全量 filler（用于词级判断）
ALL_FILLER_WORDS: Set[str] = CORE_FILLER_WORDS | EXTENDED_FILLER_PHRASES | SENTENCE_END_FILLERS | BREATH_SOUND_WORDS

# 无效开头词：视频开头出现这些词 + 后面有长停顿 → 倾向删
EDGE_OPENING_WORDS: Set[str] = {
    "好", "那", "嗯好", "各位", "大家好", "hello", "hi",
    "今天", "我们", "各位好", "朋友们",
}

# 无效结尾词：视频结尾出现这些短词 + 前后有停顿 → 倾向删
EDGE_CLOSING_WORDS: Set[str] = {
    "好", "谢谢", "感谢", "拜拜", "再见", "各位", "好的",
}

# aggressive 模式额外删减的填充词（在句中单独出现时视为 filler）
AGGRESSIVE_EXTRA_WORDS: Set[str] = {
    "基本上", "可能", "应该", "大概", "感觉",
    "说实话", "老实说", "事实上",
    "你懂的", "大家都知道", "不用说了",
    "好吧", "行吧", "那行", "行",
}

# =============================================================================
# LLM 批处理参数
# =============================================================================

LLM_BATCH_SIZE = 25
LLM_CONTEXT_TAIL = 2

# =============================================================================
# FFmpeg 参数
# =============================================================================

SEGMENT_MERGE_GAP = 0.5       # 相邻保留段合并阈值（秒）
SRT_MAX_DURATION = 6.0        # SRT 单条字幕最大时长（秒）
SRT_MAX_CHARS = 80             # SRT 单条字幕最大字符数

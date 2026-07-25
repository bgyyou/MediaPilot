"""Prompt 工程支持库 — 口播文案 / 拍摄脚本共用

集中管理：few-shot 黄金示例、钩子公式、平台 pacing 规则、运镜词表、
结构化人设展开、生成结果程序化自检（自检回路用）。
"""
import json
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)


# ==================== 时长 → 字数目标（中文口播约 4.3 字/秒） ====================

DURATION_WORD_TARGETS = {
    30: 130,
    60: 260,
    90: 400,
}


def word_target_for(duration: int) -> int:
    """时长（秒）→ 目标字数；未知档取最近的"""
    if duration in DURATION_WORD_TARGETS:
        return DURATION_WORD_TARGETS[duration]
    nearest = min(DURATION_WORD_TARGETS, key=lambda d: abs(d - duration))
    return DURATION_WORD_TARGETS[nearest]


# ==================== 钩子公式库 ====================

HOOK_FORMULAS = """钩子公式（至少用 2 种，标注在钩子后括号里）：
- 提问式：直接抛一个观众关心的问题（"你知道为什么……吗"）
- 反常识：打破惯性认知（"其实 90% 的人都搞反了"）
- 数字冲击：具体数字制造信息密度（"3 个方法，第 2 个最狠"）
- 身份代入：点名目标人群（"做 XX 的兄弟姐妹，这条一定要看"）
- 损失厌恶：不看的代价（"还在这样 XX？你正在白白浪费……"）"""


# ==================== 结构化人设展开 ====================

def format_persona(persona: str) -> str:
    """人设字符串 → prompt 用的人设段落。

    兼容两种输入：
    - 自由文本（"大厂AI产品经理"）→ 原样使用
    - JSON（{"语气": "犀利", "受众": "新手爸妈", "领域": "母婴", "口头禅": "说真的"}）
      → 分维度展开，prompt 能真正消费
    """
    persona = (persona or "").strip()
    if not persona:
        return "专业短视频创作者"
    if persona.startswith("{"):
        try:
            data = json.loads(persona)
            if isinstance(data, dict):
                lines = [f"{k}：{v}" for k, v in data.items() if v]
                if lines:
                    return "\n".join(lines)
        except (ValueError, TypeError):
            pass
    return persona


# ==================== 平台 pacing 规则 ====================

PLATFORM_PACING = {
    "douyin": """抖音 pacing 规则：
- 前 3 秒必须给留存钩子（冲突/悬念/利益点），不允许铺垫
- 单镜头 ≤ 8 秒，节奏短平快，信息点一个镜头一个
- 中段每 2-3 个镜头要有一个情绪或信息小高潮
- 竖屏构图：人物中近景为主，关键信息放画面中心""",
    "xiaohongshu": """小红书 pacing 规则：
- 第一个镜头就是"封面感"画面 + 主题句，让人想点进来
- 收藏向信息密度：步骤/清单/对比类内容，观众愿意存下来
- 节奏舒缓但信息不水，单镜头 10-20 秒
- 结尾引导收藏（"先码住"），不要硬广感""",
    "bilibili": """B站 pacing 规则：
- 开头 15 秒给观众"进度条预期"：这条视频能get到什么
- 允许适度玩梗和自黑，信息段落之间用梗或反问换气
- 横屏构图：可用全景/特写交替，支持更长镜头（15-30秒）
- 深度优先：宁可少讲一个点，也要把一个点讲透""",
}

CAMERA_VOCAB = """画面/运镜词表（必须使用专业词汇，不要泛泛"拍人物"）：
- 景别：特写（表情/细节）/ 近景（胸部以上）/ 中景（腰部以上）/ 全景（环境）
- 运镜：推（靠近主体）/ 拉（远离主体）/ 摇（水平转动）/ 移（平移）/ 跟（跟随主体）/ 固定机位
- 特殊：手持晃动感 / 慢动作 / 快剪 / 分屏 / 字幕卡"""

STYLE_EXPANSIONS = {
    "energetic": "语速快、短句爆破、多用感叹和反问，情绪外放，像在给观众打鸡血",
    "relaxed": "像朋友闲聊，允许自嘲和小段子，节奏松弛，梗要自然不硬凹",
    "professional": "逻辑清晰、数据和案例支撑，语气克制可信，不煽情不浮夸",
}


# ==================== few-shot 黄金示例 ====================

FEW_SHOT_COPYWRITING = """【黄金示例 — 照着这个质感写】
话题：久坐腰疼
人设：健身教练，语气直接，受众是办公室白领

标题：每天坐 8 小时的人，腰正在被你坐废

钩子（2-3个备选）：
1. 腰酸别只会捶，你可能是坐出来的（提问式）
2. 我带了 200 个学员，腰疼的根源 90% 是同一个（数字冲击）

文案正文：
说真的，你是不是一到下午腰就开始酸。
很多人第一反应是买按摩仪。
讲真，那玩意儿只能管半小时。
问题的根在你的坐姿和核心太弱。
说回来，解决办法真不难。
每天三个动作，每个三十秒。
平板支撑、猫式伸展、臀桥。
不用器械，办公室就能做。
坚持两周，你自己来告诉我有没有用。
对了，你现在是坐着看这条视频的吗？

【示例讲解（不用输出）】短句、口语过渡、结尾抛问题、无套话、无 # 符号。"""

FEW_SHOT_SCRIPT = """【黄金示例 — 分镜质感参考】
镜头1 [时长：0:00-0:03]
画面：特写，手部鼠标疯狂点击，眉头紧锁
台词： deadline 前一小时，方案还没写？
场景建议：深夜办公室，屏幕蓝光打脸
运镜建议：固定机位，轻微手持晃动

镜头2 [时长：0:03-0:08]
画面：中景，人物靠椅背，双手一摊
台词：别慌，我也是这么过来的。
场景建议：人物正对镜头，背景虚化工位
运镜建议：缓推，从中景推到近景

【示例讲解（不用输出）】前3秒给冲突、单句短、画面具体到景别和光线、运镜用专业词。"""


# ==================== 生成结果程序化自检 ====================

_BANNED_PHRASES = [
    "本文", "综上所述", "值得注意的是", "大家好", "今天我们来",
    "记得点赞关注", "下期更精彩", "我们下期再见", "首先", "其次",
]


def validate_generated_text(text: str, target_words: Optional[int] = None, tolerance: float = 0.25) -> list:
    """程序化自检生成文本，返回违规清单（空 = 通过）。

    检查项：
    - 含 # 符号
    - AI 套话（禁用词表）
    - 单句超 40 字（口语化红线，25 是目标，40 是容忍上限）
    - 字数偏离目标 ±tolerance（仅当传 target_words）
    """
    violations = []
    if not text:
        violations.append("正文为空")
        return violations
    if "#" in text:
        violations.append("含有 # 符号")
    for phrase in _BANNED_PHRASES:
        if phrase in text:
            violations.append(f"含禁用套话「{phrase}」")
    sentences = [s for s in re.split(r"[。！？!?\n]", text) if s.strip()]
    long_sentences = [s for s in sentences if len(s.strip()) > 40]
    if long_sentences:
        violations.append(f"{len(long_sentences)} 句超过 40 字（口语化红线）")
    if target_words:
        n = len(text)
        if abs(n - target_words) > target_words * tolerance:
            violations.append(f"字数 {n} 偏离目标 {target_words}（±{int(tolerance*100)}%）")
    return violations

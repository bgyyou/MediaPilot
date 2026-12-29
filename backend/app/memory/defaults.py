"""Out-of-the-box explicit Markdown memory templates for MediaPilot."""

from __future__ import annotations

from app.schemas import MemoryTier

MEMORY_META: dict[MemoryTier, tuple[str, str, str]] = {
    MemoryTier.SOUL: (
        "PILOT_SOUL.md",
        "Pilot Soul",
        "Creator identity, plain spoken voice rules, and non-negotiable editorial redlines.",
    ),
    MemoryTier.TASTE: (
        "TASTE_MEMORY.md",
        "Taste Memory",
        "A24 cinema visual grammar, typography discipline, and breath-pause cadence.",
    ),
    MemoryTier.FLIGHT_LOG: (
        "FLIGHT_LOG.md",
        "Flight Log",
        "Append-only ledger of confirmed director checkpoints, revisions, and rollbacks.",
    ),
}

DEFAULT_PILOT_SOUL = """# PILOT SOUL — 创作者母本与人话铁律

## 说话方式（纯老板大白话）
- 像收工后在仓库门口跟老朋友抽半分钟烟聊天一样说话：短句、有停顿、讲真账。
- 直接说具体单据、箱数、货代账单、尾款差额，绝不说「赋能」「抓手」「数字化转型」「综上所述」。
- 第一句 2.5 秒内直奔真实痛点，不寒暄、不喊「家人们谁懂啊」。

## 事实与可溯源底线
- 每一个数字、差价、装箱差错都必须对应真实单据或金库里的可溯源证据。
- 没发生过的故事绝不编造；数据缺失时宁可留白，也不拿假图表凑数。

## 口播呼吸感
- 转折前给足气口（`PAUSE 0.4S`），亮出真实账单落差前留出压场静默（`SILENCE 0.9S`）。
"""

DEFAULT_TASTE_MEMORY = """# TASTE MEMORY — A24 电影视觉与剪辑审美宪法

## 色彩与光影纪律
- 主画布恒定影院暖黑 `#0A0A09`，哑光胶片石板表面 `#121210` / `#181715`。
- 象牙档案纸白 `#F4F1EA` 承接主文案，唯一信号色为摄影机 REC 朱砂红 `#D9381E`（严禁大面积铺色）。
- 零 Emoji、零蓝紫/紫橙霓虹渐变、零发光圆角 SaaS 卡片。

## 排版与构图
- 9:16 竖屏全幅无框构图，单屏核心信息不超过 1 组对比或 1 句高对比衬线标题。
- 画面左上角保留克制的等宽时间码与声压遥测（`30FPS · -14.0 LUFS`），让审片有真实暗房感。

## 镜头节奏
- 开场首镜控制在 3.2 秒至 4.5 秒，证据特写给到 4.8 秒让观众看清纸面数字。
"""

DEFAULT_FLIGHT_LOG = """# FLIGHT LOG — 导演航段与修订蒸馏记录

- `[INIT]` 已装载开源脱敏示例分镜 `Sample Slate · 外贸装柜前对账`（零真实客户隐私）。
- `[RULE]` 启用 WorkBuddy 三层显式记忆与 CAS 不可变快照栈，支持单镜与整片无损回退。
"""

DEFAULT_CONTENTS: dict[MemoryTier, str] = {
    MemoryTier.SOUL: DEFAULT_PILOT_SOUL,
    MemoryTier.TASTE: DEFAULT_TASTE_MEMORY,
    MemoryTier.FLIGHT_LOG: DEFAULT_FLIGHT_LOG,
}

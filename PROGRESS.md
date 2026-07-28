# MediaPilot v3 — 当前进度快照

**最后更新**：2026-07-28
**main 最新 commit**：`3770201`（filter-repo 56 commits 重写 + force-push 完成，本地/远端一致）
**测试**：`pytest backend/tests 530 passed / 4 skipped / 534 collected`（filter-repo + force-push 后三次复测一致，254-338s）
**前端**：`npm run lint` 0 error，`npm test` 27 passed，`npm run build` 通过

---

## v4 重构战略（2026-07-26 战略讨论定调）

> ⚠️ **重要**：本节记录的是 v4 产品重构方向，**尚未开始实施**。v3 已上线收口（main=e6c47b1），但产品定位需要从「通用新媒体人工具集」演进为「AI 科普博主的自动驾驶系统」，否则在小豆芽（newrank）等全平台玩家面前无差异化。

### 新定位

> **AI 科普博主的自动驾驶系统**——把「日更 5 条短视频」的人工成本压到每天 30 分钟（刷热点 → 选 5 条 → 点发布）。

### 三模板体系

| 模板 | 形态 | 示例 | 出镜 | 制作 | 作用 |
|---|---|---|---|---|---|
| 1 知识科普 | 概念讲解 | "3 分钟理解 RAG" | 不出镜 | 全自动 | 拉新 |
| 2 AI 新闻 | 新闻解读 | "Kimi K3 登顶" | 不出镜 | 全自动 | 留存 |
| 3 AI 应用 | 应用教程 | "用 Codex 搭知识库" | **必须出镜** | 半自动 | **转化** |

模板 1/2 = 工具型内容（不出镜、可规模化）；模板 3 = 人设型内容（出镜、不可规模化 = 护城河）。

### 闭环定义（5 步 / 用户每天 30 分钟）

1. **AI 圈热点搜索**（量子位 / GitHub Trending / HN / arxiv）
2. 展示 10-20 条候选 → 用户选 5 条
3. 系统并行处理：文案（结构化分镜）+ TTS 配音 + 卡片动效 + ffmpeg 合成 + 字幕
4. 视频库排队 5 条 1080p 视频
5. 一键导出 / 多平台上传

### 流水线 A vs B

| | 流水线 A（模板 1/2）| 流水线 B（模板 3）|
|---|---|---|
| 入口 | AI 圈热点自动 | 用户填「案例素材卡」|
| 核心 | AI 文案 + 文生视频全自动 | AI 改写 + 真人出镜 + MediaPilot 智能剪辑|
| 频次 | 每天 5 条 | 每周 1-2 条|
| 目标 | 日更涨粉 | 转化变现|

### Template 3 = 现有 copywriting 的垂直应用

不是新产品，是现有 copywriting 引擎加：
- `mode="experience_to_script"` 入参（话题→文案 升级为 经验→文案）
- AI 赛道专属 prompt（few-shot + 结构化人设）
- persona 绑定 account_id

### 改造工作量（3-4 个月 MVP）

| 模块 | 周期 | 工作性质 |
|---|---|---|
| trending 源切换 | 1-2 周 | scraper 重写 |
| copywriting AI 垂直 prompt + 多模板 | 2-3 周 | 升级 + 新增 |
| 文生视频（TTS + 卡片 + ffmpeg）| 4-6 周 | **全新搭建** |
| 视觉模板库 3-5 套 | 2-3 周 | 设计 + 实现 |
| 一键导出 / 多平台上传 | 2-3 周 | MVP=本地导出，第二阶段=平台 API |

### 对现有功能的影响

| 现有功能 | 在 v4 里的角色 |
|---|---|
| trending 搜索 | **切换源**（→ AI 圈垂直）|
| copywriting 文案 | **升级** prompt + 加垂直模板 |
| shoot_script 脚本 | 用作分镜卡片结构化输出 |
| video_edit 剪辑 | **简化版**（不需 LLM 判断磕巴）|
| media 转写 | ❌ 不需要 |
| 数字人 #7 | **暂缓**（与 v4 重构优先级二选一）|

### 关键决策

- 不重写 copywriting 引擎，只升级 + 加模板
- 不重写产品定位文档（只同步新增）
- 「一键上传」分两阶段：MVP = 本地导出；第二阶段 = 多平台 API
- 视频质量分三阶段：MVP 80 分 → 第二阶段 90 分 → 第三阶段 95 分
- 视觉风格 = 账号护城河（3-5 套预设模板）
- 内容差异化 = 内容护城河（同热点 3 种文案角度，用户选 1）

### 风险/约束

- 平台 API 限制：抖音需创作者认证、视频号最难（微信生态）、小红书/B 站相对开放
- 数据真实性原则仍适用：AI 圈源抓不到就如实 degraded，不可用模板糊弄
- 核心痛点：「做新媒体博主很累」→ 产品要让用户感受到「系统替我工作」

### 详细文档

- 战略决策完整记录：`memory/project_v4_restructure_strategy.md`
- 计划章节：CLAUDE.md 新增「Phase 3 - v4 重构」
- 更新日志：CHANGELOG.md 新增 v4.0.0 条目

---

## Phase 1 / 2 需求清单 — 真实状态

| # | 需求 | 状态 | 备注 |
|---|---|---|---|
| 1 | 全网热点搜索 | ✅ | 真实源只剩百度新闻 + 头条搜索 + 内容参考（微博/知乎/抖音/小红书 scraper 已下线） |
| 2 | 话题订阅与自动推送 | ✅ | |
| 3 | 口播文案生成 | ✅ | + 流式 SSE / reasoning 折叠 |
| 4 | 拍摄脚本生成 | ✅ | + 流式 SSE / 三平台 × 三风格 |
| 5 | 内容关联与追踪 | ✅ | + 跨需求 hot_topic_id 链路 |
| 6 | 音视频转写 | ✅ | |
| 7 | 数字人视频生成 | ⏳ 未开始 | 调研过星云 API（不支持上传自定义照片），阻塞在 3 个产品问题 |
| 8 | 视频剪辑 | ✅ | + 360p preview / 字幕重映射 / 失败退费 / ±0.5s 微调 |

## Phase 3+ 未在路线图但代码已完整的功能（CLAUDE.md 未文档化）

| 模块 | 后端 | 前端 | 状态 |
|---|---|---|---|
| 视频分析 | `api/video.py` | `VideoAnalysisPage.jsx` | ✅ 完整 |
| 数据看板 | `api/analytics.py` | `AnalyticsPage.jsx` | ✅ 完整 |
| AI 助手 + 产品导师 | `api/ai_chat.py` | `AIChat.jsx` | ✅ 完整 |
| 用户偏好 + 人设 | `api/preferences.py` | `SettingsPage.jsx` | ✅ 完整 |
| Agent 智能体 | `api/agent.py` | ❌ 未挂载 | 🟡 后端 only |
| 任务队列 | `api/task_queue.py` | ❌ 未挂载 | 🟡 后端 only（worker 需 Redis） |
| 数据导入/导出 | `services/import_export_service.py` | — | ✅ 被 `/api/v1/trending/export` 端点调用 |
| ~~内容日历~~ | ~~已删除~~ | ~~已删除~~ | ⛔ 2026-07-25 真删（后端 8 端点 + 测试 3 个 + 前端 Context 全栈清理，无 UI 消费者） |

---

## v3 冲刺三大反馈 → 全部交付

| 反馈 | 解决方案 | commit |
|---|---|---|
| AI 生成响应慢 | copywriting + shoot-script SSE 流式 + reasoning 折叠区 | `b7ffbd1` `f34131a` |
| 下载浪费缓存 | 360p preview 视频 + 删除段落时间轴（绿/红 + hover） | `3544422` `48ce671` |
| 热点不稳定 | TTLCache 30min + 失败检测 + baidu 加重 + UI 透明化 | `034a2d1` `48ce671` `3bbf6c9` |
| AI 内容"假数据兜底" | transcribe_engine 不可用 raise RuntimeError；mock 改显式 USE_MOCK_TRANSCRIBE=True | `3bbf6c9` |
| rewrite 500 真 bug | copywriting_service.get_copywriting 缺 def 函数头 | `7b43e82` |

## v3 工程化上线（A→E 五阶段，2026-07-22 完成）

- **Phase A 止血**：VideoEditPage JSX 修复 + CopywritingPage import 修复 + 端口回归 8000/5173 + Vitest 接入
- **Phase B 安全加固**：/ai/configure 加 admin；SSRF 白名单；上传扩展名+大小校验；content/video 模板假数据兜底删除；JWT 过期读 settings
- **Phase C 部署工程化**：Dockerfile 重写；alembic 迁移齐全；`create_all` 仅 DEV_MODE；nginx SSE 反代；CI 硬门禁
- **Phase D 前端产品化**：react-router v7 接入；流式 fetch 补 Bearer；Settings/Analytics/TopicHistory 接入导航；ESLint 168→0 error
- **Phase E 内容工作流**：copywriting `/{id}/versions` 版本链 + 全文端点；脚本从内存落库 `ShootScriptTable`；内容库全文查看 + 在编辑器中打开；钩子/单镜头局部重生；`regenerate-hooks` / `regenerate-shot` + 配额 1/2

---

## 关键文件入口

| 关注点 | 路径 |
|---|---|
| AI 流式核心 | `backend/core/ai_service.py`（`generate_stream` yield 事件对象） |
| 流式 Hook | `web/src/hooks/use-reasoning-stream-request.js` |
| ReasoningToggle | `web/src/components/common/ReasoningToggle.jsx` |
| 流式 SSE 端点 | `backend/api/copywriting.py` + `backend/api/shoot_script.py`（`/generate/stream`） |
| VideoEdit preview | `backend/api/media.py`（`/video-edit/{id}/preview`） + `web/src/components/video-edit/VideoPreviewPlayer.jsx` |
| 时间轴可视化 | `web/src/components/video-edit/TimelineBar.jsx` |
| 热点缓存 + 失败检测 | `backend/scrapers/cache.py` + `backend/core/platform_api.py`（已删 sixtys.py 60s 加重层） |
| 降级 UI | `web/src/pages/insight/HotSearchPage.jsx` + `DegradedNotice` |
| 视频剪辑 v3.1 升级 | `backend/services/video_edit_service.py`（SRT 重映射 / padding / ±0.5s 微调） + `backend/tests/unit/test_video_edit_upgrade.py` |

---

## 测试覆盖现状

- 后端 pytest 目标：553 passed / 4 skipped（CLAUDE.md 2026-07-22 验证数）
- 实际函数统计（grep `def test_`）：542 个 + 5 处 parametrize
- 新增 e2e 单测：`test_security_hardening.py`（31 cases）、`test_video_edit_upgrade.py`（12）、`test_stream_flow.py`（6）、`test_trending_flow.py::TestTrendingV3Fields`（3）、`test_cache.py`（14）
- 前端 vitest：27 passed + `pages.smoke.test.jsx` 页面渲染冒烟

---

## 下次会话切入点

1. **force-push 决策**：filter-repo 已重写 62 个 commit hash（HEAD `5cb6310`），origin remote 已移除，等用户确认是否 push + 重新设置 origin
2. **泄漏 Ark key 作废**：filter-repo 不撤销已发出 key，必须去火山方舟控制台作废 `1a73929c-d549-43e8-b03f-0d6e3e979771`
3. **debug 脚本清理**：`backend/test_tables.py` + `backend/test_trending_real_sources.py`（位置错放在 `backend/` 而非 `backend/tests/`，导致 pytest collection error，filter-repo 未影响，是历史遗留）
4. **数字人**（[[project_phase2_digital_human]]）—— 阻塞在用户回答 3 个产品问题
5. **ARQ 迁移**（media 任务 in-process → 队列）—— 已记入 CLAUDE.md 遗留项

## 完整设计文档

`.claude/plans/synchronous-skipping-lantern.md` —— v3 冲刺实施方案（替代旧的 vivid-gliding-river.md）

## 详细代码-文档差异审计

2026-07-25 一轮审计发现 4 个 P0 严重问题（PROGRESS.md 过期、plan 文件丢失、端点表与代码不符、calendar/import_export 实际未清理）+ 6 个 P1 文档盲区（agent/ai_chat+tutor/analytics/video/preferences+auth/task_queue 6 个功能模块 CLAUDE.md 无章节）+ 5 个 P3 小瑕疵（测试 docstring 错、scrapers 实际只剩 3 源、Phase 1 任务清单与代码脱节、__pycache__ 残留、CHANGELOG 漏 3 commit）。本轮已全部修正或文档化。
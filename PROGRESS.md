# MediaPilot v3 — 当前进度快照

**最后更新**：2026-07-25
**main 最新 commit**：`e6c47b1`（feat(v3): complete production hardening and content workflow upgrades，189 文件 +11k/-8k）
**测试**：`pytest 553 passed / 4 skipped`（CLAUDE.md 2026-07-22 验证数）
**前端**：`npm run lint` 0 error，`npm test` 27 passed，`npm run build` 通过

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
| 内容日历（事件 CRUD） | `api/calendar.py` | `CalendarContext.jsx` | ⚠️ 残留（CLAUDE.md 历史日志说"清理"但未删） |
| 数据导入/导出 | `services/import_export_service.py` | — | ⚠️ 残留（同上） |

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

1. **数字人**（[[project_phase2_digital_human]]）—— 阻塞在用户回答 3 个产品问题
2. **ARQ 迁移**（media 任务 in-process → 队列）—— 已记入 CLAUDE.md 遗留项
3. **内容日历 / 数据导入导出** —— 决定保留并文档化 OR 真删（需用户决策）

## 完整设计文档

`.claude/plans/synchronous-skipping-lantern.md` —— v3 冲刺实施方案（替代旧的 vivid-gliding-river.md）

## 详细代码-文档差异审计

2026-07-25 一轮审计发现 4 个 P0 严重问题（PROGRESS.md 过期、plan 文件丢失、端点表与代码不符、calendar/import_export 实际未清理）+ 6 个 P1 文档盲区（agent/ai_chat+tutor/analytics/video/preferences+auth/task_queue 6 个功能模块 CLAUDE.md 无章节）+ 5 个 P3 小瑕疵（测试 docstring 错、scrapers 实际只剩 3 源、Phase 1 任务清单与代码脱节、__pycache__ 残留、CHANGELOG 漏 3 commit）。本轮已全部修正或文档化。
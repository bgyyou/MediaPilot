# MediaPilot 项目文档

## 项目信息

- **项目名称**: MediaPilot v3
- **项目路径**: `C:\Users\19802\Desktop\ClaudeCodeTest\MediaPilot`
- **当前版本**: v3（重构版本）
- **项目状态**: 开发中 - Phase 1

## 产品定位

新媒体人一站式提效工具——从发现热点到创作内容，全流程自动化。

**核心工作流**:
```
发现热点 → 生成文案/脚本 → 制作视频 → 发布内容
```

---

## Phase 1 开发计划

### 总览

- **周期**: 2周
- **任务数**: 63个
- **总工时**: 189小时

### 需求列表

| # | 需求 | 优先级 | 任务数 | 状态 |
|---|------|--------|--------|------|
| 1 | 全网热点搜索 | P0 | 15 | ✅已完成 |
| 2 | 话题订阅与自动推送 | P1 | 14 | ✅已完成 |
| 3 | 口播文案生成优化 | P0 | 12 | ✅已完成 |
| 4 | 拍摄脚本生成 | P0 | 11 | ✅已完成 |
| 5 | 内容关联与追踪 | P1 | 11 | ✅已完成 |

---

## Phase 2 开发计划（#6/#8 已完成，#7 暂缓）

### 总览

- **周期**: 2周
- **任务数**: 43个
- **总工时**: 140小时

### 需求列表

| # | 需求 | 优先级 | 任务数 | 状态 |
|---|------|--------|--------|------|
| 6 | 音视频转写 | P1 | 14 | ✅已完成 |
| 7 | 数字人视频生成 | P2 | 14 | ⏸️ 暂缓（v4 重构优先级二选一，详见 Phase 3） |
| 8 | 视频剪辑 | P2 | 15 | ✅已完成 |

---

## Phase 3 - v4 重构（2026-07-26 战略定调，**未开始实施**）

> ⚠️ 本章节是 v4 产品重构的**战略定调**，不是开发任务清单。v3 已上线收口（main=e6c47b1），但产品需要从「通用新媒体人工具集」演进为「AI 科普博主的自动驾驶系统」，否则在小豆芽（newrank）等全平台玩家面前无差异化。详见 `PROGRESS.md`「v4 重构战略」章节 + `memory/project_v4_restructure_strategy.md`。

### 产品新定位

> **AI 科普博主的自动驾驶系统**——把「日更 5 条短视频」的人工成本压到每天 30 分钟。

核心用户场景：用户刷 AI 圈热点 → 选 5 条 → 系统自动生成文案 + TTS + 卡片动效 + 字幕 → 一键导出 / 上传。

### 三模板体系（核心）

| 模板 | 形态 | 出镜 | 制作 | 频率 | 作用 |
|---|---|---|---|---|---|
| 1 知识科普 | "3 分钟理解 RAG" | 不出镜 | 全自动 | 高 | 拉新 |
| 2 AI 新闻 | "Kimi K3 登顶" | 不出镜 | 全自动 | 中 | 留存 |
| 3 AI 应用 | "用 Codex 搭知识库" | **必须出镜** | 半自动 | 中 | **转化** |

**关键洞察**：模板 1/2 = 工具型内容（不出镜/可规模化）；模板 3 = 人设型内容（出镜/不可规模化 = 护城河）。

### 闭环定义（5 步 / 用户每天 30 分钟）

1. **AI 圈热点搜索**（量子位 / GitHub Trending / Hacker News / arxiv）
2. 展示 10-20 条候选 → 用户选 5 条
3. 系统并行处理：文案（结构化分镜）+ TTS 配音 + 卡片动效 + ffmpeg 合成 + 字幕
4. 视频库排队 5 条 1080p 视频
5. 一键导出 / 多平台上传

### 流水线 A vs B

**流水线 A**（模板 1/2 全自动）：

```
AI 圈热点 → AI 文案（结构化分镜）→ TTS 配音 → 卡片动效 → ffmpeg 合成 → 一键导出
```

**流水线 B**（模板 3 半自动）：

```
用户填「案例素材卡」→ AI 改写为爆款口播稿 → 真人出镜录制 → MediaPilot 智能剪辑 → 发布
```

### Template 3 = 现有 copywriting 的垂直应用（**重要**）

不是新产品，是现有 copywriting 引擎加：
- `mode="experience_to_script"` 入参（话题→文案 升级为 经验→文案）
- AI 赛道专属 prompt（few-shot + 结构化人设）
- persona 绑定 `account_id`

**结论**：不需要重写 copywriting 引擎，只升级 prompt + 加模板即可。

### 改造工作量（3-4 个月 MVP）

| 模块 | 周期 | 工作性质 |
|---|---|---|
| trending 源切换（→ AI 圈垂直） | 1-2 周 | scraper 重写 |
| copywriting AI 垂直 prompt + 多模板 | 2-3 周 | 升级 + 新增 |
| 文生视频（TTS + 卡片 + ffmpeg）| 4-6 周 | **全新搭建** |
| 视觉模板库 3-5 套 | 2-3 周 | 设计 + 实现 |
| 一键导出 / 多平台上传 | 2-3 周 | MVP=本地导出，第二阶段=平台 API |

### 对现有功能的影响

| 现有功能 | 在 v4 里的角色 |
|---|---|
| trending 搜索（baidu + toutiao） | **切换源**（→ 量子位/GitHub/HN/arxiv）|
| copywriting 文案 | **升级** prompt + 加垂直模板 1/2 |
| shoot_script 脚本 | 用作分镜卡片结构化输出 |
| video_edit 剪辑 | **简化版**（不需 LLM 判断磕巴）|
| media 转写 | ❌ 不需要 |
| 数字人 #7 | **暂缓**（v4 不需要不出镜的内容） |

### 关键决策记录

- **不重写 copywriting 引擎**，只升级 + 加模板
- **不重写产品定位文档**，只在 PROGRESS/CLAUDE/CHANGELOG 同步新增
- **「一键上传」分两阶段**：MVP = 本地导出；第二阶段 = 多平台 API
- **视频质量分三阶段**：MVP 80 分（TTS+卡片+字幕）→ 第二阶段 90 分（Manim/AI 视频片段）→ 第三阶段 95 分（用户素材混剪）
- **视觉风格 = 账号护城河**：3-5 套预设模板（科技蓝/极简白/活泼橙/暗色赛博），用户选一套作为账号视觉身份
- **内容差异化 = 内容护城河**：同热点 3 种文案角度（事实/解读/对比），用户选 1 个

### 风险/约束

- **平台 API 限制**：抖音需创作者认证、视频号最难（微信生态）、小红书/B 站相对开放
- **数据真实性原则仍适用**：AI 圈源抓不到就如实 degraded，**不能**用「AI 大事盘点」模板糊弄
- **核心痛点**：「做新媒体博主很累」→ 产品要让用户感受到「系统替我工作」

### 优先级切入点

1. **热点源切换**（1-2 周可开工）→ 验证「AI 圈垂直定位」是否成立
2. **文案多模板 + 案例素材卡设计** → Template 3 的核心
3. **文生视频 MVP**（TTS + 卡片 + ffmpeg）→ 真正的增量开发
4. **视觉模板库设计** → 区分「自动化内容」和「个人化账号」的核心

---

---

## 已完成任务：需求 2 - 话题订阅与自动推送 ✅

### 功能说明

用户订阅感兴趣的话题，系统按频率（每日 / 每 3 天）定时扫描全网热点，把新热点作为推送记录入库，用户在订阅页查看未读推送。

三件事：

1. **订阅管理** — 创建/更新/暂停/恢复/删除订阅，按用户隔离
2. **推送记录** — 调度器为到期订阅创建推送记录，用户查看/标记已读
3. **调度器** — 每日 08:00 扫描到期订阅（`next_push_at <= now`），调热点搜索，写推送记录，推进下次推送时间

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/subscriptions` | 订阅列表 |
| POST | `/api/v1/subscriptions` | 创建（扣配额、拒绝重复话题） |
| PUT | `/api/v1/subscriptions/{id}` | 更新（话题/描述/频率/状态） |
| DELETE | `/api/v1/subscriptions/{id}` | 删除 |
| POST | `/api/v1/subscriptions/{id}/pause` | 暂停 |
| POST | `/api/v1/subscriptions/{id}/resume` | 恢复 |
| GET | `/api/v1/subscriptions/push/records` | 推送记录（支持 unread_only） |
| POST | `/api/v1/subscriptions/push/records/{id}/read` | 标记已读 |
| GET | `/api/v1/subscriptions/push/unread-count` | 未读数 |
| GET | `/api/v1/subscriptions/health` | 健康检查 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-029 | 设计订阅数据模型（SubscriptionTable + PushRecordTable） | 后端 | ✅已完成 |
| BE-030 | 实现订阅 CRUD API | 后端 | ✅已完成 |
| BE-031 | 实现暂停/恢复 API | 后端 | ✅已完成 |
| BE-032 | 实现推送记录读取/标记已读 API | 后端 | ✅已完成 |
| BE-033 | 实现调度器（定时扫描到期订阅 + 推送） | 后端 | ✅已完成 |
| BE-034 | 推送时调热点搜索服务（复用需求 1） | 后端 | ✅已完成 |
| BE-035 | next_push_at 自动推进（按频率） | 后端 | ✅已完成 |
| FE-022 | 设计订阅页面 | 前端 | ✅已完成 |
| FE-023 | 实现订阅 CRUD 交互 | 前端 | ✅已完成 |
| FE-024 | 实现推送记录展示（未读数 badge） | 前端 | ✅已完成 |
| FE-025 | 热点搜索页"前往订阅"跳转 | 前端 | ✅已完成 |
| FE-026 | 订阅页"使用此内容生成口播文案"反向跳转 | 前端 | ✅已完成 |
| QA-015 | e2e 测试（订阅完整流程 + 推送调度） | 测试 | ✅已完成 |
| QA-016 | 用户隔离测试（A 看不到 B 的订阅/推送） | 测试 | ✅已完成 |

### 测试覆盖

`backend/tests/e2e/test_subscription_flow.py` — 22 tests，覆盖：
- 订阅 CRUD + 配额扣减 + 重复话题拒绝 + 用户隔离
- 暂停/恢复 + 默认列表不显示暂停项
- 推送记录读取 + 标记已读 + 未读数 + unread_only 筛选
- 调度器：到期订阅触发推送、推进 next_push_at；无热点不崩溃；未到期不推送

### 过程中修复的 Bug

1. **DELETE/pause/resume/mark_read 找不到时返 400 而非 404**：服务层抛 `ValueError("订阅不存在")`，API 笼统映射成 400。修复：抽 `_map_value_error` 按 message 文案区分 404（"不存在"）/ 403（"无权"）/ 400
2. **`PersonaRepository` 同微秒排序失败**：测试在 1 微秒内连续 create+update，`last_used_at` 全相等，无法区分"最近用过"。之前用 `desc(id)` 反而让最新创建的排前面（语义错）。修复：回滚 `desc(id)`，测试加 `time.sleep(0.01)` 推进时间——这是测试环境的人为快速操作问题，不是产品 bug

---

## 已完成任务：需求 6 - 音视频转写 ✅

### 功能说明

用户上传音视频文件 → 后台异步转写 → 轮询任务状态 → 拿到逐字稿 + 大纲。文件走 Whisper 本地/火山引擎转写，实时模式走浏览器 SpeechRecognition。前端页 `TranscriptionPage.jsx` 接入真实 API（upload + 轮询）替换了原来的 mock。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/media/upload` | 上传音视频 → 返回 task_id |
| GET | `/api/v1/media/task/{task_id}` | 轮询任务状态/结果 |

> 注：本模块没有 `/health` 端点（依赖 `GET /health` 总入口检查 DB + Redis + AI + transcribe）。

### 配额

- `transcribe_video` = 10 / 次

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-036 | 设计转写任务数据模型 | 后端 | ✅已完成 |
| BE-037 | 实现上传 + 异步转写 | 后端 | ✅已完成 |
| BE-038 | 实现转写引擎（Whisper / 火山） | 后端 | ✅已完成 |
| BE-039 | 实现配额扣减 | 后端 | ✅已完成 |
| FE-027 | 设计转写页面 | 前端 | ✅已完成 |
| FE-028 | 实现文件上传 + 轮询 | 前端 | ✅已完成 |
| FE-029 | 实现结果展示（时间戳/大纲） | 前端 | ✅已完成 |
| FE-030 | 实时转写（SpeechRecognition） | 前端 | ✅已完成 |
| QA-017 | 单元测试（转写逻辑） | 测试 | ✅已完成 |
| QA-018 | e2e 测试（完整流程） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/unit/test_video_edit_service.py` — 共用 service 测试
- `backend/tests/e2e/test_media_flow.py` — 7 cases，覆盖：上传返 task_id、轮询、404、401、配额扣减

### 过程中修复的 Bug

1. **conftest 的 db_session 没重定向到测试内存引擎**：后台异步任务自建 session 写向生产库，TestClient 内存库永远读不到任务结果。修复：把 `media_service.SessionLocal` 重定向到测试引擎，媒体集成测试改轮询后现可确定性完成

---

## 已完成任务：需求 5 - 内容关联与追踪 ✅

### 功能说明

把"散落的内容"用「热点」这条主线串起来，让需求 1/3/4 的产出可追溯、可复盘。

三件事：

1. **内容库** — 文案/脚本生成时自动登记入库（user_id / content_type / hot_topic_id / is_processed）
2. **热点→内容反查** — 给一条 hot_topic_id，返回它催生的所有文案和脚本
3. **话题趋势历史** — 每条热点按时间累积热度记录，可看曲线判断涨跌

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/content-library/contents` | 内容列表（筛选 type/processed/hot_topic） |
| POST | `/api/v1/content-library/contents` | 显式创建（一般由生成端点自动调） |
| GET | `/api/v1/content-library/contents/{id}` | 详情 |
| PUT | `/api/v1/content-library/contents/{id}` | 更新 |
| DELETE | `/api/v1/content-library/contents/{id}` | 删除 |
| POST | `/api/v1/content-library/contents/{id}/process` | 标记已用 |
| GET | `/api/v1/content-library/hot-topic/{hot_topic_id}/contents` | 热点反查 |
| POST | `/api/v1/content-library/topic-history` | 话题历史趋势 |
| GET | `/api/v1/content-library/health` | 健康检查 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-023 | 设计内容库数据模型（ContentTable + HotTopicTrendTable） | 后端 | ✅已完成 |
| BE-024 | 实现内容库 CRUD API | 后端 | ✅已完成 |
| BE-025 | 实现热点反查 API（hot_topic_id → contents） | 后端 | ✅已完成 |
| BE-026 | 实现话题趋势历史 API | 后端 | ✅已完成 |
| BE-027 | 文案/脚本生成时自动入库（关联热点 ID） | 后端 | ✅已完成 |
| BE-028 | 用户隔离（不同用户看不到对方内容） | 后端 | ✅已完成 |
| FE-019 | 设计内容库页面 | 前端 | ✅已完成 |
| FE-020 | 实现内容列表 + 筛选 | 前端 | ✅已完成 |
| FE-021 | 实现话题历史趋势页 | 前端 | ✅已完成 |
| QA-013 | 单元测试（仓库层） | 测试 | ✅已完成 |
| QA-014 | e2e 测试（完整流程 + 跨需求集成） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/unit/test_content_tracking.py` — 23 tests，覆盖 ContentLibraryRepository 和 HotTopicTrendRepository 全部方法
- `backend/tests/e2e/test_content_library_flow.py` — 22 tests，覆盖 9 端点 + 用户隔离 + 跨需求集成（copywriting/shoot_script 入库后能反查到）

### 过程中修复的 Bug

1. **`ensure_dev_user` 导致用户隔离失效**：content_library 8 个端点用 `ensure_dev_user(db)` → 永远返回同一个 dev user（username="dev"），所有用户共享一个内容库。修复：全部改为 `Depends(get_current_user)`，按 JWT 用户隔离
2. **DELETE / process 找不到内容时返 400 而非 404**：服务层抛 `ValueError("内容不存在")`，API 笼统映射成 400 INVALID_INPUT。修复：API 检查 message 区分"不存在"→404、"无权"→403、其余→400
3. **PersonaRepository 同秒排序不确定**：SQLite datetime 默认秒级精度，4 个操作同秒完成时 `last_used_at` 全相等，排序靠 id 兜底，LRU 顺序错乱。修复：`order_by` 加 `desc(id)` 二级排序
4. **测试债**：`test_content_tracking.py` 三处脱节——import 路径错（`content_repo` → `content_library_repo`）、参数名错（`content_id=` → `content_uuid=`）、方法名不存在（`get_by_topic_id` → `get_topic_trends`）

---

## 已完成任务：需求 8 - 视频剪辑 ✅

### 功能说明

用户上传口播视频 → 后台异步转写 + LLM 智能识别磕巴片段 → FFmpeg 剪切 → 输出干净视频 + 字幕。LLM 智能判断哪些是无效片段（不会粗暴删"然后/这个"），分 3 档强度（轻柔/标准/强力）。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/media/video-edit/upload` | 上传视频 + 剪辑配置（强度） → 返 task_id |
| GET | `/api/v1/media/video-edit/task/{task_id}` | 轮询任务状态 |
| GET | `/api/v1/media/video-edit/{task_id}/segments` | 片段详情（保留/删除列表） |
| GET | `/api/v1/media/video-edit/{task_id}/download/{video\|subtitle}` | 下载原画质 |
| GET | `/api/v1/media/video-edit/{task_id}/preview` | 360p 预览（先看再下） |

### 配额

- `video_edit` = 15 / 分钟视频

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-040 | 设计视频剪辑数据模型（VideoEditTaskTable） | 后端 | ✅已完成 |
| BE-041 | 实现上传 + 异步处理（转写 + LLM 判断） | 后端 | ✅已完成 |
| BE-042 | 实现 LLM 智能判断（句级/词级双轨） | 后端 | ✅已完成 |
| BE-043 | 实现 FFmpeg 剪切 + 预览 + 字幕生成 | 后端 | ✅已完成 |
| BE-044 | 实现下载（视频/字幕） | 后端 | ✅已完成 |
| BE-045 | 实现配额扣减（按分钟） | 后端 | ✅已完成 |
| FE-031 | 设计 AI 剪辑页面 | 前端 | ✅已完成 |
| FE-032 | 实现上传 + 进度条 + 3档强度 | 前端 | ✅已完成 |
| FE-033 | 实现预览播放器 + 时间轴可视化 | 前端 | ✅已完成 |
| FE-034 | 实现统计卡片 + 删除片段列表 | 前端 | ✅已完成 |
| FE-035 | 实现下载（视频/字幕） | 前端 | ✅已完成 |
| QA-019 | 单元测试（剪辑服务逻辑） | 测试 | ✅已完成 |
| QA-020 | e2e 测试（完整流程 + 用户隔离） | 测试 | ✅已完成 |
| QA-021 | 跨模块集成（与转写/AI 复用） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/unit/test_video_edit_service.py` — 16 cases，覆盖配置/转写/检测/FFmpeg 全链路
- `backend/tests/e2e/test_video_edit_flow.py` — 16 cases，覆盖：上传、轮询、片段、下载、预览、配额、404、用户隔离

### 过程中修复的 Bug

1. **同步 session 写向生产库**：同 #6 修复点
2. **AI 不可用时回退"假数据"**：违规"数据真实性原则"，已修

---

## 已完成任务：需求 4 - 拍摄脚本生成 ✅

### 功能说明

生成视频拍摄脚本，支持三平台 × 三风格矩阵：

- **平台**：抖音（60s 竖屏 5 镜头）/ 小红书（3min 竖屏 8 镜头）/ B 站（5-10min 横屏 15 镜头）
- **风格**：energetic 激情热血 / relaxed 轻松幽默 / professional 专业分析
- **输出**：标题 + 钩子 + 分镜头脚本（编号/时长/画面/台词/场景/运镜）+ 行动号召 + 标签

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/shoot-script/generate` | 生成拍摄脚本 |
| GET | `/api/v1/shoot-script/{script_id}` | 获取已生成脚本 |
| POST | `/api/v1/shoot-script/export` | 导出（json/txt/csv） |
| GET | `/api/v1/shoot-script/health` | 健康检查 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| FE-015 | 设计拍摄脚本生成页面 | 前端 | ✅已完成 |
| FE-016 | 实现平台/风格选择组件 | 前端 | ✅已完成 |
| FE-017 | 实现分镜头展示与导出 | 前端 | ✅已完成 |
| FE-018 | 与内容库关联保存 | 前端 | ✅已完成 |
| BE-019 | 设计拍摄脚本数据模型 | 后端 | ✅已完成 |
| BE-020 | 实现脚本生成 API（三平台三风格） | 后端 | ✅已完成 |
| BE-021 | 实现脚本导出 API（json/txt/csv） | 后端 | ✅已完成 |
| BE-022 | 脚本与内容库关联 | 后端 | ✅已完成 |
| QA-010 | 单元测试（脚本生成逻辑） | 测试 | ✅已完成 |
| QA-011 | 集成测试（脚本生成 API） | 测试 | ✅已完成 |
| QA-012 | 端到端测试（完整脚本生成流程） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/unit/test_shoot_script_service.py` — 24 tests，覆盖 `_get_platform_config` / `_build_prompt` / `_mock_generate` / `_parse_ai_result` / `_calculate_duration`
- `backend/tests/e2e/test_shoot_script_flow.py` — 24 tests，覆盖三平台×三风格生成、按 ID 查询、三格式导出、配额扣减、健康检查

### 过程中修复的 Bug

1. **路由顺序错误**：`/health` 定义在 `/{script_id}` 之后被吞掉 → 404。修复：`/health` 上移至首位
2. **`_parse_ai_result` 镜头号解析 bug**：`"".join([c for c in line if c.isdigit()])` 会把 `镜头1 [时长：0:00-0:08]` 中的 `1000008` 当作 shot_number。修复：只取"镜头"后连续数字段；并兼容内联 `[时长：x:xx]`
3. **`Shot` 缺 `duration` 时响应 400**：AI 输出未含时长字段导致 `ShootScriptResponse` 校验失败。修复：在解析收尾处 `_flush()` 补默认 `duration` / `visual_description`
4. **JSON 导出 `datetime` 序列化崩溃**：`json.dumps(model_dump())` 不处理 datetime。修复：改用 `model_dump_json(indent=2)`
5. **`/generate` 误用 `ensure_dev_user`**：扣的是 dev user 的配额而非 JWT 用户的，与 copywriting 不一致。修复：改用 `get_current_user` 依赖

---

## 已完成任务：需求 3 - 口播文案生成 ✅

### 功能说明

生成口播文案，支持三种模式：
1. **从0到1**：用户输入话题 + 人设 → 生成口播文案
2. **热点框架**：热点介绍/总结 + 人设 → 生成口播文案
3. **改写**：复制文案 + 人设 → 洗稿重写

### 功能特性

- **人设系统**：存储用户最近3次输入的人设用于快捷选取
- **再改改功能**：点击选项 - 更口语化、加情绪、加观点
- **输出格式**：标题 + 钩子 + 文案（工整格式）

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| FE-010 | 设计口播文案生成页面 | 前端 | ✅已完成 |
| FE-011 | 实现人设输入组件（含快捷选取） | 前端 | ✅已完成 |
| FE-012 | 实现三种模式切换 | 前端 | ✅已完成 |
| FE-013 | 实现"再改改"功能 | 前端 | ✅已完成 |
| FE-014 | 在热点搜索添加跳转提示 | 前端 | ✅已完成 |
| BE-015 | 设计人设存储数据模型 | 后端 | ✅已完成 |
| BE-016 | 实现口播文案生成 API | 后端 | ✅已完成 |
| BE-017 | 实现文案改写 API | 后端 | ✅已完成 |
| BE-018 | 实现AI文案参考爬虫（微博/百度/知乎） | 后端 | ✅已完成 |
| QA-007 | 单元测试（文案生成逻辑） | 测试 | ✅已完成 |
| QA-008 | 集成测试（文案生成 API） | 测试 | ✅已完成 |
| QA-009 | 端到端测试（完整文案生成流程） | 测试 | ✅已完成 |

---

## 需求 1 - 全网热点搜索 ✅

### 功能说明

按关键词搜索全网热点新闻，支持时间范围筛选，返回 10 条热点，每条带摘要、热度指标和趋势方向。数据源：百度新闻、微博热搜、知乎热榜、抖音热榜、小红书等，使用网页抓取不依赖付费 API。

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| FE-001 | 设计新的热点搜索页面 | 前端 | ✅已完成 |
| FE-002 | 实现热点列表展示组件 | 前端 | ✅已完成 |
| FE-003 | 实现时间范围选择器 | 前端 | ✅已完成 |
| FE-004 | 实现热度指标和趋势展示 | 前端 | ✅已完成 |
| BE-001 | 设计热点数据结构 | 后端 | ✅已完成 |
| BE-002 | 实现百度新闻搜索爬虫 | 后端 | ✅已上线 |
| BE-002b | 实现头条搜索爬虫 | 后端 | ✅已上线 |
| BE-002c | 实现内容参考爬虫（小红书/B站/知乎真实内容拉取） | 后端 | ✅已上线 |
| BE-003~006 | 实现微博/知乎/抖音/小红书趋势爬虫 | 后端 | ⛔ **已下线**（v3 工程化阶段清理，原因：反爬与数据真实性原则——这些源抓不到时宁可降级，不回退假数据。当前热点搜索仅走百度/头条 + 内容参考） |
| BE-007 | 实现数据聚合与去重逻辑 | 后端 | ✅已完成 |
| BE-007 | 实现数据聚合与去重逻辑 | 后端 | ✅已完成 |
| BE-008 | 实现热点搜索API (POST /api/v1/trending/search) | 后端 | ✅已完成 |
| QA-001 | 单元测试（爬虫解析逻辑） | 测试 | ✅已完成 |
| QA-002 | 集成测试（搜索 API） | 测试 | ✅已完成 |
| QA-003 | 端到端测试（完整搜索流程） | 测试 | ✅已完成 |

> 注：BE-002~006 历史标"已完成"——微博/知乎/抖音/小红书四个 scraper 在 2026-07-22 工程化阶段全栈下线，**仅百度新闻 + 头条搜索 + 内容参考三个真实源**在用。原因：反爬与数据真实性原则——抓不到时宁可降级，不回退假数据。TaskList 状态已对应更新为 ⛔ 已下线。

---

## 已完成任务：需求 9 - 视频分析 ✅

### 功能说明

输入 B 站/抖音视频链接 → 抓元信息（标题/作者/播放/点赞/弹幕）+ 逐字稿 → 一键改写为新文案。视频元信息走 Playwright（小红书走 `core/xhs_playwright.py`，其他平台走通用视频抓取）；逐字稿复用需求 6 的转写服务。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/video/fetch` | 抓视频元信息（标题/作者/统计） |
| POST | `/api/v1/video/transcript` | 拿逐字稿（复用转写服务） |
| POST | `/api/v1/video/rewrite` | 基于逐字稿改写为新文案 |
| GET | `/api/v1/video/proxy-image` | SSRF 白名单图片代理（B 站图床域名） |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-050 | 设计视频元信息数据模型 | 后端 | ✅已完成 |
| BE-051 | 实现 B 站/抖音视频抓取（Playwright） | 后端 | ✅已完成 |
| BE-052 | 小红书视频解析（`core/xhs_playwright.py`，应对 X-S/X-T 加密签名） | 后端 | ✅已完成 |
| BE-053 | 实现视频改写（复用转写 + copywriting rewrite 链路） | 后端 | ✅已完成 |
| BE-054 | 图片代理 SSRF 白名单 | 后端 | ✅已完成（仅 B 站图床域名放行） |
| FE-040 | 设计视频分析页面 | 前端 | ✅已完成 |
| FE-041 | 实现链接输入 + 元信息展示 | 前端 | ✅已完成 |
| FE-042 | 实现逐字稿 + 改写 CTA | 前端 | ✅已完成 |
| QA-022 | 单元测试（视频解析逻辑） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/e2e/test_video_edit_flow.py` 间接覆盖（视频分析改写链路）
- `backend/tests/unit/test_video_edit_service.py` 部分覆盖（共用转写引擎）

---

## 已完成任务：需求 10 - 数据看板 ✅

### 功能说明

按时间范围（7/30/90 天）聚合用户的内容产出（口播文案 / 拍摄脚本 / 转写 / 剪辑），返回数据看板（按类型分布 + 按热点来源分布 + 趋势线）。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/analytics/dashboard` | 数据看板（按时间范围聚合） |
| GET | `/api/v1/analytics/health` | 健康检查 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-060 | 设计数据看板聚合查询 | 后端 | ✅已完成 |
| BE-061 | 实现 dashboard 接口（按类型/热点分组） | 后端 | ✅已完成 |
| FE-050 | 设计数据看板页面 | 前端 | ✅已完成 |
| FE-051 | 时间范围切换 + 数据可视化 | 前端 | ✅已完成 |
| QA-025 | e2e 测试（看板聚合正确性） | 测试 | ✅已完成 |

### 测试覆盖

`backend/tests/e2e/test_analytics_flow.py` — 覆盖按时间范围聚合、按类型分布

---

## 已完成任务：需求 11 - AI 助手 + 产品导师 ✅

### 功能说明

两件事：

1. **AI Chat** — 多轮对话，流式 SSE 响应。复用 copywriting 的流式协议（reasoning_content 透传）
2. **产品导师 (Tutor)** — 用户提问产品使用问题，先用 FAQ 关键词命中（无需 LLM 兜底），命中失败再走 AI 流式兜底。零成本优先

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/ai/chat` | AI 多轮对话（非流式） |
| POST | `/api/v1/ai/stream` | AI 流式 SSE 对话 |
| POST | `/api/v1/ai/tutor` | 产品导师问答（FAQ 优先 + AI 兜底） |
| GET | `/api/v1/ai/tutor/faqs` | FAQ 关键词列表 |
| POST | `/api/v1/ai/configure` | 配置 AI provider（admin only） |
| POST | `/api/v1/ai/summary` | 内容摘要（视频/文章） |
| POST | `/api/v1/ai/article/content` | 文章正文抓取 + 摘要 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-070 | 设计 AI Chat 会话数据模型 | 后端 | ✅已完成 |
| BE-071 | 实现 AI 流式对话（reasoning_content 透传） | 后端 | ✅已完成 |
| BE-072 | 设计产品导师 FAQ 库 | 后端 | ✅已完成 |
| BE-073 | 实现 FAQ 关键词匹配 + AI 兜底 | 后端 | ✅已完成 |
| BE-074 | 实现 AI provider 配置接口（admin） | 后端 | ✅已完成 |
| BE-075 | 实现内容摘要 + 文章正文抓取 | 后端 | ✅已完成 |
| FE-060 | 设计 AI Chat 组件 | 前端 | ✅已完成 |
| FE-061 | 实现流式对话 UI + reasoning 折叠 | 前端 | ✅已完成 |
| QA-030 | e2e 测试（chat + tutor） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/e2e/test_tutor_flow.py` — FAQ 命中 / AI 兜底 / 401 / 流式
- `backend/tests/e2e/test_security_hardening.py` — `/ai/configure` 需 admin

---

## 已完成任务：需求 12 - 用户偏好与认证 ✅

### 功能说明

两件事合一（共享数据层）：

1. **认证 + 配额** — register / login / refresh / me / quota / recharge；admin 路由（users / admin recharge / cleanup-tokens）
2. **用户偏好与人设** — 存储用户最近使用的 3 个人设（persona）用于快捷选取；通用偏好（语言/主题/通知）

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/auth/register` | 注册 |
| POST | `/api/v1/auth/login` | 登录 → access + refresh |
| POST | `/api/v1/auth/refresh` | 刷新 access token |
| POST | `/api/v1/auth/logout` | 登出（撤销 refresh） |
| GET | `/api/v1/auth/me` | 当前用户信息 |
| GET | `/api/v1/auth/quota` | 配额余额 |
| POST | `/api/v1/auth/recharge` | 配额充值（普通用户） |
| POST | `/api/v1/auth/admin/recharge` | 配额充值（admin） |
| GET | `/api/v1/auth/admin/users` | 用户列表（admin） |
| POST | `/api/v1/auth/admin/cleanup-tokens` | 清理过期 token（admin） |
| GET | `/api/v1/user/preferences` | 读偏好 |
| PUT | `/api/v1/user/preferences` | 写偏好 |
| GET | `/api/v1/user/preferences/personas` | 读最近 3 个人设 |
| POST | `/api/v1/user/preferences/personas` | 加人设 |
| DELETE | `/api/v1/user/preferences/personas/{id}` | 删人设 |

### 配额扣减规则

见 `backend/services/auth_service.py::QUOTA_COSTS`：trending_search / generate_copywriting / generate_shoot_script / transcribe_video / video_edit / search_competitors（已删）/ export_* 等

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-080 | 设计 User / Token 数据模型 | 后端 | ✅已完成 |
| BE-081 | 实现 register / login / refresh / me / quota | 后端 | ✅已完成 |
| BE-082 | 实现配额扣减与充值（含 admin） | 后端 | ✅已完成 |
| BE-083 | 实现 admin 路由（users / cleanup-tokens） | 后端 | ✅已完成 |
| BE-084 | 设计 Preferences / Persona 数据模型 | 后端 | ✅已完成 |
| BE-085 | 实现偏好 CRUD + 最近人设（最多 3 个） | 后端 | ✅已完成 |
| FE-070 | 设计登录页 | 前端 | ✅已完成 |
| FE-071 | 设计设置页（偏好 + 人设 + 配额） | 前端 | ✅已完成 |
| FE-072 | Header 配额徽章 + 触发充值 | 前端 | ✅已完成 |
| QA-035 | 单元测试（认证 + 配额扣减） | 测试 | ✅已完成 |
| QA-036 | e2e 测试（JWT refresh / 用户隔离） | 测试 | ✅已完成 |

### 测试覆盖

- `backend/tests/unit/test_auth_service.py`（23 cases）— 配额扣减/退费/防越权
- `backend/tests/integration/test_e2e_jwt_refresh.py`（24 cases）— refresh 流转
- `backend/tests/integration/test_e2e_auth_integration.py` — register/login 集成
- `backend/tests/e2e/test_preferences_flow.py` — 偏好 + 人设 CRUD
- `backend/tests/unit/test_persona_repo.py` — 人设 LRU 排序

---

## 已完成任务：需求 13 - Agent 智能体 ✅（后端，前端未挂载）

### 功能说明

Tool-use 风格的 agent：接收用户任务描述，自动选择可用工具（搜索/生成/转写）执行，支持流式输出中间步骤。后端 `/agent/run`（同步） + `/agent/stream`（SSE） + `/agent/tools`（可用工具清单）。

> 前端未做独立页面。CLI 调试或后续接入用。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/agent/run` | 同步跑 agent 任务 |
| GET | `/api/v1/agent/stream` | 流式跑 agent（看中间步骤） |
| GET | `/api/v1/agent/tools` | 可用工具清单 |

### 任务清单

| ID | 任务 | 负责人 | 状态 |
|----|------|--------|------|
| BE-090 | 设计 agent executor + 工具注册中心 | 后端 | ✅已完成 |
| BE-091 | 实现 run / stream / tools 端点 | 后端 | ✅已完成 |

### CLI 调用示例

后端服务地址：`http://localhost:8000`（统一 8000 端口，详见 §端口配置）。所有 agent 端点均需 JWT 认证。

```bash
# 0. 登录拿 token（首次调用前）
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"<your_user>","password":"<your_pwd>"}' | jq -r .data.access_token)

# 1) 列出可用工具（GET，无需 body）
curl -s -H "Authorization: Bearer $TOKEN" \
  http://localhost:8000/api/v1/agent/tools

# 2) 同步跑任务（POST，请求体字段为 message 而非 task）
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"搜索最近的 AI 热点并生成 3 条文案","max_iterations":5}' \
  http://localhost:8000/api/v1/agent/run

# 3) 流式跑任务（GET，SSE 格式；每步推送一条 event）
#    event 类型: tools → thought → action → observation → answer
curl -N -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/v1/agent/stream?message=搜索最近的AI热点"
```

# 注：当前无前端 UI，使用 CLI / curl 调用

---

## 已完成任务：需求 14 - 任务队列 ✅（后端，需 Redis）

### 功能说明

基于 ARQ 的异步任务队列。Redis 7+ 必填（worker 通过 `arq backend.worker.Worker` 注册）。`/queue/health` 在 `main.py:415` 直接挂载（非 router）。

### 端点

| 方法 | 路径 | 用途 |
|------|------|------|
| POST | `/api/v1/tasks/submit` | 提交异步任务（生成转写 / 热点搜索） |
| GET | `/api/v1/tasks/{task_id}` | 查任务状态 |
| GET | `/api/v1/tasks/history` | 任务历史 |
| GET | `/queue/health` | 队列健康（main.py 直挂） |

### Worker 注册函数

- `generate_copywriting_job`
- `search_trending_job`
- （其他任务按需注册）

### CLI 调用示例

Redis 7+ 必填；Worker 通过 `arq backend.worker.Worker` 启动。所有任务端点（除 `/queue/health`）需 JWT 认证。

```bash
# 1) 提交任务（POST；请求体字段为 task_type 而非 type）
#    task_type 取值: generate_copywriting | search_trending
#    - generate_copywriting: params 需含 mode/persona + topic|hotspot_content|original_text
#    - search_trending:      params 需含 keyword/platforms/days
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
        "task_type":"generate_copywriting",
        "params":{"mode":"from_scratch","persona":"AI 科普博主","topic":"RAG 入门"}
      }' \
  http://localhost:8000/api/v1/tasks/submit
# 立即返回: {"data":{"task_id":"<uuid>","status":"pending"}, ...}

# 2) 查任务状态（GET；按 task_id 轮询）
curl -s -H "Authorization: Bearer $TOKEN" \
  http://localhost:8000/api/v1/tasks/<task_id>
# 状态: pending | processing | completed | failed
# completed 时: response_data.data 含任务结果；failed 时: response_data.error 含原因

# 3) 任务历史（GET；分页 page/size）
curl -s -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/v1/tasks/history?page=1&size=20"

# 4) 队列健康（GET，无需认证；Redis ping + 注册的 worker 函数列表）
curl -s http://localhost:8000/queue/health
# 返: {"status":"ok","redis":"connected","registered_functions":[...], ...}
#     或 {"status":"down","redis":"disconnected",...}（Redis 未起时）
```

# 注：当前无前端 UI，使用 CLI / curl 调用

---

## 已完成任务：需求 16 - 数据导入/导出 ✅

### 功能说明

数据导入/导出服务，被  端点（CSV/Excel 导出热点搜索结果）实际使用。Excel 导出走 ，CSV 走 。

> 2026-07-25 审计时曾被误标为「残留」，经核实实际是活功能（trending export 直接调用 ）。

### 端点（实际使用）

| 方法 | 路径 | 用途 |
|------|------|------|
| GET |  | 导出热点搜索结果（CSV/Excel） |

### 测试覆盖

`backend/tests/unit/test_import_export_service.py`（13 cases）

---

## 技术栈

| 层 | 技术 |
|---|------|
| 前端 | React 19 + Vite + Tailwind CSS |
| 后端 | FastAPI + SQLAlchemy + Pydantic v2 |
| AI | 火山引擎 Ark API |
| 数字人 | 火山引擎 API |
| 语音转写 | Whisper 本地 / 火山引擎 |
| 视频剪辑 | FFmpeg |
| 热点搜索 | 网页抓取（百度新闻、微博、知乎等） |
| 数据库 | SQLite（开发）/ PostgreSQL（生产） |
| 认证 | JWT（access_token + refresh_token） |

---

## 项目路径

- 后端: `backend/`
- 前端: `web/src/`
- 数据库: `mediapilot.db`

---

## 端口配置

**统一端口规范，严禁修改**：

| 服务 | 端口 | 配置位置 |
|------|------|----------|
| 前端开发服务器 | 5173 | `web/vite.config.ts` |
| 后端 API 服务 | 8000 | `backend/main.py` |
| 前端代理目标 | 8000 | `web/vite.config.ts` |

**测试链接**：
- 前端热点搜索: `http://localhost:5173/trending`
- 后端 API: `http://localhost:8000/api/v1/`

---

## 更新日志

### 2026-07-25 文档-代码同步审计 + v3 上线收口

- **代码 vs MD 差异审计**：PROGRESS.md / CLAUDE.md / CHANGELOG.md 三份文档系统性偏离代码现实（PROGRESS.md 标 main=69dfa32，实际 e6c47b1；CLAUDE.md 端点表 `/media/health` 不存在；calendar/import_export 实际未被清理；6 大功能模块无对应章节）
- **PROGRESS.md 全文重写**：对齐 e6c47b1 + 553 passed / 4 skip；引用 plan 文件从 `vivid-gliding-river.md`（丢失）改为实际存在的 `synchronous-skipping-lantern.md`
- **CLAUDE.md 端点表修正**：删不存在的 `/api/v1/media/health`；需求 1 BE-002~006 拆为「在线源 (baidu/toutiao/content_reference)」+「已下线源 (weibo/zhihu/douyin/xiaohongshu)」
- **CLAUDE.md 新增 8 个章节**：需求 9 视频分析 / 10 数据看板 / 11 AI 助手+产品导师 / 12 用户偏好与认证 / 13 Agent 智能体 / 14 任务队列 / 15 内容日历（残留） / 16 数据导入导出（残留）——前 6 个未文档化，后 2 个标记为待用户决策（清理 OR 文档化）
- **CHANGELOG.md 补 3 个 commit 条目**（见下）
- **测试 docstring 修正**：`backend/tests/integration/test_e2e_core_modules.py` 顶部「四大核心模块（含已删的对标账号）」更新为「核心模块契约（含历史备注）」
- **commit `e6c47b1`** — feat(v3): production hardening + content workflow（189 文件 +11k/-8k）：新增 AGENTS.md / Dockerfile 重写 / alembic v3_full_schema_sync + video_edit_progress_stage 2 个迁移 / 后端 ai/content/copywriting/media/shoot_script/system 等大量安全加固 / 前端删 whisper.js+notion.css+theme.js 死代码、增 toast.js+video-edit service
- **commit `3bbf6c9`** — fix(data-truthfulness): BCDEF F+D 收尾 + C1 跨需求链路：transcribe_engine 不可用 raise RuntimeError（不再偷偷返 mock）；copywriting/shoot_script/rewrite prompt 加口语化硬约束；hot_topic_id 跨需求链路落地（CopywritingPage / ShootScriptPage 自动填）
- **commit `7b43e82`** — fix(test-debt): 清 12 处 v3 测试 fail 归零 + 修 rewrite 500 真 bug（copywriting_service.get_copywriting 缺 def 函数头）
- ⚠️ 残留（不影响功能）：`backend/scrapers/__pycache__/` 有 5 个已删 .py 文件的 .pyc 缓存（weibo/douyin/xiaohongshu/zhihu/sixtys），下次大清理时一并 `find -name __pycache__ -exec rm -rf {} +`

### 2026-07-22（下）四核心功能「做到非常好」升级

- **热点搜索**：修复 AI 总结前端裸 fetch 缺 Bearer（线上 100% 失败）、`topic.heat_score` AttributeError 导致趋势持久化从未生效；TTLCache 接入搜索（used_cache/cached_at 变真 + 强制刷新按钮）；头条源真实发布时间解析（不再全显"刚刚"）；热度值诚实化（无真实数据 None 显示「—」，不再硬编码 50000/30000 假排名）；export 加认证 + 导出当前参数结果 + RFC5987 中文文件名；`/article/content` 加认证；利基关键词空结果改 hint 引导（空结果不再误报"平台故障"）；AI 总结抓正文（3000 字）+ 24h 缓存（同话题不重复扣配额）；趋势方向基于历史记录真实计算；新增「全网热搜榜」模式（百度热搜 30 条真实热度）；反爬识别（wappass 验证码如实 degraded 而非静默空结果）；UA 池固定现代 Chrome；修 `float(None)` 归一化崩溃
- **口播文案 / 拍摄脚本**：脚本从内存 dict 落库 `ShootScriptTable`（重启不丢）+ `/{id}` `/export` 补认证归属（此前匿名可枚举）；`GET /copywriting/{id}` 全文端点 + `/{id}/versions` 版本链（parent_id）；口播流式 parse 失败退费；脚本预扣+失败退款；时长按台词字数估算（4.5 字/秒，不再按镜头数拍脑袋）；prompt 工程大升级——few-shot 黄金示例、结构化人设（JSON 分维度）、口播 30/60/90s 字数目标（130/260/400 字 ±10% 自检）、钩子公式库（5 类至少覆盖 2）、平台 pacing 规则（抖音前3秒/小红书封面感/B站进度条预期）+ 运镜词表、生成后程序化自检 + 违规带清单重试一次；前端：自定义指令改写、钩子/单镜头局部重生（`regenerate-hooks`/`regenerate-shot` 端点 + 配额 1/2）、版本下拉回退查看、正文可编辑、时长选择、内容库全文查看 + 在编辑器中打开；修内容库类型筛选 `'script'` ≠ 后端 `'shoot_script'` 的存量 bug
- **视频粗剪**：SRT 字幕重映射到剪辑后时间轴（此前与成片完全错位，用户可见 bug）；切点 ±120ms padding 防吃字 + 相邻 <300ms 合并防碎切 + 20ms 边缘淡入淡出防爆音；双次转码改单次 filter_complex（CRF 20，消除两代画质损失）；`original_duration` 改 ffprobe 容器时长；音频提取失败如实报错；**任务失败自动退费**；LLM 批次失败记 warnings 透出（不再静默降质）；ffmpeg silencedetect 真实静音检测（-35dB，与转写覆盖推断取并集，笑声/音乐不再被误杀）；语义重说检测（相邻句 SequenceMatcher ≥0.7）；llm_mode 实质化（primary=LLM 主决策跳过规则）；并发上限信号量（默认 1，超限如实排队 queued）；真实进度字段 progress/stage（前端假进度删除）；7 天磁盘清理（APScheduler 每日 03:17）；前端：±0.5s 切点微调、逐段试听（新增 segment-audio 端点）、时间轴点击 seek 联动、轮询超时按视频时长动态估算；`<video>/<audio>` 标签 ?token= flexible 认证（preview/试听此前 401 全挂）；修 `transcribe_engine.model_name` 属性错误（Manager 上不存在，粗剪全挂）
- **验证**：后端 pytest 553 passed / 4 skipped（基线 433 → +120）；前端 27 passed + lint 0 error + build 通过；热点/粗剪均真服务冒烟通过（真实爬虫、真实 Whisper+FFmpeg 96s 视频全流程）
- ⚠️ 遗留：百度新闻源受反爬验证码影响间歇性 degraded（如实黄条提示，属预期行为）；TimelineBar seek 用原始时间轴 vs 预览的剪辑后时间轴未换算（后续统一）

### 2026-07-22
- **工程化上线升级（A→E 五阶段）**：从"功能完成"推到"可生产部署"，详见 `docs/release/v3-launch-checklist.md`
- **Phase A 止血**：修复 `VideoEditPage.jsx` JSX 语法错误（`vite build` 此前直接失败）、`CopywritingPage.jsx` 缺失 `useHotTopic` import（页面渲染即崩）；回退未提交的 8010/5180 端口改动（坚守 8000/5173）；`npm test` 改 `vitest run`；新增页面渲染冒烟测试 `pages.smoke.test.jsx`
- **Phase B 安全加固**：`/ai/configure` 加认证+admin；`/video/proxy-image` SSRF 改 B站图床域名白名单；`/media/task/{id}` 加归属校验；`/ai/chat|stream|tutor`、`/content/*`、`/video/*` 全部加认证；上传落地扩展名白名单 + MAX_UPLOAD_SIZE 分块校验（修出 `.env` 把 MAX_UPLOAD_SIZE 写成 100 字节的存量配置错误）；`content.py`/`video.py` 模板假数据兜底删除改如实 503；mock 转写引擎回退改如实降级；JWT 过期时间改读 settings；新增 `tests/e2e/test_security_hardening.py` 25 个契约用例
- **Phase C 部署工程化**：重写 `backend/Dockerfile`（代码以 backend 包装入 /app/backend 修复绝对导入、`requirements-server.txt` 精简镜像、启动先跑 `alembic upgrade head`）；新增 alembic 迁移 `ce61b4138c40_v3_full_schema_sync`（`alembic check` 零漂移），生产关闭 create_all；相对路径全部锚定项目根；AI_BASE_URL 默认去掉第三方 relay 改 provider 官方端点；`main.py` 改 lifespan、删重复异常处理器、启动时把中断任务标记 failed；nginx 补 `/api` 反代（SSE 关缓冲 + 100m 上传上限）；compose 数据卷改 `/app/data`、JWT_SECRET 改为必填；CI 硬门禁（ESLint 不再 `|| true`、backend 用精简依赖 + Redis service、docker/deploy 不再软失败）
- **Phase D 前端产品化**：启用 react-router v7（`/` + `/:tabId`，支持刷新/深链/前进后退）；流式 fetch 补 Bearer + 修错路径；Settings/TopicHistory/Analytics 三页接入导航（Analytics 已接真实 dashboard 接口）；删演示残留（Footer 假链接/AIChat 演示 alert/`server.js` 假库/`whisper.js` + @xenova/transformers/notion.css 及 Notion 死组件）；主题/语言开关如实标注"暂未开放"；原生 alert 全部换 `utils/toast.js`；Header 加配额徽章；ESLint 168 → 0 error（补 eslint-plugin-react 的 jsx-uses-vars 防误伤）
- **验证**：后端 pytest 494 passed / 4 skipped（基线 433 + 新增 61）；前端 27 passed + lint 0 error + build 通过
- ⚠️ 遗留：black/pylint 仍是 CI 参考项（存量未格式化）；ARQ 迁移（media 任务 in-process → 队列）列入后续迭代；desktop/ PyQt5 端冻结

### 2026-07-09
- **CLAUDE.md 同步**：Phase 2 进度表 #6/#8 标 ✅已完成的真实状态（之前误标"待开始"），补 #6 音视频转写（14 任务 + 3 端点 + 7 e2e cases）、#8 视频剪辑（15 任务 + 5 端点 + 16 unit + 16 e2e cases）两个完整"已完成任务"段落。数字人 #7 保持"待开始"
- **BCDEF 进度（2026-07-09 校准）**：F ✅ / **D ✅** / **C1 ✅** 已完成；剩 B（视频剪辑补全：历史任务 + 分段精细调整）待启动，C2/E 留到下次
  - **D 完成**：AI 假数据兜底全栈清理 — `MediaProcessor.transcribe_audio` / `video_edit_service._transcribe_with_words` 不再隐式降级 mock 假数据，transcribe_engine 不可用直接 raise RuntimeError；copywriting / shoot_script / rewrite 三处 prompt 加口语化硬约束（短句 ≤25 字、禁用 AI 开场套话、结尾强引导代替"记得点赞关注"）；`video_service.get_transcript` docstring 同步
  - **C1 完成**：跨需求热点→生成链路全打通 — 后端 `hot_topic_id` 入参（copywriting/shoot_script/video-edit）；前端 `HotTopicContext` + Provider + 热点卡"去生成口播文案/去生成拍摄脚本"两个按钮 + CopywritingPage/ShootScriptPage 自动填 + ContentCard 显示来源热点
- **P0 真 bug 修复**：百度时间窗过滤 `days` 参数之前形同虚设（`_parse_source_time` 死实现永远返 None，days=7 和 days=30 拿一样的结果）。重写 `baidu_news.py` 改用 s-data JSON 里的 `dispTime`（"X小时前"/"X天前"/绝对日期），按 `now - days` 真正过滤。单元测 11 个 case 全过；真服务冒烟 4 个 days 都拿到 9 条 2026-07-09 当天真新闻
- **死代码清理 — 60s 端点及失败检测**（7 文件）：删 `backend/scrapers/sixtys.py`；`platform_api.py` 删 `SIXTYS_ENDPOINTS` / `SIXTYS_*_THRESHOLD` / `_record_sixty_*` / `_should_fast_fail_sixtys` / `_fetch_baidu_boost` 全套（v3 60s 加重逻辑已无意义）；`trending_service.py` 删 8/2 配额（依赖 60s 失败检测）；`subscription_scheduler_service` import 从 `trending_service_typed` 改回 `trending_service`
- **死代码清理 — 模板假数据兜底**（2 文件）：删 `backend/services/trending_service_typed.py` 和 `backend/services/mock_data_typed.py`（孤儿 typed 变体）；`trending_service.py` 删 `MockDataService` 引用；`video_service.get_transcript` 失败不再回退"大家好今天给大家分享..."假逐字稿，改成 `raise RuntimeError` 如实上报；删 `backend/services/mock_data.py`（最后没引用了）
- **死代码清理 — 对标账号全栈下线**（12 文件）：删 `backend/api/competitors.py` / `backend/services/competitor_service.py` / `backend/repository/competitor_repo.py` / `backend/models/domain/competitor.py` / `backend/tests/e2e/test_competitors_flow.py`；改 api 注册、repository/domain/schemas import、`QUOTA_COSTS` 删 `search_competitors`、`RATE_LIMITS` 删 `api_v1_competitors_search`、`excel_exporter` 删 `export_competitors`、`import_export_service` 删 `export_competitors`、`product_kb.yaml` 删 competitors FAQ、测试断言清理；前端 `web/src/index.css` 删 284 行 `.competitor-*` 样式 + 死 `.account-signature`、`HistoryContext.jsx` 删 `COMPETITORS` 常量
- **测试债清理**（4 文件）：`test_platform_api.py` 删 `TestCompetitorAPI` 6 个 case + `manager.get_competitor_api` 断言；`test_e2e_core_modules.py` 删 `TestCompetitorsModule` 3 个 case；`test_import_export_service.py` 删 `test_export_competitors_*` 2 个 case；`test_auth_service.py` 删 `search_competitors` 配额断言；`test_trending_service.py` 改名 `test_search_empty_keyword_returns_empty` + 修正断言（`len == 0` 而非"返回 mock"）；`test_trending_flow.py` `TestTrendingV3Fields` 改名 `TestTrendingResponseFields`，"60s"语义改"source"，断言 `sixty_failed_platforms == []`（v4 起固定空）
- **临时文件清理**：9 个 `backend/probe_baidu_*.py` + 1 个 `probe_out.txt`
- **验证**：全套 pytest 433 passed / 4 skipped / 0 failed（6:25，对比上次 435 减 8 是预期的 6+2 个 competitor case 删除）；真服务 2 源冒烟——百度 9 条 + 头条 7 条都是 2026-07-09 当天真新闻；旧 `/api/v1/competitors/*` 返 404
- **保留字段**：`TrendingSearchResponse.sixty_failed_platforms` schema 字段保留（前端 `HotSearchPage.jsx` 兼容），内部固定返空列表
- ⚠️ 遗留：`CLAUDE.md` 进度表（Phase 1 任务 ID 7 / 8）状态字段此前已 ✅，本次未动；mock 字段起什么作用死原则（数据真实性原则文档化于 §"数据真实性原则"）已落到代码注释

### 2026-07-08
- 清 v3 测试老债：12 个 fail → 0（全量 455 passed / 4 skip，另有 1 个 live-AI flaky 见下）
- P0 真 bug 修复：`copywriting_service.get_copywriting` 缺 `def` 函数头的孤儿代码补全 —— 前端「再改改」改写此前直接 500，现恢复
- 删死代码：`platform_api._fetch_{weibo,douyin,xiaohongshu}_trending` + `_mock_hot_topics`（v2 遗留，全项目无调用），连带删/重写测死代码的用例。原则：没有真实数据源就如实 degraded 降级，绝不用 mock 假数据冒充
- `test_platform_api` 重写：mock scraper 网络边界（合法 I/O 打桩），验证真实聚合/排序/降级契约，含「无数据源→topics 为空、进 degraded_platforms」用例固化原则
- `test_trending_service` 修正：断言从不存在的 `platform`/`trend` 字段 → 真实契约 `source`/`heat_value`/`trend_direction`；mock 掉网络保证确定性
- `test_calendar_service` 修复：`create_event` 测试补 `db.flush()` 回填 id/created_at 的打桩（原 mock_event 是摆设，未被 service 使用）
- 测试基建修复：`conftest.db_setup` 把 `media_service.SessionLocal` 重定向到测试内存引擎 —— 后台异步任务此前自建 session 写向生产库，导致 TestClient 内存库永远读不到任务结果；media 集成测试改轮询后现可确定性完成
- ⚠️ 遗留 flaky：`test_copywriting_flow.py::test_rewrite_each_direction[more_colloquial]` 依赖真实 AI 返回可解析非空 content，偶发空返回致断言失败（复跑即过）。非本次改动引入，待决定是否 mock AI 固定化
- ✅ 已清（2026-07-09）：`CompetitorAPI` / `_mock_competitors`（对标账号）全栈下线——路由/service/repo/domain/测试/前端样式/Schema 全部删除

### 2026-06-20
- 完成需求 6：音视频转写（前端接入真实 `/api/v1/media/upload` + 轮询 `/media/task/{id}`，替换 mock）
- 新增前端服务 `web/src/services/media.js`（uploadMedia / getMediaTask / pollMediaTask）
- 重构 `use-transcription.js`：file 模式从 simulateTranscription 切到真实 API 轮询，realtime 模式保留浏览器 SpeechRecognition
- `TranscriptionPage.jsx` 增加时间戳/大纲/任务错误展示
- 新增 e2e 测试 `test_media_flow.py`（7 cases，含配额扣减、404、未授权 401）
- 完成需求 2：话题订阅与自动推送（BE-029~035 / FE-022~026 / QA-015~016 全部 ✅）
- 新增 e2e 测试 `test_subscription_flow.py`（22 cases，含调度器集成）
- 修复 2 个 bug：subscription 4 端点返 400 应为 404/403、PersonaRepository 同微秒排序失败
- 完成需求 5：内容关联与追踪（BE-023~028 / FE-019~021 / QA-013~014 全部 ✅）
- 新增 e2e 测试 `test_content_library_flow.py`（22 cases，含跨需求集成）
- 修复 4 个 bug：content_library 用户隔离失效、DELETE/process 返 400 应为 404、PersonaRepository 同秒排序不确定、test_content_tracking 三处测试债
- 完成需求 4：拍摄脚本生成（FE-015~018 / BE-019~022 / QA-010~012 全部 ✅）
- 新增 e2e 测试 `test_shoot_script_flow.py`（24 cases）和单元测试 `test_shoot_script_service.py`（24 cases）
- 修复 5 个 bug：路由顺序、镜头号解析、Shot 缺 duration、JSON 导出 datetime、`/generate` 用错用户

### 2026-05-14
- 开始需求3：口播文案生成
- 清理过时功能（对标账号、发布日历、数据导入）
- 添加AI内容格式规范

### 2026-05-13
- 创建项目 CLAUDE.md
- 记录 Phase 1 和 Phase 2 开发计划
- 开始 Phase 1 开发

---

## 数据真实性原则（重要）

**不用 mock 假数据冒充做不了的功能。** 没有真实数据源 / 服务不可用时，必须如实降级
（degraded / 报错 / 返回空），让用户明确知道「这个源暂时没有」，绝不用模板拼的假数据糊弄。

- 热点搜索：平台无可用 scraper → 标 `degraded_platforms`，前端黄条提示，topics 不塞假数据
- 文案生成：AI 不可用 → 抛错，不回退「X运营技巧」这类模板 mock（污染用户内容）
- 测试里 mock 只用于**打桩 I/O 边界**（网络 / DB / 外部 API）以获得确定性，
  不用于伪造产品功能。测「无数据源」时应断言「如实降级」，而非「返回 mock」

## AI 内容格式规范

**所有AI生成的内容必须遵守以下规范：**

1. **禁止使用"#"符号**：AI生成的文案、标题、钩子中不得出现任何"#"字符
2. **格式必须工整**：标题、钩子、文案之间要有清晰的分隔和格式
3. **输出格式**：标题 + 钩子（2-3个备选）+ 文案主体
4. **去除AI感**：避免使用"本文""文章""综上所述"等AI常用表达

---

## 开发协作方式

开发过程中调用 MCP 工具：
- `dev.fe.*` - 前端工程师工具
- `dev.be.*` - 后端工程师工具
- `dev.qa.*` - 测试工程师工具
- `dev.pm.*` - 项目主管工具

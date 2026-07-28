# 需求详情

> 本文档记录 MediaPilot 所有已交付需求的功能说明、端点、任务清单、测试覆盖与 bug 修复历史。
> CLAUDE.md 只保留索引和高阶摘要，详细在此查阅。

---

## 已完成任务：需求 1 - 全网热点搜索 ✅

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

## 已完成任务：需求 7 - 数字人视频生成 ⏸️（v4 暂缓）

状态：⏸️ 暂缓。v4 重构时与数字人优先级二选一，详见 `docs/ROADMAP.md` Phase 3。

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

## 需求 15 - 内容日历 ⛔（待决策）

历史状态：CLAUDE.md 旧版本曾标"已清理"，但 `api/calendar.py` 实际未被清理，代码存活。详见 `docs/CHANGELOG.md` v3.0.0 章节「遗留」段。当前决策待用户拍板：清理 OR 文档化保留。

---

## 已完成任务：需求 16 - 数据导入/导出 ✅

### 功能说明

数据导入/导出服务，被 `/api/v1/trending/export` 端点（CSV/Excel 导出热点搜索结果）实际使用。Excel 导出走 `excel_exporter`，CSV 走 `csv_exporter`。

> 2026-07-25 审计时曾被误标为「残留」，经核实实际是活功能（trending export 直接调用 `import_export_service`）。

### 端点（实际使用）

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/trending/export` | 导出热点搜索结果（CSV/Excel） |

### 测试覆盖

`backend/tests/unit/test_import_export_service.py`（13 cases）
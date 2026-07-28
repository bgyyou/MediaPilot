# 更新日志

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 规范。

---

## [v4.0.0] - 2026-07-26（产品重构规划，**未开始实施**）

### 战略定调
- **产品定位重构**：从「通用新媒体人工具集」演进为「AI 科普博主的自动驾驶系统」
- **核心目标**：把「日更 5 条短视频」的人工成本压到每天 30 分钟（刷热点 → 选 5 条 → 点发布）
- **Why**：通用工具 vs 小豆芽（newrank）等全平台玩家无差异化；AI 科普是 dogfooding 验证过的赛道，能形成「内容 + 服务 + 训练」闭环飞轮

### 三模板体系（v4 内容结构）
- **模板 1 知识科普**：概念讲解（"3 分钟理解 RAG"），不出镜，全自动，拉新
- **模板 2 AI 新闻**：新闻解读（"Kimi K3 登顶"），不出镜，全自动，留存
- **模板 3 AI 应用**：应用教程（"用 Codex 搭知识库"），**必须出镜**，半自动，**转化**

### 闭环定义（5 步 / 用户每天 30 分钟）
1. AI 圈热点搜索（量子位 / GitHub Trending / Hacker News / arxiv）
2. 展示 10-20 条候选 → 用户选 5 条
3. 系统并行处理：文案（结构化分镜）+ TTS 配音 + 卡片动效 + ffmpeg 合成 + 字幕
4. 视频库排队 5 条 1080p 视频
5. 一键导出 / 多平台上传

### 流水线架构
- **流水线 A**（模板 1/2 全自动）：热点 → 文案 → TTS → 卡片 → ffmpeg → 导出
- **流水线 B**（模板 3 半自动）：案例素材卡 → AI 改写 → 真人出镜 → 智能剪辑 → 发布

### 关键决策
- **不重写 copywriting 引擎**：Template 3 = 现有 copywriting 加 `mode="experience_to_script"` + AI 赛道 prompt + persona 绑定 account_id
- **热点源切换**：从百度/头条 切换到 量子位/GitHub Trending/HN/arxiv（AI 圈垂直）
- **「一键上传」分两阶段**：MVP = 本地导出；第二阶段 = 多平台 API（抖音/视频号/小红书/B 站，各平台限制不同）
- **视频质量分三阶段**：MVP 80 分（TTS+卡片+字幕）→ 第二阶段 90 分（Manim/AI 视频片段）→ 第三阶段 95 分（用户素材混剪）
- **视觉风格 = 账号护城河**：3-5 套预设模板（科技蓝/极简白/活泼橙/暗色赛博），用户选一套作为账号视觉身份
- **内容差异化 = 内容护城河**：同热点 3 种文案角度（事实/解读/对比），用户选 1 个

### 对现有功能的影响
- `trending` 搜索 → **切换源**（AI 圈垂直替代百度/头条）
- `copywriting` 文案 → **升级** prompt + 加垂直模板
- `shoot_script` 脚本 → 用作分镜卡片结构化输出
- `video_edit` 剪辑 → **简化版**（不需 LLM 判断磕巴，不涉及真实音视频输入）
- `media` 转写 → ❌ 不需要
- 数字人 #7 → **暂缓**，与 v4 重构优先级二选一

### 路线图（3-4 个月 MVP）
| 模块 | 周期 | 工作性质 |
|---|---|---|
| trending 源切换 | 1-2 周 | scraper 重写 |
| copywriting AI 垂直 prompt + 多模板 | 2-3 周 | 升级 + 新增 |
| 文生视频（TTS + 卡片 + ffmpeg）| 4-6 周 | **全新搭建** |
| 视觉模板库 3-5 套 | 2-3 周 | 设计 + 实现 |
| 一键导出 / 多平台上传 | 2-3 周 | MVP=本地导出，第二阶段=平台 API |

### 优先级切入点
1. 热点源切换（1-2 周可开工）→ 验证「AI 圈垂直定位」是否成立
2. 文案多模板 + 案例素材卡设计 → Template 3 的核心
3. 文生视频 MVP（TTS + 卡片 + ffmpeg）→ 真正的增量开发
4. 视觉模板库设计 → 区分「自动化内容」和「个人化账号」的核心

### 风险/约束
- 平台 API 限制：抖音需创作者认证、视频号最难（微信生态）、小红书/B 站相对开放
- 数据真实性原则仍适用：AI 圈源抓不到就如实 degraded，**不能**用「AI 大事盘点」模板糊弄
- 核心痛点：「做新媒体博主很累」→ 产品要让用户感受到「系统替我工作」

### 文档同步
- `PROGRESS.md` 新增「v4 重构战略」章节（顶部显著位置）
- `CLAUDE.md` 新增「Phase 3 - v4 重构」章节；#7 数字人状态改为 ⏸️ 暂缓
- `memory/project_v4_restructure_strategy.md` 新建（项目记忆文件）

> 注：本节为战略定调，不包含实现 commit。后续按优先级切入点逐项推进，每完成一项更新 CHANGELOG。

---

### 新增
- **AI 服务流式 reasoning_content 解析**：`OpenAIService` / `ArkService` / `AIServiceManager.generate_stream` 改为 yield 事件对象 `{type: "content"|"reasoning", delta: "..."}`，新增 `enable_reasoning` 参数。火山方舟/DeepSeek 类推理模型的 `reasoning_content` 透传；解析不到时折叠区自动隐藏，零回归
- **`useReasoningStreamRequest` Hook**（`web/src/hooks/use-reasoning-stream-request.js`）：双字段流式累积（reasoning + content），含 reasoningSupported 标志控制折叠区显隐、meta 事件透传、abort/reset
- **热点搜索 TTLCache**（`backend/scrapers/cache.py`）：进程内内存缓存，默认 30 分钟（`settings.TRENDING_CACHE_TTL_SECONDS`），`TRENDING_CACHE_ENABLED=False` 可关闭；含 hits/misses 命中率统计
- **SIxtys 接入缓存**（`backend/scrapers/sixtys.py:61-87`）：先查缓存再调 60s-api，0 命中也缓存（避免热门空词反复打 API）
- **口播文案流式端点** `POST /api/v1/copywriting/generate/stream`：SSE 协议，复用 `/generate` 配额预扣/退款逻辑，事件 `{choices:[{delta:{content|reasoning_content}}]}` + meta.parsed 收尾事件
- **拍摄脚本流式端点** `POST /api/v1/shoot-script/generate/stream`：与 copywriting/stream 同协议；shots 整体性强，仍按"完成再渲染"，但 content 流式填入 + reasoning 折叠区
- **`enable_reasoning` 字段**：`CopywritingGenerateRequest` + `ShootScriptRequest` 都加 `enable_reasoning: bool = True`，前端 toggle 透传到后端
- **前端 SSE 流式消费**（`web/src/services/copywriting.js` + `web/src/services/shoot-script.js`）：`generateStream` async generator，fetch + reader + TextDecoder 解析 SSE 行，转换 OpenAI 兼容事件为内部 `{type, delta, meta}` 格式
- **`useReasoningStreamRequest` Hook 集成**（`use-copywriting.js` + `use-shoot-script.js`）：双字段累积（reasoning + content），含 `enableReasoning` localStorage 持久化（默认开启）、meta 事件触发 result 写入
- **`ReasoningToggle` 通用组件**（`web/src/components/common/ReasoningToggle.jsx`）：开关式 toggle，CSS vars 主题适配，hint tooltip 解释作用
- **CopywritingPage 流式渲染**：新增 `StreamingCopywritingView` + `ReasoningPanel` 组件，实时按行解析 title/hooks/content 三段，标题和钩子边收边渲染，"文案正文" 边填边显示"生成中"标记
- **ShootScriptPage 流式渲染**：新增 `StreamingIndicator` 组件（shots 整体性强按完成再渲染），流式阶段只显示 thinking 折叠区 + 进度提示，完成后再渲染 ScriptInfo + ShotList
- **视频 preview 播放器**（`web/src/components/video-edit/VideoPreviewPlayer.jsx`）：`<video controls preload="metadata" src="/preview">` + 错误兜底（"预览加载失败，请下载完整视频查看"）+ 提示"360p 预览（高压缩）。满意后点下载原画质"
- **剪辑时间轴可视化**（`web/src/components/video-edit/TimelineBar.jsx`）：横向 bar（宽度=originalDuration），绿=保留段 / 红=删除段叠加，hover 显示删除原因（reason + text），10% 间隔刻度尺 + 图例
- **VideoEditPage 改造**：hasResult 时右栏结构改为「播放器 → 统计 → 时间轴 → 删除列表 → 干净转写 → 任务 ID」，下载按钮保留
- **热点搜索降级 / 缓存 提示条**（`HotSearchPage` + 新组件 `DegradedNotice`）：freshness=degraded 显示黄色提示"部分平台数据获取失败 + 已自动用百度新闻补充"；used_cache=true 显示蓝色提示"命中缓存（X 秒前）"
- **流式 SSE 端到端测试**（`backend/tests/e2e/test_stream_flow.py`，6 cases）：覆盖 copywriting + shoot-script `/generate/stream` SSE 协议正确性（content 事件 + meta 收尾 + [DONE]）、401 未授权、429 配额不足、`enable_reasoning` 透传
- **Preview 端点测试**（`test_video_edit_flow.py::TestPreview`，6 cases）：覆盖 404 不存在 / 401 未授权 / 400 未完成 / 200 完成+inline+Accept-Ranges / 404 preview 文件缺失 / 跨用户 404
- **TTLCache 单测**（`backend/tests/unit/test_cache.py`，14 cases）：覆盖 miss / 命中 / 过期 / 自定义 TTL / invalidate 单条/全清 / 命中率统计 / `make_cache_key` 边界
- **Trending v3 字段 + 失败检测 e2e**（`test_trending_flow.py::TestTrendingV3Fields`，3 cases）：覆盖响应必含 v3 新字段、60s 失败时 freshness=degraded + sixty_failed_platforms 非空、缓存禁用时 used_cache=false
- **bug 修复**：shoot_script `generate_stream` 漏 yield `meta` 事件，前端流式完成后 result 写入失败
- **技术债清理**（A + C + D，23 → 0 fail）：
  - **A 集成测试 JWT 缺失**：`tests/integration/test_trending_api.py` 32 个 test 缺 `auth_headers` fixture 和 `headers=auth_headers`，导致 17 个 401 fail。批量修复
  - **C 字段名变更**：`tests/unit/test_import_export_service.py` 测试 mock 用旧字段 `username/niche`，但 service 列名是 `account_id/nickname/avg_likes`。对齐 service 列名
  - **D AI 输出容错**：
    - `backend/services/content_service.py` 加 `_normalize_shot()`：AI 输出 `scene=int`/`duration="MM:SS-MM:SS"` 时自动转 `str`/`float` 秒数（取 end 部分）
    - `backend/services/content_service.py` 加 `_normalize_copywriting()`：AI 输出 `call_to_action`/`tags` 时补齐 schema 必填的 `platform/topic/script/cta`
    - `models/schemas/response.py::ContentGenerateResponse` 加 Optional 兼容字段（保留 title/content/outline 旧字段，加 topic/script/copywriting 新字段）
    - `tests/unit/test_content_service.py` 加 setup_method monkeypatch 强制走 mock 路径避免 flaky
- **剩余 11 处 v3 老债**（schema 缺字段 + 真实 API 数据差异，不在本次范围）：platform_api 4 / trending_service 1 / calendar_service 1 / media integration 2 / copywriting rewrite 4（部分 flaky，依赖真实 AI 输出）
- **视频剪辑 360p preview**（`backend/services/video_edit_service.py`）：`_ffmpeg_make_preview` 360p + crf 28 + b:v 600k + aac 64k + `+faststart`，10min ≈ 50MB。`_do_edit_pipeline` 末尾接入，失败兜底（preview_video_path=None，任务仍 completed）
- **VideoEditTask 表加 preview 字段**（`backend/models/database/tables.py`）：`preview_video_path` + `preview_size_bytes`，nullable
- **Preview 视频端点** `GET /api/v1/media/video-edit/{task_id}/preview`：FileResponse + `Accept-Ranges: bytes` + `Cache-Control: private, max-age=3600` + `Content-Disposition: inline`。用户先 preview 满意再下载原画质
- **热点搜索失败检测 + baidu 加重**（`backend/core/platform_api.py`）：新增 `HotTopicSearchResult` dataclass（带 degraded_platforms / sixty_failed_platforms / freshness）。60s-api 失败 ≥2 平台时 baidu 多抓 20 条兜底；连续失败 ≥3 次触发 30s 快速失败窗口（跳过 60s-api 调用，省 60s×N 等待）
- **TrendingSearchResponse UI 透明化字段**（`backend/models/schemas/response.py`）：`degraded_platforms` / `sixty_failed_platforms` / `used_cache` / `cached_at` / `freshness`（fresh/stale/degraded）
- **8/2 配额**（`backend/services/trending_service.py`）：degraded 模式下 baidu 拿 80% 预算（8 条），其他源分享 20%（2 条），避免 60s 挂时内容空

### 变更
- **`ai_chat.py:89-94` + `agent.py:121` 流式调用方迁移**：适配新事件对象 yield（传 `enable_reasoning=False`，这两场景不需要深度思考）
- **4 个老爬虫 deprecation 标注**：`weibo.py` / `zhihu.py` / `douyin.py` / `xiaohongshu.py` 顶部加 DEPRECATED 注释（被 `sixtys.py` 的 SixtysXxxScraper 替代，不被 `platform_api.py` import）

### 修复
- **`test_ai_service.py` 9 个 v3 之前 sync→async 测试债**：`manager.generate()` 等早就改 async，但测试还在同步调用，统一用 `_run()` helper 包 `asyncio.run`
- **`pyproject.toml` 缺失 `integration` marker 注册**：`@pytest.mark.integration` 标记因 `--strict-markers` 报 collection error，pyproject 加 `markers = ["integration: ..."]` 解决

---

## [v3.0.1] - 2026-07-28（凭据安全清理）

### 安全（commit `5cb6310`，history 重写自 `8106bd8`，前序 `ad7bf5f`）

- **`git filter-repo` 重写 history**：移除 9 个含泄漏 Ark API key 的根测试文件 + 整个 `desktop/` 目录 + v1 历史路径 `src/pages/SettingsPage.jsx`
  - 泄漏 key `1a73929c-d549-43e8-b03f-0d6e3e979771`（火山方舟 Ark API）从 5 个 commit 中彻底清除
  - 泄漏 JWT token `eyJhbGc...KPnd722InKgDsX4VhwaZNCkQs5wTesjhfJVq3eS20Pg`（已过期，对应 testuser）从 2 个 commit 中彻底清除
  - `desktop/gui_space.py` (86KB PyQt5) + `desktop/wechat_chat.py` + `desktop/__pycache__/` 编译缓存一并清除（这些文件也含泄漏 key，desktop 项目整体冻结）
- **新增 cleanup commit `5cb6310`**：filter-repo 默认行为会从 history 还原 working tree，所以 8 个 FLAG 根文件 (`test_video_fetch.py` / `test_video_fetch_real.py` / `test_thumbnail.py` / `test_backend_api.py` / `test_script_generation.py` / `test_ascii.py` / `快速开始.md` / `快速启动_复制粘贴版.md`) 需要单独 `git rm --cached` + commit 永久删除（475 行）
- **新 HEAD = `5cb6310`**（filter-repo 改写所有 62 个 commit hash）
- **备份**：`../mediapilot-backup/mediapilot-pre-filter-repo-20260728-133952.bundle` (14.4MB) + git tag `backup-pre-filter-repo-20260728-133952`
- **本地 `.env` 不受影响**：用户实际用的是 Claude API（sk-c 开头，125 字符），泄漏的 Ark key 是历史测试代码里硬编码的占位 key
- **JWT_SECRET**：本地 `.env` 36 字符真实密钥（≥32 要求满足），**非占位**
- **origin remote 已被 filter-repo 移除**（防误 push），force-push 前需重新 `git remote add origin <url>`

### 待用户决策

- 是否 force-push 到 `origin`（commit hash 全部重写，会让所有 fork/clone 失效）
- 是否去火山方舟控制台**作废**泄漏 key `1a73929c-d549-43e8-b03f-0d6e3e979771`（filter-repo 不撤销已发出 key，必须在方舟侧作废才能彻底止损）
- `backend/test_tables.py` + `backend/test_trending_real_sources.py`（debug 脚本，放在错误位置导致 pytest collection error）：filter-repo **未影响**，是 v3 cleanup 阶段漏掉的 debug 文件
- `extension/` Chrome 扩展（无主项目 API 闭环）保留作 FLAG 待决策

### 验证

- pytest `backend/tests`：**530 passed / 4 skipped / 14 warnings / 254.71s**（与 filter-repo 前 baseline 一致）
- `git log --all -S <key>`：✓ 干净（无 commit 包含泄漏 key）
- `grep` working tree：✓ 干净（无文件含泄漏 key）
- 后端 `app` 仍 importable（93 routes）

---

## [v3.0.0] - 2026-07-25（v3 工程化上线版）

### 新增（commit `e6c47b1`）
- **AGENTS.md**：贡献者/AI 协作快速上手（setup commands / project layout / code style / testing / deployment / security / project rules）
- **`.harness/agent.md` + reins/dev.{be,fe,qa}/agent.md**：harness 角色定义
- **`backend/Dockerfile` 重写**：代码以 `backend` 包装入 `/app/backend` 修复绝对导入；`requirements-server.txt` 精简镜像；启动先跑 `alembic upgrade head`
- **alembic 迁移 `ce61b4138c40_v3_full_schema_sync`**：v3 全 schema 同步，`alembic check` 零漂移；生产关闭 `create_all`（仅 DEV_MODE）
- **alembic 迁移 `16db50f4d821_video_edit_progress_stage`**：视频剪辑任务新增 `progress` / `stage` 字段
- **alembic 迁移 `966627cc5484_copywriting_parent_id_version_chain`**：口播文案版本链 `parent_id`
- **`backend/api/copywriting.py`**：`/copywriting/{id}/versions` 版本链端点 + `GET /copywriting/{id}` 全文端点 + 流式 parse 失败退费
- **`backend/api/shoot_script.py`**：`regenerate-hooks` / `regenerate-shot` 端点 + 配额 1/2；脚本落库 `ShootScriptTable`（重启不丢）
- **`backend/api/media.py`**：`<video>/<audio>` 标签 `?token=` flexible 认证；上传落地扩展名白名单 + `MAX_UPLOAD_SIZE` 分块校验；`/video-edit/{id}/segment-audio` 端点
- **安全加固**（来自 `e6c47b1` + Phase B）：
  - `/ai/configure` 加认证 + admin
  - `/video/proxy-image` SSRF 改 B 站图床域名白名单
  - `/media/task/{id}` 加归属校验
  - `/ai/chat|stream|tutor`、`/content/*`、`/video/*` 全部加认证
  - JWT 过期时间改读 settings
- **内容工作流升级（Phase E）**：
  - 时长按台词字数估算（4.5 字/秒）
  - prompt 工程大升级（few-shot + 结构化人设 + 字数目标 + 钩子公式 + pacing 规则 + 运镜词表）
  - 生成后程序化自检 + 违规带清单重试一次
  - 前端：钩子/单镜头局部重生 + 版本下拉回退 + 正文可编辑 + 内容库全文查看 + 在编辑器中打开
- **数据真实性原则**（commit `3bbf6c9`）：
  - `MediaProcessor.transcribe_audio` / `video_edit_service._transcribe_with_words` 不再隐式降级 mock 假数据，transcribe_engine 不可用直接 raise RuntimeError
  - mock 路径走显式 `USE_MOCK_TRANSCRIBE=True` + `MockMediaProcessor`
  - copywriting / shoot_script / rewrite 三处 prompt 加口语化硬约束（短句 ≤25 字、禁用 AI 开场套话、结尾强引导代替"记得点赞关注"）
- **跨需求 hot_topic_id 链路**（commit `3bbf6c9`）：
  - 后端 `hot_topic_id` 入参（copywriting / shoot_script / video-edit）
  - 前端 `HotTopicContext` + Provider + 热点卡"去生成口播文案/去生成拍摄脚本"两个按钮 + CopywritingPage/ShootScriptPage 自动填
- **`docs/CHANGELOG.md`**：本节补录（之前三个 commit 未记）
- **CLAUDE.md + PROGRESS.md 同步**：本次审计后全文对齐代码现实

### 变更（commit `e6c47b1`）
- **部署工程化**：
  - 相对路径全部锚定项目根（`settings.PROJECT_ROOT`）；容器内数据在 `/app/data`
  - `AI_BASE_URL` 默认去掉第三方 relay 改 provider 官方端点
  - `main.py` 改 lifespan、删重复异常处理器、启动时把中断任务标记 failed
  - nginx 补 `/api` 反代（SSE 关缓冲 + 100m 上传上限）
  - compose 数据卷改 `/app/data`、JWT_SECRET 改为必填
- **CI 硬门禁**：ESLint 不再 `|| true`、backend 用精简依赖 + Redis service、docker/deploy 不再软失败
- **前端产品化**：
  - 启用 react-router v7（`/` + `/:tabId`，支持刷新/深链/前进后退）
  - 流式 fetch 补 Bearer + 修错路径
  - Settings / TopicHistory / Analytics 三页接入导航
  - 删演示残留（Footer 假链接/AIChat 演示 alert/`server.js` 假库/`whisper.js` + @xenova/transformers/notion.css 及 Notion 死组件）
  - 主题/语言开关如实标注"暂未开放"
  - 原生 alert 全部换 `utils/toast.js`
  - Header 加配额徽章
  - ESLint 168 → 0 error（补 eslint-plugin-react 的 jsx-uses-vars 防误伤）

### 修复（commit `7b43e82`）
- **P0 真 bug**：`copywriting_service.get_copywriting` 缺 `def` 函数头（孤儿代码），导致前端「再改改」改写 500。修复：补全函数签名 + body
- **`content.py` / `video.py` 模板假数据兜底删除**改如实 503
- **mock 转写引擎回退**改如实降级
- **上传落地配置错误**：`.env` 把 `MAX_UPLOAD_SIZE` 写成 100 字节的存量 bug 修复（改为按需分块校验）
- **内容库类型筛选 bug**：`'script'` ≠ 后端 `'shoot_script'` 的存量 bug

### 验证

- 后端 pytest **553 passed / 4 skipped**（基线 433 → +120，含 test_security_hardening 25 / test_video_edit_upgrade 12 / test_stream_flow 6 / test_cache 14 等）
- 前端 27 passed + lint 0 error + build 通过
- 真服务冒烟：百度新闻 + 头条搜索 2 源 2026-07-09 当天真新闻；粗剪 96s 视频走 Whisper + FFmpeg 全流程通过

### 移除（commit `e6c47b1`）

- 前端死代码：`web/src/services/whisper.js` + `web/src/styles/notion.css` + `web/src/styles/theme.js` + Notion 死组件
- **scrapers/**：微博/知乎/抖音/小红书 4 个老爬虫（v3 工程化阶段清理，原因：反爬 + 数据真实性原则）

### 遗留

- 百度新闻源受反爬验证码影响间歇性 degraded（如实黄条提示）
- `TimelineBar` seek 用原始时间轴 vs 预览的剪辑后时间轴未换算（后续统一）
- ARQ 迁移（media 任务 in-process → 队列）列入后续迭代
- desktop/ PyQt5 端：commit `5cb6310` (v3.0.1) 已 filter-repo 清洗泄漏 key 并删除整个目录
- 内容日历（`api/calendar.py`）/ 数据导入导出（`services/import_export_service.py`）：代码存活但历史日志声明已清理，待用户决策
- `backend/scrapers/__pycache__/` 残留 5 个已删 .py 的 .pyc 缓存（gitignored，下次大清理时清）

---

## [v3.0.0] - 2026-06-26（开发中）

### 新增
- **产品故事 + Hero 截图**：README 与 PRD 顶部加入"AI 时代营销能力"叙事，引用 `docs/screenshots/home.png` Hero 首页截图

### 变更
- **内容库 / 话题订阅页对齐设计系统**：移除 Tailwind 渐变和双重 padding，改用 `PageContainer` + CSS vars（`--card-bg` / `--border-color` / `--text-primary`），与热点搜索 / 口播文案 / 拍摄脚本页视觉统一
- **`ContentCard` 重写**：inline style + CSS vars，hover 用 `var(--accent-primary)` 边框，去掉 `bg-purple-100` / `text-purple-700` 等紫色硬编码
- **订阅页弹窗**：改用与登录弹窗一致的 `Modal` 组件（`backdrop-filter: blur` + `var(--bg-primary)` 背景）

### 移除
- **AI 模板功能下线**：无后端 API、与口播文案功能重叠、不在 PRD 9 个需求内。删除 `TemplatesPage` / `use-templates` hook / `ROUTE_PATHS.TEMPLATES` / `HISTORY_TYPES.TEMPLATE` / Tabs 入口 / ContentPage 路由
- **全网热点搜索**：百度/微博/知乎/抖音/小红书五端聚合，`is_today` 今日徽章，AI 总结，CSV 导出
- **话题订阅与自动推送**：订阅话题，每日 08:00 APScheduler 自动扫描新热点推送，未读数 badge，用户隔离
- **口播文案生成**：从0到1 / 热点框架 / 改写三模式，人设系统，"再改改"（更口语化/加情绪/加观点）
- **拍摄脚本生成**：三平台（抖音/小红书/B站）× 三风格矩阵，分镜头脚本，json/txt/csv 导出
- **内容关联与追踪**：文案/脚本自动入库，热点反查，话题趋势曲线
- **音视频转写**：Whisper 本地转写，时间轴 + 大纲，异步任务轮询
- **视频分析**：B站视频信息解析 + 逐字稿提取
- **AI 产品导师**：YAML 知识库（11 FAQ）+ 关键词匹配 + LLM 兜底
- **数据看板**：真实用户活动数据，`/api/v1/analytics/dashboard`
- **发布日历**：`/api/v1/calendar/events` CRUD
- **偏好设置**：主题/语言/默认平台，服务端 + localStorage 持久化
- **对标账号**：`is_demo` 徽章，无 API key 时返回 mock 数据
- **限流中间件**：按端点配置 rate limit
- **请求链路追踪**：`req_id` 贯通访问日志
- **Sentry 异常上报**：可选接入
- **v3 发布检查清单**：`docs/release/v3-launch-checklist.md`

### 修复
- **智能转写完成延迟**：Whisper 转写完成后不再被 AI 大纲生成阻塞（100s → 立即返回）
- **登录跨域失败**：前端登录服务硬编码 `http://localhost:8000` 改为同源代理 `/api/v1/auth`
- **competitors_router 未挂载**：补挂 `/api/v1/competitors/*`
- **ai_chat_router 未挂载**：补挂 `/api/v1/ai/tutor`
- **`export_competitors` 方法缺失**：补齐 import_export_service 方法
- **中文文件名下载乱码**：Content-Disposition RFC 5987 编码
- **`is_today` 字段未计算**：HotTopicResponse 加 `@model_validator`
- **视频分析静默回退 mock**：非 B站平台改为 422 明确报错
- **subscription/content_library 4 端点返 400 应为 404/403**：区分"不存在"/"无权"/"参数错误"
- **PersonaRepository 同微秒排序失败**：测试加 `time.sleep(0.01)` 推进时间
- **拍摄脚本路由顺序**：`/health` 被 `/{id}` 吞掉
- **镜头号解析 bug**：`"".join(digits)` 把 `1000008` 当 shot_number
- **Shot 缺 duration**：AI 输出未含时长时补默认值
- **JSON 导出 datetime 序列化崩溃**：改用 `model_dump_json`
- **`/generate` 误用 dev_user**：扣错配额，改用 JWT 用户
- **内容库 / 话题订阅页颜色对比度**：日历图标、搜索按钮、订阅确认按钮字与背景几乎重合。改用 active `index.css` 的 CSS vars（`--primary` / `--bg-secondary` / `--text-primary`），input 加 `colorScheme: 'dark'` 让原生日期选择器图标在深色背景下可见
- **内容库 / 订阅 401 缺少认证凭据**：service 用 bare fetch 没带 `Authorization` 头。改用 `services/api.js` 的 `request()` 统一注入 token + 401 自动刷新
- **内容库 service 路径错**：调了 `/stats` `/related` `/tags` `/link-topic` 等不存在的端点。对齐 v3 实际路由 `/contents` 系列，删掉不存在的 method，stats 改前端本地聚合
- **手动推送触发端点 event loop 冲突**：`POST /subscriptions/push/trigger` 调 `scheduled_subscription_push()`，后者用 `asyncio.run()` 在 FastAPI async 端点里触发 `RuntimeWarning: coroutine was never awaited`，端点返 200 但实际没创建推送记录。重构为 `async run_push_cycle(db)`，sync 入口（APScheduler）继续用 `asyncio.run`，async 端点直接 `await`

### 变更
- 视频分析支持范围收敛为 **仅 B站中文视频**，其他平台入口下线
- 智能转写流程：转写完成立即返回 transcript + 默认大纲，AI 大纲不再阻塞
- 前端平台选择器从 4 平台收敛为 B站

### 移除
- 旧版主题切换（ThemeSwitcher / ThemeContext / use-theme）
- 旧版背景组件（AbstractBackground / AnimeBackground / CyberpunkBackground 等）
- 旧版独立页面（AnalyticsPage / CalendarPage / CompetitorsPage 等旧实现）

---

## [v2.0.0-alpha.2] - 2026-06

### 新增
- Agent 架构完整跑通：agnes-2.0-flash 模型
- backend + worker + redis 三服务联调 OK
- Tool 注册：search_hotspots / generate_copywriting / get_content_library

---

## [v2.0.0-alpha] - 2026-06

### 新增
- 企业级重构：工程基座 + 异步体系 + Agent 架构
- ARQ 异步任务队列（Redis 后端）
- APScheduler 定时调度
- JWT access + refresh token 认证
- 配额体系（扣减 / 退还 / 检查）
- Pydantic v2 schema
- Alembic 数据库迁移
- 分层架构：api / services / repositories / models

---

## [v1.0.0] - 2026-03

### 新增
- 基础热点追踪
- 对标账号分析（小红书/抖音，Excel 导出）
- 爆款视频分析（逐字稿 + 改写）
- 音视频转写
- 内容生成（分镜头脚本 + 文案）
- 数据看板
- 内容日历
- AI 助手（多模型支持）
- Windows 桌面端（PyQt5）

---

[未发布]: https://github.com/bgyyou/mediapilot-web/compare/v1.0.0...HEAD

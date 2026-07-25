# MediaPilot v3 发布检查清单

> 适用版本：v3.0.0（工程化上线升级版，2026-07-22 全面核验）
> 前端 11 个 tab 全接入路由（react-router）：trending / copywriting / shoot-script / subscription / content-library / topic-history / transcription / video-analysis / video-edit / analytics / settings
> 对标账号（competitors）已全栈下线；模板/演示假数据已清除（数据真实性原则）

## 后端

### 配置 & 环境
- [x] `.env` 含 `AI_API_KEY` / `AI_BASE_URL` / `AI_MODEL`（留空则用 provider 官方端点；第三方 relay 默认值已移除）
- [x] `DATABASE_URL` 指向 PostgreSQL（生产）或 SQLite（开发）；相对 sqlite 路径锚定项目根
- [x] `REDIS_URL` 可达，worker 能注册（真服务冒烟：`/queue/health` 返回 `registered_functions: [generate_copywriting_job, search_trending_job]`）
- [x] `JWT_SECRET` ≥ 32 字符且非占位符（settings 校验器在非 DEV_MODE 下拒绝弱 key，启动即失败；docker-compose 改为必填）
- [x] `DEV_MODE=false`（生产；本地开发显式 `DEV_MODE=true`）
- [x] `RATE_LIMIT_ENABLED=true`（默认 True，禁止关闭）
- [x] `SENTRY_DSN` 可选；填了则自动接入
- [x] `LOG_RETENTION_DAYS=7`（默认值，按日轮转；日志目录锚定项目根）
- [x] `CORS_ORIGINS` 生产环境显式列出（DEV_MODE=False 时不能为空，启动校验）

### 数据库
- [x] `alembic upgrade head` 成功执行（当前 head: `ce61b4138c40` v3_full_schema_sync；新库全链 upgrade + `alembic check` 零漂移已验证）
- [x] schema 单一来源：生产关闭 `create_all`（仅 DEV_MODE），Dockerfile 启动先跑迁移
- [ ] 备份策略：每日全量 + WAL 增量（**运维项，部署时配置**）

### 关键端点烟测（2026-07-22 真服务 + pytest 双重验证）
- [x] `GET /health` → `status: healthy`，DB + Redis + AI + transcribe 全部 OK（真服务冒烟通过）
- [x] `GET /queue/health` → `status: ok`，`registered_functions` 含 `generate_copywriting_job` / `search_trending_job`
- [x] `POST /api/v1/auth/register` / `POST /api/v1/auth/login` → token + refresh_token
- [x] `POST /api/v1/trending/search`（带 token）→ 含 `hot_topics`；无 token → 401（真服务验证）
- [x] `POST /api/v1/copywriting/generate`（三模式，pytest e2e 覆盖）
- [x] `POST /api/v1/shoot-script/generate`（三平台 × 三风格，pytest e2e 覆盖）
- [x] `GET /api/v1/subscriptions` / `POST` 创建订阅 → 扣配额 + 拒绝重复话题（真服务 + e2e）
- [x] `GET /api/v1/subscriptions/push/records` → 推送记录列表（e2e）
- [x] `GET /api/v1/content-library/contents` → 内容列表（真服务验证）
- [x] `GET /api/v1/content-library/hot-topic/{hot_topic_id}/contents` → 热点反查（e2e）
- [x] `POST /api/v1/content-library/topic-history` → 话题趋势曲线（e2e）
- [x] `POST /api/v1/media/upload`（带 token）→ 异步转写任务；扩展名白名单（.exe → 400）+ 大小上限（→ 413）真服务验证
- [x] `GET /api/v1/media/task/{id}` → 轮询；**需认证 + 归属校验**（无 token 401 / 跨用户 404，真服务验证）
- [x] `POST /api/v1/ai/tutor` → 关键词命中（真服务验证）/ LLM 兜底两条路径；无 token → 401
- [x] `GET /api/v1/user/preferences` / `PUT` → 偏好持久化（真服务验证；前端设置页已接入导航）
- [x] `GET /api/v1/analytics/dashboard?days=30` → 真实活动数据（真服务验证；前端数据分析页已接入）
- [x] `GET/POST /api/v1/calendar/events` → 事件 CRUD（e2e）
- [x] **安全加固复核**：`/ai/configure` 无 token 401 / 非 admin 403；`proxy-image` 内网地址 400（SSRF 白名单）——真服务全部验证
- ~~`POST /api/v1/competitors/search`~~（功能已下线，端点不存在）

### 自动化
- [x] `python -m pytest tests/ -q` 全绿：**494 passed / 4 skipped**（含 26 个安全契约用例 + lifespan 启动冒烟）
- [ ] AI Circuit breaker：连续 5 次失败进入冷却（30s）（**待实机观察**）
- [ ] Agent max_iterations 硬上限 10 不可突破（**待实机观察**）

## 前端
- [x] `npm run build` 通过；`npm test` 27 passed（含页面渲染冒烟）；`npm run lint` **0 error**（CI 硬门禁）
- [x] 路由化改造：`/` Hero + `/:tabId` 功能页，支持刷新保持 / 深链 / 前进后退；`/login` 死跳已修
- [x] 演示残留清除：Footer 假链接、AIChat 演示 alert、Express 假库 server.js、浏览器 whisper.js 均已删除
- [x] 用户反馈统一 toast（原生 alert 已清零）；Header 显示配额徽章
- [ ] `/trending` 显示 `today` 徽章（`is_today=true`）（**浏览器走查项**）
- [ ] `/copywriting` 三模式切换正常，"再改改"按钮触发改写（**浏览器走查项**）
- [ ] `/shoot-script` 9 组合生成 + 三格式导出（json/txt/csv）（**浏览器走查项**）
- [ ] `/subscription` 创建订阅 → 重复话题被拒绝 → 暂停/恢复 → 未读 badge（**浏览器走查项**）
- [ ] `/content-library` 列表 + 筛选 + 详情弹窗 + 删除（**浏览器走查项**）
- [ ] `/transcription` 文件上传 + 轮询 + 时间轴展示（**浏览器走查项**）
- [ ] `/video-analysis` B站视频解析 + 逐字稿（非 B站返 422）（**浏览器走查项**）
- [ ] `/video-edit` 上传 → AI 剪辑 → 预览/时间轴/下载（**浏览器走查项**）

## 部署链路
- [x] `docker compose config` 校验通过；`version:` 过时字段已移除
- [x] nginx `/api` 反代（SSE 关缓冲 + 100m 上传上限）配置就绪
- [ ] `docker compose up` 全栈起（**本机 Docker 代理 127.0.0.1:7890 未运行导致基础镜像拉取失败，需在能访问 Docker Hub 的环境执行**）
- [ ] CI 全绿（ESLint 硬门禁 / backend pytest + Redis service / 前端 build / docker build 不再软失败）——配置已就绪，待推送后验证

## 监控 & 回滚
- [ ] Sentry 收到一条 test event（如配置）（**部署时验证**）
- [ ] 日志面板能看到 `req_id` 贯通的访问日志（中间件已就位，**部署时验证**）
- [ ] 回滚预案：上一稳定标签 + DB 备份恢复脚本路径（**运维项**）
- [ ] **APScheduler 推送任务验证**：每日 08:00 订阅推送，确认 push records 入库且 `next_push_at` 推进（**部署后观察**）

## 已知限制
- 真实平台 API（灰豚/新榜）未接入时不返回 demo 数据，如实降级（数据真实性原则）
- Whisper 本地转写在 Docker 镜像中不可用（精简镜像不含 torch），容器内请配 `TRANSCRIBE_ENGINE=volcengine/aliyun`
- 数字人视频生成（需求 7）未开始；media 转写/剪辑仍是 in-process 任务（重启会标记 failed 提示重新上传），迁移 ARQ 列入后续迭代
- `desktop/` PyQt5 桌面端冻结，不在本次上线范围

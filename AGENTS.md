# AGENTS.md

MediaPilot — 新媒体人一站式提效工具（热点 → 文案 → 脚本 → 视频 → 发布）。Full-stack: FastAPI/Python 后端 + React 19/Vite 前端 + PyQt5 桌面端。详见 `CLAUDE.md`（项目总体上下文、已完成需求、Phase 路线图）。

## Setup commands

**Backend** (Python 3.11+, port 8000):
- Install: `cd backend && python -m venv .venv && .venv\Scripts\activate; pip install -r requirements.txt`
- Migrate DB: `cd backend && alembic upgrade head`
- Run API: `cd backend && python -m uvicorn main:app --port 8000`
- Run worker (Redis required): `arq backend.worker.Worker`
- Tests: `cd backend && pytest` (unit + e2e, ~430 cases)
- Redis: `docker run -d -p 6379:6379 redis:7-alpine`

**Frontend** (Node ≥ 18, port 5173):
- Install: `cd web && npm install`
- Dev: `cd web && npm run dev` (http://localhost:5173)
- Build: `cd web && npm run build`
- Lint: `cd web && npm run lint`
- Test: `cd web && npm test` (Vitest)

**Desktop** (PyQt5):
- 见 `desktop/README.md`

## Project layout

- `backend/` — FastAPI 后端（`api/` 路由、`services/` 业务、`repository/` 数据访问、`scrapers/` 爬虫、`models/` Pydantic+ORM、`core/` AI/转写引擎、`worker.py` ARQ 异步入口）
- `web/` — React 19 前端（`src/pages` 页面、`components` 组件、`services` API 封装、`hooks` 业务、`contexts` 状态、`routes` 路由）
- `desktop/` — PyQt5 桌面端（`gui/` 界面、`api_client.py` 后端通信）
- `docs/` — 产品文档（PRD / CHANGELOG / 截图）
- `backend/tests/` — pytest 单测与 e2e（`unit/` + `e2e/`）

## Code style

- **Backend**: Python 类型注解 + Pydantic v2 models；服务层抛 `ValueError`，API 层按文案区分 400/403/404；Repository 模式封装所有 DB 访问。
- **Frontend**: React 函数组件 + Hooks；Tailwind CSS 工具类；API 调用集中在 `services/`，页面只组合不直发请求。
- 测试 mock 仅用于打桩 I/O 边界（网络/DB/外部 API）；**禁止用 mock 假数据伪造产品功能**（详见 CLAUDE.md "数据真实性原则"）。
- 端口规范：前端 5173 / 后端 8000 / Redis 6379 —— 严禁修改。

## Testing instructions

- Backend 单测 + e2e：`cd backend && pytest`（当前 553 passed / 4 skipped；注意用全局 `python -m pytest`，backend/.venv 未装 pytest）
- Backend 单跑某文件：`pytest tests/unit/test_<name>.py -v`
- 前端单测：`cd web && npm test`（Vitest run 模式 + jsdom；含 `pages.smoke.test.jsx` 页面渲染冒烟）
- 新功能必须配套测试；修 bug 必须先复现再修，断言指向真实契约字段。
- 提交前：`pytest` 全过 + `npm run lint` 无 error（CI 硬门禁，ESLint 0 error / 仅存量 warning）。

## Deployment（v3 工程化上线后）

- **Docker**：`docker compose up -d`（backend:8000 + frontend:80/nginx + redis:6379）。backend 镜像用 `requirements-server.txt`（无 torch/whisper/playwright/PyQt5），启动先跑 `alembic upgrade head`。
- **Schema 单一来源是 alembic**；`create_all` 仅 DEV_MODE 下执行。改模型必须生成迁移并跑 `alembic check` 验证零漂移。
- **路径锚定**：相对路径（UPLOAD_DIR / sqlite / logs）一律锚定项目根（`settings.PROJECT_ROOT`），容器内数据在 `/app/data`。
- **nginx**：前端容器 `web/nginx.conf` 反代 `/api → backend:8000`（SSE 关缓冲，上传上限 100m）。
- **前端路由**：react-router v7，`/` = Hero，`/:tabId` = ContentPage（tabId ∈ `routes/route_paths.js`）；跨页跳转用 navigate 或 `tab-change-with-data` 事件。
- **用户反馈**：统一 `utils/toast.js` 的 `toast.success/error`（App 挂 `<Toast />`），禁用原生 `alert()`。

## PR & commit conventions

- 主分支：`main`；功能分支从 main 切出，PR 合回 main。
- Commit：`feat:` / `fix:` / `refactor:` / `docs:` / `test:` / `chore:` 前缀。
- 单 PR 聚焦一个需求（Phase 1 任务 ID / Phase 2 任务 ID）。
- 改动跨 backend + frontend + tests 时，三个目录都要包含在内。

## Security

- **绝对不提交** `.env` / `tok.txt` / `test_token.txt` 等含密钥文件；`.gitignore` 已配置。
- `AI_API_KEY` / 数据库密码等仅从环境变量读取，绝不硬编码。
- JWT 密钥（`SECRET_KEY`）生产环境必须替换。
- 用户隔离：所有内容/订阅/转写/剪辑接口按 `Depends(get_current_user)` 隔离，**禁止用 `ensure_dev_user` 走默认用户**（CLAUDE.md 历史 bug #1）。
- **禁止新增匿名端点**：除 register/login/health/proxy-image（域名白名单）外，所有 `/api/v1/*` 必须 `Depends(get_current_user)`；管理类操作（如 `/ai/configure`）还需 `is_admin`。
- 上传必须过扩展名白名单 + `MAX_UPLOAD_SIZE` 上限（`api/media.py` 的 `_validate_extension` / `_read_upload_capped`）。
- **媒体文件端点**（preview/download/segment-audio）：`<video>/<audio>` 标签无法带 Bearer，用 `get_current_user_flexible`（`?token=` 查询参数回退）；普通 API 仍用 `get_current_user`。
- **媒体任务**：失败必须退费（refund_quota）；LLM 部分失败写 warnings 透出，不静默降质；并发走 `_EDIT_SEMAPHORE`（默认 1）。

## Project-specific rules（不可妥协）

1. **数据真实性原则**：无真实数据源/AI 不可用时，必须如实降级（degraded / 报错 / 返回空），**禁止用模板拼的假数据冒充**。
2. **AI 内容格式**：禁止 `#` 字符；输出必须工整（标题 + 钩子 + 文案主体）；避免 AI 套话（"本文""综上所述"）。
3. **端口不变**：5173 / 8000 / 6379。
4. **测试基础设施**：后台异步任务（ARQ / 调度器）的 session 必须重定向到测试内存引擎；测试基建修复见 CLAUDE.md。
5. **服务层异常语义**：抛 `ValueError("XXX不存在")` / `ValueError("XXX无权")`，API 层按 message 区分 404/403/400 —— 不要笼统 400。

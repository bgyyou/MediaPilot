# MediaPilot Architecture Specification (`docs/ARCHITECTURE.md`)

> **版本**：`v1.0-master`（权威定稿，取代根目录 `v0.1.0` 原型版 `ARCHITECTURE.md`；根目录版本将在 `PR #1` 替换为指向本文档的索引）  
> **适用范围**：`bgyyou/MediaPilot` 公开开源仓 `Stage 0` 至 `Stage 6` 全生命周期工程实现。

---

## 1. 系统定位与 `v0.1.0` 现有资产盘点

MediaPilot 是 **AI-Native 内容营销创作台**。首批落地场景为创作者与 FDE（Forward-Deployed Engineer）使用「老板听得懂的大白话 + 拟人速度的真实操作录屏 + 电影级动效」产出高转化 9:16 短视频，精准吸引智能体开发、AI 提效工作流与单一场景 SKU 的 B2B 客户；架构同时向前兼容多账号矩阵、参考视频风格与逐字稿逆向克隆。

### 1.1 基于 `chore/v0.1-a24-foundation`（`c6c4e66`）的资产处置矩阵

| 现有模块/文件 | 处置结论 | 说明与改造边界 |
| :--- | :--- | :--- |
| `scripts/secret_guard.py`、`.github/workflows/ci.yml`、`.gitignore`、`.env.example` | **直接保留** | 四道开源防泄密门禁已完备，后续阶段持续作为 CI 强阻断条件。 |
| `backend/app/memory/store.py`、`defaults.py` | **保留并增强** | WorkBuddy 三层显式 Markdown 记忆（`PILOT_SOUL.md` / `TASTE_MEMORY.md` / `FLIGHT_LOG.md`）继续落盘在 `runtime_data/memory/`，新增纠偏自动蒸馏写入接口。 |
| `backend/app/core/state_dag.py` | **升级重构** | 保留 `CASPool` SHA-256 不可变对象池；将线性 `RevisionRecord[]` 升级为带 `parent_rev_id`、`branch_id`、`pi_entry_id` 的真正分叉树，实现 `SessionManager ↔ CAS` 1:1 强绑定。 |
| `backend/app/agents/director.py`、`specialists.py` | **彻底重构** | 废弃 `v0.1.0` 硬编码 4 段离线 mock 与裸 `httpx` 直连；改为桥接 **`Pi`（`pi-coding-agent` SDK / `--mode rpc`）** 扩展运行时与 3 类隔离临时会话。 |
| `backend/app/skills/registry.py` | **升级重构** | 废弃按阶段预拼接至计划的模式；改为 KV-Cache 安全的按需工具调用 `load_skill(skill_id)`，将 Skill 正文追加到对话尾部。 |
| `backend/app/api/routes.py`、`schemas.py` | **扩展重构** | 保留 REST + SSE 主干，新增 4 层意图入口 `/api/v1/intent`、Parent+LightRAG 知识库路由、音频/视觉/录屏工坊路由及定向波纹热修路由。 |
| `frontend/tailwind.config.js`、`index.css` | **直接保留** | A24 暖黑曜石色板、衬线/等宽字体栈与 1px 发丝线样式保留为视觉底座。 |
| `frontend/src/App.tsx`、`ScreeningRoom.tsx`、`DirectorsMonitor.tsx`、`CinemaMonitor.tsx`、`MemoryVault.tsx` | **大幅瘦身重构** | 砍掉主界面 80% 工程黑话，按根目录 `DESIGN.md` v2.0 重构为「5 步极简主舞台 + 底部 `Pilot Bar` + 右上角唯一动态主按钮 + 默认折叠开发者抽屉」，并接入 Gemini 生图视觉槽位。 |
| 历史 2026-07 遗留代码 | **完全忽略** | 已于 `442a618` 退休，不参考、不复用、不迁移。 |

### 1.2 主人拍板默认模型基线与仓库外密钥加载规范

1. **默认主控 LLM**：锁定 **Gemini 主控（`gemini-3-flash-preview` / `gemini-3.5-flash-lite`）** 为默认推理与 4 层意图路由底座，支持通过环境变量可选切换 **DeepSeek**（如 `deepseek-chat`）或其他兼容接口；未配置有效 Key 时自动回退确定性离线桩（`DeterministicStubPiBridge` / `deterministic_offline`）。
2. **默认 Embedding 与可插拔检索层**：锁定 **Gemini Embedding（`gemini-embedding-001` / `gemini-embedding-2`，3072 维 MRL 多语言稠密向量）** 为 `LightRAG` 默认向量源；支持配置可插拔切换 **阿里云百炼 `text-embedding-v4`**、**硅基流动 `bge-m3`**，在零 Key 离线环境或无 AVX 指令集宿主机上自动平滑降级为纯标准库 **`SQLite FTS5`** 全文检索。
3. **目标内容平台范围**：面向 **抖音 / 小红书 / 微信视频号 / X / Reddit** 五平台双通道合规架构（开源默认：`DailyHotApi` + `Reddit 官方免费 OAuth 100 QPM` + `xiaohongshu-mcp` 本地扫码 + 全平台单链接/本地 MP4 投喂拆解；进阶可选：`TikHub API` + X 官方 `xurl` 按量 API），不包含 B 站方向。
4. **仓库外私密 Key 安全加载链**：后端配置层按 **`进程显式环境变量 > 仓库外 ~/.mediapilot/.env > 项目根目录 .env`** 顺序读取密钥配置；真实 Key 严禁入库（由 `scripts/secret_guard.py` 强制拦截 `AIza...`、`AQ....`、`sk-...` 等前缀），且严禁在任何 API 响应、健康检查或日志中回显真实密钥明文。

---

## 2. 全局系统拓扑

```mermaid
flowchart TB
    subgraph CLIENT["Web-First Frontend (React 19 + TS + Tailwind)"]
        STAGE["5-Step Minimal Stage\n选题 · 脚本 · 声音 · 画面 · 成片"]
        PBAR["Pilot Bar (Bottom)\n隐式视觉焦点 + 自然语言指令"]
        DRAWER["Collapsed Developer Drawer\nSession Tree · CAS · Skills · Memory"]
        PBRIDGE["PlatformBridge Interface\nWebAdapter (v0.1-v0.4) / ElectronPreload (v0.5+)"]
    end

    subgraph CP["FastAPI Control Plane (Python 3.11+, 127.0.0.1:8000)"]
        API["REST /api/v1/* + SSE /api/v1/events"]
        INTENT["4-Layer Intent Router\nFocus Anchor · 3-Tier Blast Radius · Next CTA · Distillation"]
        SYNC["Dual-Sync Coordinator\nPi SessionManager <-> CAS DAG (1:1)"]
        HOTFIX["Ripple Hotfix & FFmpeg Stitcher\nSegment Hash Cache + -14.0 LUFS"]
    end

    subgraph PI["Pi Agent Runtime (Node 20+ / TypeScript, Extensions Only)"]
        MASTER["Persistent Master Session\nPilotDirector + Frozen KV-Cache Prefix"]
        EXT["MediaPilot Pi Extension\npi.registerTool() + transformContext() + Compaction"]
        S1["Isolated Session: VisualCodeArtist\nHyperFrames Blueprints & Shaders"]
        S2["Isolated Session: ComputerUseOperator\nHuman-Paced Real Screen Capture"]
        S3["Isolated Session: RuthlessCritic\nIndependent QA & Risk Blacklist Gate"]
    end

    subgraph DATA["Local Persistence (runtime_data/, git-ignored)"]
        MEM["WorkBuddy 3-Tier Markdown\nPILOT_SOUL · TASTE_MEMORY · FLIGHT_LOG"]
        CAS["CAS SHA-256 Blob Pool\nSnapshots · Audio · Frames · Segments"]
        SESS["Pi JSONL Session Trees\n1:1 Mapped entryId <-> rev_id"]
        KB["Two-Layer Knowledge Base\nFull-Text Parent Store + LightRAG Graph"]
    end

    STAGE <--> API
    PBAR --> API
    DRAWER <--> API
    STAGE -. OS capability .-> PBRIDGE

    API <--> INTENT
    INTENT <--> MASTER
    MASTER <--> EXT
    EXT --> S1
    EXT --> S2
    EXT --> S3
    EXT <--> SYNC
    EXT <--> KB
    EXT <--> HOTFIX

    SYNC <--> CAS
    SYNC <--> SESS
    MASTER -. frozen soul at boot .-> MEM
    INTENT -. distill correction .-> MEM
```

---

## 3. 核心模块一：`Pi` Agent 底座与 `SessionManager ↔ CAS` 1:1 绑定

### 3.1 选型约束与零魔改原则

1. **底座选定为 `Pi`（`@mariozechner/pi-agent-core` / `@mariozechner/pi-coding-agent`）**，明确不采用任何内部耦合框架（如 `DSH`）。
2. **禁止 Fork 或魔改 `Pi` 内核源码**。所有 MediaPilot 业务能力通过标准 **Pi Extensions**（`agent_runtime/extensions/mediapilot.ts`）注册：
   - 工具注册：`pi.registerTool(...)` 暴露领域工具（脚本读写、弹药库检索、按需 Skill 加载、专家派发、定向热修、CAS 分叉/回退）。
   - 生命周期钩子：`pi.on("context", ...)` 执行上下文指针卸载与陈旧工具结果裁剪；`pi.on("session_before_compact", ...)` 保留关键状态摘要；`pi.on("tool_result", ...)` 截断大对象并落盘 CAS。
3. **进程间桥接协议（Python Control Plane ↔ Node Pi Runtime）**：
   - 首选 **`pi --mode rpc`（newline-delimited JSON-RPC over stdio）** 或独立轻量 Node Sidecar（封装 `createAgentSession()` 并暴露 localhost NDJSON RPC）。两种形态对外共享同一套 Python 抽象接口 `PiRuntimeBridge`（见下节），具体默认模式以 Helium `H-01` 实测延迟与异常恢复结论为准。

### 3.2 `PiRuntimeBridge` 抽象契约（Stage 0 落接口，Stage 1 接实机）

```python
class PiTurnRequest(BaseModel):
    episode_id: str
    session_file: str                 # runtime_data/sessions/{episode_id}.jsonl
    target_entry_id: str | None       # 当前 HEAD 绑定的 Pi tree entryId
    user_message: str                 # 经 4 层意图引擎结构化后的用户指令
    focus_context: FocusContext       # 隐式视觉焦点锚点
    blast_radius_policy: Literal["auto_tier1", "propose_tier2", "confirm_tier3"]

class PiTurnEvent(BaseModel):
    event_type: Literal[
        "token_delta", "tool_call_start", "tool_call_end",
        "fork_options", "confirm_required", "checkpoint_committed", "error"
    ]
    pi_entry_id: str | None = None
    rev_id: str | None = None
    payload: dict[str, object]
```

### 3.3 常驻主控会话 vs 3 类隔离专家会话

| 角色 | 会话生命周期 | 创建方式 | 输入上下文边界 | 输出落盘与回传 |
| :--- | :--- | :--- | :--- | :--- |
| **`PilotDirector`（主控）** | 单条视频常驻（持久化 JSONL 树） | `SessionManager.open(session_file)` | 冻结前缀 + 对话历史 + CAS 轻量指针 + 尾部按需 Skill | 仅持有意图决策、工具结果摘要与 `rev_id` 指针，绝不内联大体积 HTML/图片/视频 |
| **`VisualCodeArtist`** | 单次任务隔离，用完即毁 | `createAgentSession({ sessionManager: SessionManager.inMemory() })` | 仅当前单镜 `Beat` JSON + 激活 `StyleDNA` + 命中的 HyperFrames 蓝图/Registry 片段 | 生成 HyperFrames 合成源码与渲染静帧存入 CAS，向主控只返回 `{comp_hash, preview_url, summary}` |
| **`ComputerUseOperator`** | 单次任务隔离，用完即毁 | `createAgentSession({ sessionManager: SessionManager.inMemory() })` | 仅录屏脚本步骤 + 目标应用/URL + 9:16 裁切框 + 脱敏规则 | 驱动拟人 Bézier 光标与自然停顿（650–1100ms）录制真实操作 `.mp4` 存入 CAS，回传 `{clip_hash, duration_sec, keyframe_urls}` |
| **`RuthlessCritic`** | 独立冷启动审片会话（与创作会话零共享偏见） | `createAgentSession({ sessionManager: SessionManager.inMemory() })` | 渲染抽帧拼图（contact sheet）+ 响度/节奏遥测 + 完整口播稿 + `PILOT_SOUL.md` + `DESIGN.md` + 风控黑名单 | 输出严格 JSON 判决：`{verdict: "pass" \| "block", blocking_issues[], line_fixes[]}` |

### 3.4 `SessionManager` 分支树 ↔ CAS 资产快照 1:1 绑定协议

任何单步修改、分叉对比或回退，**必须保证 AI 对话记忆与视频分镜素材同步切换**，杜绝「画面回退到 REV 02 但 AI 还在按 REV 05 瞎聊」的状态撕裂。

```json
{
  "rev_id": "rev_01J9X4K8M2",
  "rev_number": 4,
  "rev_label": "REV 04",
  "branch_id": "main",
  "parent_rev_id": "rev_01J9X4G1A0",
  "pi_session_file": "runtime_data/sessions/ep-sample-ledger-01.jsonl",
  "pi_entry_id": "entry_0042",
  "episode_blob_hash": "sha256:9f84c2...",
  "asset_manifest_hash": "sha256:3a17e0...",
  "changed_scope": "beat",
  "changed_beat_id": "beat-02",
  "summary": "第 02 镜台词改短并切换真机录屏",
  "created_at": "2026-12-30T02:15:00Z"
}
```

#### 三类状态迁移的原子不变量

1. **普通提交（Commit）**：先将新 `EpisodeSnapshot` 与 `AssetManifest` 写入 CAS（SHA-256 校验落盘）→ 获取本次 Pi 回合的最新 `pi_entry_id` → 原子写入 `RevisionNode` 并推进 `branch_heads[branch_id]`。若 CAS 写入失败，不推进 `HEAD`。
2. **分叉试稿（Fork）**：当用户触发中风险多方案对比或从历史版本尝试新方向时，调用 `SessionManager.branch(parent.pi_entry_id)` 创建对话新分支，同时 CAS DAG 创建新 `branch_id` 指向同一 `parent_rev_id`。用户在界面切换方案时，前端提交 `branch_id`，后端同步切换 Pi 活动叶节点与 CAS 资产视图。
3. **无损回退（Rollback）**：
   - **整片回退**：非破坏性追加——调用 `SessionManager.branch(target.pi_entry_id)` 将对话上下文精准拨回目标节点，同时写入新 `RevisionNode` 复制目标 `episode_blob_hash` 与 `asset_manifest_hash`（保留完整审计链，支持再次前进）。
   - **单镜回退**：保持其余镜头与当前 `HEAD` 不变，仅替换 `beat_id` 对应的文案/音频/画面哈希，向 Pi 当前叶节点追加一条结构化系统观察消息 `<beat_rollback beat_id="beat-02" from_rev="REV 02" />`，随后触发单镜波纹重合成。

---

## 4. 核心模块二：`Web-First` 架构与后期薄 `Electron` 壳边界

### 4.1 严格分层铁律

1. **业务层零 Electron 耦合**：`frontend/src/` 下所有视图、组件、状态与 API 调用**严禁出现 `window.electronAPI`、`window.require` 或 `ipcRenderer`**。CI 静态检查将在 Stage 0 加入禁用规则。
2. **纯 HTTP + SSE 通信**：前端仅通过相对路径 `/api/v1/*`（开发态由 Vite 代理至 `127.0.0.1:8000`）与 `EventSource("/api/v1/events")` 驱动，天然支持本地开源 Web 自托管与未来云端部署。
3. **统一平台能力适配器（`frontend/src/platform/bridge.ts`）**：

```ts
export interface PlatformBridge {
  readonly runtime: 'web' | 'electron';
  pickDirectory(): Promise<string | null>;
  checkScreenCapturePermission(): Promise<'granted' | 'denied' | 'unsupported'>;
  revealInFileManager(relativePath: string): Promise<void>;
}
```

- `v0.1 – v0.4`（Stage 0–5）：仅加载 `webBridge.ts`（使用浏览器文件选择器与服务端相对路径）。
- `v0.5 / v1.0`（Stage 6）：在仓库新增极薄 `desktop/` 目录（总代码量严格控制在 **400 行以内**），仅负责：
  1. 启动并守护本地 FastAPI + Pi RPC 子进程（分配空闲回环端口并注入单次随机 `X-MediaPilot-Session` 头）；
  2. 提供无边框暖黑沉浸窗口（`backgroundColor: '#0A0A09'`、`titleBarStyle: 'hiddenInset'`，杜绝启动白屏闪烁）；
  3. 通过 `contextBridge` 注入 `PlatformBridge` 的原生实现（目录选择、macOS/Windows 屏幕录制权限预检、成片目录定位）。

### 4.2 REST & SSE 核心契约演进表

| 阶段 | 端点 | 职责 |
| :--- | :--- | :--- |
| Stage 0 | `GET /healthz`、`GET/PUT /api/v1/memory/{tier}`、`GET /api/v1/proposals`、`GET/POST /api/v1/episodes/*`、`POST /api/v1/intent`、`POST /api/v1/intent/confirm`、`GET /api/v1/events` | 开源地基、显式记忆、分镜读写、4 层意图离线桩闭环与 SSE 事件流 |
| Stage 1 | `POST /api/v1/intent`（升级真实 Pi 桥接）、`POST /api/v1/episodes/{id}/fork`、`GET /api/v1/episodes/{id}/tree` | 真实 Pi 4 层强意图路由、Session↔CAS 分叉树查询与双同步回退 |
| Stage 2 | `POST /api/v1/knowledge/ingest`、`POST /api/v1/knowledge/query`、`GET /api/v1/knowledge/parents/{doc_id}`、`POST /api/v1/topics/generate` | 整篇 Parent 入库、LightRAG 检索与基于弹药库的真实选题生成 |
| Stage 3 | `POST /api/v1/voices/profiles`、`POST /api/v1/episodes/{id}/beats/{beat_id}/synthesize`、`GET /api/v1/media/cas/{sha256}` | 声音样本管理、单句高情感语音克隆与 `-14.0 LUFS` 音频流 |
| Stage 4 | `POST /api/v1/episodes/{id}/beats/{beat_id}/visual`、`POST /api/v1/capture/record`、`GET /api/v1/hyperframes/catalog` | 5 路视觉素材生成、拟人录屏任务与 HyperFrames 渲染 |
| Stage 5 | `POST /api/v1/episodes/{id}/export`、`POST /api/v1/episodes/{id}/hotfix`、`POST /api/v1/episodes/{id}/critic` | 成片级联合成、单镜波纹热修与独立审片门禁 |
| Stage 6 | `POST /api/v1/style-dna/extract`、`POST /api/v1/style-dna/{dna_id}/apply` | 参考 MP4 风格/逐字稿 DNA 逆向提取与一键套用 |

---

## 5. 核心模块三：整篇 Parent 存储 + `LightRAG` 知识图谱双层检索

### 5.1 为什么绝不切碎爆款逐字稿

一条 350–500 字的高转化短视频逐字稿，其价值核心在于**完整的起承转合节奏**（前 2.5 秒钩子 → 真实场景共鸣 → 反常识转折 → 眼见为实证明 → 收口引导）。传统向量库按 150–200 token 切片会把钩子和转折拆散，导致模型学到碎片套话而非完整结构。

### 5.2 双层架构设计

```mermaid
flowchart LR
    RAW["原始素材入库\n(逐字稿 / 老板原话 / 账本 / 黑名单 / DNA)"]
    RAW --> L1["Layer 1: Full-Text Parent Store\nruntime_data/knowledge/parents/{cat}/{doc_id}.json\n整篇原文不可切分 + 数据/转化标签"]
    RAW --> EXT["结构化图谱抽取"]
    EXT --> L2["Layer 2: LightRAG Knowledge Graph\n人群 -> 痛点 -> 钩子句式 -> 情绪转折 -> 证明方式 -> parent_doc_id"]
    Q["Pi 工具调用: search_knowledge(query, categories)"] --> L2
    L2 -->|"命中跨行业同构节点\n返回 parent_doc_id[]"| L1
    L1 -->|"水合 Top-K (<=3) 完整整篇原文"| Q
```

### 5.3 五类必入库资产 Schema

所有资产落盘在 `runtime_data/knowledge/parents/{category}/{doc_id}.json`，统一外层信封如下：

```json
{
  "doc_id": "kb_viral_0012",
  "category": "viral_scripts | boss_quotes | delivery_ledger | risk_blacklist | visual_rhythm_dna",
  "title": "外贸装柜少两板货：三张纸对不上账",
  "full_text": "（完整未切分原文，350-500字原样保留，含气口标注）",
  "tags": ["外贸工厂", "对账漏洞", "B2B线索"],
  "metrics": {
    "views": 184000,
    "saves": 6200,
    "qualified_leads": 19,
    "conversion_grade": "A"
  },
  "structured_meta": {},
  "verified": true,
  "sha256": "...",
  "created_at": "2026-12-30T02:15:00Z"
}
```

| 序号 | 资产类别（`category`） | 核心字段（`structured_meta`） | 在创作链路中的强约束作用 |
| :--- | :--- | :--- | :--- |
| **01** | `viral_scripts`（整篇爆款帖与逐字稿） | `hook_type`、`turn_timestamp_ratio`、`word_count`、`audience_role`、`source_platform`（`douyin \| xiaohongshu \| weixin_channels \| x \| reddit`） | 跨行业结构检索（通过 LightRAG + Gemini Embedding 3072 维 MRL 找同构痛点/钩子），始终返回**完整原文**供脚本起稿参考结构而非抄字 |
| **02** | `boss_quotes`（老板原话/访谈/评论区吐槽） | `speaker_industry`、`raw_slang_terms[]`、`pain_intensity`、`source_channel` | 为「老板听得懂的大白话」提供真实口语锚点，防止模型退化成互联网黑话 |
| **03** | `delivery_ledger`（自身交付账本与 SKU 能力边界） | `sku_name`、`deliverable_scope`、`real_case_metrics`、`hard_boundaries[]`（明确不能做什么） | **绝对事实锚点**：脚本文案、实操录屏展示数字与承诺必须在能力边界内可溯源 |
| **04** | `risk_blacklist`（平台风控红线与毙稿负样本） | `severity ("block" \| "warn")`、`banned_patterns[]`、`platform`、`rejection_reason` | 被 `RuthlessCritic` 与脚本实时检查强引用，命中 `block` 级红线禁止进入导出 |
| **05** | `visual_rhythm_dna`（可复用视觉与节奏 DNA 配方） | `avg_shot_sec`、`pause_distribution[]`、`hyperframes_blueprints[]`、`capture_template_id`、`caption_area_ratio` | 对接 HyperFrames 22 蓝图与录屏模板，直接支撑 Stage 6 视频风格与逐字稿结构克隆 |

---

## 6. 核心模块四：KV-Cache 安全上下文工程

严格吸收 Anthropic / Manus / OpenHands / Pi 生产实践，用 4 条硬规则守住 Prompt Caching 命中率与长会话稳定性：

1. **前缀绝对冻结（Prefix Freeze）**：
   - 会话初始化时将 `[Static System Prompt] + [PILOT_SOUL.md 冻结快照] + [按字母序排序的静态 Tool JSON Schema]` 锁定为字节级恒定前缀。
   - **严禁**把当前时间戳、动态步骤编号、临时 Skill 正文或易变镜头 JSON 拼入 System Prompt。
   - 若用户在中途编辑了 `PILOT_SOUL.md`，当前会话仅在尾部追加一条 `<soul_delta>` 消息；新前缀仅在新建会话或触发显式 Compaction 时刷新。
2. **专家 Skill 尾部按需加载（Tail-Appended Skills）**：
   - 所有节点 Skill（如 `owner_plain_speech`、`hyperframes_choreography`、`computer_use_capture`、`ruthless_critic_audit`）均以静态摘要目录存在于工具描述中。
   - 仅当主控或隔离专家需要该能力时，调用 `load_skill(skill_id)`，Skill 正文作为标准 `toolResult` **追加在对话尾部**，前缀 KV-Cache 100% 不失效。
3. **大体积产物文件系统卸载（Filesystem Offloading）**：
   - 凡单次工具输出超过 **4 KB**（HyperFrames HTML、LightRAG 原始子图、截图/视频帧、完整音频波形数据），由 Pi Extension 的 `tool_result` 拦截器强制写入 `runtime_data/cas/`，对话中仅保留 `< 300 bytes` 指针：
     ```json
     {"cas_ref": "sha256:8c12...", "kind": "hyperframes_html", "bytes": 28410, "summary": "beat-02 三单对比动效预览已生成"}
     ```
4. **复用 Pi 原生裁剪与压缩（Zero Reinvention）**：
   - 通过 `pi.on("context")`（即 `transformContext()`）对超过 6 轮的旧工具大返回值替换为一行摘要指针。
   - 当上下文占用达到模型上限 **75%** 时，直接复用 Pi 原生 `Compaction` 流程压缩已完成航段，同时通过 `session_before_compact` 钩子保留当前 `episode_id`、`HEAD rev_id` 与待确认事项清单。

---

## 7. 核心模块五：4 层强意图识别引擎

用户通过底部 `Pilot Bar` 发出一句极短人话（如「这里太书面」「换成真录屏」「重来，节奏快一点」），无需填写任何表单，经由 `POST /api/v1/intent` 按四层链路确定性消歧与执行：

### 7.1 请求与响应契约

```json
// POST /api/v1/intent
{
  "episode_id": "ep-sample-ledger-01",
  "utterance": "这句太书面，换老板大白话",
  "focus": {
    "active_stage": "script",
    "focused_shot_id": "beat-02",
    "playback_sec": 6.4,
    "selected_text": "三张纸从来没对上过",
    "selected_range": [26, 35]
  }
}
```

```json
// Response (Union by execution_tier)
{
  "intent_id": "int_01J9X5...",
  "resolved_target": { "beat_id": "beat-02", "scope": "selected_text" },
  "execution_tier": "tier1_silent | tier2_fork | tier3_confirm",
  "summary": "已把第 02 镜选中句子改得更口语，可直接撤销。",
  "undo_rev_id": "rev_01J9X4...",
  "new_rev_id": "rev_01J9X5...",
  "fork_options": [
    {
      "option_id": "opt_a",
      "title": "方案 A · 仓库算账口吻",
      "preview_text": "三张纸凑一块，从来就没对上过数。",
      "thumbnail_url": null
    }
  ],
  "confirm_spec": {
    "confirm_token": "cfm_01J9X5...",
    "message": "将重录第 02 镜真机操作并局部重合成，预计 18 秒。",
    "estimated_seconds": 18,
    "affected_beats": ["beat-02"]
  },
  "next_cta": {
    "label": "去配音",
    "target_stage": "voice",
    "enabled": true,
    "quick_actions": ["试听全片", "历史版本"]
  }
}
```

### 7.2 四层职责分解

| 层级 | 名称 | 核心机制 |
| :--- | :--- | :--- |
| **Layer 1** | **隐式视觉焦点锚定** | 前端实时维护 `FocusContext {active_stage, focused_shot_id, playback_sec, selected_text, selected_range}`。当用户停在第 `6.4s` 说「换真录屏」，直接按时间码反查命中 `beat-02` 的视觉轨，零追问。 |
| **Layer 2** | **按爆炸半径三档执行** | **Tier 1（低风险 / 局部 / <2s / 零外部费用）**：单句微调、气口增减、已有变体切换 → **静默直改 + 轻量撤销条**；<br>**Tier 2（中风险 / 创作分叉 / 2–8s）**：换开场钩子、选画面风格、调声音情绪 → **弹出 2–3 张极简视觉分叉小卡**供一点即选；<br>**Tier 3（高耗时 / 高成本 / 影响多镜 / >10s）**：启动真实 Computer-Use 录屏、AI 视频生成、全片重配或整片渲染 → **弹出 1 句人话确认条（含预计秒数与波及镜数）**，用户确认后调用 `POST /api/v1/intent/confirm` 执行。 |
| **Layer 3** | **下一步状态机** | 根据当前 `EpisodeSnapshot` 完备度自动推算右上角唯一动态主按钮文案与目标视图：`选题(进入脚本)` → `脚本(去配音)` → `声音(配画面)` → `画面(审片导出)` → `成片(导出成片)`。 |
| **Layer 4** | **撤销/纠偏自动蒸馏** | 监听 `rollback` 事件与纠偏类话术（「别用这种词」「字挡住表格了」「语速太慢」），在后台异步提炼为去重后的 1 行偏好规则，写入 `FLIGHT_LOG.md` 并向 `TASTE_MEMORY.md` 合并（带 1 键撤销标记），让系统越用越懂创作者品味。 |

---

## 8. 成片后定向波纹热修与多路素材合成架构

### 8.1 5 路视觉素材统一产物协议（`VisualSourceSpec`）

每一镜（`Beat`）的画面轨均声明为 5 路之一，并统一渲染为标准 **1080×1920 @ 30fps（H.264 / yuv420p）** 片段：

1. **`computer_use_capture`（拟人真实录屏）**：`ComputerUseOperator` 在真实浏览器或桌面应用执行拟人速度操作（平滑 Bézier 鼠标轨迹、650–1100ms 停顿阅读、聚焦高光裁切至 9:16），杜绝僵硬瞬移与假界面截图。
2. **`hyperframes_motion`（电影级动效合成）**：调用 HyperFrames（22 个发布级动效蓝图、400+ Registry 视觉块、Three.js / WebGL Shader 转场与字幕动效），结合 A24 暖黑字体规范或叠加在实拍/生图背景之上，彻底告别枯燥暗底 PPT。
3. **`ai_image_still`（AI 电影静帧 + 镜头微运动）**：通过 Gemini 生图（Nano Banana）生成高质感电影静帧，结合 HyperFrames Ken Burns / 景深微动效驱动。
4. **`ai_video_clip`（AI 生成动态片段）**：适配外部视频生成模型产出 3–5 秒 B-roll，统一裁切与调色至 A24 暖暗影调。
5. **`user_footage`（用户实拍/真实单据）**：直接读取本地实拍视频或脱敏单据扫描件，支持自动构图裁切与隐私局部模糊。

### 8.2 成片后定向波纹热修（Targeted Ripple Hotfix）

```text
Beat k Segment Hash = sha256(
    audio_blob_hash          # 单镜配音 + PAUSE/SILENCE 静音轨
  + visual_comp_hash         # 单镜 5 路素材源码/文件哈希
  + transition_in_spec       # 入场转场参数（默认 0.25s）
  + transition_out_spec      # 出场转场参数
  + style_dna_hash           # 字幕与调色配置
)
```

- **局部失效策略**：成片完成后，若用户停在任意一镜修改台词、重配声音或替换画面，系统仅重新计算并渲染哈希发生变化的 `Beat k` 片段（若时长变化导致时间码偏移，仅波纹更新 `k+1..N` 的时间码元数据，**复用** `k+1..N` 已缓存的视频段文件）。
- **零重编码快速拼接**：未改动镜头直接按段复用，FFmpeg 对变动段与边界转场执行局部重编码与全域 `-14.0 LUFS` 响度一致性校准，随后无缝拼接导出新成片并压入新 `RevisionNode`（支持 1 秒回退到热修前的旧成片）。

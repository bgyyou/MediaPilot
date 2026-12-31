# MediaPilot 分阶段研发总计划与协作协议 (`docs/DEVELOPMENT_PLAN.md`)

> **适用仓库**：`bgyyou/MediaPilot`（Public 公开开源仓）  
> **配套权威文档**：技术契约见 [docs/ARCHITECTURE.md](./ARCHITECTURE.md)，前端视觉与极简宪法见 [DESIGN.md](../DESIGN.md)（v2.0）。  
> **计划制定者**：独立架构与研发规划师（Gemini Neon）

---

## 1. 产品北极星与开源工程治理铁律

### 1.1 产品北极星

- **首批真实落地场景**：帮助创作者与 FDE（Forward-Deployed Engineer）用「**老板听得懂的大白话 + 拟人速度的真实操作录屏 + 电影级动效**」批量产出高转化 9:16 短视频，精准吸引智能体开发、AI 提效工作流与单一场景 SKU 的 B2B 客户。
- **中长期演进兼容**：底层数据模型与 5 类知识资产原生兼容多账号矩阵号运营、对标爆款视频风格/逐字稿逆向克隆，以及薄桌面端打包。

### 1.2 公开开源仓四条硬红线

1. **严禁隐私与密钥入库**：全仓启用四道防泄密锁（`.gitignore`、`.env.example`、`scripts/secret_guard.py`、GitHub Actions CI，含 Google `AIza` 与新版 Vertex/Express `AQ.` 前缀密钥拦截）。私密 Key 支持优先从仓库外 `~/.mediapilot/.env`（回退项目根目录 `.env`）读取，严禁入库；任何 PR 合并前必须通过 `python scripts/secret_guard.py` 且结果为 **`0 findings`**，严禁出现 API Key、Token、本机用户名绝对路径、个人邮箱/手机号或内部私有域名。
2. **遗留代码清零**：历史 2026-07 原型代码已退休，严禁从旧提交回抄代码或恢复旧依赖。
3. **小 PR + Tech Lead 审核制**：主人扮演 Tech Lead 审 PR 并亲自点合并。全研发拆为 **7 个高内聚小阶段（`PR #1` – `PR #7`）**，单个 PR 职责单一、改动边界清晰，并在文末提供 5 分钟内可审完的 Tech Lead Review Checklist。
4. **核心技术路线与模型基线锁死，不反复摇摆**：
   - Agent 底座 = **`Pi`**（Extensions + `pi.registerTool()` + 3 类隔离临时会话 + `SessionManager ↔ CAS` 1:1 绑定，零内核 Fork，不用 DSH）；
   - 默认主控 LLM + Embedding 组合 = **Gemini 主控（`gemini-3-flash-preview` / `gemini-3.5-flash-lite`，可选切换 DeepSeek）+ Gemini Embedding（`gemini-embedding-001` / `gemini-embedding-2` 3072 维 MRL，可插拔切阿里云百炼 `text-embedding-v4` / 硅基流动 `bge-m3` / 零 Key `SQLite FTS5`）**；
   - 产品形态 = **`Web-First`**（前端业务层零 `window.electronAPI`）+ Stage 6 极薄 `Electron` 壳；
   - 知识库与热点信源 = **整篇原文 Parent 存储 + `LightRAG` 5 类弹药库双层检索**（绝不切碎爆款逐字稿），信源彻底去掉 B 站方向，锁定 **抖音 / 小红书 / 微信视频号 / X / Reddit** 五平台双通道架构（开源默认：`DailyHotApi` + `Reddit 官方免费 OAuth 100 QPM` + `xiaohongshu-mcp` 本地扫码 + 全平台单链接/本地 MP4 投喂拆解；进阶可选：`TikHub API` + X 官方 `xurl` 按量 API）；
   - 上下文工程 = **KV-Cache 冻结前缀 + 尾部按需 Skill + 文件系统指针卸载 + 复用 Pi 原生 Compaction / `transformContext()`**。

### 1.3 AI 评测门禁与黄金集防退化铁律（`evals/`）

从 **Stage 1（`PR #2`）** 起，每个阶段 PR 必须随仓交付 **100% 脱敏零隐私的独立黄金评测集（`evals/datasets/`）与防退化评测门禁（`evals/`）**：
- **双模式强制门禁**：`--mode stub`（零网络确定性基准）必须接入 `pytest` 与 `.github/workflows/ci.yml` 每次提交必跑；`--mode live`（仅在内存中从仓库外 `~/.mediapilot/.env` 读取密钥调真实模型，严禁打印或落盘任何 Key/本机路径）作为阶段准入实测必验项。
- **分阶段硬性量化红线**：
  1. **Stage 1（4 层强意图与焦点消歧门禁）**：禁止向模型透传答案提示（`resolved_anchor_hint`），同时汇报护栏前 `raw_llm`（定位 **`>= 90%`**、防越权 **`>= 95%`**）与护栏后 `guarded`（目标镜头定位准确率 **`>= 95%`**、爆炸半径防越权率 **`>= 98%`**、三档总体准确率 **`>= 90%`**），真实模型覆盖率 **`>= 85%`**，端到端 `wall_ms` p95 延迟（stub **`< 50 ms`**，live **`<= 3,500 ms`**），并独立通过 `evals/run_kv_cache_eval.py` 验证多轮 `PilotDirectorSession`（`>= 4,096 tok` 冻结前缀 + 尾部 `load_skill`）前缀哈希恒定与真实隐式缓存命中。
  2. **Stage 2（多 `Domain Pack` + 整篇 Parent + `LightRAG` 双层检索与清洗分流门禁）**：按「多 `Domain Pack` 四步垂类验证梯队」（Pack 1 `fde_enterprise` 企业落地与老板获客 / Pack 2 `fde_frontier_ai_pm` FDE 前沿与 AI 产品经理 / 预留 Pack 3 `hk_insurance` 香港保险强合规 / 预留 Pack 4 `cross_border` 跨境出海）物理隔离；入库经 `triage.py` 清洗分流闸剔除无字幕水贴与跨领域噪音；硬门禁要求 Parent 整篇原文零截断完整性 **`100%`**、跨 Pack 与 `risk_blacklist` 负样本串味污染率 **`0%`**、跨行业 Top-3 结构召回率 **`>= 85%`**、基于 `delivery_ledger` 交付账本边界的事实忠实度 **`100%`**，以及随机交换位置的盲评 A/B RAG Lift（裸写 vs 接库）接库组胜率 **`>= 75%`**。
  3. **Stage 3（老板大白话脚本去 AI 味与风控合规门禁）**：老板口语盲评去 AI 套话达标、《广告法》与平台 `risk_blacklist` 违禁词 **`0` 命中**。
  4. **Stage 3–5（音频与成片视听质量门禁）**：合成语音 ASR 回验字符错误率 **`CER < 3%`**、全域响度 **`-14.0 ± 0.5 LUFS`**、成片与热修拼接处 **`0` 黑帧 / `0` 爆音 / `0` 异常冻帧**、9:16 字幕安全区合规率 **`100%`**。

---

## 2. 四角色分阶段接力机制与状态追踪表

### 2.1 四角色职责与交接协议

| 角色 | 职责边界 | 产出物与交接条件 |
| :--- | :--- | :--- |
| **Neon（独立规划师）** | 编写分阶段路线图、架构契约与极简视觉宪法（不动业务源码）。 | 交付 `docs/DEVELOPMENT_PLAN.md`、`docs/ARCHITECTURE.md`、`DESIGN.md` v2.0。 |
| **Helium（独立工具验证员）** | 对关键外部组件/开源模型做实机压测与选型验证，明确期望输入、输出与满意红线。 | 产出各验证编号（`H-01` – `H-09`）的实机结论与可复现脚本，解除对应阶段前置依赖。 |
| **Carbon（单阶段研发）** | **每次仅领取 1 个阶段**在独立分支开发；前端 100% 遵守 `DESIGN.md` v2.0；遇到封面/氛围视觉槽位时**主动调用 Gemini 生图（`image-generator` / Nano Banana）**；禁止跨阶段偷跑。 | 提交原子 commit，运行全部自动化门禁通过后回报主控进入 QA。 |
| **Neon QA（独立验收官）** | 按本计划每阶段「硬验收清单」逐项执行自动化命令 + 浏览器/音视频肉眼核查（零放水）。 | 验收 100% 通过后，**直接回写本文件第 2.2 节状态追踪表与第 2.3 节实测证据**，主控据此向 Carbon 派发下一阶段。 |

### 2.2 总控阶段状态追踪表（Neon QA 每阶段验收后回写）

| 阶段 | 分支名 | PR 编号 | 核心主题 | Helium 前置依赖 | 当前状态 | 验收 Commit | QA 实测摘要 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Stage 0** | `feat/stage0-minimal-stage-and-contracts` | `PR #1` | 开源地基对齐 + `Pi` 桥接契约 + A24 极简主舞台改造 + Gemini 封面生图 | 无（立即可开工） | `PASSED` | `66bea30` | `secret_guard` 0 findings（含 `AQ.` 拦截与 `git log -p -n 6` 零泄露）；`pytest` 17/17 PASS；`tsc & vite build` 0 errors；4 张 Gemini WebP（28–87 KB）零乱码；Desktop 1440x900 + Mobile 390x844 独立 Playwright 盲审 0 黑话 / 0 Emoji / 0px 溢出 / `#D9381E` <= 0.14% |
| **Stage 1** | `feat/stage1-pi-runtime-and-intent` | `PR #2` | `Pi` 扩展底座 + WorkBuddy 记忆 + KV-Cache 安全上下文 + `Session↔CAS` + 4 层意图引擎 | `H-01`, `H-02` | `PASSED` | `303d4ac` | `secret_guard` 0 findings (91 files)；`pytest` 24/24 PASS；`agent_runtime` 6/6 PASS (0 stderr)；`tsc & vite build` 0 errors；35 题 Golden Eval 零透题实测：`stub` 35/35 (`p95=0.07 ms`)、`live` 覆盖率 35/35 (100%) / `raw_llm` 35/35 (100%) / `guarded` 35/35 (100%, 0 护栏介入) / 端到端 `wall_ms` `p50=1078.81 ms, p95=2672.22 ms`；多轮 `PilotDirectorSession` 实测 Turn 3 隐式缓存 `86.7%` (`22,452/25,893 tok`, `936.0 ms`, 前缀 SHA-256 100% 恒定)；420px 抽屉 4 Tab 无裁切且主舞台 0 黑话/0 Emoji/0px 溢出 |
| **Stage 2** | `feat/stage2-parent-lightrag-vault` | `PR #3` | 整篇 Parent + `LightRAG` 5 类弹药库 + 五平台（抖/红/视/X/Reddit）双通道采集与选题生成 | `H-03`, `H-03b`（五平台补测） | `PASSED` | `a7d1aa0` | `secret_guard` 0 findings (105 files，含 `sk-ws-` 百炼密钥规则与全 diff 零私密数据)；`pytest` 36/36 PASS；`agent_runtime` 7/7 PASS (8 工具字母序、0 stderr)；`tsc & vite build` 0 errors；20 题 RAG 黄金集 + 10 题中性盲评 A/B 实测（`text-embedding-v4` 1024d MRL L2 重建）：Parent 整篇 100% (58/58)、跨 Pack/红线污染 0% (0/20)、跨行业 Top-3 召回 100% (20/20, stub 95%)、账本忠实度 100% (5/5)、盲评 A/B 5A/5B 随机胜率 100% (10/10, 裸写 29.85 → 接库 35.95 / 40, +6.10)、最大 10-gram 重叠 0.00% 且 0 串戏/0 停顿指纹；仓外 668 条重清洗 `fde_enterprise` 40/40 零技术科普污染；Desktop+Mobile 9 张截图 0 黑话/0 Emoji/0px 溢出 |
| **Stage 3** | `feat/stage3-script-and-expressive-voice` | `PR #4` | 老板大白话脚本工坊（划词直改/气口）+ 开源高情感语音克隆胶囊 | `H-04` | `PASSED` | `250ebb0` | `secret_guard` 0 findings (118 files, 全 diff 零密钥/零个人音频/零本地路径)；`pytest` 46/46 PASS；`agent_runtime` 8/8 PASS (10 工具字母序、0 stderr)；`tsc & vite build` 0 errors；Stage 3 评测 5/5 门禁全绿（红线召回 36/36 100%、老板大白话随机 5A/5B 盲评胜率 live 100% 36.35 vs 12.80 / stub 90%、盲转写 CER 2.10% 3/143 且 4/4 专名命中、第 2 镜改 1 词其余 3 镜 CAS 100% 命中且时间码波纹精确）；独立 FFmpeg `ebur128` 复测 7 条真实 `.wav` 全落 `-14.2` 至 `-14.0 LUFS` / TP `-1.1 dBFS`（室噪底 `-55.5` 至 `-61.3 dBFS` 零死寂）；亲耳全片听审确认自然中文男声口播、零电音播音腔、零咔哒爆音、专名准确；`IMG-05` (41.0 KB WebP 零文字) 与 7 张 Desktop/Mobile 截图 0 黑话/0 Emoji/0px 溢出 |
| **Stage 4** | `feat/stage4-visual-factory-and-hyperframes` | `PR #5` | 5 路视觉素材工厂 + 拟人 Computer-Use 真录屏 + HyperFrames 动效引擎 | `H-05`, `H-06`, `H-07` | `PASSED` | `b32b108` | `secret_guard` 0 findings (135 files)；`pytest` 59/59 PASS；`agent_runtime` 9/9 PASS (12 工具字母序、0 stderr、隔离专家回传 `172B < 300B`)；`tsc & vite build` 0 errors；Stage 4 R2.5 评测 9/9 门禁全绿（`stub` + `live`，严格单调时间线 `b32b108 < stub < 8×MP4 < live`）；8/8 条 `1080×1920 @ 30.00fps H.264 yuv420p` 实片 0 黑帧、高对比极简无网格柔光底板亮度 `YAVG 213.13–233.61` / `RGB luma 225.94–252.36`（`>> 145`）；动态字幕升级为整句不断词、每句仅 1–2 个核心词/关键数字精准高亮（覆盖率 `12%–35%`，0 机械 3 字切块撕裂）；Edge CDP 30fps 真机录屏 `#402-06` 行 `148 - 100 = 48 箱` 与全表合计 `620 / 572 / -48` 100% 自洽且 6 处敏感字段第 0 秒起打码；1.2x 干脆语速 `5.27–5.49 字/秒` 0 尾音截断、商业 `upbeat_funk_pluck` BGM 侧链闪避 + 音效全域 `-14.0 LUFS` / TP `-1.0 ~ -1.2 dBFS`；Desktop `1440×900` + Mobile `390×844` 外置播放条与字幕托盘 0 叠字、距 `Pilot Bar` 净距 `80.7–125.6px`（`>= 16px`） |
| **Stage 5** | `feat/stage5-ripple-hotfix-and-critic-gate` | `PR #6` | 成片级联导出 + 单镜定向波纹热修 + 双同步回退 + 独立审片门禁 | `H-08` | `PASSED` | `dcb3a71` | 网页版独立多模态 QA Gemini Neon 终审 `VERDICT: PASS`（`BLOCKERS: None`，4 项阻断一次性整改闭环）；本地 DeepSeek Flash 自动化审计：`secret_guard` 0 findings（145 files）；`pytest` 72/72 PASS；`agent_runtime` 10/10 PASS（0 stderr）；`tsc & vite build` 0 errors；Stage 5 评测 `stub` 5/5 PASS（热修 `13856.49ms < 30000ms`、`reused=3 / rerendered=1`）+ `live` 5/5 PASS（`1080×1920 @ 30fps H.264 yuv420p`、`26.7s`、0 黑帧、`-14.0 LUFS`、TP `-1.0 dBFS`、Wanx `wanx2.1-t2i-turbo` 夜景镜 01 + 经营复盘大屏镜 04、回退 SHA 100% 字节一致、隔离审片指针 `135B < 300B`）；Desktop 1440×900 + Mobile 390×844 巡检 `console_errors=[]`、移动端净距 `64px`、占位不截断；单调时间线 `dcb3a71(03:22:15) < stub JSON(03:23:44) < 新 MP4/Wanx < live JSON(03:26:46) < UI 截图(03:28)` |
| **Stage 6** | `feat/stage6-style-clone-and-electron-shell` | `PR #7` | 参考视频风格/逐字稿克隆 + 极薄 `Electron` 桌面壳打包 | `H-09` | `PASSED` | `635cf62` | 网页版独立多模态 QA Gemini Neon 多模态终审 `VERDICT: PASS`（`BLOCKERS: None`，一次通过）；本地 DeepSeek v4.1 Flash 自动化审计 6 项全绿：`secret_guard` 0 findings（154 files）；`pytest` 78/78 PASS；Stage 6 评测 `stub` 5/5 PASS；`agent_runtime` 10/10 PASS（0 stderr）；`tsc & vite build` 0 errors；`desktop` 物理行 `286 < 400` 且 `npm install --ignore-scripts && npx tsc --noEmit` 0 errors；本地 FastAPI + Headless Edge Playwright 实机验证 `ffmpeg_live` 提取（3 镜 / 均镜 4.0 秒 / 暖调 / 字幕占比 0%），Desktop `1440×900` + Mobile `390×844` 截图摘要条与「按这套风格写新选题」按钮 0 遮挡 |

### 2.3 Neon QA 验收状态回写模板

每次 QA 通过后，在对应阶段下方或本节末尾追加如下记录，并同步更新上表状态为 `PASSED`：

```markdown
#### [Stage X] QA Sign-Off
- **QA Verdict**: PASS
- **Branch & HEAD**: `feat/stageX-...` (`<short_sha>`)
- **Automated Gates**: `secret_guard.py` (0 findings) / `pytest` (XX passed) / `tsc & vite build` (0 errors)
- **Visual & Audio Checks**: Desktop 1440x900 + Mobile 390x844 checked against `DESIGN.md` v2.0; audio/video artifacts verified.
- **Residual Risks / Follow-ups**: None (or list non-blocking notes for next stage).
```

#### [Stage 0] QA Sign-Off
- **QA Verdict**: PASS
- **Branch & HEAD**: `feat/stage0-minimal-stage-and-contracts` (`66bea30`) · Sign-off branch `qa/stage0-signoff`
- **Automated Gates**: `python scripts/secret_guard.py` (0 findings across 71 tracked files; dynamic `AQ.` Vertex/Express key rule verified; `git log -p -n 6` patch diff 0 findings) / `pytest backend/tests -v` (17 passed, 0 failed; covers `POST /api/v1/intent` Tier 1/2/3, `/api/v1/intent/confirm` replay guard, `RevisionRecord` tree fields & legacy compatibility, `~/.mediapilot/.env` precedence & zero secret echo, and Web-First zero-Electron static boundary) / `cd frontend && npx tsc --noEmit && npm run build` (0 errors, 1592 modules built).
- **Visual & Interactive Checks**: Visually inspected all 4 Gemini-generated WebP stills (`slate-01-warehouse.webp` 720x1280 85.9 KB, `slate-02-swatch.webp` 720x1280 86.6 KB, `slate-03-dispatch.webp` 720x1280 55.8 KB, `empty-screening-desk.webp` 1280x720 28.1 KB) — all `< 220 KB`, zero garbled text/watermarks, warm `#0A0A09` obsidian shadow integration. Independently ran live headless Edge Playwright verification against built `frontend/dist` + FastAPI across Desktop `1440x900` and Mobile `390x844` (all 5 stages `选题 · 脚本 · 声音 · 画面 · 成片` + `创作设定` modal + collapsed/expanded `DeveloperDrawer`): 0 console/page/API errors, 0 forbidden engineering jargon hits on main stage when drawer is collapsed, 0 Emoji, `0px` horizontal overflow on Desktop & Mobile, canvas `#0A0A09` (`rgb(10, 10, 9)`), `#D9381E` REC vermilion area `0.0066%–0.1428%` (`<< 2%`). Verified live text-selection FocusContext (`已选中 9 字`), Tier 1 silent rewrite & 1-click undo, Tier 2 3-card visual fork overlay, Tier 3 vermilion-bordered confirmation strip, dynamic Next CTA transitions (incl. `热修这一镜 →`), and `Ctrl+.` Developer Drawer across all 4 tabs (`Session & CAS` rollback, `Context & Skills`, `Memory Raw` persistence across reload, `Telemetry & Critic`).
- **Baseline Alignment & Boundary Checks**: Confirmed 5-platform dual-channel lock (`抖音 / 小红书 / 微信视频号 / X / Reddit`, Bilibili removed), Gemini Master LLM (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`) + Gemini Embedding (`gemini-embedding-001` / `gemini-embedding-2` 3072-dim MRL) default stack, and strict Stage 0 boundary (no live Pi Node process, no LightRAG, no Electron deps, `allow_live_network_llm=False`).
- **Residual Risks / Follow-ups**: None blocking Stage 0. Non-blocking polish note for Stage 1+: in `420px` Developer Drawer tab header, `Telemetry & Critic` fits cleanly on desktop without overflow but sits slightly snug against the right padding; consider concise tab spacing when adding Stage 1 Pi branch tree UI. Also note `H-01` & `H-02` Helium gates must be verified before dispatching Stage 1.

#### [Stage 1] QA Sign-Off
- **QA Verdict**: PASS (Round 2 Independent Blind Re-Audit after all 4 Round 1 AI eval integrity defects were resolved and verified on exact `HEAD = 303d4ac`)
- **Branch & HEAD**: `feat/stage1-pi-runtime-and-intent` (`303d4ac`) · Sign-off branch `qa/stage1-signoff`
- **Automated Gates**: `python scripts/secret_guard.py` (`0 findings` across 91 tracked files; full diff `origin/main..303d4ac` scanned with `0` real keys/tokens/host paths) / `pytest backend/tests -v` (`24 passed, 0 failed` in `13.31s`, including `test_router_integrity_zero_anchor_hint_and_honest_fallback_wall_latency`, 1:1 `SessionManager <-> CAS` zero-memory-tear rollback, single-beat `<beat_rollback>`, Node RPC crash auto-recovery, branch forking, dated undo distillation, and 35-sample stub eval gate) / `cd agent_runtime && npm test` (`6/6 passed` in `1.15s`, live `node <bundle>/cli.js --mode rpc --offline` loads `mediapilot.mjs` with `0` bytes stderr, verifying 6 alphabetically sorted tools, tail `load_skill`, `>4KB` CAS `<300B` pointer offload, `>6`-turn context pruning, `session_before_compact` anchor, and `/mp-tree-branch` rewind) / `cd frontend && npx tsc --noEmit && npm run build` (`0 errors`, 1592 modules built) / `.github/workflows/ci.yml` verified running `secret_guard.py`, `pytest`, `evals/run_intent_eval.py --mode stub`, `agent_runtime` `npm test`, and frontend typecheck/build.
- **AI Eval Integrity & Live Verification (Zero Leakage, Honest Wall-Clock)**:
  - **Stub Mode** (`python evals/run_intent_eval.py --mode stub`): `PASS` — `35/35` (`100.00%`) Target Beat / Anti-Overreach / 3-Tier, `wall_ms p50 = 0.02 ms / p95 = 0.07 ms / max = 0.09 ms` (`< 50.0 ms`).
  - **Live Mode** (`eval_live_final.json`, strictly post-`303d4ac`, `"passed": true`, active model `gemini-3.1-flash-lite` via Free Tier `PerDay` cascade): confirmed **`0` occurrences of `resolved_anchor_hint`** in `router.py` (pure business payload only), `intent_golden_35.json` unmodified, `live_coverage_pass >= 0.85` achieved **`35/35` (`100.00%`, `0` fallbacks)**, **`raw_llm_live` (pre-guardrail) `35/35` (`100.00%`)** Target / Anti-Overreach (`0` violations) / 3-Tier, **`guarded_live_only` `35/35` (`100.00%`)** with **`0` guardrail interventions**, honest end-to-end **`wall_ms` `min = 443.36 ms / p50 = 1,078.81 ms / p95 = 2,672.22 ms / max = 2,770.08 ms`** (`0` sub-100ms masked samples, `<= 3,500 ms`).
  - **Multi-Turn Director `H-02` KV-Cache Live Verification** (`eval_kv_cache_live.json`, `"passed": true`): Scheme B dual-pipeline wire-sent SHA-256 parity verified directly against `HEAD = 303d4ac` code (`router_prefix_sha256: 7d3e1d1bea4854433b54...`, `director_prefix_sha256: 4a815af88341d0991d1f...`, zero dead prefix code). Executed 3 real multi-turn Director turns (`25,459 -> 25,683 -> 25,893` prompt tokens) appending tail skills `["owner_plain_speech", "cinema_pacing_cadence"]`: `prefix_sha256_immutable: true` across all turns; Turn 3 achieved **`22,452 / 25,893` (`86.7%`) real Gemini Implicit KV-Cache hit in `936.0 ms`**.
- **Visual & Interactive Checks**: Visually reviewed all 8 Desktop (`1440x900`) & Mobile (`390x844`) Playwright screenshots against `DESIGN.md` v2.0: `0` main-stage engineering jargon hits when drawer is collapsed, `0` Emoji, `0` neon gradients, warm obsidian `#0A0A09`, `0px` horizontal overflow. Confirmed Stage 0 follow-up fix: `420px` Developer Drawer 4-tab bar renders `Telemetry & Critic` cleanly without clipping (`14px` right gap), `Session & CAS` displays live `Pi` branch tree (`fork-hook-b`, `pi_leaf_id`, `1:1 SYNCED`), `Context & Skills` displays both wire-truthful pipeline cards (`Fast Intent Router` + `Director Multi-Turn Session`), and `Memory Raw` confirms dated undo distillation (`- [2026-12-30] 以后别用反问句开头`) persisted to `TASTE_MEMORY.md` & `FLIGHT_LOG.md`.
- **Boundary & Hygiene Checks**: Confirmed zero Pi kernel fork (`agent_runtime/` pure ESM extension), strict H-01 `node <bundle>/cli.js --mode rpc` spawning (zero `pi.cmd`), `0` `window.electronAPI` / `ipcRenderer` references in `frontend/src/`, no Stage 2+ creep (no LightRAG / TTS / video render / Electron deps), and Helium Round 2 probes (`docs/TOOL_VERIFICATION.md` + 4 probe scripts) cleanly merged.
- **Residual Risks / Follow-ups**: None blocking Stage 1 (`PR #2`). Note for Stage 2+: Google AI Studio Free Tier enforces a `20 RPD` cap on `gemini-3-flash-preview` (handled cleanly by automatic in-memory cascade to `gemini-3.5-flash-lite` / `gemini-3.1-flash-lite`); if higher primary-model volume is needed in Stage 2 `LightRAG` evals, consider enabling billing or pacing tests accordingly.

#### [Stage 2] QA Sign-Off
- **QA Verdict**: PASS (Round 2 Independent Blind Re-Audit after all 3 Round 1 blocking defects + Bailian `text-embedding-v4` batching & `sk-ws-` secret-guard additions were verified on exact `HEAD = a7d1aa0`)
- **Branch & HEAD**: `feat/stage2-parent-lightrag-vault` (`a7d1aa0`) · Sign-off branch `qa/stage2-signoff`
- **Automated Gates**: `python scripts/secret_guard.py` (`0 findings` across `105` tracked files; synthetic dotted `sk-ws-` key dynamically verified intercepted by `secret.bailian_ws_key`; full diff `origin/main..a7d1aa0` scanned with `0` private Douyin IDs/URLs/authors/bodies, `0` API keys, `0` host username paths, and `0` local cache paths in `evals/run_rag_eval.py`) / `pytest backend/tests -v` (`36 passed, 0 failed` in `34.47s`, including Round 2 regression tests for zero-enterprise-score triage isolation, `seed_topic` rotation preservation, `sk-ws-` guard, and Bailian `text-embedding-v4` `1024d` `batch_size=10` L2 + SHA-256 disk/memory dedup cache) / `cd agent_runtime && npm test` (`7/7 passed` in `1.19s`, `0` stderr on live `node <bundle>/cli.js --mode rpc`, 8 alphabetically sorted tools incl. `generate_topic_slates` & `search_knowledge`, zero Pi kernel fork) / `cd frontend && npx tsc --noEmit && npm run build` (`0 errors`, `1592` modules built) / `.github/workflows/ci.yml` verified running `python evals/run_rag_eval.py --mode stub`.
- **AI Eval Integrity, Anti-Plagiarism & Live Blind A/B Verification (Single-Run Exact-HEAD `a7d1aa0`)**:
  - **Stub Mode** (`python evals/run_rag_eval.py --mode stub`): `PASS` — Parent 100% (`58/58`), Contamination 0% (`0/20`), Cross-Industry Top-3 Recall `95.0%` (`19/20`), Delivery Ledger Faithfulness `100.0%` (`5/5`), `wall_ms p50 = 32.68 ms / p95 = 159.89 ms`.
  - **Live Mode** (`eval_rag_live_final.json` + `eval_ab_lift_live.json`, single fresh run post-`a7d1aa0` on freshly rebuilt `LightRAG` workspaces using Bailian `text-embedding-v4 (1024d MRL L2)`): **6/6 Gates PASS** — Parent 100% (`58/58`), Cross-Pack & `risk_blacklist` Contamination `0.0%` (`0/20`), Cross-Industry Top-3 Recall `100.0%` (`20/20`, `p50 = 3,143.7 ms / p95 = 3,551.59 ms`), `delivery_ledger` Faithfulness `100.0%` (`5/5` live grounded), Blind A/B RAG Lift Win Rate **`100.0%` (`10/10` Vault wins, `0` Bare, `0` Tie)** under balanced 5A/5B randomization (`seed=20261231`, identical generation model `gemma-4-26b-a4b-it`, neutral 4D judge rubric `opening_hook / owner_authenticity / scenario_fit / compliance_prudence`, Bare mean `29.85/40` → Vault mean `35.95/40`, lift `+6.10`), and Gate 6 Anti-Plagiarism & Hygiene **`10/10` PASS** (independently recomputed max 10-char CJK shingle overlap against ALL seed docs = **`0.00%`**, `< 15.0%` gate; `0` cross-industry/region drift nouns; `0` bracketed pause-cue fingerprints; `0` absolute over-promises; `ab_08` verified cross-industry pet hospital).
- **Out-of-Repo Private 668-Item Triage & Architecture Checks**:
  - Verified private 668-item batch cleanly isolated outside Git (`~/.mediapilot/domain_packs/`): `fde_enterprise` (`40` docs, **`0/40`** `enterprise_score == 0`, **`0/40`** `frontier_pm_score > enterprise_score`, **`0/40`** programmer/RAG/Skill/interview leaks confirmed across all 40 titles + 8 full-text samples), `fde_frontier_ai_pm` (`122` docs), `filtered_noise` (`506` docs), plus Top-20 live `LightRAG` probe (`129` nodes / `103` edges, `text-embedding-v4 1024d`, `3,366.77 ms`, Top-3 100% untruncated).
  - Verified Helium `H-03` & `H-03b` compliance: Windows single-writer `asyncio.Lock` + `RLock`, `workspace=f"{pack_id}__{category}"`, `QueryParam(..., enable_rerank=False)`, manual L2 norm, lazy `lightrag`/`numpy` with pure-stdlib `SQLite FTS5` zero-AVX fallback; 4-tier Domain Pack ladder (`fde_enterprise`, `fde_frontier_ai_pm`, `hk_insurance`, `cross_border`) & Day-1 evolution fields; 5-platform dual-channel registry (`douyin`, `xiaohongshu`, `weixin_channels`, `x`, `reddit`, `0%` Bilibili, `0` auth-wall bypass); `0` `window.electronAPI` / `ipcRenderer` in `frontend/src/` and `0` Stage 3+ creep.
- **Visual & Interactive Checks**: Visually reviewed all 9 Desktop (`1440x900`) & Mobile (`390x844`) Playwright screenshots against `DESIGN.md` v2.0 (including Round 2 re-shot `stage2_04` & `stage2_07`): warm obsidian `#0A0A09`, `0` engineering jargon on main stage, `0` Emoji, `0px` horizontal overflow, crisp Pack 1 ↔ Pack 2 switcher, grounded `换一批选题` & `参考：...` basis, `爆了 / 扑了` feedback, `创作设定` 5 human ammo tabs (`爆款参考 / 老板原话 / 交付账本 / 禁用红线 / 视觉配方`) with untruncated ingest & pack export/import, and verified `Pilot Bar` hardware-quoting `seed_topic` produces exact matching precision-hardware topic & 4 script beats.
- **Residual Risks / Follow-ups**: None blocking Stage 2 (`PR #3`). Note for Stage 3 (`PR #4`): Helium `H-04` (expressive Chinese voice cloning) gate must be verified before dispatching Stage 3.

#### [Stage 3] QA Sign-Off
- **QA Verdict**: PASS (Independent Gemini Neon Blind Audit on exact `HEAD = 250ebb0`, including end-to-end ear audition of synthesized WAV tracks and independent FFmpeg `ebur128` verification)
- **Branch & HEAD**: `feat/stage3-script-and-expressive-voice` (`250ebb0`) · Sign-off branch `qa/stage3-signoff`
- **Automated Gates**: `python scripts/secret_guard.py` (`0 findings` across `118` tracked files; full `git log -p origin/main..250ebb0` diff verified `0` real API keys, `0` personal audio files, `0` hardcoded local cache/user paths, `0` `window.electronAPI`/`ipcRenderer`, `0` Stage 4+ dependency creep) / `pytest backend/tests -v` (`46 passed, 0 failed` in `69.69s`) / `cd agent_runtime && npm test` (`8/8 passed` in `1.73s`, `10` alphabetically sorted tools registered in live `node cli.js --mode rpc`, `0` stderr, zero Pi kernel fork) / `python evals/run_stage3_eval.py --mode stub` (`PASS` in `8.86s`, 5/5 gates green) / `cd frontend && npx tsc --noEmit && npm run build` (`0 errors`, `1592` modules built) / `.github/workflows/ci.yml` verified installing FFmpeg and running `python evals/run_stage3_eval.py --mode stub`.
- **AI Eval Integrity & Live Audit (`250ebb0`, Zero Cross-Run Stitching)**:
  - **Gate 1 (Compliance Redline Recall)**: `36/36` (`100.0%`), `0` false positives on clean scripts, C & pure-Python Aho-Corasick parity verified across CN Ad Law absolutes, Douyin/WeChat redirects, HK Insurance high-voltage redlines, and Cross-Border pack blacklists.
  - **Gate 2 (Boss Plain-Speech Blind A/B)**: `10/10` (`100.0%` live; `90.0%` stub) under exact balanced `5A/5B` randomization (`seed=20261231`), neutral 4D rubric with zero source fingerprints, cross-family judging (`bailian:qwen-plus` rewriter vs `gemini-3-flash-preview` / `gemini-3.5-flash-lite` judge), mean `36.35` vs `12.80 / 40` (`+23.55` lift), `0` residual jargon / `0` residual redlines.
  - **Gate 3 (Independent FFmpeg `ebur128` Loudness & Room Tone)**: Independently re-measured all 7 synthesized `48kHz Mono 16-bit PCM WAV` files (`bailian_cosyvoice-v3.5-plus` + `acompressor` + 2-pass `loudnorm`): Beat 1 `-14.1 LUFS` (`9.123s`), Beat 2 `-14.0 LUFS` (`10.166s`), Beat 3 `-14.2 LUFS` (`8.037s`), Beat 4 `-14.1 LUFS` (`6.869s`), Beat 2 Hotfix `-14.0 LUFS` (`12.107s`), Full 4-Beat Episode `-14.1 LUFS` (`34.435s`), Full Post-Hotfix Episode `-14.2 LUFS` (`36.376s`); True Peak uniformly **`-1.1 dBFS`** (`<= -1.0 dBFS`); quietest 100ms pause windows measure **`-55.49` to `-61.25 dBFS`** (`min_nonzero_ratio >= 0.9694`, zero dead-silence digital dropouts).
  - **Gate 4 (Blind Cloud ASR Proper-Noun CER)**: Confirmed zero ground-truth prompt leakage in `alignment.py`; independently recomputed strict Levenshtein CER **`3/143 = 2.10%`** (`< 3.0%`), with **`4/4`** bilingual proper nouns (`装柜对账`, `SKU`, `AI Agent`, `ROI`) accurately recognized.
  - **Gate 5 (Single-Word Beat 2 Hotfix CAS & Ripple)**: Editing `凌晨一点 → 半夜两点` achieved **`3/3` (`100.0%`)** CAS cache hits on Beats 1/3/4 (`+1` cloud synthesis call only, SHA-256 preserved) with exact 30fps timecode ripple (`00:00:00 → 00:09:04 → 00:21:07 → 00:29:08`).
- **End-to-End Ear Audition & Audio Architecture Checks**:
  - Listened end-to-end (`00:00` to end) to both `full_episode_4beats.wav` (`34.435s`) and `full_episode_4beats_after_beat2_hotfix.wav` (`36.376s`) plus isolated inline-pause beats: warm, expressive Chinese male conversational delivery with natural micro-breaths (notably the candid sigh on `熬到半夜两点` after hotfix), zero robotic vocoder buzz, zero stiff broadcast-announcer cadence, zero click/pop or truncated syllables across beat joins and room-tone pauses, and crisp bilingual pronunciation of `装柜对账`, `SKU`, `AI Agent`, and `ROI`.
  - Verified `faster-whisper` strict lazy import behind `cpu_supports_avx2()` Xeon X5670 `SIGILL` guard and 3-tier voice capsule contracts (`prod_cloud` Bailian `cosyvoice-v3.5` / `free_zerogpu` `Fun-CosyVoice3` Python `bool` `stream=False` / `draft_edge` `edge-tts`).
- **Visual & Interactive Checks**: Visually inspected `IMG-05` (`frontend/public/editorial/voice-booth-still.webp`, `1280×720`, `41.02 KB < 220 KB`, matte black studio condenser mic under warm tungsten rim light on dark acoustic foam, `#0A0A09` blend, zero garbled text/watermarks) and all 7 Desktop (`1440×900`) & Mobile (`390×844`) screenshots against `DESIGN.md` v2.0: `脚本` view inline pause pills (`· 停 0.4s ·` / `· 静默 0.9s ·`) and vermilion hairline compliance alerts with 1-click fix, `声音` view minimalist WeChat-voice-style single-line players (zero DAW multi-track clutter), clean voice-cloning modal and instant `专属原声` capsule activation, `0` main-stage jargon, `0` Emoji, `0px` horizontal overflow, `#D9381E` area `<= 0.13%`.
- **Residual Risks / Follow-ups**: None blocking Stage 3 (`PR #4`). Two minor non-blocking polish items for Stage 4/5: (1) anchor inline `[PAUSE 0.4S]` splits using Paraformer word-level timestamps rather than character-ratio valley estimation so inline pauses land on the exact comma (currently Beat 1 & Beat 3 split smoothly in a neighboring breath valley with zero clipping); (2) deduplicate boundary word overlap during offline stub `[一键改稳妥]` substitution (e.g., `私信领核对表` → `参考台面核对表核对表`). Note Helium `H-05`/`H-06`/`H-07` gates before dispatching Stage 4.

#### [Stage 4] QA Sign-Off
- **QA Verdict**: PASS（Stage 4 R2 联合盲审 `1ba5c69` / `feff2f5` 5 项硬审查全过 + Stage 4 R2.5 审美精修 Carbon 独立终审验真 `HEAD = b32b108` 100% 通过，零业务/前端/音视频回退）
- **Branch & HEAD**: `feat/stage4-visual-factory-and-hyperframes` (`b32b108`) · 签字分支 `qa/stage4-signoff`
- **Automated Gates**: `python scripts/secret_guard.py`（`135` 个跟踪文件 `0 findings`；`git diff feff2f5..b32b108` 严格仅涉及 `backend/app/visual/hyperframes_engine.py`、`backend/app/visual/themes.py`、`backend/app/visual/demo_pages/fde_container_ledger.html`、`backend/tests/test_stage4_visual_factory.py` 4 个预期文件，0 触碰前端 UI/`agent_runtime/`，0 硬编码本机或缓存路径，0 密钥） / `pytest backend/tests -v`（`59 passed, 0 failed`，含 Stage 3 遗留词级时间戳气口锚定与合规后缀去重回归、Stage 4 五通道归一化与侧链闪避，以及 R2.5 新增重点词高亮零切块、无网格高明度底板、`#402-06` 算术自洽 3 项单测） / `python evals/run_stage4_eval.py --mode stub`（`9/9` 门禁 100% PASS） / 继承 `feff2f5` 已过审基线 `cd agent_runtime && npm test`（`9/9 passed`，12 工具字母序、`0` stderr、隔离专家会话回传 `172 B < 300 B`）与 `cd frontend && npx tsc --noEmit && npm run build`（`0 errors`，`1592` 模块，全仓 22 个 Tailwind 透明度类 100% 合法）。
- **Stage 4 R2.5 防注水时间线、9 门禁实片评测与独立音视频复算（`eval_stage4_live_final.json`，8/8 条 MP4）**:
  - **严格单调时间线与编码完整性**：独立核验 `b32b108` 提交时间（`2027-01-01 00:02:58 +0800`） `< eval_stage4_stub_final.json`（`00:04:54.678`） `<` 全部 8 条重渲染 `.mp4`（`00:05:24.660 – 00:09:23.937`） `< eval_stage4_live_final.json`（`00:09:51.753`）。独立 `ffprobe` 与全帧 `blackdetect` 核实 8/8 条成片均为 `1080×1920 @ 30.00fps`、`H.264 yuv420p`、`0` 黑帧。
  - **精修 1 — 整句不断词 + 核心重点词/数字精准高亮**：完整亲眼审片确认 `#caption-band` 彻底告别 `.kw-chip` 机械 3 字切块与满屏黄块泛滥；全片字幕保持自然完整中文断句（如 `仓库对账才发现工厂手写单和码头水单 / 少了整整两板货。`，零 `仓库对/账才发` 跨块撕裂），每句仅对 `1–2` 个核心关键词或数字打荧光黄/朱红高亮（`高柜`/`到港`、`少了整整两板货`、`月底`、`半夜一点`、`白干半个月`、`利润`、`三张单据`、`杂费`/`白跑`，高亮字数占比约束在 `12%–35%`）。
  - **精修 2 — 彻底去网格极简杂志纸/柔光底板（门禁 2, 6, 7）**：`themes.py`（`bright_plates_v3`）与 `hyperframes_engine.py` 彻底移除横竖网格线与 Canvas 透视横线，升级为奶油杂志纸与极简冷白柔光渐变底板；全片第 1、2、4 镜视觉干净通透，独立全帧 `signalstats YAVG` 亮度达 **`213.13 – 233.61`**（RGB 口径 `mean_luma = 225.94 – 252.36`，远超 `>= 145` 红线），3 条 `hyperframes_cli_live` 实片 `hyperframes check` `0` 错误且前 `0.35s` 入场冲击与全片连续 GSAP 动效饱满零死区。
  - **精修 3 — `#402-06` 账本算术 100% 自洽与第 0 秒隐私打码（门禁 1）**：第 3 镜 Edge CDP 30fps 真机录屏（`01_computer_use_bright_30fps.mp4`）实帧核验 `#402-06` 行显示 `148 箱 / 100 箱 / 差 48 箱`（`148 - 100 = 48`），7 行箱装明细（`120+96+84+60+64+148+48 = 620` vs `120+96+84+60+64+100+48 = 572`）与顶部 KPI 卡片 `620 箱 / 572 箱 / -48 箱` 100% 精确闭合；Bézier 弧线光标（`28.0px` 偏移、`740.2ms` 停顿、拟人打字 `56–273ms/字`）自然流畅，全页 `6` 处敏感字段（`api_key`、`cn_mobile`、`email`、`data_redact_attr`）从第 0 秒首帧起完整高斯打码零裸露。
  - **音视频质感零回退（门禁 3, 5, 8, 9）**：全程亲耳听审 `00_stage4_high_energy_reel_preview.mp4`（`30.200s`）及独立复算 `00`、`01`–`04` `ebur128=peak=true`：1.2x 老板口播干脆自然（`5.27 – 5.49 字/秒`）、句尾零截断，商业 `upbeat_funk_pluck` 配乐在人声段平滑闪避（`-19.5 dB` 目标）、飞单/砸章/圈选/点击音效卡点悦耳，5 条带音轨成片综合响度全部精确命中 **`-14.0 LUFS`**（True Peak **`-1.0 ~ -1.2 dBFS <= -1.0 dBFS`**）。
- **Visual & Interactive UI Baseline (`feff2f5`, Zero Regression)**: `b32b108` 对前端代码零改动，完整保留 `feff2f5` Desktop `1440×900` + Mobile `390×844` 过审状态（外置播放条与字幕托盘 0 叠字、首屏双行控件距 `Pilot Bar` 净距 `80.7–125.6px >= 16px`、0 黑话/0 Emoji/0px 溢出、朱红占比 `0.0237%–0.0995% << 2%`）。
- **Residual Risks / Follow-ups**: 无阻塞 Stage 4（`PR #5`）合并项（原 Stage 4 R2 两项跟进建议——动态字幕切词与 `#402-06` 账本算术对齐——均已在 R2.5 `b32b108` 圆满闭环）。派发 Stage 5 前请确认 Helium `H-08` 门禁基线。

#### [Stage 5] QA Sign-Off
- **QA Verdict**: PASS（网页版独立多模态 QA **Gemini Neon** 多模态终审 `VERDICT: PASS`、`BLOCKERS: None`，4 项阻断缺陷一次性整改闭环）
- **Branch & HEAD**: `feat/stage5-ripple-hotfix-and-critic-gate`（基准 commit `dcb3a71`）
- **Automated Gates**: 本地 DeepSeek v4.1 Flash 自动化审计：`python scripts/secret_guard.py`（`0 findings` across `145` files）/ `pytest backend/tests -v`（`72 passed, 0 failed`，含新增 7 项镜 02 动态文案与夜景/场景去重回归）/ `cd agent_runtime && npm test`（`10/10 passed`，`0` stderr，14 工具字母序注册）/ `cd frontend && npx tsc --noEmit && npm run build`（`0 errors`）/ `python evals/run_stage5_eval.py --mode stub`（`5/5 PASS`，热修 `elapsed_ms=13856.49 < 30000ms`）/ `python evals/run_stage5_eval.py --mode live`（`5/5 PASS`）。
- **Visual & Audio Checks**: `live` 成片 `00_stage5_ai_agent_full_export.mp4` 与热修成片 `01_stage5_after_beat_hotfix.mp4` 均为 `1080×1920 @ 30fps H.264 yuv420p`、`26.7s`、`0` 黑帧、`-14.0 LUFS`、TP `-1.1 / -1.0 dBFS`、`mean_luma=177.59`；`live` 镜 01/04 均由百炼万相 `wanx2.1-t2i-turbo` 实景生成（镜 01 `night_paper_order_desk` 夜景采购单桌、镜 04 `profit_review_dashboard` 经营复盘大屏看板+团队，`fallback_used=false`）；镜 02 动效文案按当前 Beat 动态注入（`3 小时 vs 3 分钟` 输出 `60× 效率提升`，0 外贸旧词泄漏，外贸主题保留 Stage 4 文案）；Playwright Desktop `1440×900` + Mobile `390×844` 巡检 4 张新截图 + `geometry_audit.json`：`console_errors=[]`、移动端 `overflow_px=0`、距悬浮 `Pilot Bar` 净距 `64px`（警告卡 `307px`）、占位文字不截断；严格单调时间线 `dcb3a71 (2027-01-01 03:22:15 +0800) < stub JSON (03:23:44) < Wanx 原图 (03:24:26 / 03:25:40) < 新版 MP4 (03:25:57 / 03:26:42) < live JSON (03:26:46) < UI 截图 (03:28:00–03:28:45)`；验收包 `D:/handoff/stage5_qa_bundle/` 9 文件 0 密钥。
- **Residual Risks / Follow-ups**: 无阻塞 Stage 5（`PR #6`）合并项；非阻塞备注：① `live` 模式单镜热修需重新调用 HyperFrames CLI 渲染，耗时约 `43.16s`（`live` 不设耗时门限，`30000ms` 门限仅约束 `stub/CI`）；② 移动端整页截图为视口 `390×844` 滚动到底部后的 `390×1348` 整页图，Pilot Bar 落于 `pb-32` 留白区无压盖。

#### [Stage 6] QA Sign-Off
- **QA Verdict**: PASS（网页版独立多模态 QA **Gemini Neon** 多模态终审 `VERDICT: PASS`、`BLOCKERS: None`，一次通过）
- **Branch & HEAD**: `feat/stage6-style-clone-and-electron-shell`（基准 commit `635cf62`）
- **Automated Gates**: 本地 DeepSeek v4.1 Flash 自动化审计 6 项全绿：`python scripts/secret_guard.py`（`0 findings` across `154` files）/ `pytest backend/tests -v`（`78 passed, 0 failed`，含新增 6 项 Stage 6 用例：extract 双入库与确定性复现、apply 不照抄原文且镜数/镜长匹配、`MEDIAPILOT_SESSION_TOKEN` 401/200、`desktop/main.ts + preload.ts` 物理行 `286 < 400`、`frontend/src/` 零违规 Electron 引用、`ffmpeg_live` 实机提取）/ `python evals/run_stage6_eval.py --mode stub`（`5/5 PASS`：`gate1_style_dna_extract_dual_ingest`、`gate2_style_clone_apply_no_copy`、`gate3_session_token_guard`、`gate4_desktop_shell_loc_budget`、`gate5_web_first_boundary`）/ `cd agent_runtime && npm test`（`10/10 passed`，`0` stderr，14 工具字母序注册、零 Pi 内核 fork）/ `cd frontend && npx tsc --noEmit && npm run build`（`0 errors`，1590 模块）/ `cd desktop && npm install --ignore-scripts && npx tsc --noEmit`（`0 errors`，无 Electron GUI 二进制下载与窗口启动）。
- **Visual & Functional Checks**: 本地拉起 FastAPI（`uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8017`，日志重定向到文件，验收后已 `taskkill` 清理并确认端口释放）+ Headless Edge Playwright 实测 `选题` 阶段底部「有想模仿的爆款视频」槽位：选择 12.1 秒 / 3 个不同色温场景的参考 MP4 → `POST /api/v1/style-dna/extract` 返回 `200` 且 `extraction_mode=ffmpeg_live`（`3 镜 / 均镜 4.03 秒 / 色温 暖调 / 字幕占比 0% / 推荐语速 punchy_1.2x`）→ 页面渲染紧凑节奏摘要条 + 新选题标题输入框 + 「按这套风格写新选题」按钮，填入标题后按钮可用并经 `elementFromPoint` 校验未被底部悬浮 `Pilot Bar` 遮挡（Desktop `1440×900` 与 Mobile `390×844` 均为 `true`）；`frontend/src/` 除唯一适配器 `platform/electronBridge.ts` 外零 `window.electronAPI` / `ipcRenderer` / `window.require` 引用；极薄 `Electron` 壳（`main.ts` 273 行 + `preload.ts` 13 行 = 286 行）保留 `contextIsolation: true`、`nodeIntegration: false`，含随机端口、`randomBytes(24)` 会话令牌、`X-MediaPilot-Session` 自动注入、3 个 IPC 通道与子进程 `SIGTERM` + 2s `SIGKILL` 清理；验收包 `D:/handoff/stage6_qa_bundle/`（`QA_INPUT.md` + 6 项命令日志 + 行数统计 + `git diff --stat` + 2 张 UI 截图，0 密钥）。
- **Residual Risks / Follow-ups**: 无阻塞 Stage 6（`PR #7`）合并项；非阻塞备注：① 实机提取在无在线 ASR Key 时自动回退确定性逐字稿占位分段（`MEDIAPILOT_ASR_ENDPOINT` / `MEDIAPILOT_ASR_API_KEY` 均未配置即走回退，不抛异常）；② 桌面壳验收仅执行类型检查，未在 CI 中下载 Electron GUI 二进制或拉起窗口；③ Stage 0–6 七个 PR 全部 `PASSED`，本项目路线图收官。

---

## 3. Helium 工具选型验证依赖总表（`H-01` – `H-09`）

在对应 Stage 派发给 Carbon 前，需确认对应 Helium 实测项已输出明确选型参数与满意基线：

| 编号 | 验证板块 | 期望输入 | 期望输出与满意红线 | 阻塞阶段 |
| :--- | :--- | :--- | :--- | :--- |
| **`H-01`** | **`Pi` 运行时桥接模式（SDK vs `--mode rpc`）与分支树恢复** | Python FastAPI 调起 Pi 会话 + 注册 3 个自定义工具 + 触发 `SessionManager.branch()` 回退 + 杀进程重启恢复 | 单次工具往返控制面额外延迟 `< 150ms`；回退后 `leafId` 与上下文消息 100% 一致；异常崩溃后可自动重连并恢复会话树 | Stage 1 |
| **`H-02`** | **KV-Cache 冻结前缀命中率实测** | 同一会话连续 8 轮对话，中间动态调用 `load_skill()` 追加至尾部 | 第 2–8 轮 `cached_input_tokens / prompt_tokens >= 75%`；不因 Skill 加载触发全量重算 | Stage 1 |
| **`H-03`** | **整篇 Parent + `LightRAG` 中文短剧/爆款检索（Gemini Embedding 基线）** | 20 篇 350–500 字中文爆款逐字稿与老板吐槽入库，默认绑定 `gemini-embedding-001` / `gemini-embedding-2`（3072 维 MRL，对比 `text-embedding-v4` / `bge-m3` / `SQLite FTS5` 降级）发起 5 个跨行业主题检索 | Top-3 召回全部返回完整未切分 `parent_doc_id`；跨行业痛点/钩子同构匹配准确率 `>= 80%`；单次检索耗时 `< 3s` | Stage 2 |
| **`H-03b`** | **五平台双通道热点与投喂拆解补测（彻底去除 B 站方向）** | 面向 **抖音 / 小红书 / 微信视频号 / X / Reddit** 五平台验证双通道（开源默认：`DailyHotApi` + `Reddit 官方免费 OAuth 100 QPM` + `xiaohongshu-mcp` 本地扫码 + 全平台单链接/本地 MP4 投喂拆解；进阶可选：`TikHub API` + X 官方 `xurl` 按量 API） | Stage 2 开工前由 Helium 完成五平台补测：开源默认通道零违规绕过且单次拉取 `< 5s`，MP4/单链投喂转写 CER `< 3%`，可选付费接口契约对齐 | Stage 2 |
| **`H-04`** | **开源高情感中文语音克隆引擎选型** | 10–15 秒干声样本 + 5 句带 `PAUSE 0.4S`/`SILENCE 0.9S` 的老板大白话口播 | 自然口语度无明显电音/播音腔、标点与停顿可控、单句 15–30 字合成耗时 `< 8s`（含本地或零成本池降级方案） | Stage 3 |
| **`H-05`** | **拟人速度真实 Computer-Use 录屏** | 目标 Web/桌面单据页 + 3 步操作指令（滚动、聚焦高亮、对比点击） | 光标轨迹呈自然 Bézier 速度曲线、关键行停顿 `650–1100ms`、输出清晰 30fps 无掉帧 `.mp4`、Windows/macOS 权限路径清晰 | Stage 4 |
| **`H-06`** | **HyperFrames 渲染管线与 WebGL/Shader 确定性** | 2 个官方蓝图 + 1 个 Registry 块 + Three.js/Shader 转场，渲染 1080×1920 @ 30fps（5 秒片段） | `hyperframes check` 零错、无随机抖动（seek-safe）、单 5 秒片段本机渲染耗时 `< 25s`、音画同步误差 `< 30ms` | Stage 4 |
| **`H-07`** | **AI 生图/短视频素材适配器** | 3 条 A24 暖黑构图提示词（生图）+ 1 条 4 秒 B-roll（生视频） | 9:16 比例准确、无乱码文字、支持离线缓存落盘 CAS、异常超时可优雅降级 | Stage 4 |
| **`H-08`** | **FFmpeg 分段缓存拼接与波纹热修无缝度** | 5 段 1080×1920 音频+视频段，仅替换第 2 段重新拼接并校准 `-14.0 LUFS` | 局部热修总耗时 `< 8s`（仅重算变更段）；拼接处无黑帧、无音频爆音（click/pop）、全域响度误差 `<= ±0.5 LUFS` | Stage 5 |
| **`H-09`** | **参考 MP4 风格/逐字稿 DNA 逆向提取** | 2 条真实 30–60 秒中文竖屏爆款 MP4 | 自动提取完整带时间戳逐字稿、镜长分布（切镜准确率 `>= 85%`）、主色温与字幕占屏比，输出有效 `visual_rhythm_dna` JSON | Stage 6 |

---

## 4. 七阶段详细开发与验收拆解

---

### Stage 0（`PR #1`）：开源地基对齐 + `Pi` 桥接契约 + A24 极简主舞台重构

- **分支名**：`feat/stage0-minimal-stage-and-contracts`
- **PR 编号**：`PR #1`
- **前置依赖**：本规划文档合并或基线确认（无需等待 Helium，立即可启动）。
- **阶段目标**：彻底整改 `v0.1.0` 主界面暴露工程黑话的问题，确立符合 `DESIGN.md` v2.0 的「3 元素极简舞台 + 5 步导航 + 底部 `Pilot Bar` + 折叠开发者抽屉」，同时在后端落下 `PiRuntimeBridge`、`PlatformBridge`、4 层意图契约与 `SessionManager ↔ CAS` 扩展 Schema，为 Stage 1 接入真实 `Pi` 运行时铺平零摩擦轨道。
- **明确不做什么（边界铁律）**：
  - 不启动真实 `Pi` Node 进程、不调真实 LLM API；
  - 不接 `LightRAG`、不接真实 TTS/HyperFrames/录屏渲染；
  - 不引入 Electron 依赖。

#### Carbon 开发任务清单

1. **文档与防泄密加固**：
   - 将根目录 `ARCHITECTURE.md` 替换为精简导航页指向 `docs/ARCHITECTURE.md`；同步更新 `README.md` 与 `ROADMAP.md` 与新 7 阶段路线一致。
   - 在 CI 与测试中新增静态规则校验：禁止 `frontend/src/`（除预留 `platform/electronBridge.ts` 外）出现 `window.electronAPI` / `ipcRenderer`。
2. **后端契约与扩展骨架（`backend/app/`）**：
   - 新增 `backend/app/runtime/pi_bridge.py`：定义 `PiRuntimeBridge` 抽象基类与 `DeterministicStubPiBridge`（确定性离线桩，完整实现 `FocusContext` 锚定与 Tier 1/2/3 模拟响应，使前端 `Pilot Bar` 在 Stage 0 即可交互闭环）。
   - 扩展 `backend/app/schemas.py` 与 `backend/app/core/state_dag.py`：为 `RevisionRecord` 增加 `rev_id`、`branch_id`、`parent_rev_id`、`pi_entry_id`（默认 `null`）字段，保持既有单镜修改与回退测试 100% 兼容。
   - 新增 `POST /api/v1/intent` 与 `POST /api/v1/intent/confirm` 路由（由 `DeterministicStubPiBridge` 驱动）。
3. **前端极简大重构（严格按 `DESIGN.md` v2.0）**：
   - 按 `DESIGN.md` 第 3 节黑话对照表，**彻底清零**主舞台上的 `OFFLINE PLANNER`、`SKILLS INJECTED`、`CAS REVISION STACK`、`AMMO-01`、`RUTHLESS CRITIC APPROVED`、`30FPS · -14.0 LUFS`、`DYNAMIC FLIGHT PLAN` 等全部工程术语。
   - 实现 5 步极简顶部导航（`选题 · 脚本 · 声音 · 画面 · 成片`）+ 右上角唯一动态「下一步」主按钮 + 最多 2 个轻量快捷动作 + 底部悬浮 `Pilot Bar`（自动绑定当前 `FocusContext`，支持划词高亮与三档交互浮层演示）。
   - 实现默认折叠的右侧 **「开发者抽屉」**（`</>` 按钮或 `Ctrl+.` 展开），将旧 `v0.1.0` 的 `CAS Revision Stack`、`Skills`、原始 Markdown 记忆编辑器、遥测与审片状态全部妥善迁入抽屉。
   - 新增 `frontend/src/platform/bridge.ts` 与 `webBridge.ts`（零 Electron 耦合）。
4. **Gemini 生图素材槽位（必须执行）**：
   - 主动调用 `image-generator`（Nano Banana）生成 `DESIGN.md` 第 7 节规定的前 4 张电影感实图并压缩为 WebP（`< 220KB`）：
     - `frontend/public/editorial/slate-01-warehouse.webp` (`720×1280`)
     - `frontend/public/editorial/slate-02-swatch.webp` (`720×1280`)
     - `frontend/public/editorial/slate-03-dispatch.webp` (`720×1280`)
     - `frontend/public/editorial/empty-screening-desk.webp` (`1280×720`)
   - 将前 3 张真实挂载至 `选题` 列表缩略图与 `脚本/画面` 9:16 预览画布底图，第 4 张挂载至空状态/参考片投片区。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令（全部 Exit 0）**：
  - `python scripts/secret_guard.py` → `0 findings`
  - `pytest backend/tests -v` → 100% PASS（含新增 `POST /api/v1/intent` Tier 1/2/3 与 `RevisionNode` 新字段测试）
  - `cd frontend && npx tsc --noEmit && npm run build` → 0 errors
- **肉眼与交互逐项核验（Desktop `1440×900` + Mobile `390×844`）**：
  1. 主舞台全屏搜索 `OFFLINE PLANNER`、`SKILLS INJECTED`、`CAS REVISION`、`AMMO-01`、`RUTHLESS CRITIC`、`LUFS`、`FLIGHT PLAN`：在开发者抽屉**折叠**状态下出现次数必须为 **0**。
  2. 验证 0 Emoji、0 霓虹渐变、`#D9381E` 面积 `< 2%`、背景暖黑 `#0A0A09`。
  3. 肉眼逐张审查 4 张 Gemini 生成 WebP：无 AI 乱码文字、暗部融入暖黑底色、叠加象牙白标题对比度清晰。
  4. 点击 5 步导航流畅切换，右上角动态主按钮文案严格按状态流转表变化。
  5. 在 `脚本` 页划选一句台词，底部 `Pilot Bar` 焦点徽章自动更新；发送模拟指令可分别验证 Tier 1 撤销条、Tier 2 分叉小卡、Tier 3 确认条。
  6. 展开「开发者抽屉」，确认 Markdown 记忆编辑保存与历史快照回退仍完整可用。

#### Tech Lead（主人）PR #1 Review Checklist（5 分钟审完）
- [ ] 打开主界面截图：是否已彻底像 A24 极简创作台，不再有工程仪表盘噪音？
- [ ] 3 条选题封面与 9:16 预览图是否为高质感暖黑电影静帧（非死黑空框）？
- [ ] `Pilot Bar` 与右上角唯一「下一步」按钮是否直观顺手？
- [ ] `secret_guard.py` 与 CI 全部绿灯，无任何隐私路径或密钥？

---

### Stage 1（`PR #2`）：`Pi` 扩展底座 + KV-Cache 安全上下文 + 4 层强意图引擎

- **分支名**：`feat/stage1-pi-runtime-and-intent`
- **PR 编号**：`PR #2`
- **前置依赖**：Stage 0 `QA PASS` + Helium **`H-01`**（Pi RPC/SDK 实测）、**`H-02`**（KV-Cache 命中率实测）结论落地。
- **阶段目标**：接入真实的 `Pi` Agent 底座（Extensions + `pi.registerTool()`），打通 `SessionManager` 分支树与 `CAS` 资产快照的 1:1 双向同步，落盘 KV-Cache 冻结前缀与尾部 Skill 机制，让底部 `Pilot Bar` 真正能听懂带视觉焦点的自然语言并自动蒸馏纠偏至 `TASTE_MEMORY.md`。
- **明确不做什么**：不接 `LightRAG` 知识库、不生成真实音频/视频文件、不跑真实浏览器录屏。

#### Carbon 开发任务清单

1. **`Pi` 扩展运行时（`agent_runtime/`）**：
   - 初始化 `agent_runtime/package.json`（引入 `@mariozechner/pi-coding-agent` / `@mariozechner/pi-agent-core`，严禁 Fork 修改内核）。
   - 编写 `agent_runtime/extensions/mediapilot.ts`：
     - 注册工具：`get_episode_pointer`、`update_beat_script`、`propose_script_forks`、`load_skill`、`rollback_episode_or_beat`、`distill_taste_rule`。
     - 实现 KV-Cache 冻结前缀（仅在会话初始化载入静态 System Prompt + `PILOT_SOUL.md` 快照 + 排序静态工具 Schema）。
     - 实现 `pi.on("context")`（`transformContext()`）裁剪 6 轮前陈旧大工具返回；实现 `pi.on("tool_result")` 将 > 4 KB 输出卸载至 CAS 仅留指针；接入 Pi 原生 `Compaction`。
2. **`PiRuntimeBridge` 实机桥接与 `SessionManager ↔ CAS` 1:1 绑定**：
   - 在 `backend/app/runtime/pi_rpc_bridge.py` 实现真实进程桥接（按 `H-01` 选定模式，含崩溃自动重启与无 Key 时的优雅离线降级）。
   - 升级 `backend/app/core/state_dag.py`：实现 `fork_branch()`、`rollback_synced()`（整片回退同步调用 Pi `SessionManager.branch(target.pi_entry_id)`，单镜回退保留主干并追加 `<beat_rollback>` 观察事件）。
3. **4 层强意图路由与纠偏蒸馏（`backend/app/intent/`）**：
   - 实现 `FocusContext` 时间码→镜头反查器、三档爆炸半径判定器（Tier 1 静默直改 / Tier 2 生成 2–3 张分叉小卡 / Tier 3 返回含预计秒数的确认令牌）、撤销/纠偏自动蒸馏至 `FLIGHT_LOG.md` 与 `TASTE_MEMORY.md`。
4. **前端联调**：
   - `Pilot Bar` 接入真实 SSE 流式响应与三档真实交互；开发者抽屉 `Session & CAS` 展示真实 `Pi` 分支树与 `Context & Skills` KV-Cache 遥测。
- **Gemini 生图槽位**：本阶段无新增静态视觉槽位。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`secret_guard.py` (0 findings) + `pytest backend/tests -v` + `cd agent_runtime && npm test` + `python evals/run_intent_eval.py --mode stub`（及 `--mode live` 实测核验：覆盖率 `>= 85%`、`raw_llm` 定位 `>= 90%` / 防越权 `>= 95%`、`guarded` 定位 `>= 95%` / 防越权 `>= 98%` / 总体 `>= 90%`、端到端 wall p95 `<= 3,500 ms`，加 `python evals/run_kv_cache_eval.py` 3 轮多轮隐式缓存命中实测）+ `cd frontend && npx tsc --noEmit && npm run build`。
- **实机联调与硬指标核验**：
  1. **零内核魔改检查**：确认 `agent_runtime/` 仅通过官方包与 `extensions/` 定制，无 Pi 源码修改。
  2. **1:1 同步回退测试**：修改第 2 镜台词 2 次形成 `REV 01 → REV 02 → REV 03` → 执行整片回退至 `REV 01` → 立即向 `Pilot Bar` 提问「现在第 2 镜写的是什么」→ AI 回答必须与 `REV 01` 画面文本 100% 一致（无记忆撕裂）。
  3. **划词与时间码焦点测试**：停在 `00:05` 不点名镜头，发送「把这句改短一半」，必须准确改写对应镜头且触发 Tier 1 静默直改 + 1 键撤销。
  4. **纠偏蒸馏测试**：点击撤销并输入「以后别用反问句开头」，检查 `TASTE_MEMORY.md` 与 `FLIGHT_LOG.md` 均已落盘对应规则。
  5. **KV-Cache 遥测核对**：开发者抽屉中连续 3 轮对话调用 `load_skill` 后，System Prompt 哈希保持不变且缓存命中率指标可见。

#### Tech Lead（主人）PR #2 Review Checklist
- [ ] `agent_runtime/extensions/mediapilot.ts` 是否纯扩展实现、无任何魔改 Pi 内核代码？
- [ ] 回退某个历史版本后，对话记忆和分镜正文是否严格同步回退？
- [ ] 划词发一句人话，是否真能 1–2 秒内安静改好并一键撤销？
- [ ] 撤销或纠偏后，规则是否清晰落进 `TASTE_MEMORY.md` 而不是塞进黑盒数据库？

---

### Stage 2（`PR #3`）：多 `Domain Pack` + 整篇 Parent + `LightRAG` 5 类弹药库与五平台双通道选题生成

- **分支名**：`feat/stage2-parent-lightrag-vault`
- **PR 编号**：`PR #3`
- **前置依赖**：Stage 1 `QA PASS` + Helium **`H-03`**（LightRAG + Gemini Embedding 3072/1536 维 MRL 整篇 Parent 双层检索实测）+ **`H-03b`**（**Stage 2 前由 Helium 按抖音 / 小红书 / 微信视频号 / X / Reddit 五平台双通道完成补测**，彻底移除 B 站方向）。
- **阶段目标**：落地 **「多 `Domain Pack` 四步垂类验证梯队」**（Pack 1 `fde_enterprise` 企业落地与老板获客 / Pack 2 `fde_frontier_ai_pm` FDE 前沿与 AI 产品经理 / 预留 Pack 3 `hk_insurance` 香港保险强合规模板 / 预留 Pack 4 `cross_border` 跨境出海模板）与 **「入库清洗分流闸（`triage.py`）」**；建成「整篇原文 Parent 存储（内建 `win_score` 等进化飞轮字段）+ `LightRAG` 知识图谱双层检索」引擎（默认绑定 `gemini-embedding-2` 并兼容 `gemini-embedding-001`、阿里云百炼 `text-embedding-v4`、硅基流动 `bge-m3` 与零 Key / 零 AVX `SQLite FTS5` 优雅降级）；打通五平台双通道合规信源适配层，让 `选题` 页面升级为支持垂类切换、基于真实弹药库与交付账本的跨行业选题生成器。
- **明确不做什么**：不做违规黑灰产爬虫群控或绕过平台风控登录墙（不做 B 站方向）；严禁把私密真实爆款原数据提交进公开仓库；不做音频合成或视频渲染（不偷跑 Stage 3+）。

#### Carbon 开发任务清单

1. **多 `Domain Pack`、整篇 Parent 存储与入库清洗分流闸（`backend/app/knowledge/`）**：
   - `domain_pack.py`：标准化 `pack.json`（`pack_id`、`display_name`、`target_audience`、`benchmark_accounts`、`tone_rules`、`compliance_level`）与一键导入/导出接口；预置 `fde_enterprise` 与 `fde_frontier_ai_pm` 2 套 **100% 脱敏开源示例种子包**（各含完整 5 类弹药：`viral_scripts`、`boss_quotes`、`delivery_ledger`、`risk_blacklist`、`visual_rhythm_dna`），并预留 `hk_insurance` 与 `cross_border` 冷启动骨架包。
   - `parent_store.py`：管理物理隔离路径 `runtime_data/knowledge/packs/{pack_id}/{category}/{doc_id}.json`（支持 `MEDIAPILOT_KNOWLEDGE_DIR` 指向仓库外私密目录），保证 350–500+ 字爆款逐字稿 **100% 整篇原文零切分** + SHA-256 去重，并内建进化权重字段（`win_score`、`adopted_count`、`rejected_count`、`outcome_status`、`conversion_notes`、`outlier_multiplier`）。
   - `triage.py`：批量导入类 `all_meta.json` 爆款元数据集，自动清洗过滤无有效字幕水贴与跨领域噪音（`filtered_noise`，记录淘汰原因），精准分流至 `fde_enterprise`（老板大白话 / 业务落地 / ROI 算账）与 `fde_frontier_ai_pm`（FDE 前沿 / Agent 架构 / AI 产品经理），杜绝程序员技术科普污染老板获客主库。
2. **`LightRAG` 双层检索引擎 + 五平台双通道适配层 + `Pi` 扩展工具**：
   - `lightrag_index.py`：严格遵守 Helium `H-03` 实测铁律——Windows 单写者异步锁队列、`workspace=f"{pack_id}__{category}"` 物理/逻辑双隔离、`QueryParam(..., enable_rerank=False)`、`gemini-embedding-2` 默认向量源与 MRL 手动 L2 归一化、`lightrag`/`numpy` 懒加载与无 Key / 无 AVX 自动降级 `SQLite FTS5`；所有检索强制水合 **100% 未截断 Parent 原文**（Top-K ≤ 3）并结合 `win_score` 排序微调。
   - `backend/app/trends/adapters.py`：统一 `TrendItem` Schema 与五平台双通道注册表（抖音 / 小红书 / 微信视频号 / X / Reddit + 单链/粘贴/批量 JSON 收件箱，彻底零 B 站、零违规绕过）。
   - 补齐 REST 接口（`/api/v1/packs*`、`/api/v1/knowledge/*`、`/api/v1/topics/generate`），并在 `agent_runtime/extensions/mediapilot.mjs` 静态字母序新增 `generate_topic_slates` 与 `search_knowledge` 工具（零 Pi 内核 Fork，守住 KV-Cache 冻结前缀）。
3. **前端「素材与案例库」与动态选题主舞台升级（严格守 `DESIGN.md` v2.0）**：
   - `选题` 页顶部极简人话垂类切换条（`企业落地 · 老板获客` / `FDE 前沿 · AI 产品经理`），接通真实 `换一批选题`、底部 `Pilot Bar` 一句话生选题、人话案例依据展示与轻量反馈入口（爆了 / 扑了 / 采纳计数）。
   - `创作设定` 升级为人话 5 分区（`爆款参考` / `老板原话` / `交付账本` / `禁用红线` / `视觉配方`），支持整篇粘贴入库（自动查重不切碎）、一键导出/导入 Domain Pack JSON 及五平台通道健康状态查看。
- **Gemini 生图槽位**：Stage 2 复用 Stage 0 已验收的 4 张 A24 暖黑电影静帧（零乱码文字），为后续 Stage 4 实时生图保留触发钩子。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`python scripts/secret_guard.py` (`0 findings`，且 `git status` / `git log -p origin/main..HEAD` 确认私密真实库 0 字节进仓) + `pytest backend/tests -v` + `cd agent_runtime && npm test` + `python evals/run_rag_eval.py --mode stub` + `python evals/run_rag_eval.py --mode live` + `cd frontend && npx tsc --noEmit && npm run build`。
- **Stage 2 五项硬量化评测门禁（`evals/run_rag_eval.py` 对 `rag_golden_20.json` + 10 题盲评 A/B）**：
  1. **Parent 整篇零截断完整性** = **`100%`**（返回字数与 SHA-256 同 Parent 原文 100% 一致）；
  2. **跨 Pack & `risk_blacklist` 负样本串味污染率** = **`0%`**；
  3. **跨行业 Top-3 结构召回率** **`>= 85%`**；
  4. **交付账本事实忠实度（0 幻觉夸大承诺、0 越界数字）** = **`100%`**；
  5. **随机交换 A/B 位置盲评 RAG Lift（裸写 vs 接 Pack 1 弹药库）** 接库组胜率 **`>= 75%`**（保留完整随机顺序映射、双版正文与裁判 4 维打分理由）。
- **实机交互与视觉核验**：
  1. 在 `选题` 页切换 Pack 1 ↔ Pack 2 并点击「换一批选题」或用 `Pilot Bar` 输入痛点生选题：选题风格与引用依据随 Pack 严格隔离切换，主舞台 0 工程黑话、0 Emoji、0px 溢出。
  2. 在 `创作设定` 粘贴一篇 420+ 字完整逐字稿入库并导出 Domain Pack JSON，验证零切分落盘、重复粘贴自动 SHA-256 去重，新增 `risk_blacklist` 违禁词可立即检出。

#### Tech Lead（主人）PR #3 Review Checklist
- [ ] 350–500+ 字逐字稿是否确实 100% 整篇原样落盘，没有被切碎？
- [ ] Pack 1（老板获客）与 Pack 2（FDE 前沿 / AI PM）是否物理隔离，程序员技术科普没有污染老板库？
- [ ] 随机盲评 A/B（裸写 vs 接库）是否真实跑出 `>= 75%` 胜率且正文明显更有老板算账人味？
- [ ] 公开仓种子数据是否 100% 脱敏零隐私，本地真实库是否严格隔离在仓库外？

---

### Stage 3（`PR #4`）：老板大白话脚本工坊 + 开源高情感语音克隆胶囊

- **分支名**：`feat/stage3-script-and-expressive-voice`
- **PR 编号**：`PR #4`
- **前置依赖**：Stage 2 `QA PASS` + Helium **`H-04`**（开源高情感中文语音克隆选型实测）结论落地。
- **阶段目标**：打通「脚本定稿 → 气口驱动时长 → 真实高情感克隆配音试听」，让用户切到 `声音` 视图即可听到有呼吸感、零播音腔的真实单句音频，并支持单句重配与 `-14.0 LUFS` 自动响度统一。
- **明确不做什么**：不做画面渲染与视频导出；不做多轨复杂混音台。

#### Carbon 开发任务清单

1. **语音克隆引擎适配层（`backend/app/audio/`）**：
   - `voice_engine.py`：按 Helium `H-04` 胜出开源方案实现 `VoiceCloneProvider` 适配器（支持本地推理或零成本 GPU 池，带明确超时/重试与清晰降级提示）。
   - `loudness.py`：使用 FFmpeg `loudnorm` 将每镜合成语音精准校准至 `-14.0 LUFS`（48kHz Mono），并根据脚本中的 `PAUSE 0.4S` / `SILENCE 0.9S` 插入精准自然室噪底（room tone，而非死寂数码 0 电平），将最终真实音频 `.wav`/`.mp3` 存入 CAS 并回填该镜真实 `duration_sec` 与 `timecode`。
2. **脚本工坊增强**：
   - 支持行内点击调节 `停 0.4s` / `静默 0.9s`、新增/删减/拖拽排序分镜、划词通过 `Pilot Bar` 局部改写大白话（严格引用 `boss_quotes` 与 `PILOT_SOUL.md`）。
3. **前端 `声音` 极简视图**：
   - 实现音色样本上传与声线胶囊切换、逐镜人话语气微调（如 `平实算账` / `冷静复盘` / `干脆收尾`）、单句播放/重配、全片连播预览。
4. **Gemini 生图素材槽位（必须执行）**：
   - 调用 `image-generator` 生成 `DESIGN.md` 第 7 节规定的 **`IMG-05`**：`frontend/public/editorial/voice-booth-still.webp`（`1280×720`），挂载至 `声音` 页暗房静谧试听头部/空音色引导区。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`secret_guard.py` + `pytest backend/tests -v`（含音频响度测试、气口时长回填测试、CAS 音频流接口测试）+ `frontend` build。
- **人耳实听与交互核验**：
  1. 用 10–15 秒参考干声克隆音色，为 3 镜老板大白话台词生成真实音频并在浏览器点击试听：人耳核验无爆音、无机械播音腔、气口停顿位置与脚本标注一致。
  2. 修改第 2 镜其中一个词并点单句重配：仅第 2 镜重新合成，其余镜头复用 CAS 缓存且时间码自动波纹重算。
  3. 实测导出单镜音频响度在 `-14.0 ± 0.5 LUFS` 内。
  4. 肉眼核查 `IMG-05` 音棚氛围图质感与零乱码要求。

#### Tech Lead（主人）PR #4 Review Checklist
- [ ] 点开 `声音` 页试听：像不像真老板聊天，停顿气口是否自然？
- [ ] 改一个词只重配这一镜，速度是否够快且不影响其他镜？
- [ ] 声音页是否保持极简，没有出现复杂的音乐制作软件轨道？

---

### Stage 4（`PR #5`）：5 路视觉素材工厂 + 拟人 Computer-Use 真录屏 + HyperFrames 动效引擎

- **分支名**：`feat/stage4-visual-factory-and-hyperframes`
- **PR 编号**：`PR #5`
- **前置依赖**：Stage 3 `QA PASS` + Helium **`H-05`**（拟人 Computer-Use 录屏）、**`H-06`**（HyperFrames 确定性渲染）、**`H-07`**（AI 生图/视频适配）结论落地。
- **阶段目标**：彻底告别枯燥暗底 PPT！建成 5 路视觉素材统一工厂，落地隔离会话 `VisualCodeArtist`（玩转 HyperFrames 22 蓝图 + 400+ Registry 视觉块 + Three.js/WebGL Shader 转场）与隔离会话 `ComputerUseOperator`（拟人响应速度真实场景录屏），并在 `画面` 视图支持停在任意一秒用人话换画面。
- **明确不做什么**：不做全片最终交付封装与成片后热修（留给 Stage 5）；不做参考视频 MP4 逆向克隆（留给 Stage 6）。

#### Carbon 开发任务清单

1. **隔离专家会话实装（`agent_runtime/specialists/`）**：
   - `visual_code_artist.ts`：使用 `createAgentSession({ sessionManager: SessionManager.inMemory() })` 独立运行；按分镜口播、音频时长与 `StyleDNA` 搜索 HyperFrames 蓝图与 Registry 块，产出可渲染 9:16 合成源码（支持动态字幕、数据对比动效、Three.js/WebGL Shader 转场、实景/生图叠层），调用 `hyperframes check` 校验后渲染单镜片段存入 CAS。
   - `computer_use_operator.ts`：使用隔离会话规划真实操作路径，调用 `backend/app/visual/capture_worker.py` 执行拟人 Bézier 光标移动、自然阅读停顿（`650–1100ms`）、真实窗口/浏览器录制与 9:16 聚焦裁切，输出真实 `.mp4` 与关键帧缩略图存入 CAS。
2. **5 路素材适配器（`backend/app/visual/`）**：
   - 统一实现 `VisualSourceSpec`：`computer_use_capture`、`hyperframes_motion`、`ai_image_still`（Gemini Nano Banana + 镜头微动效）、`ai_video_clip`、`user_footage`（本地实拍上传/裁切），统一标准化为 `1080×1920 @ 30fps`。
3. **前端 `画面` 导演台升级**：
   - 右侧 9:16 画布升级为真实视频/动效同步播放器（音画对齐试播），左侧胶片条展示每镜真实渲染缩略图与人话来源标识（`真机录屏` / `电影动效` / `实拍画面`）。
   - 停在任意秒数通过 `Pilot Bar` 下令「这里换真录屏」「换成账单对比动效」「给我两个画面方案」，分别走 Tier 3 确认（真录屏/重渲染）或 Tier 2 视觉小卡分叉。
- **Gemini 生图槽位**：本阶段通过 `ai_image_still` 能力打通创作态动态生图（非新增静态固定占位图）。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`secret_guard.py` + `pytest backend/tests -v` + `cd agent_runtime && npm test` + `hyperframes check`（对生成的示例合成工程零报错）+ `frontend` build。
- **真实视觉产物肉眼核验（严禁假预览）**：
  1. **真录屏核验**：触发 1 次真实 `ComputerUseOperator` 录屏任务（录制一个真实脱敏本地/Web 表单或单据页面）→ 播放产出 `.mp4`，肉眼确认鼠标移动平滑拟人（非瞬移）、关键区域停留自然、9:16 构图清晰无裁断。
  2. **HyperFrames 动效核验**：对至少 2 镜分别应用 HyperFrames 蓝图/Registry 块与 Shader 转场 → 播放真实渲染片段，确认视觉丰富有电影质感（非静态黑底 PPT）、无闪烁掉帧、符合 `DESIGN.md` 色彩克制规范。
  3. **上下文隔离核验**：在开发者抽屉确认 `VisualCodeArtist` 与 `ComputerUseOperator` 执行完大体积 HTML/视频任务后，主控 Pi 会话中仅保留 `< 300 bytes` CAS 指针，未污染主上下文。

#### Tech Lead（主人）PR #5 Review Checklist
- [ ] 看 1 条真实生成的分镜动效 + 1 条真实录屏：有没有彻底摆脱枯燥 PPT 感？
- [ ] 真录屏的鼠标速度和停顿是不是像真人在演示，而不是机器人瞬移？
- [ ] 停在某一秒对底部输入框说「换真录屏」，是否弹出 1 句人话确认条并准确替换这一镜？

---

### Stage 5（`PR #6`）：成片级联导出 + 单镜定向波纹热修 + 独立审片门禁

- **分支名**：`feat/stage5-ripple-hotfix-and-critic-gate`
- **PR 编号**：`PR #6`
- **前置依赖**：Stage 4 `QA PASS` + Helium **`H-08`**（FFmpeg 分段缓存拼接与响度无缝校准）结论落地。
- **阶段目标**：完成端到端可发布 9:16 成片交付闭环，核心交付**成片后单镜定向波纹热修**（改一镜只重算该镜，秒级出新片且支持 `Session ↔ CAS` 双同步回退）与独立冷启动的 **`RuthlessCritic` 审片门禁**。
- **明确不做什么**：不做多平台自动发布上传（避免平台风控与账号密钥风险）；不做 Electron 打包。

#### Carbon 开发任务清单

1. **分段哈希缓存合成与定向波纹热修引擎（`backend/app/render/`）**：
   - `stitcher.py`：按每镜 `seg_hash` 复用未改动片段，仅重渲染变更镜及其边界转场，执行全域 `-14.0 LUFS` 校准与 FFmpeg 无缝拼接，将最终成片 `.mp4` 写入 CAS 并绑定 `RevisionNode`。
   - 新增 `POST /api/v1/episodes/{id}/export` 与 `POST /api/v1/episodes/{id}/hotfix`（支持成片后单镜改台词 / 改配音 / 换画面三种热修路径）。
2. **独立 `RuthlessCritic` 审片门禁（`agent_runtime/specialists/ruthless_critic.ts`）**：
   - 冷启动隔离会话，输入成片抽帧联系表（contact sheet）、音频响度/静默遥测、完整口播、LightRAG `risk_blacklist` 与 `DESIGN.md` 禁令；
   - 输出结构化 JSON 审片报告：发现 `block` 级问题（风控红线词、Emoji、严重遮挡、音画脱节）时拦截导出并给出单镜一键人话修复动作；全通过则静默放行。
3. **前端 `成片` 交付视图**：
   - 完整 9:16 成片播放器 + 带镜头切点的时间轴 + 一键导出 MP4；
   - 暂停于任意秒点击 `只改这一镜` 或向 `Pilot Bar` 发出热修指令 → 局部热修完成后自动刷新成片，支持 1 键对比/回退热修前版本。
4. **Gemini 生图素材槽位（必须执行）**：
   - 调用 `image-generator` 生成 `DESIGN.md` 第 7 节规定的 **`IMG-06`**：`frontend/public/editorial/export-reel-poster.webp`（`720×1280`），挂载至 `成片` 页未导出空态与片尾静帧默认底图。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`secret_guard.py` + `pytest backend/tests -v` + `cd agent_runtime && npm test` + `frontend` build。
- **端到端成片与热修压测**：
  1. 完整跑通 1 条 4–5 镜（约 20–30 秒）从选题→脚本→克隆配音→真录屏+动效→成片导出的真实 MP4，实播核验：1080×1920 @ 30fps、音画全程同步、无黑帧/爆音、响度 `-14.0 ± 0.5 LUFS`。
  2. **定向波纹热修测试**：成片后仅修改第 3 镜台词并触发热修 → 验证第 1/2/4/5 镜命中 CAS 片段缓存（0 重渲染），热修总耗时 `< 10s`（不含外部慢速生视频），新成片无缝拼接。
  3. **热修回退测试**：热修后点击回退至热修前版本 → 播放器瞬间切回旧成片且 Pi 对话记忆同步回退。
  4. **审片门禁反测**：故意在第 2 镜植入一条 `risk_blacklist` 违禁词或 Emoji → 进入 `成片` 时必须自动阻断导出并给出人话一键修复提示；修复后复检通过。

#### Tech Lead（主人）PR #6 Review Checklist
- [ ] 亲自看一遍完整导出的 9:16 MP4：声音、真录屏、动效、字幕是否达到可直接发布的质感？
- [ ] 成片后只改第 3 镜，是不是几秒内就热修完成、没有傻傻重跑整条视频？
- [ ] 审片通过时是不是安静不打扰，放进违禁词时是不是稳准狠拦住？

---

### Stage 6（`PR #7`）：视频风格/逐字稿逆向克隆 + 极薄 `Electron` 桌面壳打包

- **分支名**：`feat/stage6-style-clone-and-electron-shell`
- **PR 编号**：`PR #7`
- **前置依赖**：Stage 5 `QA PASS` + Helium **`H-09`**（参考 MP4 镜头/逐字稿/风格 DNA 提取管线）结论落地。
- **阶段目标**：激活 `选题` 页底部「丢入对标视频」槽位，实现爆款视频风格与逐字稿结构逆向提取入库并一键复用到新选题；同时落地 `< 400 LOC` 极薄 `Electron` 桌面壳，实现一套 Web 代码同时交付开源网页版与沉浸式桌面 App。
- **明确不做什么**：不把任何业务状态搬进 Electron 主进程；不做云端账号计费系统。

#### Carbon 开发任务清单

1. **参考视频 Style & Script DNA 逆向提取（`backend/app/dna/`）**：
   - `extractor.py`：按 Helium `H-09` 方案对本地拖入 MP4 执行镜头切分（镜长分布）、ASR 逐字稿与停顿分布提取、关键帧主色温与字幕占屏比测算，生成规范的 `visual_rhythm_dna` 与 `viral_scripts` 整篇 Parent 记录存入第 5 类与第 1 类知识库。
   - 新增 `POST /api/v1/style-dna/extract` 与 `POST /api/v1/style-dna/{dna_id}/apply`（一键将某条爆款的节奏与视觉配方套用到新选题）。
2. **极薄 `Electron` 桌面壳（`desktop/`，严格 `< 400 LOC`）**：
   - `desktop/main.ts`：拉起本地 FastAPI + Pi RPC 子进程（随机空闲回环端口 + 单次会话随机 `X-MediaPilot-Session` 头）、创建无边框暖黑窗口（`#0A0A09` 防白屏）、退出时干净回收子进程。
   - `desktop/preload.ts`：通过 `contextBridge` 仅暴露 `PlatformBridge` 3 个原生能力（本地目录选择、系统录屏权限检查、在文件管理器定位导出 MP4）。
   - `frontend/src/platform/electronBridge.ts`：实现 `PlatformBridge`，业务组件零改动。
3. **打包与开源文档收尾**：
   - 提供 `desktop/` 本地开发与打包脚本，补齐 Web 与 Desktop 双形态 Quickstart 说明。
- **Gemini 生图槽位**：本阶段无新增静态占位图；桌面应用图标可基于 A24 暖黑 + 极简象牙白几何标与 REC 朱砂红单点生成（严格零文字、零渐变）。

#### 独立 Neon QA 逐项硬验收清单

- **自动化命令**：`secret_guard.py` + `pytest backend/tests -v` + `cd agent_runtime && npm test` + `cd frontend && npx tsc --noEmit && npm run build` + `cd desktop && npx tsc --noEmit`。
- **实机功能与边界核验**：
  1. **视频克隆闭环**：拖入 1 条 30–60 秒中文竖屏参考 MP4 → 成功提取镜长分布、逐字稿与视觉 DNA 并存入知识库 → 点击「按这套风格写新选题」，确认生成的新脚本节奏与分镜长度分布显著贴合原片且内容 100% 替换为创作者自身事实。
  2. **薄壳与零耦合核验**：统计 `desktop/` 核心源码 `< 400 LOC`；扫描 `frontend/src/`（除 `platform/electronBridge.ts` 外）`window.electronAPI` 引用数为 **0**；纯浏览器访问 Web 版全部功能 100% 正常。
  3. **桌面壳体验核验**：启动 Electron 桌面壳无白屏闪烁、自动拉起后端、关闭窗口后无僵尸 Python/Node 进程残留、原生选择导出目录与定位成片正常。

#### Tech Lead（主人）PR #7 Review Checklist
- [ ] 拖入一条对标爆款 MP4，抽出来的节奏 DNA 和套用后的新片是否真的像？
- [ ] Electron 壳是否足够薄（`< 400` 行）、业务代码是否依然保持 100% Web-First？
- [ ] 关掉桌面窗口后，后台 Python/Node 进程是否干净退出？

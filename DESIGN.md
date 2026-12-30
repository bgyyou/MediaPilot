# MediaPilot Design Constitution v2.0 (`DESIGN.md`)

> **版本**：`v2.0`（极简强意图权威版，取代 `v0.1.0` 初版）  
> **审美基调**：**A24 独立电影工作室 × Frame.io 暗房审片室 × Read.cv 杂志级极简排版**  
> **适用范围**：MediaPilot 全部 Web 界面、9:16 电影预览画布、桌面壳窗口、动效字幕与空状态视觉。Carbon 开发任何前端页面前必须逐条核对本规范；Neon QA 将按本规范执行一票否决审查。

---

## 1. `v1.0 → v2.0` 整改定调（核心变化说明）

`v0.1.0` 建立了正确的 A24 暗房色板与衬线字体骨架，但主界面暴露了过多面向开发者的后端管道术语（`OFFLINE PLANNER`、`SKILLS INJECTED (5)`、`CAS REVISION STACK`、`AMMO-01`、`RUTHLESS CRITIC APPROVED`、`30FPS · -14.0 LUFS` 等），让真实创作者一进页面就被工程仪表盘劝退。

`v2.0` 确立三条不可动摇的升级纪律：

1. **保留 100% A24 电影杂志美学**：暖黑曜石画布、象牙白衬线标题、1px 发丝线、唯一 `#D9381E` REC 朱砂红信号点、0 Emoji、0 霓虹渐变。
2. **主界面砍掉 80% 工程文字与管道杂讯**：所有模型状态、Skill 数量、CAS 哈希栈、弹药编号、审片 Agent 英文代号、帧率/响度工程遥测，全部移出主舞台，收进默认折叠的 **「开发者抽屉」**。
3. **主界面 3 元素铁律**：任何时刻，主视野里只允许存在三样东西——
   - **① 作品本身**：干净的 9:16 画布 + 正在打磨的老板大白话 + 一眼看懂的 5 步极简导航（`选题 · 脚本 · 声音 · 画面 · 成片`）；
   - **② 底部万能 `Pilot Bar`**：一行自然语言指令条，自带当前视觉焦点感知；
   - **③ 右上角唯一顺滑的动态「下一步」主按钮**（随阶段自动变形 `去写脚本 →` / `去配音 →` / `配画面 →` / `导出成片 →`）+ **最多 2 个**低对比度轻量快捷动作。

---

## 2. 色彩、字体、间距与动效宪法

### 2.1 色彩 Token（暖黑曜石体系，严禁蓝黑底）

| Token | Hex | `oklch()` | 用途 |
| :--- | :--- | :--- | :--- |
| `--mp-canvas` | `#0A0A09` | `oklch(0.145 0.004 85)` | 主画布（影院暖黑，严禁 `#0b0d13` 等冷蓝黑） |
| `--mp-surface` | `#121210` | `oklch(0.182 0.005 85)` | 哑光暗房面板、监视器外框、抽屉底板 |
| `--mp-surface-elevated` | `#181715` | `oklch(0.208 0.006 80)` | 悬停态、当前聚焦分镜行、分叉小卡底色 |
| `--mp-hairline` | `rgba(244, 241, 234, 0.10)` | `oklch(0.955 0.011 85 / 0.10)` | 1px 建筑发丝分割线 |
| `--mp-hairline-strong` | `rgba(244, 241, 234, 0.22)` | `oklch(0.955 0.011 85 / 0.22)` | 悬停边框、聚焦描边 |
| `--mp-ink-primary` | `#F4F1EA` | `oklch(0.955 0.011 85)` | 档案象牙白：主标题、正在打磨的口播台词 |
| `--mp-ink-secondary` | `#8C887E` | `oklch(0.625 0.014 82)` | 杂志暖灰：辅助说明、非激活导航、静音按钮 |
| `--mp-ink-telemetry` | `#56534C` | `oklch(0.440 0.011 80)` | 极暗灰：时间码、折叠抽屉技术字段 |
| `--mp-signal-rec` | `#D9381E` | `oklch(0.568 0.198 31)` | **唯一信号色**：摄影机 REC 提示点、激活步骤下划线、阻断级错误边线 |

- **信号红面积上限**：`#D9381E` 在任意视口中的像素占比必须 **< 2%**，严禁作为大按钮背景铺色或渐变色。

### 2.2 字体系统

| 角色 | 字体栈 | 排印规范 |
| :--- | :--- | :--- |
| **杂志标题 / 镜头番号** | `'Instrument Serif', 'Noto Serif SC', Georgia, serif` | 字距 `-0.02em`，行高 `1.08–1.18`，用于页面大标题、`01/02/03` 编号与 9:16 封面标题 |
| **口播正文 / 人话控件** | `'Plus Jakarta Sans', 'Noto Sans SC', -apple-system, sans-serif` | 主界面默认交互字体，口播台词 `15px–16px`、行高 `1.7`，保证老板大白话一眼可读 |
| **等宽时间码 / 抽屉遥测** | `'JetBrains Mono', ui-monospace, monospace` | `tabular-nums`；主舞台**仅允许用于极简时间码**（如 `00:06 / 00:22`），其余工程参数全部退入折叠开发者抽屉 |

### 2.3 间距、圆角与动效曲线

- **留白优先**：主容器最大宽度 `1320px`，左右留白桌面端 `40px`、移动端 `20px`；模块间采用 `1px` 发丝线分隔，不做层层嵌套的厚卡片盒子。
- **锐利暗房边角**：圆角严格限定为 `0px`（画布、分割行、面板）或 `2px`（底部 `Pilot Bar` 焦点徽章与小型确认条），禁止 `16px+` 糖果圆角。
- **克制动效**：统一使用 `cubic-bezier(0.22, 1, 0.36, 1)`，时长 `180ms–260ms`。禁止弹性回弹（spring bounce）、霓虹流光边框与无意义的呼吸闪烁。

### 2.4 一票否决反 AI 味禁令（Hard Rejection Rules）

以下任意一条出现即 **QA 直接打回**：

1. **零 Emoji**：全界面、占位提示、Toast、按钮、示例脚本中禁止出现任何 Emoji 字符；图标统一使用 `1.5px` 极细线 `lucide-react` 或自定义单线 SVG。
2. **零霓虹渐变与发光阴影**：禁止蓝紫/紫橙/青品红渐变、禁止 `box-shadow` 发光光晕、禁止毛玻璃赛博卡片。
3. **零冷蓝黑背景**：底色恒定暖黑 `#0A0A09`。
4. **零工程黑话裸露主舞台**：严禁违反第 3 节黑话对照表。
5. **零纯黑无图空盒子**：选题封面、空状态与试听背景必须使用第 7 节规定的 Gemini 生图电影感实图，禁止用粗陋线条画或大块死黑留空敷衍。

---

## 3. 严禁出现在主界面的工程黑话对照表（逐项整改 `v0.1.0`）

| `v0.1.0` 现有裸露文案（及所在文件） | 为什么必须砍掉 | `v2.0` 主界面人话替代 | 底层信息归宿 |
| :--- | :--- | :--- | :--- |
| `DIRECTOR · OFFLINE PLANNER` / `LLM LIVE`（`App.tsx`、`DirectorsMonitor.tsx`） | 创作者不关心推理模式与离线回退状态 | **彻底移除**；仅在无 Key 时于底部输入后用一句人话提示配置 | 收进折叠「开发者抽屉」 |
| `30FPS · -14.0 LUFS` / `REC · 9:16 SAFE`（`App.tsx`、`CinemaMonitor.tsx`） | 广播工程遥测塞满顶栏与画布四角，喧宾夺主 | 画布仅在底部轻显极简时间进度 `00:06 / 00:22` | 收进导出详情 / 开发者抽屉 |
| `DYNAMIC FLIGHT PLAN` / `SKILLS INJECTED (5)`（`DirectorsMonitor.tsx`） | Agent 调度内部概念，用户完全看不懂 | **彻底移除**，改用极简 5 步导航 `选题 · 脚本 · 声音 · 画面 · 成片` | 收进折叠「开发者抽屉」 |
| `01 SLATE / 02 VISUAL / 03 CAPTURE / 04 CRITIC`、`CHECKPOINT · PilotDirector`、`CONFIRM STEP / SKIP / INSERT`（`DirectorsMonitor.tsx`） | 4 个英文工程按钮堆满顶栏，打断创作心流 | 合并为右上角 **唯一动态「下一步」主按钮**，特殊调整直接对底部 `Pilot Bar` 说话 | 收进折叠「开发者抽屉」 |
| `CAS REVISION STACK · HEAD REV 01`、`COMMIT NEW REV`、`ROLLBACK BEAT`（`DirectorsMonitor.tsx`） | 存储引擎术语（CAS / REV / COMMIT）暴露给业务用户 | 主界面改用极简 `撤销` 与 `历史版本` 图标；保存动作自动静默完成 | 完整分叉树与 SHA-256 收进开发者抽屉 |
| `AMMO-01`、`EVIDENCE · AMMO-01`、`TRACEABLE AMMO LATTICE`（`DirectorsMonitor.tsx`、`MemoryVault.tsx`） | 内部数据库编号与工程黑话 | 仅在脚本行末用极轻灰字写人话依据，如 `依据：402 号装箱单`；金库改称 `素材与案例库` | 编号与图谱关系收进素材详情 / 开发者抽屉 |
| `RUTHLESS CRITIC · APPROVED`、`RUN CRITIC`（`DirectorsMonitor.tsx`） | 内部审核子代理代号暴露 | 审片在进入「成片」时**自动静默执行**；全绿时不刷存在感，有问题才出人话提示（如「第 2 句太像广告词，点此改顺口」） | 完整审片 JSON 报告收进开发者抽屉 |
| `SHOT VARIANT FORKS (02)`、`SINGLE-BEAT BRANCH`（`CinemaMonitor.tsx`） | Git/分叉工程术语 | 平时隐藏；仅在用户让 AI 出备选方案时，以 2–3 张极简视觉小卡浮现（`方案 A / B / C`） | 分支拓扑收进开发者抽屉 |
| `WORKBUDDY THREE-TIER EXPLICIT MEMORY`、`PLAIN MARKDOWN ON DISK · ZERO BLACK-BOX VECTORS`（`MemoryVault.tsx`） | 架构宣传口号，非产品功能词 | 入口收纳至顶栏轻图标「创作设定」，内部用人话分区：`说话风格` / `画面偏好` / `我的素材库` | 原始 `PILOT_SOUL.md` 等 Markdown 编辑器放进抽屉内「高级源码」Tab |
| `INITIALIZING DARKROOM CONTROL PLANE...`（`App.tsx`） | 后端控制面黑话 | 改为 `正在打开片场...`（或直接骨架屏） | 删除 |

---

## 4. 主界面 3 元素铁律与全局布局骨架

```text
+--------------------------------------------------------------------------------------+
| [●] MediaPilot         选题 · 脚本 · 声音 · 画面 · 成片        [设定] [</>]  [ 去配音 → ] |  <- 48px 顶栏：5步导航 + 最多2轻动作 + 唯一主按钮
+--------------------------------------------------------------------------------------+
|                                                                                      |
|                                                                                      |
|                            【元素 ①：作品本身（占视口 >= 80%）】                        |
|                     干净 9:16 电影画布 + 当前步骤正在打磨的大白话内容                     |
|                                                                                      |
|                                                                                      |
|                +----------------------------------------------------+                |
|                | [第 02 镜 · 00:06]  说一句想怎么改，比如“换真录屏”  [发送] |  <- 元素 ②：底部悬浮 Pilot Bar
|                +----------------------------------------------------+                |
+--------------------------------------------------------------------------------------+
                                                                      ^
                                                   点击 [</>] 才从右侧滑出「开发者抽屉」（默认关闭）
```

### 4.1 右上角唯一动态「下一步」主按钮状态流转表

| 当前步骤 | 按钮文案（唯一主 CTA） | 触发行为 | 顶栏最多 2 个轻量快捷动作 |
| :--- | :--- | :--- | :--- |
| `选题` | `开始写脚本 →`（选中某选题后高亮） | 载入该选题进入 `脚本` | `导入参考片`、`创作设定` |
| `脚本` | `去配音 →` | 锁定当前台词并进入 `声音` | `撤销`、`历史版本` |
| `声音` | `配画面 →` | 确认各镜配音与气口，进入 `画面` | `全片试听`、`历史版本` |
| `画面` | `看成片 →` | 静默跑完审片检查，进入 `成片` | `撤销`、`历史版本` |
| `成片` | `导出成片 →` | 导出 1080×1920 成品 MP4（或选中单镜时显示 `热修这一镜`） | `只改这一镜`、`导出目录` |

---

## 5. 五个极简核心视图与折叠开发者抽屉线框

### 5.1 视图一：选题灵感（`选题`）

- **目标**：打开 3 秒就能选出今晚要拍的真选题，看到电影杂志感封面与老板第一句钩子，绝不堆满技术标签。
- **结构**：
  - 顶部一句极简杂志标题：`今晚拍哪一条` + 右侧极轻按钮 `换一批选题`（调用 LightRAG 弹药库刷新）。
  - 中部 `01 / 02 / 03` 非对称杂志行：左侧大号衬线编号 + **9:16 / 4:5 Gemini 电影静帧封面缩略图** + 中部老板大白话钩子与预计时长（如 `22 秒`）+ 右侧极轻 `选这条 →`。
  - 底部一条极细虚线投片条：`有想模仿的爆款视频？把 MP4 拖到这里，自动拆它的节奏和写法`。

### 5.2 视图二：脚本对白（`脚本`）

- **目标**：把每一句口播打磨成「老板站在仓库门口脱口而出的真话」。
- **双栏比例**：左栏 7 列（干净逐镜大白话正文）+ 右栏 5 列（干净 9:16 静帧/字幕实时预览画布）。
- **核心交互**：
  - 每镜只显示：`01` 编号 + 可直接编辑的口播正文 + 行内极轻气口标记（`· 停 0.4s ·`、`· 静默 0.9s ·`，点击可调时长）+ 底部极轻 1 行真实依据（如 `依据：402 号装箱单`）。
  - **划词直改**：鼠标划选任意一句话，底部 `Pilot Bar` 焦点徽章自动变为 `已选中 9 字`，直接输入「说人话」或「更狠一点」即局部替换。

### 5.3 视图三：声音试听（`声音`）

- **目标**：像听微信语音一样自然试听、挑音色、调单句语气，不出现复杂 DAW 多轨波形控制台。
- **结构**：
  - 顶部单行极简音色选择条：显示创作者已克隆的 2–3 个真实声线胶囊（支持 `+ 录一段样本克隆我的声音`）。
  - 主体左栏：逐镜台词配单行极简播放条（播放/暂停 + 时长 + 极轻语气标签如 `平实算账` / `略带无奈`），点击任意一句即可单独试听或重配。
  - 右栏：同步亮起对应镜头的 9:16 画面与实时字幕高亮。

### 5.4 视图四：画面导演台（`画面`）

- **目标**：让 9:16 真实播放画布占主角；点击任意镜头或拖动到任意一秒，就能直接对 `Pilot Bar` 说「这里换真录屏」「换成动态账单对比」。
- **结构**：
  - 左栏 4 列：极简垂直分镜胶片条（每镜显示小号真实缩略图 + 一句口播摘要 + 极轻来源词：`真机录屏` / `动效卡` / `实拍图`）。
  - 右栏 8 列：**高占比居中 9:16 真实播放画布**（仅保留四角极细取景准星与底部极简进度条 `00:06 / 00:22`，无任何工程遥测浮层）。
  - 画面下方仅放一条极细单镜快捷切换（当该镜有备选方案或素材类型切换时轻量展开）。

### 5.5 视图五：成片交付（`成片`）

- **目标**：全片沉浸审片、一键导出，以及发现某一句或某一帧不顺眼时**停在那一秒直接热修**。
- **结构**：
  - 居中大尺寸 9:16 完整成片播放器 + 极简底部时间轴（带分镜切点刻度）。
  - 右侧轻量审片状态栏：
    - 审片通过：仅极克制一行象牙白提示 `画面、口播与风控检查均已通过，可导出。`
    - 发现问题：朱砂红细竖线标出具体人话问题（如 `第 02 镜出现平台敏感词「百分百保底」，点此改稳妥`），点击直达修复。
  - 任意时间暂停后点击 `只改这一镜` 或直接在底部 `Pilot Bar` 下令 → 触发成片后**定向波纹热修**，仅局部重算该镜并数秒内刷新成片预览。

### 5.6 默认折叠的「开发者抽屉」（`</>` 或快捷键 `⌘.` / `Ctrl+.`）

仅在开发者或 Tech Lead 需要排查底层架构时从右侧滑出（宽 `420px`，`#121210` 哑光面板），包含 4 个精简 Tab：
1. **`Session & CAS`**：`Pi SessionManager` 分支树、`CAS SHA-256` 哈希、`REV 01..NN` 单镜/整片回退控件。
2. **`Context & Skills`**：KV-Cache 前缀命中状态、当前已按需加载的 Skill 列表与 Token 预算、离线/在线模型状态。
3. **`Memory Raw`**：`PILOT_SOUL.md` / `TASTE_MEMORY.md` / `FLIGHT_LOG.md` 原始 Markdown 编辑器与蒸馏日志。
4. **`Telemetry & Critic`**：`30FPS · -14.0 LUFS` 详细音视频遥测、`RuthlessCritic` 原始 JSON 审片报告、SSE 事件流。

---

## 6. 4 层强意图三档交互形态规范

所有交互均在底部 `Pilot Bar` 上方原位轻量浮出，不跳转页面、不弹全屏遮罩模态框：

1. **Tier 1（低风险静默直改）**：
   - 指令发出后 `Pilot Bar` 右侧朱砂红圆点轻呼吸（< 1.5s），目标句子/画面直接无闪烁替换，顶部或 `Pilot Bar` 上方出现 1 行极简撤销条（4 秒后自动淡出）：
     `已把第 02 镜改得更口语 · [撤销]`
2. **Tier 2（中风险视觉分叉小卡）**：
   - 在 `Pilot Bar` 正上方浮出 **2–3 张横向并排极简小卡**（1px 细线框，`#181715` 底，每张仅含：简短标题 + 视觉缩略图或 1 句改写预览），点击任意一张即刻采用并收起，点击 `都不要` 即还原。
3. **Tier 3（高耗时/高成本 1 句确认条）**：
   - 在 `Pilot Bar` 正上方浮出 1 行带左侧朱砂红 2px 边线的确认条：
     `将重录第 02 镜真机操作并局部重合成，预计 18 秒。   [继续]  [取消]`
   - 执行期间同一位置变为极细 `1px` 进度线与剩余步骤人话提示（如 `正在录制操作画面...` → `正在合成第 02 镜...`）。

---

## 7. 前端视觉素材 Gemini 生图清单（Carbon 强制执行）

为了彻底消除空洞的暗黑线框感，**Carbon 在对应开发阶段必须主动调用 Gemini 生图能力（`image-generator` / Nano Banana）** 生成下列电影级静帧并存入 `frontend/public/editorial/`（WebP 格式，单张控制在 `< 220KB`）。严禁以纯色块或粗糙矢量示意图敷衍替代。

| 素材编号 | 输出路径 | 尺寸 / 比例 | 落地阶段 & 槽位 | 构图与影调生图提示词（A24 胶片统一基准） |
| :--- | :--- | :--- | :--- | :--- |
| **`IMG-01`** | `frontend/public/editorial/slate-01-warehouse.webp` | `720×1280` (`9:16`) | Stage 0 · 选题 01 封面与默认画布底图 | `A24 independent documentary film still, moody dusk light inside an export cargo warehouse, wooden shipping pallets and a dark clipboard under a single warm tungsten overhead beam, deep warm obsidian shadows, subtle 35mm Kodak Vision3 film grain, restrained editorial minimalism, zero text, zero neon, vertical 9:16` |
| **`IMG-02`** | `frontend/public/editorial/slate-02-swatch.webp` | `720×1280` (`9:16`) | Stage 0 · 选题 02 封面与画布底图 | `A24 editorial photography still, quiet factory sample workbench at night, matte fabric swatches, steel caliper and kraft paper order sheet resting on dark slate surface, warm directional tungsten desk lamp, shallow depth of field, warm darkroom palette, fine film grain, zero text, vertical 9:16` |
| **`IMG-03`** | `frontend/public/editorial/slate-03-dispatch.webp` | `720×1280` (`9:16`) | Stage 0 · 选题 03 封面与画布底图 | `A24 cinema still, late-night wholesale shipping counter after hours, neatly stacked brown kraft parcels and a single brass lamp casting warm amber light against matte charcoal walls, quiet atmospheric solitude, 35mm analog film grain, zero text, zero neon, vertical 9:16` |
| **`IMG-04`** | `frontend/public/editorial/empty-screening-desk.webp` | `1280×720` (`16:9`) | Stage 0 · 空选题/导入参考片暗房氛围底图 | `Minimalist film director darkroom desk viewed from slight top angle, matte warm obsidian table, a strip of 35mm celluloid film and archival ivory notebook edge in warm tungsten key light, vast negative space for editorial typography, A24 restraint, subtle grain, zero text, 16:9` |
| **`IMG-05`** | `frontend/public/editorial/voice-booth-still.webp` | `1280×720` (`16:9`) | Stage 3 · 声音试听页极简暗房氛围图 | `Close-up editorial photograph of a matte black studio condenser microphone in a quiet dimly lit voice booth, warm tungsten rim light against deep warm obsidian background, tactile acoustic foam texture, A24 documentary aesthetic, fine film grain, zero text, 16:9` |
| **`IMG-06`** | `frontend/public/editorial/export-reel-poster.webp` | `720×1280` (`9:16`) | Stage 5 · 成片交付空状态/片尾静帧底图 | `Atmospheric A24 screening room beam of warm projector light cutting diagonally through soft dark cinema air onto matte obsidian wall, subtle archival paper dust motes, calm understated ending mood, 35mm film grain, zero text, vertical 9:16` |

### 生图验收硬标准（Neon QA 逐张肉眼检查）

1. **零乱码文字**：画面中不得出现 AI 乱造的英文/中文字符或水印。
2. **暖黑影调一致**：暗部必须自然融入 `#0A0A09` 暖黑背景，不得出现冷蓝偏色或过曝刺眼的高光块。
3. **叠加可读性**：在画布叠放 `#F4F1EA` 象牙白衬线标题时，配合顶部/底部极柔和暖黑渐隐蒙版（`rgba(10,10,9,0.72)` → 透明），确保文字对比度满足 WCAG AA（≥ 4.5:1）。

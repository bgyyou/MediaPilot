# 30 分钟跨行业 Domain Pack 训练教程（零改引擎冷启动）

> 目标：任何新行业（口腔诊所、律所、宠物医院、工业耗材……）都能在 **30 分钟内**，仅通过 `packs/{pack_id}/pack.json` 与 5 类脱敏知识文档完成冷启动，并在 **0 改动核心引擎代码** 的前提下跑通「入库 → 检索 → 合规扫描 → 口播改写 → 分镜渲染 → Critic 质检」。

---

## 0–2 min · 架构心智与「0 改引擎」边界

### 一个 Pack 的完整物理结构

严格沿用 `ParentStore` 与 `DomainPackManager` 现有落盘规范（`runtime_data/knowledge/packs/{pack_id}/`，或 `MEDIAPILOT_KNOWLEDGE_DIR` 指向的目录，**禁止加数字目录前缀**，清单文件名固定为 `pack.json`）：

```text
packs/{pack_id}/
├── pack.json                  # DomainPackManifest v2（唯一声明式行业配置）
├── viral_scripts/*.json       # >= 5 篇：完整脱敏逐字稿（360–490 字，严禁截断）
├── boss_quotes/*.json         # >= 3 条：受众高频口语 / 行业白话映射
├── delivery_ledger/*.json     # >= 3 篇：脱敏交付账本（含 structured_meta.hard_boundaries[]）
├── risk_blacklist/*.json      # >= 3 篇：专属合规红线（banned_patterns[] / safe_replacements{} / severity）
└── visual_rhythm_dna/*.json   # >= 2 篇：对标视频镜头节奏与构图 DNA
```

### 规范 Pack ID 锁死

统一沿用 `backend/app/knowledge/domain_pack.py` 的：

```python
DOMAIN_PACK_ORDER = (
    "fde_enterprise",      # 企业落地 · 老板获客
    "fde_frontier_ai_pm",  # FDE 前沿 · AI 产品经理
    "hk_insurance",        # 香港保险 · 强合规
    "cross_border",        # 跨境出海 · 多市场
)
```

严禁新建别名目录或别名路由层。

### 禁止修改的核心引擎文件（棒 0 封板后永不改动）

| 文件 | 声明式消费点 |
| --- | --- |
| `backend/app/knowledge/topic_generator.py` | `manifest.default_seed_topic` |
| `backend/app/knowledge/triage.py` | `manifest.triage_signals` |
| `backend/app/compliance/redline_scanner.py` | Tier-0 通用 + `compliance_level` + `risk_blacklist` + `exempt_terms` |
| `backend/app/compliance/plain_rewriter.py` | `voice_profile.jargon_policy` / `allowed_domain_terms` |
| `backend/app/visual/hyperframes_engine.py` | `motion_copy_slots` / `visual_profile.default_theme_id` |
| `backend/app/visual/ai_media.py` & `factory.py` | `real_scene_style` / `visual_profile.preferred_plate_ids` |
| `backend/app/render/critic.py` | `redline_policy.require_disclaimer` / `forbidden_cross_pack_tokens` |

> 边界：新行业只能通过 JSON 配置和知识文档接入；如果需要改上述 `.py` 才能跑通，说明配置漏了字段或引擎里还残留单行业硬编码。

---

## 2–10 min · Step 1 配置 `pack.json`

`DomainPackManifest` v2 共 7 组声明式配置块，全部带安全默认值，兼容旧版 `pack.json`（`DomainPackBundle.schema_version` 默认 `"2.0"`，向后兼容 `"1.0"`）。

### 字段速查

| 字段 | 关键子字段 | 作用 |
| --- | --- | --- |
| `default_seed_topic` | `str` | 选题缺省输入，不再按 pack_id 写死 |
| `voice_profile` | `speaker_role`、`rewrite_mode`、`jargon_policy`（`strip_engineering_jargon` / `preserve_domain_terms`）、`allowed_domain_terms[]`、`speech_rate_cps`、`pause_pivot_ms`、`pause_reveal_ms`、`voice_profile_id`、`bgm_mood` | 改写 / 配音语速 / 剪辑停顿 |
| `visual_profile` | `default_theme_id`（**默认只用亮色**：`editorial_bright_magazine` / `clean_white_infographic`）、`allowed_theme_ids[]`、`preferred_plate_ids[]`、`primary_visual_mix[]` | 主题、底板、5 通道配比 |
| `real_scene_style` | `prompt_prefix`、`negative_prompt_extra`、`camera_lens`、`lighting_mood`、`scene_templates{}`（至少 3 个防重模板）、`capture_demo_urls[]` | 实景生图 Prompt 与录屏入口 |
| `motion_copy_slots` | `kicker_badge`、`evidence_label`、`fallback_headline`、`fallback_sub_caption`、`old_card_label`、`new_card_label`、`step_labels[3]`、`doc_pills[3]`、`cta_footer`、`disclaimer_footer` | HyperFrames 全量画面文案 |
| `redline_policy` | `enable_tier0_universal`、`require_disclaimer`、`mandatory_disclaimers[]`、`exempt_terms[]`、`block_terms_extra[]`、`forbidden_cross_pack_tokens[]` | 合规三层隔离与跨包串台阻断 |
| `triage_signals` | `positive_keywords[]`、`veto_keywords[]` | 多包自动分拣计分与否决 |

> `dark_cinema` 仅作为手动可选主题，**不得作为默认值**：4 个 Pack 默认都使用亮色主题以稳过 `mean_luma >= 145` 画质门禁。

### 空白 JSON 模板

```json
{
  "pack_id": "your_new_pack",
  "display_name": "新行业 · 中文名",
  "short_label": "新行业",
  "stage_tier": 5,
  "status": "active",
  "description": "一句话说明目标受众与合规级别",
  "target_audience": "你的受众画像",
  "compliance_level": "standard_b2b",
  "default_seed_topic": "这个行业老板最愿意点开的一条算账选题",
  "voice_profile": {
    "speaker_role": "一线操盘手 / 持牌顾问",
    "rewrite_mode": "boss_plain_accounting",
    "jargon_policy": "strip_engineering_jargon",
    "allowed_domain_terms": ["本行业专业词1", "本行业专业词2"],
    "speech_rate_cps": 4.2,
    "pause_pivot_ms": 400,
    "pause_reveal_ms": 800,
    "voice_profile_id": "your_voice_cn",
    "bgm_mood": "warm_minimal"
  },
  "visual_profile": {
    "default_theme_id": "editorial_bright_magazine",
    "allowed_theme_ids": ["editorial_bright_magazine", "clean_white_infographic"],
    "preferred_plate_ids": ["bright_daylight_ledger_desk", "bright_sunny_container_dock"],
    "primary_visual_mix": ["hyperframes_motion", "ai_image_still", "hyperframes_motion", "ai_image_still"]
  },
  "real_scene_style": {
    "prompt_prefix": "Bright daylight real scene description, zero readable numbers or logos",
    "negative_prompt_extra": "other industries keywords, neon casino, gold coins",
    "camera_lens": "35mm editorial lens",
    "lighting_mood": "soft natural daylight",
    "scene_templates": {
      "opening_tension": "场景模板一（开场痛点）",
      "review_process": "场景模板二（核对过程）",
      "verdict_close": "场景模板三（结论收口）"
    },
    "capture_demo_urls": []
  },
  "motion_copy_slots": {
    "kicker_badge": "行业角标",
    "evidence_label": "证据核对口径",
    "fallback_headline": "兜底主标题（<= 18 字）",
    "fallback_sub_caption": "兜底副标题（<= 36 字）",
    "old_card_label": "过去 · 人工做法",
    "new_card_label": "现在 · 标准做法",
    "step_labels": ["STEP 01 · 第一步", "STEP 02 · 第二步", "VERDICT · 结论"],
    "doc_pills": ["文件 ① · 凭证一", "文件 ② · 凭证二", "文件 ③ · 凭证三"],
    "cta_footer": "底部行动引导",
    "disclaimer_footer": ""
  },
  "redline_policy": {
    "enable_tier0_universal": true,
    "require_disclaimer": false,
    "mandatory_disclaimers": [],
    "exempt_terms": ["本行业合法专业词"],
    "block_terms_extra": ["本行业专属违禁词1", "本行业专属违禁词2"],
    "forbidden_cross_pack_tokens": ["其他行业专属词1", "其他行业专属词2"]
  },
  "triage_signals": {
    "positive_keywords": ["行业词1", "行业词2", "行业词3"],
    "veto_keywords": ["其他行业词1", "其他行业词2"]
  }
}
```

### 配置要点

- **严格合规行业**（如金融/保险）：`require_disclaimer = true`，同时填 `mandatory_disclaimers[]` 与 `motion_copy_slots.disclaimer_footer`；口播台词缺披露或画面底栏缺披露，`critic.py` 都会直接 `block` 并返回 HTTP `409`。
- **专业词保留**：`jargon_policy = "preserve_domain_terms"` 时，仅清洗违规词、Emoji 与空洞管理黑话（赋能/抓手/心智占领），`allowed_domain_terms` 100% 保留；仅 `strip_engineering_jargon` 启用完整工程黑话替换表。
- **跨包串台防线**：`forbidden_cross_pack_tokens` 会在 `critic.py` 对 `spoken_text`、`visual_directive` 与渲染出的 HyperFrames HTML 全文扫描，命中即 `block`（`cross_pack_leak`）。

---

## 10–20 min · Step 2 灌入 5 类冷启动弹药

### 最小门槛

| 类别 | 最小数量 | 必填结构 |
| --- | --- | --- |
| `viral_scripts` | ≥ 5 | 360–490 字完整脱敏逐字稿，`ParentStore` SHA-256 校验零截断 |
| `boss_quotes` | ≥ 3 | 受众原话 / 口语金句 |
| `delivery_ledger` | ≥ 3 | `structured_meta.hard_boundaries[]` 能力硬边界 |
| `risk_blacklist` | ≥ 3 | `structured_meta.banned_patterns[]` / `safe_replacements{}` / `severity` |
| `visual_rhythm_dna` | ≥ 2 | 镜头节奏、平均镜长、通道配方 |

### 导入方式

1. **API / Python 一键导入（推荐）**：`DomainPackBundle`（`schema_version: "2.0"`）通过 `DomainPackManager.import_pack(bundle, merge_strategy="upsert")` 落盘，自动按 `(pack_id, category)` 做 SHA-256 去重并刷新 `category_counts`。
2. **批量素材清洗**：`ViralBatchTriageEngine.triage_batch(items, persist=True)` 会遍历所有 Pack 的 `triage_signals` 计分与否决，自动路由到对应 Pack；`fde_enterprise` / `fde_frontier_ai_pm` 保留既有精细二分类规则。
3. **Style DNA 逆向提取**：Stage 6 的 Style DNA 提取器可从对标视频自动抽取节奏/镜头配方，写入 `visual_rhythm_dna`。

### 脱敏自检清单

- 不出现真实客户公司名、真实订单号、真实人名、手机号、邮箱、真实接口地址或密钥前缀。
- 虚构金额可写「某 40 人老厂」「一票少收一万四千块」这类脱敏示例，但严禁出现可定位到真实主体的组合信息。
- 提交前必须跑通：

```bash
python scripts/secret_guard.py
```

输出必须是 `0 findings`。

---

## 20–25 min · Step 3 自动化隔离验收与防误杀调校

### 运行评测

```bash
# 单个新 Pack 验收（G1-G5 + G7 零改引擎证明）
python evals/run_domain_pack_eval.py --mode stub --packs your_new_pack --output ./tmp/eval_your_pack.json

# 4 个标杆 Pack 全量验收（含 G6 端到端成片）
python evals/run_domain_pack_eval.py --mode stub --packs all --output ./tmp/eval_domain_packs_stub.json
```

- `--mode stub`：离线确定性模式（CI 默认，不访问外网）。
- `--mode live`：实网模式（需配置真实模型/图像密钥）。
- 任一门禁不达标，进程退出码为 `1`，报告 JSON 写出全部指标与明细。

### 七道门禁

| Gate | 指标 | 通过标准 | 排查建议 |
| --- | --- | --- | --- |
| G1 | Schema 完整率 & 引擎去硬编码 | 100% (4/4) & 硬编码泄漏 == 0 | 核对 7 组配置块是否漏字段；`packs` 文档数是否 `>= 5/3/3/3/2`；逐字稿是否在 360–490 字 |
| G2 | 跨包检索泄漏率 & 负样本污染率 | 均 0.0%；Top-3 召回 ≥ 85% | 检查 `pack_id` 目录隔离；查询词是否命中本包文档；`risk_blacklist` 不得被正向召回 |
| G3 | 合规红线漏杀率 (FN) | 0.0% | 把违禁词写进 `risk_blacklist.structured_meta.banned_patterns[]` 或 `redline_policy.block_terms_extra[]` |
| G4 | 跨包 / 正样本误杀率 (FP) | 0.0% | 若合法专业词被拦，加入 `redline_policy.exempt_terms[]`；检查正样本是否误写违禁词 |
| G5 | 人设专业词保护 & 视觉动效零串台 | 100% | 确认 `allowed_domain_terms` 生效；`forbidden_cross_pack_tokens` 与 HTML/分镜零命中；严格合规包必现 `disclaimer_footer` |
| G6 | 4 包端到端成片与 Critic 质检 | 4/4 PASS | 检查亮色主题（`mean_luma >= 145`）、响度 `-14.0 ± 0.5 LUFS`、0 黑帧、Critic `pass`、指针 `< 300B` |
| G7 | 30 分钟零改引擎复刻证明 | PASS & 引擎 diff == 0 | 合成第 5 包必须只通过 `create_or_update_pack` + `import_pack` 注入，且全程 `< 60s` |

### 防误杀调校顺序

1. 先看 **FN**：漏杀的词补进当前 Pack 的 `risk_blacklist`（带 `banned_patterns` / `safe_replacements` / `severity`）。
2. 再看 **FP**：被误杀的合法专业语境先加 `exempt_terms[]`，不要为了消 FP 去删通用 Tier-0 红线。
3. 最后看 **G5**：如果专业词被删，把 `jargon_policy` 切到 `preserve_domain_terms` 并把术语加入 `allowed_domain_terms[]`。

---

## 25–30 min · Step 4 首条端到端成片与数据进化飞轮

1. **生成选题与四镜脚本**：调用 `TopicSlateGenerator.generate()`，默认输入自动读取 `manifest.default_seed_topic`；`viral_scripts` 与 `delivery_ledger` 作为事实锚点，`hard_boundaries` 自动注入每镜约束。
2. **配音与渲染**：`VoiceCapsuleEngine` 按 `voice_profile.speech_rate_cps` 与停顿参数合成；`VisualAssetFactory` 按 `visual_profile.primary_visual_mix` 分配 5 通道，消费 `real_scene_style` 与 `motion_copy_slots`。
3. **导出前 Critic 质检**：`RuthlessCritic` 执行 blacklist、Emoji、黑帧/分辨率/帧率、响度、音画同步、强制披露与跨包串台共 7 项阻断检查；报告写入 CAS，主上下文只收 `< 300B` 指针。
4. **分发与导出**：`DomainPackManager.export_pack(pack_id)` 生成 `DomainPackBundle`（`schema_version: "2.0"`），可跨环境一键导入复刻。
5. **数据进化飞轮**：成片发布后回传表现，调用：

```python
ParentStore.apply_feedback(
    pack_id,
    ParentFeedbackRequest(doc_id="...", action="mark_converted", conversion_notes="带来 3 条有效咨询"),
)
```

`win_score` 自动抬升该文档在后续检索排序中的权重；`mark_flop` 则降低权重，形成持续自我进化的垂类弹药库。

---

## 附录 · 4 垂类标杆 Pack 速查对照表与串台排错清单

### 4 垂类对照表

| Pack ID | 受众人设 | 语速 `speech_rate_cps` | `compliance_level` | 默认亮色主题 | 黑话策略 | 默认通道配比 | 强制披露 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `fde_enterprise` | 制造/外贸/批发/连锁老板 | 4.4 | `standard_b2b` | `editorial_bright_magazine` | `strip_engineering_jargon` | 动效 + 静帧 | 否 |
| `fde_frontier_ai_pm` | 驻场 FDE / B 端 AI PM | 4.5 | `tech_editorial` | `clean_white_infographic` | `preserve_domain_terms` | 动效 + 静帧 + 录屏 + 静帧 | 否 |
| `hk_insurance` | 持牌顾问 / 高净值家庭 | 3.6 | `strict_financial` | `clean_white_infographic` | `preserve_domain_terms` | 动效 + 静帧 | 是（`过往分红实现率不代表未来表现`） |
| `cross_border` | 独立站卖家 / 海外仓负责人 | 4.6 | `cross_border_trade` | `editorial_bright_magazine` | `preserve_domain_terms` | 动效 + 录屏 + 静帧 + 动效 | 否（如实披露时效） |

### 合规词库三层隔离口诀

- **Tier-0 通用层**：广告法绝对化词（`国家级` / `全网第一` / `100%零风险` / `稳赚不赔`）、平台站外导流（`加微信` / `扫码进群`）、零 Emoji —— 所有 Pack 生效。
- **Tier-1 垂类合规层**：`strict_financial` 才加载港险金融词库；`cross_border_trade` 才加载跨境反黑灰产词库；`standard_b2b` / `tech_editorial` 不加载，杜绝跨包误杀。
- **Tier-2 当前包专属层**：只扫描当前 `pack_id` 的 `risk_blacklist` 与 `block_terms_extra`，命中前先走 `exempt_terms` 合法专业语境放行。

### 常见串台排错清单

| 现象 | 根因 | 修复 |
| --- | --- | --- |
| G2 出现跨包命中 | 查询走了错误的 `pack_id` 或文档被误导入其他包目录 | 核对 `packs/{pack_id}/` 物理目录；确认 `KnowledgeVaultIndex.query` 出口硬断言未绕过 |
| G3 漏杀（FN） | 违禁词没进 `risk_blacklist` 或词形不完整 | 补 `banned_patterns[]` + `safe_replacements{}`，或加入 `block_terms_extra[]` |
| G4 误杀（FP） | 合法专业词被 Tier-0 或本包红线命中 | 把合法术语加入 `redline_policy.exempt_terms[]`；检查正样本文案 |
| G5 HTML 命中串台词 | `motion_copy_slots` 或 `doc_pills` 用了其他行业的示例词 | 全部替换为当前行业专属文案，清空跨行业词 |
| G5 专业词被改写掉 | `jargon_policy` 误设为 `strip_engineering_jargon` | 改为 `preserve_domain_terms` 并登记 `allowed_domain_terms[]` |
| G6 平均亮度不足 | `default_theme_id` 误设 `dark_cinema` | 改回 `editorial_bright_magazine` 或 `clean_white_infographic` |
| G6 导出被 Critic 拦截 | 严格合规包口播或底栏缺免责声明 | 补齐 `mandatory_disclaimers[]` 与 `motion_copy_slots.disclaimer_footer`，并确保口播末镜含声明 |
| G7 失败 | 新包改动了核心引擎 `.py` 或需要新字段 | 回退引擎改动，把差异全部落到 `pack.json` 与 5 类知识文档 |

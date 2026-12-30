# MediaPilot Roadmap (`ROADMAP.md`)

MediaPilot ships through **7 high-cohesion stages (`PR #1` – `PR #7`)** governed by a strict **four-role relay workflow** (see [`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md) for full acceptance criteria and QA sign-off records).

---

## Four-Role Relay Workflow

1. **Neon (Architect & Planner)**: Authors master architecture specs ([`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)), phased plans ([`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md)), and the minimalist visual constitution ([`DESIGN.md`](DESIGN.md) v2.0).
2. **Helium (Empirical Tool Verifier)**: Benchmarks external runtimes, models, and licenses (`H-01` – `H-09` in [`docs/TOOL_VERIFICATION.md`](docs/TOOL_VERIFICATION.md)) before dependent stages begin.
3. **Carbon (Single-Stage Engineer)**: Implements exactly one stage per branch with atomic commits, Gemini editorial image assets, and 100% automated gate compliance.
4. **Neon QA (Independent Acceptance Officer)**: Audits automated gates, visual/audio artifacts, and redline constraints before signing off in `docs/DEVELOPMENT_PLAN.md` for Tech Lead PR review.

---

## Seven-Stage Delivery Plan (`PR #1` – `PR #7`)

### Stage 0 (`PR #1`) — Minimalist A24 Stage v2.0 & `Pi` Bridge Contracts *(Active)*
- **Branch**: `feat/stage0-minimal-stage-and-contracts`
- Zero-jargon 5-step main stage (`选题 · 脚本 · 声音 · 画面 · 成片`), dynamic Next CTA, floating `Pilot Bar` with `FocusContext` and Tier 1/2/3 micro-interactions, and collapsed `420px` Developer Drawer (`</>` / `Ctrl+.`).
- `PiRuntimeBridge` + `DeterministicStubPiBridge`, `POST /api/v1/intent` & `/api/v1/intent/confirm`, extended `RevisionRecord` (`rev_id`, `branch_id`, `parent_rev_id`, `pi_entry_id`), out-of-repo `~/.mediapilot/.env` loader, `AQ.` secret guard rule, `Web-First` `PlatformBridge`, and Gemini-generated editorial stills (`IMG-01` – `IMG-04`).

### Stage 1 (`PR #2`) — `Pi` Extension Runtime, KV-Cache Context & 4-Layer Intent Engine
- **Branch**: `feat/stage1-pi-runtime-and-intent` · **Pre-Gates**: `H-01`, `H-02`
- Pure `Pi` extension (`agent_runtime/extensions/mediapilot.ts`, zero kernel forks), frozen KV-Cache prefix + tail-appended Skills + `> 4 KB` CAS pointer offloading.
- Live `PiRuntimeBridge` (default **Gemini `gemini-3-flash-preview` / `gemini-3.5-flash-lite`**, optional **DeepSeek**), 1:1 `SessionManager ↔ CAS` branching/rollback, and automatic preference distillation into `TASTE_MEMORY.md` & `FLIGHT_LOG.md`.

### Stage 2 (`PR #3`) — Full-Text Parent Store + `LightRAG` 5-Category Vault & 5-Platform Discovery
- **Branch**: `feat/stage2-parent-lightrag-vault` · **Pre-Gates**: `H-03`, `H-03b` (Helium 5-platform verification)
- Zero-chunking full-text Parent Store paired with `LightRAG` across 5 asset classes (`viral_scripts`, `boss_quotes`, `delivery_ledger`, `risk_blacklist`, `visual_rhythm_dna`), defaulting to **Gemini Embedding** (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim MRL; pluggable Bailian `text-embedding-v4` / SiliconFlow `bge-m3` / zero-key `SQLite FTS5`).
- Compliant dual-channel discovery & feed deconstruction strictly targeting **抖音 / 小红书 / 微信视频号 / X / Reddit** (OSS default: `DailyHotApi` + Reddit official free OAuth `100 QPM` + `xiaohongshu-mcp` local QR + single-URL/local MP4 feed; optional: `TikHub API` + X official `xurl`).

### Stage 3 (`PR #4`) — Candid Boss Script Workshop & Expressive Voice Cloning Capsules
- **Branch**: `feat/stage3-script-and-expressive-voice` · **Pre-Gate**: `H-04`
- Breath-cue timing (`PAUSE 0.4S` / `SILENCE 0.9S` with natural room tone), 3-tier expressive voice cloning capsules, per-beat re-synthesis, `-14.0 LUFS` loudness normalization, and darkroom voice-booth still (`IMG-05`).

### Stage 4 (`PR #5`) — 5-Source Visual Factory, Human Computer-Use Capture & HyperFrames Motion
- **Branch**: `feat/stage4-visual-factory-and-hyperframes` · **Pre-Gates**: `H-05`, `H-06`, `H-07`
- Isolated `VisualCodeArtist` (HyperFrames blueprints, registry blocks, WebGL/Shader transitions) and `ComputerUseOperator` (human-paced Bézier cursor trajectories, natural dwell pauses, `30 fps` `9:16` H.264 capture) unified under `VisualSourceSpec`.

### Stage 5 (`PR #6`) — Cascaded Reel Export, Targeted Ripple Hotfix & `RuthlessCritic` Gate
- **Branch**: `feat/stage5-ripple-hotfix-and-critic-gate` · **Pre-Gate**: `H-08`
- Segment-hash-cached FFmpeg stitching (`1080×1920 @ 30fps`, `-14.0 ± 0.5 LUFS`), post-export single-beat ripple hotfix with instant dual-sync rollback, cold-started `RuthlessCritic` compliance gate, and export poster still (`IMG-06`).

### Stage 6 (`PR #7`) — Reference MP4 Style/Transcript DNA Cloning & Thin `Electron` Shell
- **Branch**: `feat/stage6-style-clone-and-electron-shell` · **Pre-Gate**: `H-09`
- One-drop reference `.mp4` reverse-engineering into reusable `visual_rhythm_dna` and `viral_scripts` Parent records, paired with a `< 400 LOC` warm-obsidian (`#0A0A09`) `Electron` desktop shell implementing `PlatformBridge`.

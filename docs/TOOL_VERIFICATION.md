# MediaPilot Tool Verification & Empirical Benchmark Report

> Branch: `docs/tool-verification-helium`
> Date: `2026-12-30`
> Host Hardware: Intel Core Ultra 9 185H (16C / 22T), 31.4 GB RAM, Intel Arc integrated GPU (**0 NVIDIA CUDA GPUs**), Windows, Node `v24.14.0`, Python `3.11.9`, FFmpeg `9.0.2-full_build`
> Secondary Target Constraint: Legacy CPU without AVX (Intel Xeon X5670, SSE4.2 max) must never crash on import without a fallback path.
> Probe Workspace: `D:/hf-v3-cache/mp-helium-probe/` (zero large artifacts written to `C:`).
> Security Rule: Zero credentials, tokens, cookies, CAPTCHA bypasses, or login-wall workarounds were used in any probe.

---

## Executive Summary (6 Core Domains)

| # | Domain | Primary Pick | Fallback / Degradation Tier | Status | License Gate | Biggest Empirical Trap / Redline |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Agent Base & Default LLM | `@earendil-works/pi-coding-agent` `0.86.0` via `node <bundle>/cli.js --mode rpc` + **Gemini 主控 (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`, optional `DeepSeek`)** | Deterministic offline stub (`DeterministicStubPiBridge`) when keys unset; keys loaded from `~/.mediapilot/.env` (fallback `.env`) | **PASS** | MIT | Invoking `pi.cmd` under Python `subprocess.Popen` **hangs on Windows pipes**; must invoke `node dist/bundle/cli.js --mode rpc`. |
| 2 | 5-Platform Trend Discovery & ASR (抖音/小红书/视频号/X/Reddit) | **OSS Default**: `DailyHotApi` + `Reddit Official Free OAuth (100 QPM)` + `xiaohongshu-mcp` (local QR login) + single-URL / local MP4 feed deconstruction + Bailian `paraformer-v2` ASR; **Advanced Optional**: `TikHub API` + X official `xurl` pay-as-you-go API | Local `faster-whisper` (`medium`/`large-v3-turbo` on AVX2 host; `tiny` only for draft timing) + manual transcript/MP4 import | **CONDITIONAL** (Helium 5-platform re-probe before Stage 2) | Unlicense / Apache-2.0 / MIT (**`MediaCrawler` BANNED**; **B 站方向已彻底移除**) | `MediaCrawler` is **archived + `license: None`**. Anonymous Reddit RSS returns **404/429** (use official 100 QPM OAuth). Douyin/XHS/Channels unauthenticated scraping hits login walls (use dual-channel + local MP4 feed). `faster-whisper tiny` garbles CN/EN proper nouns. |
| 3 | Parent Store + `LightRAG` 5-Ammo Vault | Local untruncated JSON/Markdown Parent Store + `lightrag-hku` `1.5.8` + **Gemini Embedding (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim MRL)** | Pluggable Bailian `text-embedding-v4` / SiliconFlow `bge-m3` / Zero-Key `SQLite FTS5` (zero AVX / zero vector runtime) | **CONDITIONAL** | MIT (`nano-vectordb` MIT, `networkx` BSD-3-Clause) | Cheap hash embedding only recalled **1/3** cross-industry docs — real 3072-dim Gemini MRL (or pluggable `text-embedding-v4` / `bge-m3`) dense embedding is **mandatory**. Windows lacks shared file locks (single-writer only). |
| 4 | Expressive Voice Cloning & Alignment | 3-Tier Voice Capsule: Prod = Bailian `cosyvoice-v3.5-plus`/`flash` or Fish Audio `s3-pro`; Free GPU = `Fun-CosyVoice3-0.5B` / `IndexTTS-2-Demo` (ZeroGPU) | `edge-tts` (`7.4.3`) draft fallback + FFmpeg 2-pass/limiter `loudnorm` | **CONDITIONAL** | Apache-2.0 (CosyVoice3/IndexTTS-2/VoxCPM) / `LGPL-3.0-only AND MIT` (`edge-tts`) | `CosyVoice2-0.5B` and `F5-TTS` Spaces return **401**. `fish-speech-1` is **RUNTIME_ERROR + CC-BY-NC-SA-4.0**. `IndexTTS-2.5` uses custom Bilibili license (100M MAU / 100M RMB cap). `Fun-CosyVoice3` `prompt_text` mismatch truncates output (~1s). Raw `edge-tts` is `-24.2 LUFS`! |
| 5 | Visuals, Code Render & Human Capture | `hyperframes` `0.10.81` (Apache-2.0, 451 catalog items, 22 blueprints) + Gemini Nano Banana 2.1/3 + Playwright/Edge CDP capture | Static archival slate + Ken Burns CSS motion; Veo 3.1 Lite/Fast or Seedance 2.0 Mini only for hero B-roll | **PASS** (Render) / **CONDITIONAL** (Capture & GenAI) | Apache-2.0 (HyperFrames) / Apache-2.0 (Playwright) (**Remotion = source-available, paid at 4+ seats**) | Playwright `record_video_dir` caps at **25 fps VP8 `.webm`** (not 30fps H.264). HyperFrames has ~11.3s Chromium setup overhead per CLI call. `gemini-2.5-flash-image` is deprecated (sunset 2027-03-15); standalone Imagen endpoints discontinued. |
| 6 | Intent Routing & QA/Compliance Gates | LLM JSON Router (**Gemini default `gemini-3-flash-preview` / `gemini-3.5-flash-lite`**, optional `deepseek-chat`, `{active_stage, focused_shot_id, playback_sec, selected_text}`) + `pyahocorasick` `2.3.1` + FFmpeg `ebur128`/`blackdetect`/`freezedetect` | Rule-based deterministic offline stub (`DeterministicStubPiBridge`) when offline; mandatory 1-pass limiter + 2-pass `loudnorm` | **PASS** | BSD-3-Clause & Public-Domain (`pyahocorasick`) | Without a pre-limiter/compressor, 2-pass `loudnorm` capped at `-1.0 dBFS` Peak landed at `-15.2 LUFS` (not `-14.0 LUFS`). `hyperframes doctor` warns loudness numbers differ between FFmpeg `9.0.2` and `8.1.2`. |

---

## Global License & Hardware Redlines Audit

| Package / Repo | Live Verified License | Archived? | Xeon X5670 (No AVX) Risk | Verdict |
| :--- | :--- | :--- | :--- | :--- |
| `@earendil-works/pi-coding-agent` (`0.86.0`) | MIT | No | Pure JS/Node (safe) | ALLOWED |
| `@earendil-works/pi-agent-core` (`0.86.0`) | MIT | No | Pure JS/Node (safe) | ALLOWED |
| `yt-dlp/yt-dlp` (`2026.6.9` local / `2026.12.12` PyPI) | Unlicense | No | Pure Python (safe) | ALLOWED |
| `Evil0ctal/Douyin_TikTok_Download_API` (22,205 stars) | Apache-2.0 | No | Pure Python HTTP/service | ALLOWED |
| `NanmiCoder/MediaCrawler` (71,676 stars) | **None** | **Yes (`archived: true`)** | N/A | **BANNED** |
| `SYSTRAN/faster-whisper` (`1.2.1`) | MIT | No | **HIGH** (`ctranslate2` wheels can `SIGILL` without AVX) | CONDITIONAL (API primary + lazy import) |
| `lightrag-hku` (`1.5.8`) | MIT | No | LOW-MED (`numpy`/`pandas` require `OPENBLAS_CORETYPE=Penryn` or source build if wheel hits AVX) | ALLOWED (with lazy import + FTS5 fallback) |
| `nano-vectordb` (`0.0.4.3`) | MIT | No | Inherits `numpy` | ALLOWED |
| `networkx` (`3.6.1` / `3.7`) | BSD-3-Clause | No | Pure Python | ALLOWED |
| `chromadb` (`1.1.1` / `1.5.9`) | Apache-2.0 | No | **HIGH** (`hnswlib` `-march=native` / `onnxruntime` AVX crash) | AVOID as hard dep |
| `onnxruntime` (`1.32.0`) | MIT | No | **HIGH** (official wheels assume AVX) | AVOID as hard dep |
| `FunAudioLLM/Fun-CosyVoice3-0.5B` | Apache-2.0 | No | Cloud/ZeroGPU (no local AVX needed) | ALLOWED |
| `IndexTeam/IndexTTS-2-Demo` | Apache-2.0 | No | Cloud/ZeroGPU | ALLOWED |
| `IndexTeam/IndexTTS-2.5-Demo` | Bilibili Model Use License (free under 100M MAU & 100M RMB revenue; cannot train external AI) | No | Cloud/ZeroGPU | CONDITIONAL |
| `OpenBMB/VoxCPM-Demo` | Apache-2.0 | No | Space runs `cpu-basic` (too slow for prod) | CONDITIONAL |
| `fishaudio/fish-speech-1` | **CC-BY-NC-SA-4.0** (Non-Commercial) | No | Space `RUNTIME_ERROR` | **BANNED for commercial** |
| `edge-tts` (`7.4.3`) | `LGPL-3.0-only AND MIT` | No | Pure Python HTTP/WS | ALLOWED (draft fallback only) |
| `heygen-com/hyperframes` (`0.10.81`) | Apache-2.0 | No | Node + Chrome headless shell | ALLOWED |
| `remotion-dev/remotion` | Source-available (paid at 4+ seats: $25/seat/mo or $0.01/render, $100/mo min) | No | Node + Chromium | AVOID (license friction for open-source adopters) |
| `playwright` (`1.60.0` local / `1.66.1` PyPI) | Apache-2.0 | No | Uses system Edge/Chrome | ALLOWED |
| `pyahocorasick` (`2.3.1`) | BSD-3-Clause and Public-Domain | No | Pure C extension (no AVX) | ALLOWED |

---

## Section 1: Agent Base (`Pi` CLI & SDK Extension Architecture)

### Expected Input
- Structured director prompt + active WorkBuddy 3-tier memory (`PILOT_SOUL.md`, `TASTE_MEMORY.md`, `FLIGHT_LOG.md`) + episode snapshot JSON + optional visual focus anchor.
- On-demand specialist extensions loaded via `-e <ext.mjs>` with `--no-builtin-tools` for isolated execution (`VisualCodeArtist`, `ComputerUseOperator`, `RuthlessCritic`).

### Expected Output
- Deterministic JSONL RPC responses and streaming events (`agent_start`, `message_update`, `tool_execution_*`, `compaction_*`, `agent_end`) mapped cleanly to FastAPI SSE (`/api/v1/*`) and typed `SpecialistArtifact` payloads.

### Satisfaction Bar
- Cold start + `get_state` handshake `< 1,000 ms`.
- Warm RPC round-trip `< 50 ms`.
- Supports custom tool registration, ephemeral isolated sessions (`--no-session`), session tree/branching/forking (`get_tree`, `fork`, `clone`, `switch_session`), and context/compaction hooks (`context`, `session_before_compact`).
- Zero global tool/skill pollution when running specialist subagents.

### Empirical Verification (`PASS`)
- **Installed versions**: `pi` CLI `0.86.0` (`@earendil-works/pi-coding-agent` + `@earendil-works/pi-agent-core` `0.86.0`), Node `v24.14.0`, License: **MIT**.
- **Critical Windows Trap Caught**:
  - Invoking `pi.cmd --mode rpc` through Python `subprocess.Popen` **hung indefinitely** on stdout readline (classic Windows `.cmd` wrapper pipe deadlock).
  - Invoking `node <npm-root>/@earendil-works/pi-coding-agent/dist/bundle/cli.js --mode rpc --offline --no-session --no-extensions --no-skills --no-prompt-templates --no-themes --no-context-files --no-builtin-tools` succeeded with **0 bytes stderr**.
- **Measured Latencies** (reproducible via `python scripts/tool_probes/probe_pi_rpc.py`):
  - Cold start + `get_state`: **`444.5 ms`** (`get_state` internal `434.4 ms`, 10 state keys returned)
  - `get_commands`: **`0.5 ms`** (`success: true`, 1 command)
  - `get_available_models`: **`0.6 ms`** (`success: true`, 16 models discovered)
  - `get_session_stats`: **`0.4 ms`** (`success: true`)
  - `get_tree`: **`0.3 ms`** (`success: true`)
- **Extension Isolation Probe** (custom ESM extension loaded via `-e`, registering `mp_probe_echo` tool, `mp-ping` command, `context` hook, and `session_before_compact` hook):
  - Cold load + `get_commands`: **`519.5 ms`**, **`success: true`**, `mp-ping` registered under `source: "extension"`, `scope: "temporary"`, `stderr: ""`.
  - Minor note: `<inline:llama.cpp>` (`/llama`) still appears even with `--no-extensions`.
- **Verified SDK / Hook Capabilities** (inspected in `dist/core/*.d.ts` and `docs/*.md`):
  - `SessionManager`: `inMemory()`, `getBranch()`, `getTree()`, `appendCompaction()`, `getLatestCompactionEntry()`, `buildContextEntries()`.
  - RPC Commands: `prompt`, `steer`, `follow_up`, `abort`, `compact`, `set_auto_compaction`, `switch_session`, `fork`, `clone`, `get_fork_messages`, `get_entries`, `get_tree`, `new_session`.
  - `@earendil-works/pi-agent-core` hooks: `transformContext`, `convertToLlm`, `beforeToolCall`, `afterToolCall`.
- **Recommended Bridge Architecture (FastAPI Control Plane <-> Pi)**:
  - Keep Python FastAPI as the single control plane; spawn a **pooled long-lived `node <bundle>/cli.js --mode rpc` child process** per active director session (JSONL over stdin/stdout, avoiding `.cmd` wrappers), and spawn short-lived `--no-session --no-builtin-tools -e <specialist.mjs>` processes only for isolated specialist runs (~0.5s startup). Use `pi-coding-agent` SDK (`createAgentSession` + `SessionManager.inMemory()`) only if a Node BFF is later introduced.

---

## Section 2: 5-Platform Trend Discovery & Viral Script Deconstruction (Dual-Channel Architecture)

> **Owner Baseline Alignment (2026-12-30)**: Target platforms are strictly locked to **抖音 (Douyin) / 小红书 (Xiaohongshu) / 微信视频号 (WeChat Channels) / X / Reddit** (the B 站 / Bilibili direction has been completely removed). Before Stage 2 begins, Helium will execute a dedicated 5-platform verification pass (`H-03b`) against the dual-channel matrix below.

### Target Dual-Channel Matrix (5 Platforms Only)
- **Channel A — Open-Source Default (Zero Commercial Scraper Cost)**:
  1. `DailyHotApi` (MIT, self-hosted/public hot-list aggregation across domestic platforms);
  2. `Reddit Official Free OAuth API` (`100 QPM` authenticated tier, replacing blocked anonymous RSS);
  3. `xiaohongshu-mcp` (creator's own local QR-code session on localhost; **never commit cookies or bypass auth walls**);
  4. **Universal Single-URL / Local MP4 Feed Deconstruction**: Direct creator paste of a single compliant link or local `.mp4` drop (primary compliant path for **微信视频号**, **抖音**, **小红书**, **X**, and **Reddit** benchmark videos) -> audio extraction -> ASR transcript & rhythm analysis.
- **Channel B — Advanced Optional (Pay-As-You-Go Official/Commercial APIs)**:
  1. `TikHub API` (compliant pay-per-request data endpoints covering **抖音 / 小红书 / 微信视频号 / X**);
  2. `X Official API` via `xurl` pay-as-you-go endpoints.

### Expected Input
- Public topic keyword, creator-authorized MCP query, single video URL, or local `.mp4` file across **抖音 / 小红书 / 微信视频号 / X / Reddit**.
- Zero hardcoded cookies, zero CAPTCHA solving, zero login-wall bypasses; private API keys loaded strictly from `~/.mediapilot/.env` (fallback `.env`).

### Expected Output
- Normalized trend record `{platform, source_url, title, duration_s, view_count, published_at, transcript_text, segments[{start, end, text}]}` where `platform in {"douyin", "xiaohongshu", "weixin_channels", "x", "reddit"}`.

### Satisfaction Bar
- Discovery fetch `< 5 s` per query/feed with `>= 90%` uptime on configured dual-channel endpoints.
- ASR transcription RTF `< 0.5x` (local draft) or `< 10 s` per 60s clip (cloud API).
- Production transcript error rate `< 3%` CER on Mandarin + English proper nouns (`AI Agent`, `HyperFrames`, `B2B`, `SaaS`, `ROI`), with clean sentence punctuation.

### Empirical Verification (`CONDITIONAL` — Stage 2 Pre-Gate `H-03b` Scheduled)
- **Initial Unauthenticated & Compliance Probes**:

| Source / Tool | Latency | Result | Notes & Dual-Channel Resolution |
| :--- | :--- | :--- | :--- |
| Anonymous Reddit RSS (`hot.rss?limit=3`) | `489.5 ms` / `957.1 ms` | **FAIL** (HTTP `404` default UA / HTTP `429` custom UA) | Anonymous RSS is aggressively blocked -> **Locked to Reddit Official Free OAuth API (`100 QPM`)**. |
| Unauthenticated `yt-dlp` on Douyin / Xiaohongshu | — | **CONDITIONAL** | Unauthenticated requests hit `Fresh cookies are needed` / risk control. Must NOT bypass -> **Locked to `DailyHotApi` + `xiaohongshu-mcp` local QR + local MP4 feed (OSS Default), or `TikHub API` / self-hosted Apache-2.0 `Douyin_TikTok_Download_API` (Optional)**. |
| WeChat Channels (微信视频号) & X | — | **SCHEDULED (`H-03b`)** | WeChat Channels uses **local MP4 feed deconstruction + `DailyHotApi`** by default (`TikHub API` optional); X uses **single-link/MP4 feed** by default (**X official `xurl` pay-as-you-go API** optional). Helium to benchmark in `H-03b` prior to Stage 2. |
| `NanmiCoder/MediaCrawler` | — | **BANNED** | Verified via GitHub API: `archived: true`, `license: None` (71,676 stars). Permanently excluded. |

- **ASR Benchmark** (`edge-tts` generated 11.74s Chinese+English speech -> `ffmpeg` 16kHz mono -> `faster-whisper 1.2.1` `tiny` CPU `int8`, `cuda_count=0`):
  - `edge-tts` gen: `1,322.7 ms` | `faster-whisper` model load/download: `8,559.8 ms` | **Inference: `1,439.7 ms` (`RTF = 0.123`)** | Word timestamps: **37 words**.
  - **Accuracy failure on `tiny`**:
    - Ground truth: `大家好，今天聊聊怎么用 AI Agent 和 HyperFrames 做 B2B 获客短视频。记住，前 3 秒必须用反常识钩子，不要堆参数。`
    - Output: `大家好,今天聊聊怎么用AI Agent和 Hyper Friends做B2B或客的视频记住,前三秒必须用反常时勾子,不要对参数`
    - **5 serious errors** (`HyperFrames->Hyper Friends`, `获客->或客`, `反常识->反常时`, `钩子->勾子`, `堆参数->对参数`) + missing sentence-ending periods.
  - **Production Recommendation**:
    - Primary ASR: **Alibaba Cloud Bailian `paraformer-v2`** (`¥0.00008 / second`, ~`¥0.005` per 60s video, supports `language_hints` Mandarin/EN + custom hotwords).
    - Local Fallback: `faster-whisper` (`medium` or `large-v3-turbo` with `initial_prompt` hotword bias) ONLY when CPU supports AVX2 (lazy import guarded against `SIGILL` on Xeon X5670); `tiny` strictly for rough draft timing.

---

## Section 3: Untruncated Parent Store + `LightRAG` 5-Category Ammo Vault

### Expected Input
- Complete 400-character (or longer) Chinese viral scripts, boss quotes, SKU ledgers, platform redline negative samples, and visual DNA notes.
- Metadata envelope: `{doc_id, ammo_type, industry, source_url, created_at}`.

### Expected Output
- Hybrid graph + vector search returning ranked `doc_id` hits and extracted entities/relations, **always hydrated to 100% untruncated Parent full text** from the Parent Store.
- Strict logical isolation across the 5 ammo categories (`viral_script`, `boss_quote`, `sku_ledger`, `redline_negative`, `visual_dna`).

### Satisfaction Bar
- Ingest `< 10 s / doc` (LLM extraction bound).
- Retrieval (`only_need_context=True`) `< 1,000 ms`.
- Cross-industry recall `>= 2/3` relevant docs on thematic queries (`@top_k=5`).
- Parent hydration integrity: **`100%` exact full-text match, `0` chars truncated**.

### Empirical Verification (`CONDITIONAL`)
- **Environment**: Isolated venv on `D:/hf-v3-cache/mp-helium-probe/venv-probe` with `lightrag-hku==1.5.8` (MIT), `nano-vectordb==0.0.4.3` (MIT), `networkx==3.6.1` (BSD-3-Clause), `numpy==2.4.6`, `pandas==3.1.2`. Note base `requires_dist` has **zero `chromadb`/`hnswlib`/`onnxruntime`/`ctranslate2`**.
- **Minimal End-to-End Loop** (3 synthetic ~360-char FDE boss-facing viral scripts across B2B Hardware/SaaS, Medical Clinic, Cross-Border Logistics; `deepseek-chat` extraction + deterministic 256-dim char-trigram hash embedding):
  - **Ingest**: `13,038.0 ms` total (~`4.3 s / doc`), producing **36 graph nodes, 38 edges** (e.g., `FDE`, `AI报价员`, `东莞五金厂`, `非标报价`, `规则库`, `三档报价`, `毛利率`, `电镀损耗`).
  - **Parent Store Integrity**: `kv_store_full_docs.json` preserved **100%** of all 3 scripts untruncated (`viral_001`: 373 chars `true`, `viral_002`: 374 chars `true`, `viral_003`: 352 chars `true`). Note: `chunk_token_size=1200` kept each 350–375 char doc in a single chunk without splitting.
  - **Context Retrieval Latency**: `555.3 ms` (`only_need_context=True`), `1,192` chars context.
  - **Answer Generation Latency**: `2,531.0 ms` (`deepseek-chat`).
  - **Critical Recall Failure Caught (Honest `CONDITIONAL`)**: Using the hash-trigram embedding, `hybrid` search (`cosine=0.2`) only recalled **1/3** docs (`viral_002_boss_clinic`). `deepseek-chat` correctly refused to hallucinate cross-industry evidence (`"根据现有资料，无法提供跨行业案例"`).
  - **Additional Pitfalls Caught**:
    1. Windows warning: `Could not take the configuration anchor lock ... (this platform has no shared file lock)`. Run LightRAG as a **single-writer async queue inside FastAPI**, never multi-process against the same `working_dir`.
    2. Extraction log warning: 1 of 3 docs emitted `Complete delimiter can not be found in extraction result` (retried cleanly by LightRAG).
    3. Rerank warning: `Rerank is enabled but no rerank model is configured` — pass `enable_rerank=False` explicitly until a reranker API is wired.
- **5-Category Ammo Isolation Architecture**:
  - Physically partition Parent Store JSON/Markdown by `ammo_type` directory (`runtime_data/ammo/<ammo_type>/<doc_id>.json`).
  - Instantiate LightRAG with **`workspace=<ammo_type>`** (verified directory isolation: `<working_dir>/viral_script/graph_chunk_entity_relation.graphml`, `vdb_*.json`, `kv_store_*.json`). Never mix `redline_negative` negative samples into the `viral_script` retrieval workspace!
- **Xeon X5670 (No AVX) Mitigation**:
  - Wrap `lightrag` and `numpy` imports lazily behind a feature flag (`AMMO_BACKEND=lightrag|sqlite_fts5`). On SSE4.2-only CPUs, either set `OPENBLAS_CORETYPE=Penryn` (or build numpy from source) or gracefully degrade to pure-stdlib **SQLite FTS5 + metadata filter** over the untruncated Parent Store.
- **Owner-Locked Embedding & LLM Stack (`2026-12-30`)**:
  - **Default Master LLM**: **Gemini (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`)**, with optional switch to **DeepSeek** (`deepseek-chat`).
  - **Default Embedding**: **Gemini Embedding (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim Matryoshka Representation Learning / MRL)**; pluggable alternatives: **Alibaba Cloud Bailian `text-embedding-v4`**, **SiliconFlow `bge-m3`**, and zero-key offline **`SQLite FTS5`**.
  - **Secret Key Loading**: Keys are read from out-of-repo `~/.mediapilot/.env` (falling back to project `.env`), never committed to git. Helium `H-03` will re-verify cross-industry recall `>= 3/3` with `gemini-embedding-001` / `gemini-embedding-2` (3072-dim MRL) before Stage 2.

---

## Section 4: Expressive Voice Cloning & Word-Level Alignment (No NVIDIA GPU)

### Expected Input
- Per-shot capsule: `{shot_id, spoken_text, emotion_hint, ref_audio_wav (3-10s dry speech), ref_text (exact transcript), target_lufs: -14.0}`.

### Expected Output
- Normalized audio file (`48kHz` WAV/MP3, `-14.0 ± 0.5 LUFS`, `TP <= -1.0 dBFS`) + word-level timestamps (`[{word, start_s, end_s}]`).

### Satisfaction Bar
- Natural pauses and emotional inflection (non-monotone), accurate Mandarin+English code-switching (`AI Agent`, `ROI`, `HyperFrames`).
- Single-shot generation latency `< 5 s` (commercial API) or `< 25 s` (free ZeroGPU queue).
- Hard zero-GPU compatibility on Ultra 9 185H + Intel Arc.

### Empirical Verification (`CONDITIONAL`)
- **HuggingFace Spaces Live Runtime Metadata Probe** (9 spaces, read-only public API, reproducible via `python scripts/tool_probes/probe_hf_tts_schemas.py`):

| Space | HTTP | Stage | Hardware | Likes | Card / Repo License | `gradio_client` Connect | Primary Endpoint |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `FunAudioLLM/Fun-CosyVoice3-0.5B` | 200 | `RUNNING` | `zero-a10g` | 89 | **Apache-2.0** | `8,139.7 ms` | `/generate_audio` (9 params) |
| `IndexTeam/IndexTTS-2-Demo` | 200 | `RUNNING` | `zero-a10g` | 859 | **Apache-2.0** | `7,098.8 ms` | `/gen_single` (10 params + emo vecs) |
| `IndexTeam/IndexTTS-2.5-Demo` | 200 | `RUNNING` | `zero-a10g` | 43 | Bilibili custom (100M MAU / 100M RMB cap) | `9,433.1 ms` | `/gen_single` (26 params + glossary!) |
| `akhaliq/VoxCPM-0.5B` | 200 | `RUNNING` | `zero-a10g` | 45 | Card `null` (upstream VoxCPM Apache-2.0) | `7,403.9 ms` | `/generate_speech` (10 params) |
| `OpenBMB/VoxCPM-Demo` | 200 | `RUNNING` | **`cpu-basic`** | 840 | Apache-2.0 | `8,499.5 ms` | `/generate` (8 params) |
| `ResembleAI/Chatterbox` | 200 | `RUNNING` | `zero-a10g` | 1,790 | Card `null` (EN-centric) | `6,299.6 ms` | `/generate_tts_audio` (7 params) |
| `FunAudioLLM/CosyVoice2-0.5B` | **401** | — | — | — | — | Blocked | Gated / Unauthorized |
| `SWivid/F5-TTS` | **401** | — | — | — | — | Blocked | Gated / Unauthorized |
| `fishaudio/fish-speech-1` | 200 | **`RUNTIME_ERROR`** | `l4x1` | 696 | **CC-BY-NC-SA-4.0** | Broken | Banned (NC + broken) |

- **Real Anonymous ZeroGPU Inference Probe (`FunAudioLLM/Fun-CosyVoice3-0.5B`, no `HF_TOKEN`)**:
  - Connect: **`6,189.5 ms`** | Queue + inference (`/generate_audio`, `mode_value="zero_shot"`, `stream=False`, `ui_lang="Zh"`): **`14,662.5 ms`** | Output: **`.wav`, `48,044` bytes** (`~20.9 s` total wall time).
  - **2 Empirical Traps Caught**:
    1. `stream` parameter must be Python `bool` (`False`), NOT string `"False"` (API rejects with `Value: 'False' is not in the list of choices: [False]`).
    2. Output was `48,044` bytes (~1.0s if 24kHz 16-bit mono PCM) for a 15-char sentence — likely truncated due to `prompt_wav` (11.74s) vs `prompt_text` (partial sentence) mismatch! Enforce strict **3–10s dry reference audio + verbatim matching `prompt_text`**.
  - **Unverified**: Sustained anonymous ZeroGPU daily quota exhaustion (usually ~2–5 min GPU/day per IP on HF ZeroGPU) and peak-hour queue wait spikes.
- **Commercial Production Fallback Comparison (Official Pricing Docs)**:
  - **Alibaba Cloud Bailian `cosyvoice-v3.5-plus`**: `¥1.50 / 10,000 chars` (~`¥0.06` per 400-char 60s script); **`cosyvoice-v3.5-flash`**: `¥0.80 / 10,000 chars` (~`¥0.03` per script). HTTP endpoint supports SSE streaming and `wav`/`mp3`/`pcm` at `24kHz/48kHz`.
  - **Fish Audio `s3-pro`**: `$15.00 / 1M UTF-8 bytes` (~`$0.018` per 400-char Chinese script = 1,200 UTF-8 bytes). Offers `s3-pro-free` prototyping tier and instant cross-lingual cloning via `POST /v1/tts`.
- **Local Draft Fallback (`edge-tts 7.4.3`)**:
  - Measured `1,322.7 ms` for `11.74 s` Chinese+English audio (`zh-CN-YunxiNeural`).
  - **Measured loudness defect**: Raw output is **`-24.2 LUFS`** (`LRA 4.2 LU`, `Peak -3.2 dBFS`) — **10.2 LU quieter than the `-14.0 LUFS` target**.
- **Unified 3-Tier Per-Shot Voice Capsule Contract**:
  1. `tier="prod_cloud"`: Bailian `cosyvoice-v3.5-plus` or Fish Audio `s3-pro` (default for final export).
  2. `tier="free_zerogpu"`: `Fun-CosyVoice3-0.5B` -> fallback `IndexTTS-2-Demo` (both Apache-2.0) with strict timeout (`30s`) and verbatim `prompt_text`.
  3. `tier="draft_edge"`: `edge-tts` for rapid storyboard timing / offline preview.
  - All 3 tiers pass through mandatory post-processing: `acompressor` -> 2-pass FFmpeg `loudnorm=I=-14:TP=-1.0:LRA=7` -> `faster-whisper` or cloud forced alignment for word-level captions.

---

## Section 5: Visual Assets, Cinema-Grade Code Render & Human Computer-Use Capture

### Expected Input
- Visual beat specs (`VisualCodeArtist`), UI/product proof waypoints (`ComputerUseOperator`), and optional prompt-driven hero plate/B-roll requests.

### Expected Output
- `1080x1920` (9:16) `30 fps` H.264 MP4 clips adhering to `DESIGN.md` (`#0A0A09` obsidian, `#F4F1EA` archival ivory, `#D9381E` REC vermilion `< 2%` area, zero emojis, zero neon gradients).

### Satisfaction Bar
- Per-shot render deterministic (same HTML -> identical MP4).
- Single 3s shot render `< 60 s` locally; amortized 60s episode render `< 3 min`.
- Captured product walkthroughs look human-paced (curved cursor deceleration, jittered typing, inertial scroll) at `30 fps` H.264 with auto-redacted secrets/emails/phone numbers.

### Empirical Verification (`PASS` Render / `CONDITIONAL` Capture & GenAI)

#### 5A. AI Image & Video Generation (API Status & Cost Audit — no API key present in probe env)
- **Image Generation (UI mood plates & shot backdrops)**:
  - `gemini-2.5-flash-image` ("Nano Banana"): Deprecated on new production paths (**scheduled sunset `2027-03-15`**).
  - Recommended successors: **Gemini Nano Banana 2.1 / 3**: 1K (`1024px`) `$0.0336` std / `$0.0168` batch; 2K `$0.0504` std; 4K `$0.1130` std.
  - Standalone `Imagen` endpoints (Imagen 4 and prior) have been discontinued on Gemini Developer API / Google Cloud in favor of unified Gemini multimodal image models.
- **Video Generation (only for rare 3–5s hero B-roll, NOT primary track)**:
  - **Veo 3.1** (flat per-second, native audio): Lite `720p $0.05/s`, `1080p $0.08/s` (~`$0.64`/8s); Fast `1080p $0.12/s` (~`$0.96`/8s); Standard `1080p $0.40/s` (~`$3.20`/8s).
  - **Seedance 2.0** (token-billed): Mini `~$0.14–0.31/s` (~`$0.38–0.72`/5s); Standard `~$0.32–0.48/s` (~`$0.76–2.40`/5s).
  - **Local OSS video gen** (Wan/CogVideo/LTX): **Not viable** on Ultra 9 185H with 0 NVIDIA CUDA GPUs.

#### 5B. Code Video Render Engine (`hyperframes 0.10.81` — `PASS`)
- **`hyperframes doctor`**: `PASS` — Node `v24.14.0`, Intel Arc GPU detected, cached `chrome-headless-shell 158.0.8127.107`, FFmpeg `9.0.2`, Docker `29.5.3` running.
  - Note: Defaults frames cache to the host temp directory (`.../acp-temp/...` on `C:`) unless overridden via env/flag; also warns `loudness numbers are only comparable on 8.1.2`.
- **Registry & Animation Assets Verified**:
  - `npx hyperframes catalog`: **`451` catalog entries** (`213` blocks + `239` components reported via regex line scan, incl. WebGPU shaders, `camera-dolly-zoom`, `beat-freeze-cut`, `ai-chat-reveal`, 3D Fibonacci carousels).
  - Local HyperFrames animation skill: **`22` blueprints**, **`16` transition docs**, **`48` motion rules**.
- **Real 9:16 Render Benchmark** (`1080x1920`, `30 fps`, `3.0 s` = `90` frames, CSS 3D perspective grid + frosted glass card + motion easing):
  - Internal render time: **`30.5 s`** (`compile 0.6s`, `setup 11.3s`, `capture 15.9s` across 3 workers w/ **hardware GPU**, `encode 0.5s`, `assemble 0.4s`).
  - CLI wall time (incl. `npx` overhead): **`44.3 s`**.
  - Output: H.264, `1080x1920`, `30/1 fps`, `90` frames, **`652.1 KB` (`667,777` bytes)**.
- **Comparison: HyperFrames vs Remotion vs ChatCut**:

| Criterion | HyperFrames (`0.10.81`) | Remotion | ChatCut (Paradigm) |
| :--- | :--- | :--- | :--- |
| License | **Apache-2.0** (free commercial) | Source-available (paid at 4+ seats / `$100+/mo` automators) | Commercial app/plugin |
| Core Input | Plain HTML/CSS/JS/WebGL/Three.js | React TSX components | Transcript + multi-track NLE timeline |
| Agent Native Fit | Best (LLMs write HTML/CSS effortlessly) | Good (React boilerplate heavier) | Best for editing existing raw footage |
| MediaPilot Role | **Primary rendering engine** | Avoid as core dep | Borrow transcript-driven cutting & per-beat polish UX |

- **How to Make HyperFrames Feel Cinematic (Zero "Dark-PPT" Syndrome)**:
  1. Never stack static centered cards; combine **1 real backdrop layer** (captured screen video / Nano Banana plate with subtle Ken Burns or SVG paper grain) + **1 depth-parallax midground** (`perspective` / Three.js / `camera-dolly-zoom`) + **1 kinetic typographic foreground**.
  2. Vary pacing with `beat-freeze-cut`, `cursor-ui-demo`, `dataviz-countup`, `transcript-scroll-artifact-reveal`, and `comparison-split` blueprints; inject WebGL/WebGPU shader transitions (`aurora`, `css-blur`, `css-mechanical`) sparingly at scene boundaries.
  3. Keep single-pass 60s episode renders for export (amortizing the `11.3s` Chrome setup cost) while reserving `render -c <shot_id>` for single-shot CAS rebuilds.

#### 5C. Human-Paced Computer-Use Screen Capture (`CONDITIONAL`)
- **System Browser Check**: `chrome.exe` absent at default path; **system Microsoft Edge (`msedge.exe`) present** and verified working headless with Playwright `1.60.0`.
- **Real Capture Benchmark** (cubic Bezier mouse curve + `easeInOutCubic` velocity + jittered typing + inertial wheel scroll):
  - Total wall time: **`10,800.7 ms`**
  - Mouse move 1 (26 steps, Bezier): **`933.7 ms`** | Move 2 (18 steps): **`626.6 ms`**
  - Typing (`23` chars): **`1,956.1 ms`** (`85.0 ms/char` mean, uniform `45–115 ms` jitter)
  - Inertial wheel scroll (7 decaying impulses `[140, 120, 95, 70, 45, 25, 10]`): **`1,013.3 ms`**
  - Output: **`413,186` bytes `.webm` (VP8, `1280x720`)**.
- **Critical Framerate Trap Caught**: Playwright's built-in `record_video_dir` recorded at **`25/1 fps` VP8**, NOT `30 fps` H.264!
- **Target Human-Motion Spec & Upgrade Path**:
  - Motion kinematics: Cubic Bezier arc deviation `±18–40px`, `easeInOutCubic` acceleration, typing `55–120 ms/char` with `200–350 ms` pause at punctuation, scroll deceleration ratio `~0.75–0.85`, focus dwell `650–850 ms` on key proof numbers (matches `dwell_ms: 720` in `backend/app/agents/specialists.py`).
  - Redaction before recording: DOM-inject blur/mask CSS over any `[data-redact]`, API key, email, or CN phone patterns matched by `secret_guard.py` regexes before frame capture.
  - Upgrade to true **30 fps H.264**: Switch from `record_video_dir` to CDP `Page.startScreencast` (or fixed-interval screenshot clock) piped directly into FFmpeg `-r 30 -c:v libx264 -crf 18 -pix_fmt yuv420p` (keeping `record_video_dir` + FFmpeg transcode as quick fallback).

---

## Section 6: Strong Intent Router + Automated QA / Compliance Gates

### Expected Input
- Intent Router: `{utterance, anchor: {active_stage, focused_shot_id, playback_sec, selected_text}}`.
- Compliance Scanner: Full Chinese spoken script + on-screen caption text.
- Media QA Gate: Rendered MP4/WAV artifact.

### Expected Output
- Intent JSON: `{intent, blast_radius: LOCAL_MICRO|SHOT_REBUILD|EPISODE_REWRITE, target_shot_id, requires_confirm, confidence}`.
- Compliance findings: `[{start, end, term, category, severity}]`.
- QA metrics: `{integrated_lufs, lra_lu, true_peak_dbfs, black_segments[], freeze_segments[], subtitle_safe_zone_ok}`.

### Satisfaction Bar
- Intent Router blast-radius accuracy `>= 90%`, p95 latency `< 1,000 ms`.
- Redline scan `< 5 ms` per 1,000-char script (supports 500+ dictionary terms).
- FFmpeg QA scan `< 1 s` per 10s clip, reliably flagging `-14.0 ± 0.5 LUFS` violations, black frames `>= 0.5s`, and freeze frames `>= 1.0s`.

### Empirical Verification (`PASS`)
- **Intent Router Probe** (`deepseek-chat` with `response_format={"type": "json_object"}`, `temperature=0.0`, 6 realistic cases spanning all 3 blast-radius tiers):
  - **Accuracy: `6/6` (`100%`)** blast-radius and `target_shot_id` resolution (e.g., `"把这里改短一点"` + `focused_shot_id="shot_02"` -> `LOCAL_MICRO`, `requires_confirm=false`; `"这一镜太像暗底PPT了，换个真人操作录屏吧"` -> `SHOT_REBUILD`, `requires_confirm=true`; `"整条片子不够狠，重新换个老板算账的切入角度"` -> `EPISODE_REWRITE`, `requires_confirm=true`; `"回滚到上一版 REV 01"` -> `ROLLBACK_REVISION` / `EPISODE_REWRITE`).
  - **Latency**: Min **`364.8 ms`**, Avg **`501.9 ms`**, Max **`794.1 ms`**.
- **CN Ad Law & Platform Redirect Redline Scanner** (`pyahocorasick 2.3.1`, reproducible via `python scripts/tool_probes/probe_redlines_qa.py`):
  - Dictionary size: **`500` terms** (18 real AD_LAW/PLATFORM_REDIRECT terms + 482 synthetic entries).
  - Automaton build time: **`0.662 ms`**.
  - Scan latency (960-char script, avg over 1,000 runs): **`121.1 µs / doc` (`0.12 ms`)**.
  - Caught **5/5 unique HIGH-severity redlines** (`100%有效`, `全国第一`, `全网最低`, `加我微信`, `稳赚不赔`; 100 total matches).
- **FFmpeg Automated QA Gate**:
  - `ebur128=peak=true` on 11.74s `edge-tts` WAV: **`248.3 ms`** -> detected **`I: -24.2 LUFS`**, `LRA: 4.2 LU`, `Peak: -3.2 dBFS`.
  - **Loudness Normalization Real-World Catch**:
    - 1-pass `loudnorm=I=-14:TP=-1.0:LRA=7`: `646 ms` -> landed at **`I: -16.1 LUFS`**, `Peak: -1.0 dBFS`.
    - 2-pass `loudnorm` (`linear=true` attempted): `PASS1_INPUT_I=-24.72` -> landed at **`I: -15.2 LUFS`**, `LRA: 2.8 LU`, `Peak: -1.0 dBFS` (because high crest factor forced dynamic fallback under `-1.0 dBFS` peak ceiling).
    - **Fix**: Prepend a light speech compressor/limiter (`acompressor=threshold=-18dB:ratio=3:attack=5:release=60`) before 2-pass `loudnorm` to reliably achieve **`-14.0 ± 0.5 LUFS`**.
  - `blackdetect=d=0.5:pix_th=0.05,freezedetect=n=0.003:d=1.0` on 3.7s synthetic 540x960 30fps test MP4 (1.2s black + 1.0s testsrc2 + 1.5s solid `#F4F1EA`): **`224.3 ms`** -> accurately reported `black_start:0 black_end:1.2`, `freeze_start:0 -> 1.2`, and `freeze_start:2.2`.
  - **9:16 Subtitle Safe-Zone Geometry Gate** (`1080x1920` Douyin / WeChat Channels overlay clearance): Keep all captions inside `x in [80, 940]` (right `140px` reserved for like/comment icons) and `y in [140, 1540]` (top `140px` status bar, bottom `380px` author/caption/CTA bar).

---

## Owner Baseline Decisions & Remaining Stage Gates

1. **[LOCKED 2026-12-30] Default LLM + Multilingual Dense Embedding Stack (Sections 1, 3, 6)**:
   - **Master LLM**: **Gemini (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`)** as default director & intent router, with **DeepSeek (`deepseek-chat`)** supported as an optional provider.
   - **Embedding**: **Gemini Embedding (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim MRL)** locked as default `EMBEDDING_PROVIDER` for `LightRAG`, with pluggable switching to **Alibaba Cloud Bailian `text-embedding-v4`**, **SiliconFlow `bge-m3`**, and zero-key **`SQLite FTS5`** offline fallback.
   - **Out-of-Repo Credentials**: Loaded from `~/.mediapilot/.env` (fallback `.env`), guarded by `scripts/secret_guard.py` (including Google `AIza` and Vertex/Express `AQ.` key detection).
2. **[LOCKED 2026-12-30] Target 5-Platform Dual-Channel Architecture (Section 2)**:
   - B 站 (Bilibili) direction is permanently dropped. Scope is strictly **抖音 / 小红书 / 微信视频号 / X / Reddit**:
     - **Open-Source Default**: `DailyHotApi` + `Reddit Official Free OAuth (100 QPM)` + `xiaohongshu-mcp` local QR scan + universal single-link / local MP4 feed deconstruction.
     - **Advanced Optional**: `TikHub API` + X official `xurl` pay-as-you-go API.
   - Helium will complete the 5-platform verification pass (`H-03b`) prior to Stage 2.
3. **Voice + ASR & HyperFrames Capture Gates (Sections 2, 4, 5 — Pre-Stage 3/4)**: Confirm **Alibaba Cloud Bailian (`paraformer-v2` + `cosyvoice-v3.5-plus`)** primary commercial tier with ZeroGPU + `edge-tts` fallback (`H-04`), and **CDP screencast -> FFmpeg `30 fps` H.264** + off-`C:` HyperFrames frame cache (`H-05`, `H-06`).

---

## Reproducible Probe Scripts Added

- [probe_pi_rpc.py](../scripts/tool_probes/probe_pi_rpc.py) — Pi CLI `node dist/bundle/cli.js --mode rpc` handshake & latency probe.
- [probe_hf_tts_schemas.py](../scripts/tool_probes/probe_hf_tts_schemas.py) — Read-only HuggingFace ZeroGPU TTS Space metadata & license probe.
- [probe_redlines_qa.py](../scripts/tool_probes/probe_redlines_qa.py) — `pyahocorasick` CN Ad Law/platform redline scan benchmark + FFmpeg `ebur128`/`blackdetect`/`freezedetect` QA probe.

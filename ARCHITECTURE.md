# MediaPilot Architecture Index (`ARCHITECTURE.md`)

> **Authoritative Specification**: The complete v1.0 master architecture specification lives in **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)**.

---

## Core Architecture Navigation

| Document | Scope |
| :--- | :--- |
| **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** | Full system topology, `Pi` Extension runtime & `PiRuntimeBridge` contract, `SessionManager ↔ CAS` 1:1 dual-sync DAG, `Web-First` `PlatformBridge`, Parent + `LightRAG` two-layer knowledge base, KV-Cache-safe context engineering, 4-layer strong intent router, and targeted ripple hotfix pipeline. |
| **[`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md)** | Seven-stage delivery plan (`Stage 0 / PR #1` – `Stage 6 / PR #7`), four-role relay protocol (`Neon` / `Helium` / `Carbon` / `Neon QA`), and QA sign-off ledger. |
| **[`docs/TOOL_VERIFICATION.md`](docs/TOOL_VERIFICATION.md)** | Empirical tool benchmarks, license & Xeon no-AVX safety gates, 5-platform dual-channel matrix (`抖音 / 小红书 / 微信视频号 / X / Reddit`), and owner-locked Gemini LLM + Embedding baseline. |
| **[`DESIGN.md`](DESIGN.md)** | Design Constitution v2.0 — A24 darkroom editorial minimalism, 3-element stage iron rule, zero-jargon main stage table, 3-tier intent micro-interactions, and editorial film still specifications. |
| **[`ROADMAP.md`](ROADMAP.md)** | Milestone summary aligned with the 7-stage `PR #1` – `PR #7` plan. |

---

## Non-Negotiable Architectural Invariants

1. **`Pi` Extension Base (Zero Kernel Fork)**: Agent orchestration runs through standard `Pi` extensions and 3 isolated ephemeral specialist sessions (`VisualCodeArtist`, `ComputerUseOperator`, `RuthlessCritic`) with 1:1 synchronized `SessionManager` tree entries and SHA-256 `CAS` revision nodes.
2. **`Web-First` Zero Electron Coupling**: `frontend/src/` communicates exclusively over relative HTTP (`/api/v1/*`) and SSE (`/api/v1/events`), isolating OS capabilities behind `PlatformBridge` (`webBridge.ts` in Stages 0–5; `< 400 LOC` thin `Electron` shell in Stage 6).
3. **Locked Model & Embedding Baseline**: Defaults to **Gemini Master LLM** (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`, optional `DeepSeek`) + **Gemini Embedding** (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim MRL; pluggable Bailian `text-embedding-v4` / SiliconFlow `bge-m3` / zero-key `SQLite FTS5`).
4. **Out-of-Repo Credential Hygiene**: Private keys load from `~/.mediapilot/.env` (falling back to local `.env`), never enter git, and are enforced by `scripts/secret_guard.py` on every commit and CI run.

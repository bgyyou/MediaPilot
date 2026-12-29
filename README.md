# MediaPilot

**An AI-Native Short-Film Creation Desk — Built with A24 Editorial Restraint.**

MediaPilot helps creators and Forward-Deployed Engineers turn grounded plain-spoken insights, human-paced screen walkthroughs, and cinema-grade motion graphics into high-converting `9:16` short films—inside a calm, jargon-free darkroom workspace.

---

## Core Architecture & Design Principles

- **A24 Editorial Minimalism v2.0 ([`DESIGN.md`](DESIGN.md))**: Strict 3-element workspace—**① The Work Itself** (`选题 · 脚本 · 声音 · 画面 · 成片` 5-step stage + clean `9:16` monitor occupying `>= 80%` viewport), **② Floating `Pilot Bar`** (implicit visual-focus badge + 3-tier blast-radius micro-interactions), and **③ Single Dynamic Next Button**—while all engineering internals live inside a collapsed `420px` **Developer Drawer** (`</>` or `Ctrl+.`). Warm cinema obsidian (`#0A0A09`), archival ivory (`#F4F1EA`), REC vermilion (`#D9381E` `< 2%` area), zero emojis, zero neon gradients.
- **`Pi` Extension Runtime & `SessionManager ↔ CAS` 1:1 Sync ([`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md))**: Built on standard `Pi` extensions (`PiRuntimeBridge`, zero kernel forks) with three isolated specialist sessions (`VisualCodeArtist`, `ComputerUseOperator`, `RuthlessCritic`) and SHA-256 Content-Addressed Storage (`CAS`) revisions (`rev_id`, `branch_id`, `parent_rev_id`, `pi_entry_id`).
- **Locked Gemini LLM + Embedding Baseline**: Defaults to **Gemini** (`gemini-3-flash-preview` / `gemini-3.5-flash-lite`, optional `DeepSeek`) for orchestration/intent routing and **Gemini Embedding** (`gemini-embedding-001` / `gemini-embedding-2`, 3072-dim MRL; pluggable Bailian `text-embedding-v4` / SiliconFlow `bge-m3` / zero-key `SQLite FTS5`) for the untruncated Parent + `LightRAG` 5-category Vault across **抖音 / 小红书 / 微信视频号 / X / Reddit**.
- **`Web-First` Platform Boundary**: Zero `window.electronAPI` or `ipcRenderer` coupling in `frontend/src/` (enforced by static test gates), backed by `PlatformBridge` (`webBridge.ts` in Stages 0–5, `< 400 LOC` thin Electron shell in Stage 6).
- **Four-Role Staged Governance ([`docs/DEVELOPMENT_PLAN.md`](docs/DEVELOPMENT_PLAN.md))**: Delivered across 7 small PR stages (`Stage 0 / PR #1` – `Stage 6 / PR #7`) via independent roles: **Neon** (Architecture & Plan) → **Helium** (Empirical Tool Verification, [`docs/TOOL_VERIFICATION.md`](docs/TOOL_VERIFICATION.md)) → **Carbon** (Single-Stage Engineering) → **Neon QA** (Zero-Compromise Acceptance).

---

## Quickstart

### 1. Configure Credentials (Optional — Out-of-Repo Supported)

MediaPilot runs out of the box with zero API keys using its deterministic offline `PiRuntimeBridge` stub and sanitized editorial sample slates.

When configuring live keys, place them in **`~/.mediapilot/.env`** outside the repository (recommended) or copy `.env.example` to local git-ignored `.env`:

```bash
mkdir -p ~/.mediapilot
cp .env.example ~/.mediapilot/.env
```

Never commit `.env` or real API keys. Configuration precedence is:
`process environment > ~/.mediapilot/.env > project .env`.

### 2. Start the Backend Control Plane (Port 8000)

```bash
pip install -e "./backend[dev]"
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

### 3. Start the Frontend (Port 5173)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. For single-origin preview, run `npm run build` inside `frontend/` and FastAPI serves `frontend/dist` directly at `http://127.0.0.1:8000`.

---

## Verification & Security Gates

```bash
# 1. Secret & privacy guard (blocks AIza..., AQ...., sk-..., host user paths, PII)
python scripts/secret_guard.py

# 2. Backend contracts, intent tiers, CAS DAG, config safety & Web-First boundary tests
pytest backend/tests -v

# 3. Frontend strict TypeScript check & production bundle
cd frontend && npx tsc --noEmit && npm run build
```

---

## Documentation Map

- [ARCHITECTURE.md](ARCHITECTURE.md) → [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)
- [docs/TOOL_VERIFICATION.md](docs/TOOL_VERIFICATION.md)
- [DESIGN.md](DESIGN.md)
- [ROADMAP.md](ROADMAP.md)

## License

[MIT](LICENSE)

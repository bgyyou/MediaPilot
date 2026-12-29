# MediaPilot

**An AI-Native Short-Film Director's Desk — Built with A24 Editorial Restraint.**

MediaPilot pairs an explicit three-tier Markdown memory engine, a model-driven `Pilot Director` with on-demand Skills/MCP injection, three isolated specialist subagents, and an immutable Content-Addressed Storage (CAS) revision DAG—inside a darkroom-inspired screening room and 9:16 director's monitor.

---

## Core Architecture

- **WorkBuddy Three-Tier Explicit Memory**: `PILOT_SOUL.md` (voice & redlines), `TASTE_MEMORY.md` (visual grammar & cadence), and `FLIGHT_LOG.md` (distilled decisions)—all plain Markdown on disk, directly editable from the UI.
- **Pilot Director + Dynamic Skills**: Plans adaptable production segments with human-in-the-loop Checkpoints instead of rigid wizards; loads specialist Skills only when needed.
- **Isolated Specialist Contracts**: `VisualCodeArtist`, `ComputerUseOperator`, and `RuthlessCritic` run behind strict typed interfaces.
- **Immutable CAS Revision DAG**: Every single-beat edit creates a content-addressed snapshot (`REV 01..NN`) supporting instant single-beat or full-episode rollback.
- **A24 Cinema Editorial Interface**: Warm cinema obsidian (`#0A0A09`), archival ivory (`#F4F1EA`), 1px architectural hairlines, `Instrument Serif` + `Plus Jakarta Sans` + `JetBrains Mono`, and REC vermilion (`#D9381E`) telemetry. Zero emojis. Zero neon gradients.

See [ARCHITECTURE.md](ARCHITECTURE.md), [DESIGN.md](DESIGN.md), and [ROADMAP.md](ROADMAP.md) for full specifications.

---

## Quickstart

### 1. Configure Environment (Optional)

```bash
cp .env.example .env
```

MediaPilot works out of the box without any API key using its deterministic offline director planner and a sanitized sample slate. Add `LLM_API_KEY` in `.env` when you want live model-driven flight planning.

### 2. Start the Backend (Port 8000)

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

Open `http://localhost:5173` in your browser. For a single-server production preview, run `npm run build` in `frontend/` and FastAPI will automatically serve `frontend/dist` at `http://127.0.0.1:8000`.

---

## Verification & Security Gate

```bash
# 1. Secret & privacy scan across all git-tracked files
python scripts/secret_guard.py

# 2. Backend unit & API contract tests
pytest backend/tests -v

# 3. Frontend typecheck & production bundle
cd frontend && npx tsc --noEmit && npm run build
```

---

## License

[MIT](LICENSE)

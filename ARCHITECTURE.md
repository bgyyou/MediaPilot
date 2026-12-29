# MediaPilot Architecture (`ARCHITECTURE.md`)

MediaPilot is built around an **AI-Native hybrid director architecture**: explicit human-editable Markdown memory, a single model-driven `Pilot Director` with on-demand Skills/MCP injection, three isolated specialist subagents, and an immutable Content-Addressed Storage (CAS) revision DAG.

---

## System Overview

```mermaid
flowchart TB
    subgraph UI["A24 Cinema Editorial Frontend (React + TypeScript + Tailwind)"]
        SR["Screening Room\n01/02/03 Slate Proposals"]
        DM["Director's Monitor\nDynamic Flight Plan · Live Script · 9:16 Preview"]
        MV["Memory & Vault\nMarkdown Editor · Style DNA · Ammo Lattice"]
    end

    subgraph API["FastAPI Control Plane (/api/v1/* + SSE)"]
        ROUTES["REST Routes & Event Stream"]
    end

    subgraph MEMORY["WorkBuddy 3-Tier Explicit Memory (Markdown on Disk)"]
        M1["Tier 1: PILOT_SOUL.md\nIdentity, Tone & Redlines"]
        M2["Tier 2: TASTE_MEMORY.md\nVisual Grammar & Pacing Rules"]
        M3["Tier 3: FLIGHT_LOG.md\nDistilled Session Decisions"]
    end

    subgraph DIRECTOR["Pilot Director (Model-Driven Orchestrator)"]
        PD["Dynamic Flight Planner\nGenerates Checkpoints & Next Segment"]
        SK["Dynamic Skill / MCP Registry\nOn-demand Prompt Injection (Zero Context Pollution)"]
    end

    subgraph SPECIALISTS["3 Isolated Specialist Subagents"]
        SP1["VisualCodeArtist\nFull-Screen Motion & Frame Blueprints"]
        SP2["ComputerUseOperator\nAuthentic Screen Capture & Walkthroughs"]
        SP3["RuthlessCritic\nFrame QA, Pacing Audit & Slop Rejection"]
    end

    subgraph DAG["Immutable State Engine"]
        CAS["CAS Content-Addressed Blob Pool (SHA-256)"]
        REV["Revision Snapshot Stack\nSingle-Beat & Full-Episode Rollback"]
    end

    SR <--> ROUTES
    DM <--> ROUTES
    MV <--> ROUTES

    ROUTES <--> MEMORY
    ROUTES <--> PD
    ROUTES <--> DAG

    MEMORY -. context .-> PD
    SK -. on-demand skill .-> PD
    PD --> SP1
    PD --> SP2
    PD --> SP3
    SP1 --> CAS
    SP2 --> CAS
    SP3 -. critique .-> PD
    CAS --> REV
```

---

## Core Design Pillars

### 1. WorkBuddy Three-Tier Explicit Memory (`backend/app/memory/`)
Instead of opaque vector blobs, MediaPilot persists creator preferences as plain Markdown files under the local, git-ignored `runtime_data/memory/` directory:
- **`PILOT_SOUL.md`**: Creator persona, spoken-language rules (plain, grounded speech with zero buzzwords), and non-negotiable brand redlines.
- **`TASTE_MEMORY.md`**: Visual grammar, A24 cinema color/type rules, breathing pause cadence, and anti-slop guardrails.
- **`FLIGHT_LOG.md`**: Append-only distilled log of approved checkpoints, beat revisions, and rollbacks.

Every tier is directly readable and editable in the `Memory & Vault` view via `GET/PUT /api/v1/memory/{tier}`.

### 2. Model-Driven `Pilot Director` + Dynamic Skills (`backend/app/agents/`, `backend/app/skills/`)
- Rather than hardcoding a rigid waterfall wizard, `Pilot Director` evaluates the episode state, active memory, and user intent to emit a **Dynamic Flight Plan**—an ordered sequence of segments (`confirmable`, `skippable`, `insertable`) with explicit human-in-the-loop Checkpoints.
- When `LLM_API_KEY` is configured with a real key, the director calls the OpenAI-compatible chat endpoint; when running offline or in tests, a clean deterministic planner produces the exact same typed contract without faking external calls.
- **Dynamic Skill / MCP Registry**: Domain capabilities (e.g. `cinema_pacing`, `a24_visual_slate`, `screen_capture_choreography`, `ruthless_critic_qa`) are registered declaratively and injected **only** when selected for the current segment, keeping context windows clean.

### 3. Three Isolated Specialist Subagents (`backend/app/agents/specialists.py`)
Each specialist exposes a typed contract (`SpecialistRequest` -> `SpecialistArtifact`) so v0.2+ execution backends can plug in cleanly without rewriting the control plane:
1. **`VisualCodeArtist`**: Turns a beat's spoken text and breath pauses into a full-screen 9:16 typographic/motion composition specification.
2. **`ComputerUseOperator`**: Plans and records authentic, human-paced screen walkthroughs for product proof shots.
3. **`RuthlessCritic`**: Audits beats and rendered previews against `DESIGN.md` and `PILOT_SOUL.md`, blocking AI slop or monotone cadence.

### 4. CAS Content-Addressed Pool & Revision DAG (`backend/app/core/state_dag.py`)
- Every episode snapshot and beat payload is hashed (`sha256`) and stored immutably in the local CAS blob pool (`runtime_data/cas/`).
- Editing a single beat (`POST /api/v1/episodes/{episode_id}/beats/{beat_id}`) creates a new immutable `Revision` (`REV 01`, `REV 02`, ...) pointing to its parent revision hash.
- Users can instantaneously perform **single-beat rollback** or **full-episode rollback** (`POST /api/v1/episodes/{episode_id}/rollback`) without destructive overwrites.

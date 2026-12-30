# Contributing to MediaPilot

Thank you for helping build MediaPilot. Because this is a public open-source repository with an explicit design and security bar, every contribution must follow the guidelines below.

---

## 1. Security & Privacy First

Before staging or opening a PR, run the built-in secret and privacy scanner:

```bash
python scripts/secret_guard.py
```

Never commit:
- `.env` files, real API keys, tokens, cookies, or private keys
- Host-machine absolute paths (Windows or POSIX user home paths)
- Personal email addresses or phone numbers
- Media binaries (`.mp4`, `.mov`, `.wav`, `.mp3`) or local `runtime_data/`

---

## 2. Development Setup

### Backend (Python 3.11+)

```bash
pip install -e "./backend[dev]"
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Run backend tests:

```bash
pytest backend/tests -v
```

### Frontend (Node 20+)

```bash
cd frontend
npm install
npm run dev
```

Typecheck and production build:

```bash
cd frontend
npx tsc --noEmit
npm run build
```

---

## 3. Aesthetic & Code Standards

- **Frontend UI**: Read `DESIGN.md` before writing CSS or components. Keep zero emojis, zero neon gradients, and warm cinema obsidian (`#0A0A09`) with archival ivory (`#F4F1EA`) and REC vermilion (`#D9381E`) accents.
- **Commits**: Use Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`).
- **Pull Requests**: Branch from `main`, keep PRs focused on a single cohesive change, and fill out `.github/PULL_REQUEST_TEMPLATE.md`.

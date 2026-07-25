# -*- coding: utf-8 -*-
"""
Sync MediaPilot reins into mavis daemon via HTTP PATCH.

Avoids all shell/PowerShell/cmd codepage translation layers — sends UTF-8
JSON directly to the daemon's REST API on localhost:15321.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

DAEMON = "http://127.0.0.1:15321"

# dotted rein name -> kebab-case agent name + ASCII-only description
# (description <= 100 chars to satisfy daemon validation)
AGENTS = [
    ("dev.be", "mediapilot-be", "MediaPilot backend engineer + data layer (dev.be rein). FastAPI/SQLAlchemy/AI. MediaPilot only."),
    ("dev.fe", "mediapilot-fe", "MediaPilot frontend engineer (dev.fe rein). React 19/Vite/Tailwind. MediaPilot only."),
    ("dev.qa", "mediapilot-qa", "MediaPilot QA engineer (dev.qa rein). pytest/Vitest/e2e. MediaPilot only."),
]


def strip_frontmatter(text: str) -> str:
    """Drop YAML frontmatter and return body text."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end > 0:
            return text[end + 5:].lstrip("\n")
    return text


def patch(agent: str, body: dict) -> tuple[int, str]:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{DAEMON}/mavis/api/agent/{agent}",
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="PATCH",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def delete(agent: str) -> tuple[int, str]:
    req = urllib.request.Request(f"{DAEMON}/mavis/api/agent/{agent}", method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["register", "diff", "unregister"], default="register")
    p.add_argument("--reins-dir", required=True, help=".harness/reins/ path")
    args = p.parse_args()

    reins_dir = Path(args.reins_dir)
    if not reins_dir.exists():
        print(f"[err] reins dir not found: {reins_dir}", file=sys.stderr)
        return 1

    for dotted, agent, desc in AGENTS:
        rein_path = reins_dir / dotted / "agent.md"
        if not rein_path.exists():
            print(f"[skip] {agent}: rein source missing at {rein_path}", file=sys.stderr)
            continue

        if args.mode == "diff":
            print(f"  would PATCH {agent} ({desc[:50]}...)")
            print(f"    source: {rein_path}")
            print(f"    desc:   {desc}")
            print(f"    body:   {len(rein_path.read_text(encoding='utf-8'))}c (after frontmatter strip)")
            continue

        if args.mode == "unregister":
            code, resp = delete(agent)
            tag = "OK" if code in (200, 204) else f"ERR({code})"
            print(f"[{tag}] DELETE {agent}: {resp[:80]}")
            continue

        # mode == register
        raw = rein_path.read_text(encoding="utf-8")
        body = strip_frontmatter(raw)
        code, resp = patch(agent, {
            "description": desc,
            "systemPrompt": body,
        })
        tag = "OK" if code == 200 else f"FAIL({code})"
        print(f"[{tag}] {agent}: desc={len(desc)}c body={len(body)}c -> {resp[:80]}")

    if args.mode == "unregister":
        print("\nNote: .harness/reins/ files untouched. Re-run with --mode register to bring agents back.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
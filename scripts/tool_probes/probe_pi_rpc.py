#!/usr/bin/env python3
"""Reproducible probe for Pi CLI RPC mode over JSONL stdin/stdout.

Resolves the global @earendil-works/pi-coding-agent bundle via `npm root -g`
and invokes `node <cli.js> --mode rpc` directly (avoiding the Windows `pi.cmd`
wrapper pipe hang observed during verification).
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path


def find_pi_bundle() -> Path:
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm not found on PATH")
    root = subprocess.run(
        [npm, "root", "-g"], capture_output=True, text=True, check=True
    ).stdout.strip()
    candidate = Path(root) / "@earendil-works" / "pi-coding-agent" / "dist" / "bundle" / "cli.js"
    if not candidate.is_file():
        raise FileNotFoundError(f"Pi bundle not found: {candidate}")
    return candidate


def main() -> int:
    bundle = find_pi_bundle()
    env = {**os.environ, "PI_OFFLINE": "1", "PI_TELEMETRY": "0"}
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [
            "node",
            str(bundle),
            "--mode",
            "rpc",
            "--offline",
            "--no-session",
            "--no-extensions",
            "--no-skills",
            "--no-prompt-templates",
            "--no-themes",
            "--no-context-files",
            "--no-builtin-tools",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
        env=env,
    )
    assert proc.stdin and proc.stdout and proc.stderr
    out_q: queue.Queue[str] = queue.Queue()
    threading.Thread(target=lambda: [out_q.put(line) for line in proc.stdout], daemon=True).start()

    def rpc(payload: dict, timeout_s: float = 12.0) -> tuple[dict | None, float]:
        t_send = time.perf_counter()
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        while True:
            rem = timeout_s - (time.perf_counter() - t_send)
            if rem <= 0:
                return None, round((time.perf_counter() - t_send) * 1000, 1)
            try:
                line = out_q.get(timeout=rem)
            except queue.Empty:
                return None, round((time.perf_counter() - t_send) * 1000, 1)
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("type") == "response" and obj.get("id") == payload.get("id"):
                return obj, round((time.perf_counter() - t_send) * 1000, 1)

    res_state, ms_state = rpc({"id": "1", "type": "get_state"})
    cold_ms = round((time.perf_counter() - t0) * 1000, 1)
    res_cmds, ms_cmds = rpc({"id": "2", "type": "get_commands"})
    res_models, ms_models = rpc({"id": "3", "type": "get_available_models"})
    res_tree, ms_tree = rpc({"id": "4", "type": "get_tree"})

    proc.stdin.close()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    stderr = proc.stderr.read()

    report = {
        "cold_start_plus_get_state_ms": cold_ms,
        "get_state": {"ok": bool(res_state and res_state.get("success")), "ms": ms_state},
        "get_commands": {
            "ok": bool(res_cmds and res_cmds.get("success")),
            "ms": ms_cmds,
            "count": len((res_cmds or {}).get("data", {}).get("commands", [])),
        },
        "get_available_models": {
            "ok": bool(res_models and res_models.get("success")),
            "ms": ms_models,
            "count": len((res_models or {}).get("data", {}).get("models", [])),
        },
        "get_tree": {"ok": bool(res_tree and res_tree.get("success")), "ms": ms_tree},
        "stderr_len": len(stderr),
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["get_state"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

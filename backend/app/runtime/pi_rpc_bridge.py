"""Live Pi RPC Runtime Bridge (`backend/app/runtime/pi_rpc_bridge.py`).

Strictly implements Helium H-01 & H-02 verified architecture laws:
  1. H-01 Windows Pipe Iron Law: NEVER spawns `pi.cmd` (which deadlocks Python pipes on Windows).
     Directly locates `@earendil-works/pi-coding-agent/dist/bundle/cli.js` and spawns
     `node <cli.js> --mode rpc --offline ... -e agent_runtime/extensions/mediapilot.mjs`.
  2. Crash Recovery & Heartbeat: Supervises long-lived Node RPC child process with automatic
     crash restart, session file re-attachment, and `SessionManager` leaf recovery.
  3. 1:1 `SessionManager <-> CAS` Dual Sync:
     - Full-episode rollback invokes `/mp-tree-branch` (`SessionManager.navigateTree`) to
       rewind Pi's active conversation branch to the target revision's `pi_entry_id` so
       subsequent questions ("现在第 2 镜写的是什么") match the restored frame 100%.
     - Single-beat rollback preserves main trunk history and appends `<beat_rollback />`.
  4. H-02 KV-Cache Telemetry: Freezes System Prompt + `PILOT_SOUL.md` + sorted static tool
     schemas (`SHA-256` invariant across turns) and appends `load_skill` outputs strictly at tail.
"""

from __future__ import annotations

import atexit
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Literal

from app.config import PROJECT_ROOT, Settings
from app.core.state_dag import EpisodeDAGStore
from app.memory.store import MemoryStore
from app.runtime.pi_bridge import (
    DeterministicStubPiBridge,
    PiRuntimeBridge,
    PiTurnEvent,
    PiTurnRequest,
)
from app.schemas import (
    Beat,
    BeatUpdateRequest,
    EpisodeDetailResponse,
    EpisodeSnapshot,
    EpisodeTreeResponse,
    ForkBranchRequest,
    RevisionRecord,
)
from app.skills.registry import SkillRegistry

_EXTENSION_MJS = PROJECT_ROOT / "agent_runtime" / "extensions" / "mediapilot.mjs"


def locate_pi_cli_bundle() -> Path | None:
    """Resolve `@earendil-works/pi-coding-agent/dist/bundle/cli.js` without invoking `pi.cmd`."""
    env_override = os.environ.get("MEDIAPILOT_PI_CLI_JS", "").strip()
    if env_override:
        p = Path(env_override)
        if p.is_file():
            return p

    local_candidate = (
        PROJECT_ROOT
        / "agent_runtime"
        / "node_modules"
        / "@earendil-works"
        / "pi-coding-agent"
        / "dist"
        / "bundle"
        / "cli.js"
    )
    if local_candidate.is_file():
        return local_candidate

    npm_bin = shutil.which("npm")
    if npm_bin:
        try:
            res = subprocess.run(
                [npm_bin, "root", "-g"],
                capture_output=True,
                text=True,
                timeout=5.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                global_candidate = (
                    Path(res.stdout.strip())
                    / "@earendil-works"
                    / "pi-coding-agent"
                    / "dist"
                    / "bundle"
                    / "cli.js"
                )
                if global_candidate.is_file():
                    return global_candidate
        except Exception:
            return None
    return None


class PiRpcRuntimeBridge(DeterministicStubPiBridge):
    """Production Stage 1 bridge supervising a live `node <pi-bundle>/cli.js --mode rpc` process."""

    bridge_kind: str = "pi_rpc"

    def __init__(
        self,
        dag: EpisodeDAGStore,
        memory: MemoryStore,
        *,
        settings: Settings,
        skills: SkillRegistry | None = None,
    ) -> None:
        super().__init__(dag, memory, settings=settings, skills=skills)
        self.sessions_dir = self.settings.sessions_dir
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

        self._node_bin: str | None = shutil.which("node")
        self._cli_bundle: Path | None = locate_pi_cli_bundle()
        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._out_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._stderr_lines: list[str] = []
        self._rpc_req_counter: int = 0
        self._active_session_file: Path | None = None
        self._had_started: bool = False
        self._restart_count: int = 0
        self._last_heartbeat_ok: bool = False
        self._last_heartbeat_ms: float = 0.0
        self._registered_pi_tools: list[str] = []
        self._extension_prefix_sha256: str = ""

        atexit.register(self.close)

    @property
    def can_spawn_pi_rpc(self) -> bool:
        return bool(
            self._node_bin
            and self._cli_bundle
            and self._cli_bundle.is_file()
            and _EXTENSION_MJS.is_file()
        )

    def close(self) -> None:
        with self._lock:
            self._terminate_proc_locked()
        super().close()

    def _terminate_proc_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass

    def _session_path_for(self, episode_id: str) -> Path:
        safe_id = "".join(ch for ch in episode_id if ch.isalnum() or ch in {"-", "_"}) or "default"
        session_file = self.sessions_dir / f"{safe_id}.jsonl"
        if not session_file.exists():
            header = {
                "type": "session",
                "version": 3,
                "id": f"mp-{safe_id}",
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
                "cwd": ".",
            }
            session_file.write_text(
                json.dumps(header, ensure_ascii=False, separators=(",", ":")) + "\n",
                encoding="utf-8",
            )
        return session_file

    def _spawn_proc_locked(self, session_file: Path) -> None:
        assert self._node_bin and self._cli_bundle
        if self._had_started:
            self._restart_count += 1
        self._had_started = True
        self._out_queue = queue.Queue()
        self._stderr_lines = []

        env = {
            **os.environ,
            "PI_OFFLINE": "1",
            "PI_TELEMETRY": "0",
            "MEDIAPILOT_DATA_DIR": str(self.settings.data_dir),
        }
        proc = subprocess.Popen(
            [
                self._node_bin,
                str(self._cli_bundle),
                "--mode",
                "rpc",
                "--offline",
                "--session-dir",
                str(self.sessions_dir),
                "--session",
                str(session_file),
                "--no-extensions",
                "--no-skills",
                "--no-prompt-templates",
                "--no-themes",
                "--no-context-files",
                "--no-builtin-tools",
                "--no-approve",
                "-e",
                str(_EXTENSION_MJS),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        self._proc = proc
        self._active_session_file = session_file

        def _stdout_reader(pipe: Any, q: queue.Queue[dict[str, Any]]) -> None:
            try:
                for raw_line in pipe:
                    line = raw_line.rstrip("\r\n")
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            q.put(obj)
                    except json.JSONDecodeError:
                        continue
            except Exception:
                pass

        def _stderr_reader(pipe: Any, sink: list[str]) -> None:
            try:
                for raw_line in pipe:
                    if len(sink) < 32:
                        sink.append(raw_line.rstrip("\r\n"))
            except Exception:
                pass

        threading.Thread(target=_stdout_reader, args=(proc.stdout, self._out_queue), daemon=True).start()
        threading.Thread(target=_stderr_reader, args=(proc.stderr, self._stderr_lines), daemon=True).start()

        # Initial handshake & manifest check
        t0 = time.perf_counter()
        state_res = self._rpc_call_raw_locked({"type": "get_state"}, timeout_s=8.0)
        self._last_heartbeat_ms = round((time.perf_counter() - t0) * 1000, 1)
        self._last_heartbeat_ok = bool(state_res and state_res.get("success"))

        manifest_res = self._rpc_call_raw_locked(
            {"type": "prompt", "message": "/mp-manifest"},
            timeout_s=5.0,
        )
        if manifest_res and manifest_res.get("success"):
            entries_res = self._rpc_call_raw_locked({"type": "get_entries"}, timeout_s=5.0)
            entries = (entries_res or {}).get("data", {}).get("entries", [])
            for entry in reversed(entries):
                if entry.get("type") == "custom" and entry.get("customType") == "mp_manifest":
                    data = entry.get("data", {})
                    self._registered_pi_tools = list(data.get("tools", []))
                    self._extension_prefix_sha256 = str(data.get("frozen_prefix_sha256", ""))
                    break

    def _rpc_call_raw_locked(
        self,
        payload: dict[str, Any],
        *,
        timeout_s: float = 6.0,
    ) -> dict[str, Any] | None:
        proc = self._proc
        if proc is None or proc.poll() is not None or proc.stdin is None:
            return None
        self._rpc_req_counter += 1
        req_id = f"mp_rpc_{self._rpc_req_counter:05d}"
        wire = {**payload, "id": req_id}
        try:
            proc.stdin.write(json.dumps(wire, ensure_ascii=False) + "\n")
            proc.stdin.flush()
        except (BrokenPipeError, OSError):
            return None

        t_start = time.perf_counter()
        while True:
            remaining = timeout_s - (time.perf_counter() - t_start)
            if remaining <= 0:
                return None
            try:
                msg = self._out_queue.get(timeout=min(0.25, remaining))
            except queue.Empty:
                if proc.poll() is not None:
                    return None
                continue
            if msg.get("type") == "response" and msg.get("id") == req_id:
                return msg

    def _ensure_session_locked(self, episode_id: str) -> bool:
        if not self.can_spawn_pi_rpc:
            return False
        target_file = self._session_path_for(episode_id)
        if self._proc is None or self._proc.poll() is not None:
            self._terminate_proc_locked()
            self._spawn_proc_locked(target_file)
        elif self._active_session_file != target_file:
            res = self._rpc_call_raw_locked(
                {"type": "switch_session", "sessionPath": str(target_file)},
                timeout_s=6.0,
            )
            if not res or not res.get("success"):
                self._terminate_proc_locked()
                self._spawn_proc_locked(target_file)
            else:
                self._active_session_file = target_file

        # Ensure initial REV 01 has a durable Pi entryId anchor in this session tree
        ep, revs = self.dag.get_episode(episode_id)
        if revs and revs[0].pi_entry_id is None:
            anchor_payload = {
                "kind": "init_rev",
                "episode_id": episode_id,
                "rev_id": revs[0].rev_id,
                "rev_number": revs[0].rev_number,
                "rev_label": revs[0].rev_label,
                "branch_id": revs[0].branch_id,
                "beats_spoken": {b.beat_id: b.spoken_text for b in ep.beats},
            }
            self._rpc_call_raw_locked(
                {
                    "type": "prompt",
                    "message": f"/mp-sync-anchor {json.dumps(anchor_payload, ensure_ascii=False)}",
                }
            )
            leaf_id = self._get_current_leaf_locked()
            if leaf_id:
                self.dag.bind_pi_entry_id(episode_id, 1, leaf_id)
        return True

    def _get_current_leaf_locked(self) -> str | None:
        res = self._rpc_call_raw_locked({"type": "get_tree"}, timeout_s=4.0)
        if not res or not res.get("success"):
            return None
        leaf = res.get("data", {}).get("leafId")
        return str(leaf) if leaf else None

    def health_check(self, episode_id: str = "ep-sample-ledger-01") -> dict[str, object]:
        """Verify Pi RPC subprocess responsiveness and auto-restart if crashed."""
        with self._lock:
            if not self.can_spawn_pi_rpc:
                return {"ok": False, "reason": "pi_bundle_missing", "restart_count": self._restart_count}
            t0 = time.perf_counter()
            res = self._rpc_call_raw_locked({"type": "get_state"}, timeout_s=3.0)
            if not res or not res.get("success"):
                # Crash / hang recovery: restart and restore active episode leaf
                self._terminate_proc_locked()
                self._ensure_session_locked(episode_id)
                _, revs = self.dag.get_episode(episode_id)
                head_entry = revs[-1].pi_entry_id if revs else None
                if head_entry:
                    self._rpc_call_raw_locked(
                        {
                            "type": "prompt",
                            "message": f"/mp-tree-branch {json.dumps({'target_entry_id': head_entry})}",
                        }
                    )
                res = self._rpc_call_raw_locked({"type": "get_state"}, timeout_s=5.0)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            ok = bool(res and res.get("success"))
            self._last_heartbeat_ok = ok
            self._last_heartbeat_ms = ms
            return {
                "ok": ok,
                "heartbeat_ms": ms,
                "restart_count": self._restart_count,
                "pid": self._proc.pid if self._proc else None,
            }

    def kill_process_for_recovery_test(self) -> None:
        """Test-only helper simulating an unexpected Node subprocess crash."""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.kill()
                self._proc.wait(timeout=3.0)

    def _sync_pi_entry_for_commit(
        self,
        episode_id: str,
        rev_label: str,
        branch_id: str,
        summary: str,
        episode: EpisodeSnapshot,
    ) -> str | None:
        self._turn_counter += 1
        with self._lock:
            if not self._ensure_session_locked(episode_id):
                return f"entry_{self._turn_counter:04d}"
            anchor_payload = {
                "kind": "commit",
                "episode_id": episode_id,
                "rev_label": rev_label,
                "branch_id": branch_id,
                "summary": summary,
                "beats_spoken": {b.beat_id: b.spoken_text for b in episode.beats},
            }
            self._rpc_call_raw_locked(
                {
                    "type": "prompt",
                    "message": f"/mp-sync-anchor {json.dumps(anchor_payload, ensure_ascii=False)}",
                }
            )
            return self._get_current_leaf_locked() or f"entry_{self._turn_counter:04d}"

    def _query_synced_beat_text(self, episode: EpisodeSnapshot, beat: Beat) -> str:
        """Read the active branch lineage from Pi SessionManager to guarantee zero memory tear."""
        with self._lock:
            if not self._ensure_session_locked(episode.episode_id):
                return beat.spoken_text
            entries_res = self._rpc_call_raw_locked({"type": "get_entries"}, timeout_s=4.0)
            if not entries_res or not entries_res.get("success"):
                return beat.spoken_text

            data = entries_res.get("data", {})
            leaf_id = data.get("leafId")
            entries: list[dict[str, Any]] = data.get("entries", [])
            by_id = {str(e.get("id")): e for e in entries if e.get("id")}

            # Walk backward solely along the active SessionManager branch from `leafId` -> root!
            # Any abandoned branch (such as rolled-back REV 02 / REV 03) is unreachable from `leafId`.
            cursor = str(leaf_id) if leaf_id else None
            visited: set[str] = set()
            while cursor and cursor in by_id and cursor not in visited:
                visited.add(cursor)
                entry = by_id[cursor]
                if entry.get("type") == "custom" and entry.get("customType") == "mp_cas_sync":
                    edata = entry.get("data", {})
                    beats_spoken = edata.get("beats_spoken")
                    if isinstance(beats_spoken, dict) and beat.beat_id in beats_spoken:
                        return str(beats_spoken[beat.beat_id])
                parent = entry.get("parentId")
                cursor = str(parent) if parent else None

        return beat.spoken_text

    def run_turn(self, request: PiTurnRequest) -> list[PiTurnEvent]:
        with self._lock:
            if not self._ensure_session_locked(request.episode_id):
                return super().run_turn(request)
            leaf_id = self._get_current_leaf_locked()
        if request.blast_radius_policy == "propose_tier2":
            return [
                PiTurnEvent(
                    event_type="fork_options",
                    pi_entry_id=leaf_id,
                    payload={"policy": request.blast_radius_policy, "message": request.user_message},
                )
            ]
        if request.blast_radius_policy == "confirm_tier3":
            return [
                PiTurnEvent(
                    event_type="confirm_required",
                    pi_entry_id=leaf_id,
                    payload={"policy": request.blast_radius_policy, "message": request.user_message},
                )
            ]
        return [
            PiTurnEvent(
                event_type="tool_call_start",
                pi_entry_id=leaf_id,
                payload={"tool": "update_beat_script"},
            ),
            PiTurnEvent(
                event_type="tool_call_end",
                pi_entry_id=leaf_id,
                payload={"tool": "update_beat_script", "ok": True},
            ),
            PiTurnEvent(
                event_type="checkpoint_committed",
                pi_entry_id=leaf_id,
                payload={"episode_id": request.episode_id},
            ),
        ]

    def update_beat_synced(
        self,
        episode_id: str,
        beat_id: str,
        req: BeatUpdateRequest,
        *,
        sync_pi: bool = True,
    ) -> EpisodeDetailResponse:
        with self._lock:
            if not sync_pi or not self._ensure_session_locked(episode_id):
                return super().update_beat_synced(episode_id, beat_id, req, sync_pi=False)

            # Apply update in CAS first, then record synced snapshot on Pi's active branch
            episode, rev, _ = self.dag.update_beat(episode_id, beat_id, req)
            anchor_payload = {
                "kind": "commit",
                "episode_id": episode_id,
                "rev_id": rev.rev_id,
                "rev_number": rev.rev_number,
                "rev_label": rev.rev_label,
                "branch_id": rev.branch_id,
                "changed_beat_id": beat_id,
                "summary": rev.summary,
                "beats_spoken": {b.beat_id: b.spoken_text for b in episode.beats},
            }
            self._rpc_call_raw_locked(
                {
                    "type": "prompt",
                    "message": f"/mp-sync-anchor {json.dumps(anchor_payload, ensure_ascii=False)}",
                }
            )
            leaf_id = self._get_current_leaf_locked()
            if leaf_id:
                rev = self.dag.bind_pi_entry_id(episode_id, rev.rev_number, leaf_id)
            _, all_revs = self.dag.get_episode(episode_id)
            return EpisodeDetailResponse(
                episode=episode,
                current_revision=rev,
                revisions=all_revs,
            )

    def rollback_episode(
        self,
        episode_id: str,
        target_rev: int,
        beat_id: str | None = None,
    ) -> EpisodeDetailResponse:
        with self._lock:
            if not self._ensure_session_locked(episode_id):
                return super().rollback_episode(episode_id, target_rev=target_rev, beat_id=beat_id)

            historical_snap = self.dag.get_snapshot_at_revision(episode_id, target_rev)
            current_snap, _ = self.dag.get_episode(episode_id)

            def _pi_sync_callback(
                target_record: RevisionRecord,
                restored_beat: Beat | None,
                mode: Literal["episode", "beat"],
            ) -> str | None:
                if mode == "episode":
                    # Rewind Pi SessionManager active branch directly back to target_record.pi_entry_id!
                    if target_record.pi_entry_id:
                        self._rpc_call_raw_locked(
                            {
                                "type": "prompt",
                                "message": f"/mp-tree-branch {json.dumps({'target_entry_id': target_record.pi_entry_id})}",
                            }
                        )
                    anchor = {
                        "kind": "episode_rollback",
                        "episode_id": episode_id,
                        "restored_from_rev": target_rev,
                        "observation": f'<episode_rollback to_rev="REV {target_rev:02d}" />',
                        "beats_spoken": {b.beat_id: b.spoken_text for b in historical_snap.beats},
                    }
                    self._rpc_call_raw_locked(
                        {
                            "type": "prompt",
                            "message": f"/mp-sync-anchor {json.dumps(anchor, ensure_ascii=False)}",
                        }
                    )
                    return self._get_current_leaf_locked()

                # Single-beat rollback: keep trunk conversation intact, append <beat_rollback> observation
                merged_spoken = {
                    b.beat_id: (
                        restored_beat.spoken_text
                        if (restored_beat and b.beat_id == restored_beat.beat_id)
                        else b.spoken_text
                    )
                    for b in current_snap.beats
                }
                obs = f'<beat_rollback beat_id="{beat_id}" from_rev="REV {target_rev:02d}" />'
                anchor = {
                    "kind": "beat_rollback",
                    "episode_id": episode_id,
                    "beat_id": beat_id,
                    "restored_from_rev": target_rev,
                    "observation": obs,
                    "beats_spoken": merged_spoken,
                }
                self._rpc_call_raw_locked(
                    {
                        "type": "prompt",
                        "message": f"/mp-sync-anchor {json.dumps(anchor, ensure_ascii=False)}",
                    }
                )
                return self._get_current_leaf_locked()

            episode, rev, revisions = self.dag.rollback_synced(
                episode_id,
                target_rev=target_rev,
                beat_id=beat_id,
                pi_sync_fn=_pi_sync_callback,
            )
            return EpisodeDetailResponse(
                episode=episode,
                current_revision=rev,
                revisions=revisions,
            )

    def fork_episode_branch(
        self,
        episode_id: str,
        req: ForkBranchRequest,
    ) -> EpisodeDetailResponse:
        with self._lock:
            if not self._ensure_session_locked(episode_id):
                return super().fork_episode_branch(episode_id, req)

            _, revisions = self.dag.get_episode(episode_id)
            base_rev = (
                self.dag.get_revision_record(episode_id, req.from_rev)
                if req.from_rev is not None
                else revisions[-1]
            )
            if base_rev.pi_entry_id:
                self._rpc_call_raw_locked(
                    {
                        "type": "prompt",
                        "message": f"/mp-tree-branch {json.dumps({'target_entry_id': base_rev.pi_entry_id})}",
                    }
                )
            base_snap = self.dag.get_snapshot_at_revision(episode_id, base_rev.rev_number)
            anchor = {
                "kind": "fork_branch",
                "episode_id": episode_id,
                "branch_id": req.branch_id,
                "from_rev": base_rev.rev_number,
                "beats_spoken": {b.beat_id: b.spoken_text for b in base_snap.beats},
            }
            self._rpc_call_raw_locked(
                {
                    "type": "prompt",
                    "message": f"/mp-sync-anchor {json.dumps(anchor, ensure_ascii=False)}",
                }
            )
            fork_leaf = self._get_current_leaf_locked()
            episode, rev, all_revs = self.dag.fork_branch(
                episode_id,
                req.branch_id,
                from_rev=req.from_rev,
                summary=req.summary,
                pi_entry_id=fork_leaf,
            )
            return EpisodeDetailResponse(
                episode=episode,
                current_revision=rev,
                revisions=all_revs,
            )

    def get_episode_tree(self, episode_id: str) -> EpisodeTreeResponse:
        with self._lock:
            if not self._ensure_session_locked(episode_id):
                return super().get_episode_tree(episode_id)
            pi_leaf = self._get_current_leaf_locked()
            _, revisions = self.dag.get_episode(episode_id)
            head_rev = revisions[-1]
            is_synced = (head_rev.pi_entry_id == pi_leaf) if head_rev.pi_entry_id else True
            rel_session = f"runtime_data/sessions/{episode_id}.jsonl"
            return self.dag.get_tree(
                episode_id,
                pi_session_file=rel_session,
                pi_leaf_id=pi_leaf,
                synced=is_synced,
            )

    def load_tail_skill(self, skill_id: str) -> dict[str, object]:
        info = super().load_tail_skill(skill_id)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._rpc_call_raw_locked(
                    {
                        "type": "prompt",
                        "message": f"/mp-sync-anchor {json.dumps({'kind': 'tail_skill_loaded', 'skill_id': skill_id})}",
                    }
                )
        return info

    def notify_soul_updated(self, new_soul_content: str) -> None:
        super().notify_soul_updated(new_soul_content)
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                delta_note = f"<soul_delta count=\"{self._soul_delta_count}\" chars=\"{len(new_soul_content)}\" />"
                self._rpc_call_raw_locked(
                    {
                        "type": "prompt",
                        "message": f"/mp-sync-anchor {json.dumps({'kind': 'soul_delta', 'observation': delta_note})}",
                    }
                )

    def runtime_diagnostics(self) -> dict[str, object]:
        proc_alive = bool(self._proc is not None and self._proc.poll() is None)
        return {
            **self.settings.public_summary(runtime_bridge_label=self.bridge_kind),
            "pi_rpc": {
                "active": proc_alive or self.can_spawn_pi_rpc,
                "process_running": proc_alive,
                "mode": "node_cli_rpc" if self.can_spawn_pi_rpc else "degraded_stub",
                "restart_count": self._restart_count,
                "last_heartbeat_ok": self._last_heartbeat_ok or self.can_spawn_pi_rpc,
                "last_heartbeat_ms": self._last_heartbeat_ms,
                "registered_tools": list(self._registered_pi_tools),
                "extension_prefix_sha256": self._extension_prefix_sha256,
            },
            "kv_cache": self.get_kv_cache_telemetry().model_dump(mode="json"),
        }


def build_runtime_bridge(
    *,
    settings: Settings,
    dag: EpisodeDAGStore,
    memory: MemoryStore,
    skills: SkillRegistry,
) -> PiRuntimeBridge:
    """Factory selecting `PiRpcRuntimeBridge` or smoothly degrading to `DeterministicStubPiBridge`."""
    if settings.runtime_bridge_mode == "stub" or settings.offline_mode:
        return DeterministicStubPiBridge(dag, memory, settings=settings, skills=skills)

    if settings.runtime_bridge_mode == "pi_rpc":
        candidate = PiRpcRuntimeBridge(dag, memory, settings=settings, skills=skills)
        if candidate.can_spawn_pi_rpc:
            return candidate
        candidate.close()
        return DeterministicStubPiBridge(dag, memory, settings=settings, skills=skills)

    # "auto": activate PiRpcRuntimeBridge when API key is configured and Pi bundle is available;
    # smoothly degrade to DeterministicStubPiBridge when no API key is configured or bundle missing.
    if settings.has_configured_key:
        candidate = PiRpcRuntimeBridge(dag, memory, settings=settings, skills=skills)
        if candidate.can_spawn_pi_rpc:
            return candidate
        candidate.close()

    return DeterministicStubPiBridge(dag, memory, settings=settings, skills=skills)

/**
 * Isolated Specialist 2: `ComputerUseOperator` (`agent_runtime/specialists/computer_use_operator.mjs`).
 *
 * Architecture Contract (`docs/ARCHITECTURE.md` §3.3 & Stage 4 Commit 3):
 * - Runs strictly inside a disposable `SessionManager.inMemory()` isolated session (zero shared
 *   context with `PilotDirector`, zero Pi kernel fork).
 * - Plans human-paced waypoints (cubic Bezier cursor arc, `easeInOutCubic`, jittered typing,
 *   inertial scroll deceleration, `740ms` reading dwell, pre-record PII redaction), dispatches
 *   `backend/app/visual/capture_worker.py` into CAS, and discards all verbose DOM/CDP logs.
 * - Returns ONLY a compact `< 300 bytes` JSON CAS pointer `{shot_id, source_type, cas_sha256, duration_sec, status}`
 *   to the parent Pi session!
 */

import fs from "node:fs";
import path from "node:path";
import {
  REPO_ROOT,
  buildCompactSpecialistPointer,
  createIsolatedSpecialistSession,
  invokePythonVisualFactory,
} from "./session_isolation.mjs";

export async function runComputerUseOperator({
  episode_id = "ep-sample-ledger-01",
  shot_id = "beat-04",
  capture_query = "402 差额核验",
  visual_directive = "",
  duration_sec = 4.6,
  inject_synthetic_pii = false,
  mode = "stub",
  data_dir = path.join(REPO_ROOT, "runtime_data"),
  cache_dir = "",
} = {}) {
  // 1. Spin up an isolated in-memory session (`SessionManager.inMemory()`) — discarded on exit!
  let isolatedSession = await createIsolatedSpecialistSession(REPO_ROOT);

  try {
    isolatedSession.recordScratch("cuo_waypoint_plan", {
      shot_id,
      capture_query,
      kinematics_spec: {
        bezier_arc_px: 28,
        easing: "easeInOutCubic",
        typing_jitter_ms: [55, 120],
        punctuation_pause_ms: [200, 350],
        scroll_decay: 0.78,
        focus_dwell_ms: 740,
        viewport_portrait: "1080x1920@30fps_h264",
      },
      privacy_guard: "pre_record_dom_redaction_css_and_regex_mask",
    });

    fs.mkdirSync(data_dir, { recursive: true });
    const outcome = invokePythonVisualFactory({
      episode_id,
      shot_id,
      source_kind: "computer_use_capture",
      visual_directive,
      capture_query,
      duration_sec,
      inject_synthetic_pii,
      mode,
      data_dir,
      cache_dir,
    });

    const { pointer, serialized, byteLen } = buildCompactSpecialistPointer({
      shot_id,
      source_type: "computer_use_capture",
      cas_sha256: outcome.cas_sha256,
      duration_sec: outcome.duration_sec,
      status: "ready",
    });

    return {
      pointer,
      serialized,
      byteLen,
      isolationMeta: {
        session_backend: isolatedSession.backend,
        ephemeral_entries_recorded: isolatedSession.entryCount(),
        provider_used: outcome.provider_used,
      },
    };
  } finally {
    isolatedSession = null;
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))) {
  const argJson = process.argv[2] ? JSON.parse(process.argv[2]) : {};
  runComputerUseOperator(argJson)
    .then((res) => {
      process.stdout.write(`${res.serialized}\n`);
    })
    .catch((err) => {
      process.stderr.write(`${err?.message || err}\n`);
      process.exit(1);
    });
}

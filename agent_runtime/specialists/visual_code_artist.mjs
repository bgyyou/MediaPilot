/**
 * Isolated Specialist 1: `VisualCodeArtist` (`agent_runtime/specialists/visual_code_artist.mjs`).
 *
 * Architecture Contract (`docs/ARCHITECTURE.md` §3.3 & Stage 4 Commit 3):
 * - Runs strictly inside a disposable `SessionManager.inMemory()` isolated session (zero shared
 *   messages with `PilotDirector`, zero Pi kernel fork).
 * - Drafts & validates multi-KB 9:16 HyperFrames composition HTML + triggers deterministic render,
 *   offloading ALL HTML/logs/frames to CAS/disk.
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

const VALID_TEMPLATES = new Set([
  "ledger_comparison_split",
  "depth_parallax_receipt_reveal",
  "kinetic_proof_verdict_slate",
]);

function chooseTemplate(params) {
  const explicit = String(params?.template_id || "").trim();
  if (VALID_TEMPLATES.has(explicit)) {
    return explicit;
  }
  const hint = `${params?.visual_directive || ""} ${params?.spoken_text || ""}`;
  if (hint.includes("走纸") || hint.includes("深夜") || hint.includes("流水")) {
    return "depth_parallax_receipt_reveal";
  }
  if (hint.includes("收尾") || hint.includes("定格") || hint.includes("白跑")) {
    return "kinetic_proof_verdict_slate";
  }
  return "ledger_comparison_split";
}

export async function runVisualCodeArtist({
  episode_id = "ep-sample-ledger-01",
  shot_id = "beat-02",
  source_type = "hyperframes_motion",
  template_id = null,
  visual_directive = "",
  spoken_text = "",
  duration_sec = 4.2,
  mode = "stub",
  data_dir = path.join(REPO_ROOT, "runtime_data"),
  cache_dir = "",
} = {}) {
  // 1. Spin up an isolated in-memory session (`SessionManager.inMemory()`) — discarded on exit!
  let isolatedSession = await createIsolatedSpecialistSession(REPO_ROOT);
  const resolvedTemplate =
    source_type === "hyperframes_motion" ? chooseTemplate({ template_id, visual_directive, spoken_text }) : null;

  try {
    // Large multi-KB choreography plan & HTML stay strictly inside the ephemeral session / CAS disk
    isolatedSession.recordScratch("vca_choreography_draft", {
      shot_id,
      source_type,
      template_id: resolvedTemplate,
      design_tokens: {
        canvas: "#0A0A09",
        ink: "#F2EFE9",
        signal_rec: "#D9381E",
        max_vermilion_ratio: 0.02,
      },
      layers: [
        "Layer 1: Editorial real plate backdrop w/ seek-safe Ken Burns scale/pan",
        "Layer 2: 1200px 3D perspective midground ledger / shader sweep / parallax seal",
        "Layer 3: Safe-zone kinetic typography & lower-third spoken caption band",
      ],
      draft_note: "Large HTML & render logs offloaded strictly to runtime_data/cas/visual_src/ and visual/",
    });

    fs.mkdirSync(data_dir, { recursive: true });
    const outcome = invokePythonVisualFactory({
      episode_id,
      shot_id,
      source_kind: source_type,
      template_id: resolvedTemplate,
      visual_directive,
      duration_sec,
      mode,
      data_dir,
      cache_dir,
    });

    // Build and verify `< 300 bytes` pointer payload before returning to parent Pi session
    const { pointer, serialized, byteLen } = buildCompactSpecialistPointer({
      shot_id,
      source_type,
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
        comp_html_sha256: outcome.comp_html_sha256 || null,
        provider_used: outcome.provider_used,
      },
    };
  } finally {
    // Explicitly release isolated session reference so specialist scratch is GC'd
    isolatedSession = null;
  }
}

// CLI entry point for standalone `node agent_runtime/specialists/visual_code_artist.mjs '<json>'`
if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))) {
  const argJson = process.argv[2] ? JSON.parse(process.argv[2]) : {};
  runVisualCodeArtist(argJson)
    .then((res) => {
      process.stdout.write(`${res.serialized}\n`);
    })
    .catch((err) => {
      process.stderr.write(`${err?.message || err}\n`);
      process.exit(1);
    });
}

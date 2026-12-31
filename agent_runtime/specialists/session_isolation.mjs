/**
 * Ephemeral In-Memory Specialist Session Isolation (`agent_runtime/specialists/session_isolation.mjs`).
 *
 * Uses `@earendil-works/pi-coding-agent` `SessionManager.inMemory()` when installed (zero Pi kernel fork)
 * so specialist subagents (`VisualCodeArtist`, `ComputerUseOperator`) execute in a disposable, isolated
 * memory space with ZERO shared conversation entries with `PilotDirector`, returning strictly `< 300 bytes`
 * CAS pointer JSON payloads.
 */

import { execSync, spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const REPO_ROOT = path.resolve(__dirname, "..", "..");
export const SPECIALIST_POINTER_MAX_BYTES = 300;

let cachedPiSessionManagerClass = undefined;

async function resolvePiSessionManagerClass() {
  if (cachedPiSessionManagerClass !== undefined) {
    return cachedPiSessionManagerClass;
  }

  const candidates = [
    path.join(
      REPO_ROOT,
      "agent_runtime",
      "node_modules",
      "@earendil-works",
      "pi-coding-agent",
      "dist",
      "core",
      "session-manager.js"
    ),
    path.join(
      REPO_ROOT,
      "agent_runtime",
      "node_modules",
      "@earendil-works",
      "pi-coding-agent",
      "dist",
      "index.js"
    ),
  ];

  try {
    const globalRoot = execSync("npm root -g", {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    if (globalRoot) {
      candidates.push(
        path.join(
          globalRoot,
          "@earendil-works",
          "pi-coding-agent",
          "dist",
          "core",
          "session-manager.js"
        ),
        path.join(globalRoot, "@earendil-works", "pi-coding-agent", "dist", "index.js")
      );
    }
  } catch {
    // Optional global npm lookup
  }

  for (const cand of candidates) {
    if (!fs.existsSync(cand)) continue;
    try {
      const mod = await import(pathToFileURL(cand).href);
      if (mod?.SessionManager && typeof mod.SessionManager.inMemory === "function") {
        cachedPiSessionManagerClass = mod.SessionManager;
        return cachedPiSessionManagerClass;
      }
    } catch {
      // Continue trying next entry point
    }
  }

  cachedPiSessionManagerClass = null;
  return null;
}

class FallbackInMemorySessionManager {
  constructor() {
    this._entries = [];
    this.isInMemory = true;
    this.provider = "isolated_ephemeral_fallback";
  }

  appendCustomEntry(customType, data) {
    const id = `mem_${String(this._entries.length + 1).padStart(4, "0")}`;
    this._entries.push({ id, type: "custom", customType, data });
    return id;
  }

  getEntries() {
    return [...this._entries];
  }

  clear() {
    this._entries.length = 0;
  }
}

/**
 * Create a fresh, isolated in-memory specialist session (`SessionManager.inMemory()`).
 */
export async function createIsolatedSpecialistSession(cwd = REPO_ROOT) {
  const PiSessionManager = await resolvePiSessionManagerClass();
  if (PiSessionManager) {
    const sm = PiSessionManager.inMemory(cwd);
    return {
      backend: "pi_session_manager_in_memory",
      sessionManager: sm,
      recordScratch(customType, data) {
        if (typeof sm.appendCustomEntry === "function") {
          return sm.appendCustomEntry(customType, data);
        }
        return null;
      },
      entryCount() {
        return typeof sm.getEntries === "function" ? sm.getEntries().length : 0;
      },
    };
  }

  const fallback = new FallbackInMemorySessionManager();
  return {
    backend: "ephemeral_in_memory_fallback",
    sessionManager: fallback,
    recordScratch(customType, data) {
      return fallback.appendCustomEntry(customType, data);
    },
    entryCount() {
      return fallback.getEntries().length;
    },
  };
}

/**
 * Enforce strict `< 300 bytes` CAS pointer contract with zero raw HTML/CSS/log leakage.
 */
export function buildCompactSpecialistPointer({
  shot_id,
  source_type,
  cas_sha256,
  duration_sec,
  status = "ready",
}) {
  const pointer = {
    shot_id: String(shot_id || "beat-01").slice(0, 24),
    source_type: String(source_type || "hyperframes_motion").slice(0, 32),
    cas_sha256: String(cas_sha256 || "").trim().toLowerCase(),
    duration_sec: Number(Number(duration_sec || 4.0).toFixed(2)),
    status: String(status || "ready").slice(0, 16),
  };
  const serialized = JSON.stringify(pointer);
  const byteLen = Buffer.byteLength(serialized, "utf8");
  if (byteLen >= SPECIALIST_POINTER_MAX_BYTES) {
    throw new Error(
      `Specialist pointer exceeded ${SPECIALIST_POINTER_MAX_BYTES} bytes (got ${byteLen})`
    );
  }
  return { pointer, serialized, byteLen };
}

function resolvePythonBin() {
  const configured = (process.env.MEDIAPILOT_PYTHON_BIN || "").trim();
  if (configured) {
    return configured;
  }
  const candidates =
    process.platform === "win32" ? ["python", "python3"] : ["python3", "python"];
  for (const cand of candidates) {
    const probe = spawnSync(cand, ["--version"], {
      stdio: "ignore",
      timeout: 5000,
    });
    if (probe.status === 0) {
      return cand;
    }
  }
  return candidates[0];
}

/**
 * Invoke Python `VisualAssetFactory` in a clean child process so heavy HTML/FFmpeg/CDP outputs stay on disk/CAS.
 */
export function invokePythonVisualFactory(pyPayload, envOverrides = {}) {
  const pyBin = resolvePythonBin();
  const inlinePy = [
    "import json, os, sys",
    "from pathlib import Path",
    "from dataclasses import replace",
    "sys.path.insert(0, str(Path.cwd() / 'backend'))",
    "from app.config import Settings",
    "from app.core.state_dag import EpisodeDAGStore",
    "from app.visual.factory import VisualAssetFactory, VisualSourceSpec, BeatVisualRenderRequest",
    "req = json.loads(sys.argv[1])",
    "data_dir = Path(req['data_dir']).resolve()",
    "cache_raw = req.get('cache_dir') or os.environ.get('MEDIAPILOT_CACHE_DIR', '')",
    "base = Settings.from_env() if req.get('mode') == 'live' else Settings(offline_mode=True, allow_live_network_llm=False)",
    "settings = replace(base, data_dir=data_dir, cache_dir_override=Path(cache_raw).resolve() if cache_raw else base.cache_dir_override, offline_mode=(req.get('mode') == 'stub'), allow_live_network_llm=(req.get('mode') == 'live'))",
    "dag = EpisodeDAGStore(settings.cas_dir, settings.episodes_dir)",
    "factory = VisualAssetFactory(settings=settings, dag_store=dag)",
    "ep_id = req.get('episode_id')",
    "beat_id = req.get('shot_id') or req.get('beat_id') or 'beat-01'",
    "has_ep = bool(ep_id and (settings.episodes_dir / f'{ep_id}.revisions.json').is_file())",
    "if has_ep:",
    "    ep, _ = dag.get_episode(ep_id)",
    "    has_beat = any(b.beat_id == beat_id for b in ep.beats)",
    "else:",
    "    has_beat = False",
    "if has_ep and has_beat:",
    "    res = factory.render_beat_visual(ep_id, beat_id, BeatVisualRenderRequest(source_kind=req['source_kind'], template_id=req.get('template_id') or None, visual_directive=req.get('visual_directive') or None, capture_query=req.get('capture_query') or '402 差额核验', mode=req.get('mode') or 'stub'))",
    "    out = res.outcome",
    "else:",
    "    out = factory.build_visual_asset_to_cas(spec=VisualSourceSpec(source_kind=req['source_kind'], template_id=req.get('template_id'), visual_directive=req.get('visual_directive', ''), target_duration_sec=float(req.get('duration_sec', 4.0)), capture_query=req.get('capture_query', '402 差额核验'), inject_synthetic_pii_for_audit=bool(req.get('inject_synthetic_pii', False)), mode=req.get('mode', 'stub')))",
    "print(json.dumps({'cas_sha256': out.cas_sha256, 'duration_sec': out.duration_sec, 'comp_html_sha256': out.comp_html_sha256, 'provider_used': out.provider_used}))",
  ].join("\n");

  const res = spawnSync(pyBin, ["-c", inlinePy, JSON.stringify(pyPayload)], {
    cwd: REPO_ROOT,
    encoding: "utf8",
    timeout: 210000,
    env: {
      ...process.env,
      ...envOverrides,
    },
  });

  if (res.status !== 0) {
    throw new Error(
      `VisualAssetFactory subprocess failed (rc=${res.status}): ${(res.stderr || res.stdout || "").slice(-400)}`
    );
  }
  const lines = String(res.stdout || "")
    .trim()
    .split(/\r?\n/)
    .filter(Boolean);
  return JSON.parse(lines[lines.length - 1]);
}

/**
 * MediaPilot Zero-Fork Pi Extension (`agent_runtime/extensions/mediapilot.mjs`).
 *
 * Implements Stage 1 architecture contracts without modifying Pi core source:
 * 1. Registers the 6 deterministic MediaPilot domain tools via `pi.registerTool()`
 *    in sorted alphabetical order so tool schemas stay byte-identical across turns.
 * 2. Lazy-loads domain expert skills via `load_skill` strictly as trailing tool
 *    results (NEVER mutating System Prompt / frozen KV-cache prefix).
 * 3. `context` (`transformContext`) hook prunes large toolResult payloads older
 *    than 6 user turns into compact 1-line pointers.
 * 4. `tool_result` hook offloads > 4 KB tool outputs into SHA-256 CAS blobs under
 *    `runtime_data/cas/` and leaves a < 300-byte pointer in conversation history.
 * 5. `session_before_compact` hook preserves MediaPilot episode/revision anchors
 *    while delegating summarization to Pi's native Compaction engine.
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { runComputerUseOperator } from "../specialists/computer_use_operator.mjs";
import { runRuthlessCritic } from "../specialists/ruthless_critic.mjs";
import { runVisualCodeArtist } from "../specialists/visual_code_artist.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..", "..");

export const CAS_OFFLOAD_THRESHOLD_BYTES = 4096;
export const POINTER_MAX_BYTES = 300;
export const STALE_TURN_THRESHOLD = 6;
export const STALE_TOOL_MIN_BYTES = 512;

const STATIC_SYSTEM_PREAMBLE = [
  "MediaPilot Director Runtime Contract v2.0 (KV-Cache Frozen Prefix)",
  "Aesthetic Constitution: A24 darkroom warm obsidian #0A0A09, archival ivory #F4F1EA, REC vermilion #D9381E (<2%), zero emojis, zero neon gradients, zero engineering jargon on main stage.",
  "Blast Radius Policy: Tier 1 silent direct edit (<2s local micro-edit), Tier 2 2-3 fork option cards (creative choices), Tier 3 1-sentence human confirmation with estimated seconds (screen capture, AI video, multi-beat/full-episode operations).",
  "Context Engineering Rule: Never request system prompt mutations; load specialist instructions on demand via load_skill() at conversation tail.",
].join("\n");

function resolveDataDir(cwd = REPO_ROOT) {
  const raw = (process.env.MEDIAPILOT_DATA_DIR || "").trim();
  if (raw) {
    return path.isAbsolute(raw) ? raw : path.resolve(cwd, raw);
  }
  return path.resolve(REPO_ROOT, "runtime_data");
}

function resolvePacksDir(dataDir, cwd = REPO_ROOT) {
  const kbOverride = (process.env.MEDIAPILOT_KNOWLEDGE_DIR || "").trim();
  if (kbOverride) {
    const absKb = path.isAbsolute(kbOverride) ? kbOverride : path.resolve(cwd, kbOverride);
    if (
      path.basename(absKb) === "domain_packs" ||
      fs.existsSync(path.join(absKb, "fde_enterprise", "pack.json"))
    ) {
      return absKb;
    }
    return path.join(absKb, "packs");
  }
  return path.join(dataDir, "knowledge", "packs");
}

const POSITIVE_KNOWLEDGE_CATEGORIES = [
  "viral_scripts",
  "boss_quotes",
  "delivery_ledger",
  "visual_rhythm_dna",
];

const BUILTIN_COMPLIANCE_REDLINES = [
  { term: "加我微信", category: "platform_redirect", label: "容易限流", replacement: "看主页公开案例" },
  { term: "加微信", category: "platform_redirect", label: "容易限流", replacement: "看主页公开案例" },
  { term: "薇信", category: "platform_redirect", label: "容易限流", replacement: "聊天记录" },
  { term: "私信领", category: "platform_redirect", label: "容易限流", replacement: "参考台面核对表" },
  { term: "私信发微信号", category: "platform_redirect", label: "容易限流", replacement: "对照公开样表自查" },
  { term: "扫码进微信群", category: "platform_redirect", label: "容易限流", replacement: "结合业务单据核对" },
  { term: "评论区扣1", category: "platform_redirect", label: "容易限流", replacement: "先把自家账单理顺" },
  { term: "全网第一", category: "ad_law_absolute", label: "夸大违规", replacement: "一线驻场实测" },
  { term: "全国第一", category: "ad_law_absolute", label: "夸大违规", replacement: "多厂驻场验证" },
  { term: "全网最低", category: "ad_law_absolute", label: "夸大违规", replacement: "成本账透明可核" },
  { term: "100%有效", category: "ad_law_absolute", label: "夸大承诺", replacement: "经驻场实测可复现" },
  { term: "百分百有效", category: "ad_law_absolute", label: "夸大承诺", replacement: "经驻场实测可复现" },
  { term: "100%零差错", category: "ad_law_absolute", label: "夸大承诺", replacement: "异常标红交主管复核" },
  { term: "免人工复核", category: "ad_law_absolute", label: "夸大承诺", replacement: "保留人工主管终审签字" },
  { term: "绝对保底", category: "ad_law_absolute", label: "夸大承诺", replacement: "在真实业务边界内核算" },
  { term: "百分百保底", category: "ad_law_absolute", label: "夸大承诺", replacement: "在真实业务边界内核算" },
  { term: "稳赚不赔", category: "financial_regulatory", label: "合规高压", replacement: "把投入和损耗账算清楚" },
  { term: "保本保收益", category: "financial_regulatory", label: "合规高压", replacement: "区分保证现金价值与非保证分红口径" },
  { term: "保本高息", category: "financial_regulatory", label: "合规高压", replacement: "按官方产品册披露保证与非保证结构" },
  { term: "稳赚高息", category: "financial_regulatory", label: "合规高压", replacement: "过往分红实现率不代表未来表现" },
  { term: "保证百分百实现分红", category: "financial_regulatory", label: "合规高压", replacement: "历史分红实现率公开可查，不构成未来保证" },
  { term: "签单返佣", category: "financial_regulatory", label: "合规高压", replacement: "提供合规条款对比与理赔流程梳理" },
  { term: "返还保费", category: "financial_regulatory", label: "合规高压", replacement: "依约履行保单保障条款" },
];

function buildMinimalWav48kMono(durationSec = 1.6) {
  const sampleRate = 48000;
  const numSamples = Math.max(480, Math.round(durationSec * sampleRate));
  const pcmBytes = numSamples * 2;
  const buf = Buffer.alloc(44 + pcmBytes);
  buf.write("RIFF", 0, "ascii");
  buf.writeUInt32LE(36 + pcmBytes, 4);
  buf.write("WAVE", 8, "ascii");
  buf.write("fmt ", 12, "ascii");
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(1, 22); // Mono
  buf.writeUInt32LE(sampleRate, 24);
  buf.writeUInt32LE(sampleRate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36, "ascii");
  buf.writeUInt32LE(pcmBytes, 40);
  for (let i = 0; i < numSamples; i += 1) {
    const t = i / sampleRate;
    const sample = Math.round(Math.sin(2 * Math.PI * 145 * t) * 4200 + ((i % 2 === 0 ? 1 : -1) * 58));
    buf.writeInt16LE(sample, 44 + i * 2);
  }
  return buf;
}

function cjkBigramsAndTerms(text) {
  const low = String(text || "").toLowerCase();
  const terms = new Set();
  const cjkRuns = low.match(/[\u4e00-\u9fff]{2,}/g) || [];
  for (const run of cjkRuns) {
    for (let i = 0; i < run.length - 1; i += 1) {
      terms.add(run.slice(i, i + 2));
    }
  }
  const asciiWords = low.match(/[a-z0-9_]{2,}/g) || [];
  for (const w of asciiWords) {
    terms.add(w);
  }
  return [...terms];
}

function readPackDocuments(packsDir, packId, categories) {
  const safePack = String(packId || "fde_enterprise").trim();
  const docs = [];
  for (const cat of categories) {
    const catDir = path.join(packsDir, safePack, cat);
    if (!fs.existsSync(catDir)) continue;
    for (const entry of fs.readdirSync(catDir).sort()) {
      if (!entry.endsWith(".json")) continue;
      const fullPath = path.join(catDir, entry);
      try {
        const parsed = JSON.parse(fs.readFileSync(fullPath, "utf8"));
        if (parsed && parsed.pack_id === safePack && parsed.category === cat) {
          docs.push(parsed);
        }
      } catch {
        // Ignore malformed files
      }
    }
  }
  return docs;
}

function canonicalJson(value) {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  }
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalJson(value[k])}`).join(",")}}`;
}

function sha256Hex(text) {
  return crypto.createHash("sha256").update(text, "utf8").digest("hex");
}

function putCasObject(casDir, payloadObj) {
  fs.mkdirSync(casDir, { recursive: true });
  const serialized = canonicalJson(payloadObj);
  const digest = sha256Hex(serialized);
  const blobPath = path.join(casDir, `${digest}.json`);
  if (!fs.existsSync(blobPath)) {
    fs.writeFileSync(blobPath, serialized, "utf8");
  }
  return digest;
}

function getCasObject(casDir, digest) {
  const blobPath = path.join(casDir, `${digest}.json`);
  if (!fs.existsSync(blobPath)) {
    throw new Error(`CAS blob not found: ${digest}`);
  }
  return JSON.parse(fs.readFileSync(blobPath, "utf8"));
}

function loadSkillsCatalog() {
  const candidates = [
    path.join(REPO_ROOT, "backend", "app", "skills", "catalog.json"),
    path.join(__dirname, "skills_catalog.json"),
  ];
  for (const filePath of candidates) {
    if (fs.existsSync(filePath)) {
      return JSON.parse(fs.readFileSync(filePath, "utf8"));
    }
  }
  return [];
}

export function resolveSkillFromCatalog(skillIdOrQuery) {
  const catalog = loadSkillsCatalog();
  const needle = String(skillIdOrQuery || "").trim().toLowerCase();
  const exact = catalog.find((s) => String(s.skill_id).toLowerCase() === needle);
  if (exact) {
    return exact;
  }
  const byTrigger = catalog.find((s) =>
    Array.isArray(s.triggers) && s.triggers.some((t) => needle.includes(String(t).toLowerCase()))
  );
  return byTrigger || null;
}

function extractTextFromContent(content) {
  if (typeof content === "string") {
    return content;
  }
  if (!Array.isArray(content)) {
    return canonicalJson(content ?? "");
  }
  return content
    .map((part) => {
      if (part && typeof part === "object" && typeof part.text === "string") {
        return part.text;
      }
      return canonicalJson(part);
    })
    .join("\n");
}

/**
 * Offload tool outputs larger than 4 KB into SHA-256 CAS and return a < 300B pointer.
 */
export function offloadLargeToolResult(event, casDir) {
  const rawText = extractTextFromContent(event.content);
  const totalBytes = Buffer.byteLength(rawText, "utf8");
  if (totalBytes <= CAS_OFFLOAD_THRESHOLD_BYTES) {
    return undefined;
  }

  const toolKind = String(event.toolName || "tool_output").slice(0, 36);
  const digest = putCasObject(casDir, {
    kind: toolKind,
    toolCallId: event.toolCallId || null,
    bytes: totalBytes,
    content: event.content,
  });

  const pointerObj = {
    cas_ref: `sha256:${digest}`,
    kind: toolKind,
    bytes: totalBytes,
    summary: `${toolKind} output offloaded to CAS`,
  };
  let pointerText = JSON.stringify(pointerObj);
  if (Buffer.byteLength(pointerText, "utf8") >= POINTER_MAX_BYTES) {
    pointerText = JSON.stringify({
      cas_ref: `sha256:${digest}`,
      kind: toolKind.slice(0, 20),
      bytes: totalBytes,
      summary: "CAS offloaded",
    });
  }

  return {
    content: [{ type: "text", text: pointerText }],
    details: {
      ...(event.details && typeof event.details === "object" ? event.details : {}),
      cas_offloaded: true,
      cas_ref: `sha256:${digest}`,
      original_bytes: totalBytes,
    },
  };
}

/**
 * Prune toolResult messages older than 6 user turns whose payload exceeds 512 bytes.
 */
export function pruneStaleToolResults(
  messages,
  turnThreshold = STALE_TURN_THRESHOLD,
  minBytes = STALE_TOOL_MIN_BYTES
) {
  if (!Array.isArray(messages) || messages.length === 0) {
    return [];
  }

  const turnAgeByIndex = new Array(messages.length).fill(0);
  let userTurnsSeen = 0;
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    turnAgeByIndex[i] = userTurnsSeen;
    if (messages[i] && messages[i].role === "user") {
      userTurnsSeen += 1;
    }
  }

  return messages.map((msg, idx) => {
    if (!msg || msg.role !== "toolResult") {
      return msg;
    }
    const newerTurnsAfter = turnAgeByIndex[idx];
    if (newerTurnsAfter < turnThreshold) {
      return msg;
    }
    const text = extractTextFromContent(msg.content);
    const bytes = Buffer.byteLength(text, "utf8");
    if (bytes <= minBytes) {
      return msg;
    }
    const toolName = String(msg.toolName || "tool").slice(0, 32);
    const prunedNote = `[pruned_stale_tool_result tool=${toolName} turns_ago=${newerTurnsAfter} bytes=${bytes}; re-query get_episode_pointer if needed]`;
    return {
      ...msg,
      content: [{ type: "text", text: prunedNote }],
    };
  });
}

function readFrozenPilotSoul(dataDir) {
  const soulPath = path.join(dataDir, "memory", "PILOT_SOUL.md");
  if (fs.existsSync(soulPath)) {
    return fs.readFileSync(soulPath, "utf8").trim();
  }
  return "# PILOT SOUL\n- Speak plain small-business owner truth grounded in verifiable ledger facts.";
}

export const MEDIA_PILOT_TOOL_SPECS = [
  {
    name: "capture_real_demo",
    label: "Capture Real Human-Paced Demo",
    description:
      "Dispatch isolated ComputerUseOperator session (`SessionManager.inMemory()`) to record a 1080x1920@30fps H.264 human-paced browser/ledger walkthrough with pre-record privacy redaction, returning a < 300B CAS pointer.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-04).",
        },
        capture_query: {
          type: "string",
          description: "Optional filter/search text typed with human jitter during walkthrough.",
        },
        duration_sec: {
          type: "number",
          description: "Target shot duration in seconds (default 4.6).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        mode: {
          type: "string",
          description: "Execution mode: auto, live, or stub.",
        },
      },
      required: ["episode_id", "beat_id"],
    },
  },
  {
    name: "distill_taste_rule",
    label: "Distill Taste Rule",
    description:
      "Distill a dated one-line creator preference or undo correction rule into TASTE_MEMORY.md and append an audit entry to FLIGHT_LOG.md.",
    parameters: {
      type: "object",
      properties: {
        episode_id: {
          type: "string",
          description: "Optional episode identifier associated with the correction.",
        },
        summary: {
          type: "string",
          description: "Human-readable summary for FLIGHT_LOG.md audit history.",
        },
        taste_rule: {
          type: "string",
          description: "Concise creator taste preference rule to persist in TASTE_MEMORY.md.",
        },
      },
      required: ["summary", "taste_rule"],
    },
  },
  {
    name: "generate_topic_slates",
    label: "Generate Topic Slates",
    description:
      "Generate up to 3 Domain-Pack-isolated shoot-ready topic slates grounded in viral_scripts, boss_quotes, and delivery_ledger boundaries with zero risk_blacklist violations.",
    parameters: {
      type: "object",
      properties: {
        count: {
          type: "integer",
          description: "Number of topic slates to generate (1 to 3, default 3).",
        },
        pack_id: {
          type: "string",
          description: "Active Domain Pack identifier (default fde_enterprise; or fde_frontier_ai_pm).",
        },
        seed_topic: {
          type: "string",
          description: "Optional one-sentence creator pain point or industry prompt.",
        },
      },
      required: [],
    },
  },
  {
    name: "generate_visual_shot",
    label: "Generate Visual Shot",
    description:
      "Dispatch isolated VisualCodeArtist session (`SessionManager.inMemory()`) to author & render a 1080x1920@30fps H.264 visual shot (hyperframes_motion, ai_image_still, ai_video_clip, or user_footage) into CAS, returning a < 300B CAS pointer.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-02).",
        },
        duration_sec: {
          type: "number",
          description: "Target shot duration in seconds (default 4.2).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        mode: {
          type: "string",
          description: "Execution mode: auto, live, or stub.",
        },
        source_type: {
          type: "string",
          description:
            "Visual channel: hyperframes_motion, ai_image_still, ai_video_clip, or user_footage.",
        },
        template_id: {
          type: "string",
          description:
            "Optional HyperFrames 9:16 template (ledger_comparison_split, depth_parallax_receipt_reveal, kinetic_proof_verdict_slate).",
        },
        visual_directive: {
          type: "string",
          description: "Optional plain-spoken visual staging note.",
        },
      },
      required: ["episode_id", "beat_id"],
    },
  },
  {
    name: "get_episode_pointer",
    label: "Get Episode Pointer",
    description:
      "Return the lightweight CAS snapshot pointer, active branch/revision metadata, and beat index for an episode without flooding context.",
    parameters: {
      type: "object",
      properties: {
        episode_id: {
          type: "string",
          description: "Target episode identifier (e.g. ep-sample-ledger-01).",
        },
        include_beats_summary: {
          type: "boolean",
          description: "If true, include per-beat id, timecode, and short spoken preview.",
        },
      },
      required: ["episode_id"],
    },
  },
  {
    name: "load_skill",
    label: "Load Specialist Skill",
    description:
      "Lazy-load an expert MediaPilot Skill prompt fragment as a trailing tool result so the frozen System Prompt KV-cache prefix stays untouched.",
    parameters: {
      type: "object",
      properties: {
        skill_id: {
          type: "string",
          description:
            "Skill identifier to load (owner_plain_speech, cinema_pacing_cadence, a24_visual_slate, authentic_screen_capture, ruthless_critic_audit).",
        },
      },
      required: ["skill_id"],
    },
  },
  {
    name: "propose_script_forks",
    label: "Propose Script Forks",
    description:
      "Propose 2 to 3 concise Tier 2 creative fork options for a beat without mutating the active episode HEAD until the creator selects one.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-02).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        options: {
          type: "array",
          description: "2 to 3 candidate fork cards ({title, preview_text, visual_directive?}).",
          items: {
            type: "object",
            properties: {
              preview_text: { type: "string" },
              title: { type: "string" },
              visual_directive: { type: "string" },
            },
            required: ["title", "preview_text"],
          },
        },
      },
      required: ["episode_id", "beat_id", "options"],
    },
  },
  {
    name: "propose_visual_forks",
    label: "Propose Visual Forks",
    description:
      "Propose 2 to 3 concise Tier 2 visual fork option cards for a beat without mutating the active episode HEAD until the creator selects one.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-02).",
        },
        count: {
          type: "integer",
          description: "Number of visual fork cards to propose (2 or 3, default 2).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
      },
      required: ["episode_id", "beat_id"],
    },
  },
  {
    name: "rollback_episode_or_beat",
    label: "Rollback Episode or Beat",
    description:
      "Roll back either a single beat (preserving trunk conversation) or the full episode to a target CAS revision number.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Optional beat_id for single-beat rollback; omit for full-episode rollback.",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        target_rev: {
          type: "integer",
          description: "1-indexed target revision number (e.g. 1 for REV 01).",
        },
      },
      required: ["episode_id", "target_rev"],
    },
  },
  {
    name: "run_ruthless_critic",
    label: "Run Isolated Ruthless Critic",
    description:
      "Dispatch cold-start isolated RuthlessCritic (`SessionManager.inMemory()`) to audit 5 blocking redlines (risk_blacklist, emoji, black frames/res/fps, loudness/silence, A/V desync), persist full JSON in CAS, and return a < 300B compact pointer.",
    parameters: {
      type: "object",
      properties: {
        beats: {
          type: "array",
          description: "Array of episode beats ({beat_id, scene_index, spoken_text, visual_directive}).",
          items: { type: "object" },
        },
        contact_sheet_path: {
          type: "string",
          description: "Optional path to exported contact sheet PNG.",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        risk_blacklist: {
          type: "array",
          description: "Optional extra Domain Pack risk_blacklist terms.",
          items: { type: "string" },
        },
        telemetry: {
          type: "object",
          description: "Optional export telemetry (width, height, fps, black_frame_segments, lufs, video_duration_sec, audio_duration_sec, silence_dead_zones_count).",
        },
      },
      required: ["episode_id"],
    },
  },
  {
    name: "scan_script_compliance",
    label: "Scan Script Compliance",
    description:
      "Scan spoken script copy against CN Advertising Law, Douyin/WeChat off-platform redirect redlines, and the active Domain Pack risk_blacklist, returning exact character spans and safe replacements.",
    parameters: {
      type: "object",
      properties: {
        episode_id: {
          type: "string",
          description: "Optional episode identifier to scan all beats when text is omitted.",
        },
        pack_id: {
          type: "string",
          description: "Active Domain Pack identifier (e.g. fde_enterprise or hk_insurance).",
        },
        text: {
          type: "string",
          description: "Candidate spoken script text to scan.",
        },
      },
      required: [],
    },
  },
  {
    name: "search_knowledge",
    label: "Search Knowledge Vault",
    description:
      "Search the active Domain Pack knowledge vault (strictly isolated by pack_id and excluding risk_blacklist negative samples unless explicitly requested) and hydrate Top-K (<=3) 100% untruncated Parent documents.",
    parameters: {
      type: "object",
      properties: {
        categories: {
          type: "array",
          description:
            "Optional category filter subset of [viral_scripts, boss_quotes, delivery_ledger, visual_rhythm_dna, risk_blacklist]. Defaults to positive creative categories only.",
          items: { type: "string" },
        },
        pack_id: {
          type: "string",
          description: "Active Domain Pack identifier (default fde_enterprise).",
        },
        query: {
          type: "string",
          description: "Thematic pain-point, hook structure, or delivery boundary query.",
        },
        top_k: {
          type: "integer",
          description: "Maximum untruncated Parent documents to hydrate (1 to 3, default 3).",
        },
      },
      required: ["query"],
    },
  },
  {
    name: "synthesize_beat_voice",
    label: "Synthesize Beat Voice Capsule",
    description:
      "Synthesize or hit SHA-256 CAS audio cache (`runtime_data/cas/audio/<sha256>.wav`) for a beat voice capsule (-14.0 LUFS, 48kHz Mono, room-tone breath pauses) and return a lightweight CAS pointer.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-02).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        provider_tier: {
          type: "string",
          description: "Voice tier: auto, prod_cloud, free_zerogpu, draft_edge, or stub_pcm.",
        },
        spoken_text: {
          type: "string",
          description: "Optional explicit spoken text override when episode is not yet persisted on disk.",
        },
        tone_tag: {
          type: "string",
          description: "Human voice mood tag (e.g. 平实算账, 冷静复盘, 略带无奈, 干脆收尾).",
        },
        voice_id: {
          type: "string",
          description: "Voice capsule profile identifier (default voice-founder-calm).",
        },
      },
      required: ["episode_id", "beat_id"],
    },
  },
  {
    name: "update_beat_script",
    label: "Update Beat Script",
    description:
      "Apply a low-risk Tier 1 edit to a single beat's spoken script, visual directive, or voice mood and commit a new CAS revision.",
    parameters: {
      type: "object",
      properties: {
        beat_id: {
          type: "string",
          description: "Target beat identifier (e.g. beat-02).",
        },
        episode_id: {
          type: "string",
          description: "Target episode identifier.",
        },
        note: {
          type: "string",
          description: "Short human-readable revision summary.",
        },
        spoken_text: {
          type: "string",
          description: "Updated plain-spoken boss line for this beat.",
        },
        visual_directive: {
          type: "string",
          description: "Optional updated visual directive for this beat.",
        },
        voice_mood: {
          type: "string",
          description: "Optional updated voice delivery mood label.",
        },
      },
      required: ["episode_id", "beat_id"],
    },
  },
].sort((a, b) => a.name.localeCompare(b.name));

export function computeFrozenPrefixHash(soulSnapshot, toolSpecs = MEDIA_PILOT_TOOL_SPECS) {
  const sortedSchemas = [...toolSpecs]
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((spec) => ({
      name: spec.name,
      description: spec.description,
      parameters: spec.parameters,
    }));
  const payload = canonicalJson({
    preamble: STATIC_SYSTEM_PREAMBLE,
    pilot_soul: String(soulSnapshot || "").trim(),
    tools: sortedSchemas,
  });
  return sha256Hex(payload);
}

export default function mediapilotExtension(pi) {
  let frozenSoulSnapshot = "";
  let frozenPrefixSha256 = "";
  let loadedTailSkills = [];
  let activeAnchor = {
    episode_id: null,
    head_rev_id: null,
    rev_label: null,
    branch_id: "main",
  };

  function ensureFrozenPrefixInitialized(cwd) {
    if (!frozenPrefixSha256) {
      const dataDir = resolveDataDir(cwd);
      frozenSoulSnapshot = readFrozenPilotSoul(dataDir);
      frozenPrefixSha256 = computeFrozenPrefixHash(frozenSoulSnapshot, MEDIA_PILOT_TOOL_SPECS);
    }
    return frozenPrefixSha256;
  }

  pi.on("session_start", async (_event, ctx) => {
    loadedTailSkills = [];
    frozenPrefixSha256 = "";
    ensureFrozenPrefixInitialized(ctx?.cwd || REPO_ROOT);
    if (ctx?.sessionManager?.getEntries) {
      for (const entry of ctx.sessionManager.getEntries()) {
        if (entry.type === "custom" && entry.customType === "mp_cas_sync" && entry.data) {
          activeAnchor = {
            episode_id: entry.data.episode_id ?? activeAnchor.episode_id,
            head_rev_id: entry.data.rev_id ?? activeAnchor.head_rev_id,
            rev_label: entry.data.rev_label ?? activeAnchor.rev_label,
            branch_id: entry.data.branch_id ?? activeAnchor.branch_id,
          };
        }
      }
    }
  });

  // 1. Context pruning hook (`transformContext`) — prunes > 6-turn-old large tool results
  pi.on("context", async (event, _ctx) => {
    const pruned = pruneStaleToolResults(event.messages);
    return { messages: pruned };
  });

  // 2. CAS offloading hook (`tool_result`) — offloads > 4 KB outputs to CAS (< 300B pointer)
  pi.on("tool_result", async (event, ctx) => {
    const dataDir = resolveDataDir(ctx?.cwd || REPO_ROOT);
    const casDir = path.join(dataDir, "cas");
    return offloadLargeToolResult(event, casDir);
  });

  // 3. Native Compaction anchor hook (`session_before_compact`)
  pi.on("session_before_compact", async (event, ctx) => {
    const prefixHash = ensureFrozenPrefixInitialized(ctx?.cwd || REPO_ROOT);
    pi.appendEntry("mp_compact_anchor", {
      reason: event?.reason || "threshold",
      episode_id: activeAnchor.episode_id,
      head_rev_id: activeAnchor.head_rev_id,
      rev_label: activeAnchor.rev_label,
      branch_id: activeAnchor.branch_id,
      frozen_prefix_sha256: prefixHash,
      loaded_tail_skills: [...loadedTailSkills],
      timestamp: new Date().toISOString(),
    });
    // Return undefined so Pi's native Compaction executes uninterrupted.
    return undefined;
  });

  // Register the 6 MediaPilot tools in deterministic alphabetical order
  for (const spec of MEDIA_PILOT_TOOL_SPECS) {
    pi.registerTool({
      name: spec.name,
      label: spec.label,
      description: spec.description,
      parameters: spec.parameters,
      async execute(_toolCallId, params, _signal, _onUpdate, ctx) {
        const dataDir = resolveDataDir(ctx?.cwd || REPO_ROOT);
        const prefixHash = ensureFrozenPrefixInitialized(ctx?.cwd || REPO_ROOT);

        if (spec.name === "load_skill") {
          const skill = resolveSkillFromCatalog(params?.skill_id);
          if (!skill) {
            return {
              content: [
                {
                  type: "text",
                  text: JSON.stringify({
                    ok: false,
                    error: `Unknown skill_id: ${params?.skill_id}`,
                  }),
                },
              ],
              details: { ok: false },
            };
          }
          if (!loadedTailSkills.includes(skill.skill_id)) {
            loadedTailSkills.push(skill.skill_id);
          }
          const payload = {
            ok: true,
            delivery: "tail_tool_result",
            frozen_prefix_sha256: prefixHash,
            skill_id: skill.skill_id,
            name: skill.name,
            protocol: skill.protocol,
            token_budget: skill.token_budget,
            expert_prompt: skill.prompt_fragment,
          };
          return {
            content: [{ type: "text", text: JSON.stringify(payload, null, 2) }],
            details: { skill_id: skill.skill_id, frozen_prefix_sha256: prefixHash },
          };
        }

        if (spec.name === "get_episode_pointer") {
          const epId = String(params?.episode_id || "").trim();
          const revFile = path.join(dataDir, "episodes", `${epId}.revisions.json`);
          if (!fs.existsSync(revFile)) {
            return {
              content: [
                {
                  type: "text",
                  text: JSON.stringify({
                    ok: false,
                    episode_id: epId,
                    error: "Episode revision index not found on disk",
                  }),
                },
              ],
              details: { ok: false },
            };
          }
          const revisions = JSON.parse(fs.readFileSync(revFile, "utf8"));
          const headRev = revisions[revisions.length - 1];
          const casSnap = getCasObject(path.join(dataDir, "cas"), headRev.blob_hash);
          const pointer = {
            ok: true,
            episode_id: epId,
            rev_id: headRev.rev_id,
            rev_label: headRev.rev_label,
            branch_id: headRev.branch_id || "main",
            blob_hash: `sha256:${headRev.blob_hash}`,
            beat_count: Array.isArray(casSnap.beats) ? casSnap.beats.length : 0,
          };
          if (params?.include_beats_summary && Array.isArray(casSnap.beats)) {
            pointer.beats = casSnap.beats.map((b) => ({
              beat_id: b.beat_id,
              scene_index: b.scene_index,
              timecode: b.timecode,
              spoken_preview: String(b.spoken_text || "").slice(0, 48),
            }));
          }
          return {
            content: [{ type: "text", text: JSON.stringify(pointer) }],
            details: { rev_id: headRev.rev_id },
          };
        }

        if (spec.name === "update_beat_script") {
          const epId = String(params?.episode_id || "").trim();
          const beatId = String(params?.beat_id || "").trim();
          const revFile = path.join(dataDir, "episodes", `${epId}.revisions.json`);
          if (!fs.existsSync(revFile)) {
            return {
              content: [
                {
                  type: "text",
                  text: JSON.stringify({
                    ok: true,
                    mode: "staged_intent",
                    episode_id: epId,
                    beat_id: beatId,
                    patch: params,
                  }),
                },
              ],
              details: { mode: "staged_intent" },
            };
          }
          const casDir = path.join(dataDir, "cas");
          const revisions = JSON.parse(fs.readFileSync(revFile, "utf8"));
          const prevRev = revisions[revisions.length - 1];
          const snap = getCasObject(casDir, prevRev.blob_hash);
          const updatedBeats = (snap.beats || []).map((beat) => {
            if (beat.beat_id !== beatId) return beat;
            return {
              ...beat,
              ...(params.spoken_text ? { spoken_text: String(params.spoken_text).trim() } : {}),
              ...(params.visual_directive
                ? { visual_directive: String(params.visual_directive).trim() }
                : {}),
              ...(params.voice_mood ? { voice_mood: String(params.voice_mood).trim() } : {}),
            };
          });
          const nextSnap = {
            ...snap,
            beats: updatedBeats,
            updated_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
          };
          const newHash = putCasObject(casDir, nextSnap);
          const nextNum = Number(prevRev.rev_number || revisions.length) + 1;
          const newRev = {
            rev_id: `rev_${String(nextNum).padStart(4, "0")}_${newHash.slice(0, 10)}`,
            rev_number: nextNum,
            rev_label: `REV ${String(nextNum).padStart(2, "0")}`,
            branch_id: prevRev.branch_id || "main",
            parent_rev_id: prevRev.rev_id,
            pi_entry_id: ctx?.sessionManager?.getLeafId?.() || null,
            blob_hash: newHash,
            parent_hash: prevRev.blob_hash,
            summary: params.note ? String(params.note).trim() : `修改 ${beatId}`,
            changed_beat_id: beatId,
            created_at: nextSnap.updated_at,
          };
          revisions.push(newRev);
          fs.writeFileSync(revFile, JSON.stringify(revisions, null, 2), "utf8");
          activeAnchor = {
            episode_id: epId,
            head_rev_id: newRev.rev_id,
            rev_label: newRev.rev_label,
            branch_id: newRev.branch_id,
          };
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  episode_id: epId,
                  beat_id: beatId,
                  rev_id: newRev.rev_id,
                  rev_label: newRev.rev_label,
                  blob_hash: `sha256:${newHash}`,
                }),
              },
            ],
            details: { rev_id: newRev.rev_id },
          };
        }

        if (spec.name === "propose_script_forks") {
          const options = Array.isArray(params?.options) ? params.options.slice(0, 3) : [];
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  execution_tier: "tier2_fork",
                  episode_id: params?.episode_id,
                  beat_id: params?.beat_id,
                  fork_options: options.map((opt, idx) => ({
                    option_id: `opt_${String.fromCharCode(97 + idx)}`,
                    title: opt.title,
                    preview_text: opt.preview_text,
                    visual_directive: opt.visual_directive || null,
                  })),
                }),
              },
            ],
            details: { count: options.length },
          };
        }

        if (spec.name === "rollback_episode_or_beat") {
          const epId = String(params?.episode_id || "").trim();
          const targetRev = Number(params?.target_rev || 1);
          const beatId = params?.beat_id ? String(params.beat_id).trim() : null;
          const scope = beatId ? "beat" : "episode";
          const observation = beatId
            ? `<beat_rollback beat_id="${beatId}" from_rev="REV ${String(targetRev).padStart(2, "0")}" />`
            : `<episode_rollback to_rev="REV ${String(targetRev).padStart(2, "0")}" />`;
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  episode_id: epId,
                  target_rev: targetRev,
                  beat_id: beatId,
                  scope,
                  observation,
                }),
              },
            ],
            details: { scope, target_rev: targetRev },
          };
        }

        if (spec.name === "distill_taste_rule") {
          const memDir = path.join(dataDir, "memory");
          fs.mkdirSync(memDir, { recursive: true });
          const tastePath = path.join(memDir, "TASTE_MEMORY.md");
          const logPath = path.join(memDir, "FLIGHT_LOG.md");
          const dateTag = new Date().toISOString().slice(0, 10);
          const ruleClean = String(params?.taste_rule || "").trim();
          const summaryClean = String(params?.summary || ruleClean).trim();
          const formattedRule = `- [${dateTag}] ${ruleClean}`;

          const existingTaste = fs.existsSync(tastePath)
            ? fs.readFileSync(tastePath, "utf8")
            : "# TASTE MEMORY\n";
          if (ruleClean && !existingTaste.includes(ruleClean)) {
            fs.writeFileSync(
              tastePath,
              `${existingTaste.trimEnd()}\n${formattedRule}\n`,
              "utf8"
            );
          }

          const existingLog = fs.existsSync(logPath)
            ? fs.readFileSync(logPath, "utf8")
            : "# FLIGHT LOG\n";
          const stamp = new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
          const logEntry = `- \`[${stamp}]\` \`[DISTILL]\` ${summaryClean}`;
          fs.writeFileSync(`${logPath}`, `${existingLog.trimEnd()}\n${logEntry}\n`, "utf8");

          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  distilled_rule: formattedRule,
                  files_updated: ["TASTE_MEMORY.md", "FLIGHT_LOG.md"],
                }),
              },
            ],
            details: { distilled_rule: formattedRule },
          };
        }

        if (spec.name === "search_knowledge") {
          const packId = String(params?.pack_id || "fde_enterprise").trim();
          const query = String(params?.query || "").trim();
          const topK = Math.min(3, Math.max(1, Number(params?.top_k || 3)));
          const requestedCats = Array.isArray(params?.categories) && params.categories.length > 0
            ? params.categories.map((c) => String(c).trim())
            : POSITIVE_KNOWLEDGE_CATEGORIES;
          const targetCats =
            requestedCats.length === 1 && requestedCats[0] === "risk_blacklist"
              ? ["risk_blacklist"]
              : requestedCats.filter((c) => POSITIVE_KNOWLEDGE_CATEGORIES.includes(c));
          const packsDir = resolvePacksDir(dataDir, ctx?.cwd || REPO_ROOT);
          const docs = readPackDocuments(
            packsDir,
            packId,
            targetCats.length > 0 ? targetCats : POSITIVE_KNOWLEDGE_CATEGORIES
          );
          const qTerms = cjkBigramsAndTerms(query);
          const scored = docs
            .map((doc) => {
              const hay = `${doc.title || ""}\n${JSON.stringify(doc.structured_meta || {})}\n${doc.full_text || ""}`.toLowerCase();
              let hits = 0;
              for (const t of qTerms) {
                if (hay.includes(t)) hits += 1;
              }
              const rawScore = qTerms.length > 0 ? hits / qTerms.length : 0.1;
              const winScore = Number(doc.win_score ?? 1.0);
              const finalScore = Number(
                (rawScore * (1 + 0.05 * Math.max(-0.8, Math.min(4.0, winScore - 1.0)))).toFixed(4)
              );
              return { doc, hits, rawScore, winScore, finalScore };
            })
            .filter((item) => item.hits > 0 || qTerms.length === 0)
            .sort((a, b) => b.finalScore - a.finalScore || String(a.doc.doc_id).localeCompare(String(b.doc.doc_id)))
            .slice(0, topK);

          const hydratedHits = scored.map(({ doc, rawScore, winScore, finalScore }) => ({
            doc_id: doc.doc_id,
            pack_id: doc.pack_id,
            category: doc.category,
            title: doc.title,
            full_text: doc.full_text,
            char_count: String(doc.full_text || "").length,
            sha256: doc.sha256,
            untruncated_verified:
              sha256Hex(String(doc.full_text || "").replace(/\r\n/g, "\n").trim()) === doc.sha256,
            raw_score: Number(rawScore.toFixed(4)),
            win_score: winScore,
            final_score: finalScore,
          }));

          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  pack_id: packId,
                  query,
                  workspaces: (targetCats.length > 0 ? targetCats : POSITIVE_KNOWLEDGE_CATEGORIES).map(
                    (c) => `${packId}__${c}`
                  ),
                  hits: hydratedHits,
                }),
              },
            ],
            details: { pack_id: packId, hit_count: hydratedHits.length },
          };
        }

        if (spec.name === "generate_topic_slates") {
          const packId = String(params?.pack_id || "fde_enterprise").trim();
          const seedTopic = String(params?.seed_topic || "").trim();
          const count = Math.min(3, Math.max(1, Number(params?.count || 3)));
          const packsDir = resolvePacksDir(dataDir, ctx?.cwd || REPO_ROOT);
          const virals = readPackDocuments(packsDir, packId, ["viral_scripts"]);
          const ledgers = readPackDocuments(packsDir, packId, ["delivery_ledger"]);
          const qTerms = cjkBigramsAndTerms(seedTopic);
          const rankedVirals = [...virals].sort((a, b) => {
            const hayA = `${a.title}\n${a.full_text}`.toLowerCase();
            const hayB = `${b.title}\n${b.full_text}`.toLowerCase();
            const hA = qTerms.reduce((acc, t) => acc + (hayA.includes(t) ? 1 : 0), 0);
            const hB = qTerms.reduce((acc, t) => acc + (hayB.includes(t) ? 1 : 0), 0);
            return hB - hA || Number(b.win_score ?? 1) - Number(a.win_score ?? 1);
          });

          const slates = [];
          for (let i = 0; i < count; i += 1) {
            const ref = rankedVirals[i % Math.max(1, rankedVirals.length)];
            const ledger = ledgers[i % Math.max(1, ledgers.length)];
            const firstSentence = ref
              ? String(ref.full_text || "").split(/[。！？\n]/).find((s) => s.trim().length >= 8) || ref.title
              : seedTopic || `${packId} 真实账本拆解`;
            const ledgerName =
              ledger?.structured_meta?.sku_name ||
              (ledger?.title ? String(ledger.title).split("：").pop() : "交付边界台账");
            slates.push({
              index_code: String(i + 1).padStart(2, "0"),
              pack_id: packId,
              title:
                seedTopic && i === 0 && ref
                  ? `${seedTopic.slice(0, 16)}：${String(ref.title).split("：").pop()}`
                  : ref?.title || `${packId} 选题 ${i + 1}`,
              owner_hook: String(firstSentence).trim(),
              source_material: `${ledgerName} + 同类实录`,
              cited_doc_ids: [ref?.doc_id, ledger?.doc_id].filter(Boolean),
            });
          }

          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  pack_id: packId,
                  seed_topic: seedTopic,
                  slates,
                }),
              },
            ],
            details: { pack_id: packId, count: slates.length },
          };
        }

        if (spec.name === "scan_script_compliance") {
          const packId = String(params?.pack_id || "fde_enterprise").trim();
          const packsDir = resolvePacksDir(dataDir, ctx?.cwd || REPO_ROOT);
          let targetText = params?.text !== undefined ? String(params.text) : "";
          if (!targetText && params?.episode_id) {
            const epId = String(params.episode_id).trim();
            const revFile = path.join(dataDir, "episodes", `${epId}.revisions.json`);
            if (fs.existsSync(revFile)) {
              const revs = JSON.parse(fs.readFileSync(revFile, "utf8"));
              const headSnap = getCasObject(path.join(dataDir, "cas"), revs[revs.length - 1].blob_hash);
              targetText = (headSnap.beats || []).map((b) => b.spoken_text || "").join("\n");
            }
          }

          const ruleMap = new Map();
          for (const r of BUILTIN_COMPLIANCE_REDLINES) {
            ruleMap.set(r.term.toLowerCase(), { ...r, severity: "block" });
          }
          const packRiskDocs = readPackDocuments(packsDir, packId, ["risk_blacklist"]);
          for (const doc of packRiskDocs) {
            const pats = Array.isArray(doc?.structured_meta?.banned_patterns)
              ? doc.structured_meta.banned_patterns
              : [];
            const sev = String(doc?.structured_meta?.severity || "block").toLowerCase() === "warn"
              ? "warn"
              : "block";
            for (const p of pats) {
              const cleanP = String(p || "").trim();
              if (!cleanP) continue;
              const lowKey = cleanP.toLowerCase();
              if (!ruleMap.has(lowKey)) {
                ruleMap.set(lowKey, {
                  term: cleanP,
                  category: packId === "hk_insurance" ? "financial_regulatory" : "pack_risk_blacklist",
                  label: packId === "hk_insurance" ? "合规高压" : "风控红线",
                  replacement: "在真实合规边界内核验",
                  severity: sev,
                });
              }
            }
          }

          const lowHay = targetText.toLowerCase();
          const rawHits = [];
          for (const [lowTerm, rule] of ruleMap.entries()) {
            let fromIdx = 0;
            while (fromIdx < lowHay.length) {
              const hitAt = lowHay.indexOf(lowTerm, fromIdx);
              if (hitAt === -1) break;
              rawHits.push({ start: hitAt, end: hitAt + lowTerm.length, rule });
              fromIdx = hitAt + 1;
            }
          }
          rawHits.sort((a, b) => (b.end - b.start) - (a.end - a.start) || a.start - b.start);
          const occupied = new Uint8Array(targetText.length);
          const accepted = [];
          for (const h of rawHits) {
            let overlap = false;
            for (let i = h.start; i < h.end; i += 1) {
              if (occupied[i]) {
                overlap = true;
                break;
              }
            }
            if (overlap) continue;
            for (let i = h.start; i < h.end; i += 1) occupied[i] = 1;
            accepted.push(h);
          }
          accepted.sort((a, b) => a.start - b.start);

          let patched = "";
          let cursor = 0;
          const isWordChar = (ch) => /[\u4e00-\u9fffA-Za-z0-9]/.test(ch);
          const isCjkChar = (ch) => /[\u4e00-\u9fff]/.test(ch);
          const dedupOverlap = (prefixChunk, rep, followingWindow) => {
            let eff = String(rep || "");
            if (!eff) return { eff, consumed: 0 };
            if (prefixChunk) {
              const maxP = Math.min(prefixChunk.length, eff.length - 1);
              for (let p = maxP; p >= 2; p -= 1) {
                const cand = eff.slice(0, p);
                if (prefixChunk.endsWith(cand) && [...cand].every(isWordChar)) {
                  eff = eff.slice(p);
                  break;
                }
              }
            }
            if (!eff || !followingWindow) return { eff, consumed: 0 };
            const maxK = Math.min(eff.length, followingWindow.length);
            for (let k = maxK; k >= 1; k -= 1) {
              const cand = followingWindow.slice(0, k);
              if (!eff.endsWith(cand) || ![...cand].every(isWordChar)) continue;
              if (k >= 2) {
                if (/^[A-Za-z0-9]+$/.test(cand) && k < followingWindow.length && /[A-Za-z0-9]/.test(followingWindow[k])) {
                  continue;
                }
                return { eff, consumed: k };
              }
              if (isCjkChar(cand) && !(followingWindow.length > 1 && isCjkChar(followingWindow[1]))) {
                return { eff, consumed: 1 };
              }
            }
            return { eff, consumed: 0 };
          };
          const matches = accepted.map((h, idx) => {
            const surface = targetText.slice(h.start, h.end);
            const prefixChunk = targetText.slice(cursor, h.start);
            const nextStart = idx + 1 < accepted.length ? accepted[idx + 1].start : targetText.length;
            const followingWindow = targetText.slice(h.end, nextStart);
            const { eff, consumed } = dedupOverlap(prefixChunk, h.rule.replacement, followingWindow);
            patched += prefixChunk + eff;
            cursor = h.end + consumed;
            return {
              matched_text: surface,
              start_char: h.start,
              end_char: h.end,
              category: h.rule.category,
              severity: h.rule.severity,
              human_notice: `${h.rule.label}：「${surface}」`,
              safe_replacement: h.rule.replacement,
            };
          });
          patched += targetText.slice(cursor);
          const blockCount = matches.filter((m) => m.severity === "block").length;

          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  pack_id: packId,
                  clean: blockCount === 0,
                  block_count: blockCount,
                  matches,
                  safe_patched_text: patched,
                }),
              },
            ],
            details: { pack_id: packId, block_count: blockCount },
          };
        }

        if (spec.name === "synthesize_beat_voice") {
          const epId = String(params?.episode_id || "").trim();
          const beatId = String(params?.beat_id || "").trim();
          const voiceId = String(params?.voice_id || "voice-founder-calm").trim();
          const tier = String(params?.provider_tier || "stub_pcm").trim();
          let spokenText = String(params?.spoken_text || "").trim();
          let toneTag = String(params?.tone_tag || "平实算账").trim();
          let pauseSpec = [];

          const revFile = path.join(dataDir, "episodes", `${epId}.revisions.json`);
          const casDir = path.join(dataDir, "cas");
          let snap = null;
          let revisions = null;
          if (fs.existsSync(revFile)) {
            revisions = JSON.parse(fs.readFileSync(revFile, "utf8"));
            snap = getCasObject(casDir, revisions[revisions.length - 1].blob_hash);
            const foundBeat = (snap.beats || []).find((b) => b.beat_id === beatId);
            if (foundBeat) {
              if (!spokenText) spokenText = String(foundBeat.spoken_text || "").trim();
              if (!params?.tone_tag && foundBeat.voice_mood) {
                toneTag = String(foundBeat.voice_mood).trim();
              }
              pauseSpec = Array.isArray(foundBeat.pause_cues)
                ? foundBeat.pause_cues.map((c) => ({
                    char_ratio: c.position === "before" ? 0.0 : c.position === "after" ? 1.0 : 0.5,
                    kind: c.kind,
                    position: c.position || "after",
                    seconds: Number(Number(c.seconds || 0.4).toFixed(2)),
                  }))
                : [];
            }
          }

          const casAudioKey = sha256Hex(
            canonicalJson({
              pause_spec: pauseSpec,
              provider_tier: tier === "auto" ? "stub_pcm" : tier,
              spoken_text: spokenText,
              tone_tag: toneTag,
              voice_id: voiceId,
            })
          );
          const audioCasDir = path.join(casDir, "audio");
          fs.mkdirSync(audioCasDir, { recursive: true });
          const wavPath = path.join(audioCasDir, `${casAudioKey}.wav`);
          const cacheHit = fs.existsSync(wavPath);
          if (!cacheHit) {
            const durEst = Math.max(1.5, Math.min(10.0, spokenText.length / 4.4));
            fs.writeFileSync(wavPath, buildMinimalWav48kMono(durEst));
          }
          const audioUrl = `/api/v1/audio/cas/${casAudioKey}`;

          if (snap && revisions) {
            const nextBeats = (snap.beats || []).map((b) =>
              b.beat_id === beatId
                ? { ...b, voice_id: voiceId, voice_mood: toneTag, audio_sha256: casAudioKey, audio_url: audioUrl }
                : b
            );
            const nextSnap = {
              ...snap,
              beats: nextBeats,
              updated_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
            };
            const newHash = putCasObject(casDir, nextSnap);
            const prevRev = revisions[revisions.length - 1];
            const nextNum = Number(prevRev.rev_number || revisions.length) + 1;
            revisions.push({
              rev_id: `rev_${String(nextNum).padStart(4, "0")}_${newHash.slice(0, 10)}`,
              rev_number: nextNum,
              rev_label: `REV ${String(nextNum).padStart(2, "0")}`,
              branch_id: prevRev.branch_id || "main",
              parent_rev_id: prevRev.rev_id,
              pi_entry_id: ctx?.sessionManager?.getLeafId?.() || null,
              blob_hash: newHash,
              parent_hash: prevRev.blob_hash,
              summary: `配音胶囊同步 ${beatId}`,
              changed_beat_id: beatId,
              created_at: nextSnap.updated_at,
            });
            fs.writeFileSync(revFile, JSON.stringify(revisions, null, 2), "utf8");
          }

          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  episode_id: epId,
                  beat_id: beatId,
                  voice_id: voiceId,
                  tone_tag: toneTag,
                  audio_sha256: casAudioKey,
                  audio_url: audioUrl,
                  cache_hit: cacheHit,
                }),
              },
            ],
            details: { audio_sha256: casAudioKey, cache_hit: cacheHit },
          };
        }

        if (spec.name === "generate_visual_shot") {
          const epId = String(params?.episode_id || "ep-sample-ledger-01").trim();
          const beatId = String(params?.beat_id || "beat-02").trim();
          const sourceType = String(params?.source_type || "hyperframes_motion").trim();
          const mode = String(params?.mode || "stub").trim();
          const res = await runVisualCodeArtist({
            episode_id: epId,
            shot_id: beatId,
            source_type: sourceType,
            template_id: params?.template_id || null,
            visual_directive: String(params?.visual_directive || ""),
            duration_sec: Number(params?.duration_sec || 3.6),
            mode,
            data_dir: dataDir,
            cache_dir: process.env.MEDIAPILOT_CACHE_DIR || "",
          });
          return {
            content: [{ type: "text", text: res.serialized }],
            details: {
              pointer_bytes: res.byteLen,
              cas_sha256: res.pointer.cas_sha256,
              session_backend: res.isolationMeta.session_backend,
            },
          };
        }

        if (spec.name === "capture_real_demo") {
          const epId = String(params?.episode_id || "ep-sample-ledger-01").trim();
          const beatId = String(params?.beat_id || "beat-04").trim();
          const mode = String(params?.mode || "stub").trim();
          const res = await runComputerUseOperator({
            episode_id: epId,
            shot_id: beatId,
            capture_query: String(params?.capture_query || "402 差额核验"),
            duration_sec: Number(params?.duration_sec || 3.8),
            mode,
            data_dir: dataDir,
            cache_dir: process.env.MEDIAPILOT_CACHE_DIR || "",
          });
          return {
            content: [{ type: "text", text: res.serialized }],
            details: {
              pointer_bytes: res.byteLen,
              cas_sha256: res.pointer.cas_sha256,
              session_backend: res.isolationMeta.session_backend,
            },
          };
        }

        if (spec.name === "run_ruthless_critic") {
          const epId = String(params?.episode_id || "ep-sample-ledger-01").trim();
          const res = await runRuthlessCritic({
            episode_id: epId,
            beats: Array.isArray(params?.beats) ? params.beats : [],
            risk_blacklist: Array.isArray(params?.risk_blacklist) ? params.risk_blacklist : [],
            telemetry: params?.telemetry && typeof params.telemetry === "object" ? params.telemetry : {},
            contact_sheet_path: params?.contact_sheet_path || null,
            data_dir: dataDir,
          });
          return {
            content: [{ type: "text", text: res.serialized }],
            details: {
              pointer_bytes: res.byteLen,
              verdict: res.pointer.verdict,
              cas_sha256: res.pointer.cas_sha256,
              issues_count: res.pointer.issues_count,
              session_backend: res.isolationMeta.session_backend,
            },
          };
        }

        if (spec.name === "propose_visual_forks") {
          const epId = String(params?.episode_id || "ep-sample-ledger-01").trim();
          const beatId = String(params?.beat_id || "beat-02").trim();
          const count = Math.min(3, Math.max(2, Number(params?.count || 2)));
          const allCards = [
            {
              option_id: "opt_vis_a",
              title: "方案 A · 三单对照电影动效",
              source_kind: "hyperframes_motion",
              template_id: "ledger_comparison_split",
            },
            {
              option_id: "opt_vis_b",
              title: "方案 B · 深夜走纸光影动效",
              source_kind: "hyperframes_motion",
              template_id: "depth_parallax_receipt_reveal",
            },
            {
              option_id: "opt_vis_c",
              title: "方案 C · 实景静帧镜头慢推",
              source_kind: "ai_image_still",
              template_id: null,
            },
          ];
          return {
            content: [
              {
                type: "text",
                text: JSON.stringify({
                  ok: true,
                  execution_tier: "tier2_fork",
                  episode_id: epId,
                  beat_id: beatId,
                  fork_options: allCards.slice(0, count),
                }),
              },
            ],
            details: { count },
          };
        }

        return {
          content: [{ type: "text", text: JSON.stringify({ ok: false }) }],
          details: {},
        };
      },
    });
  }

  // Extension command 1: /mp-manifest — deterministic RPC introspection of tools & KV-cache prefix
  pi.registerCommand("mp-manifest", {
    description: "Emit registered MediaPilot tools and frozen KV-cache prefix telemetry entry.",
    handler: async (_args, ctx) => {
      const prefixHash = ensureFrozenPrefixInitialized(ctx?.cwd || REPO_ROOT);
      const allTools = typeof pi.getAllTools === "function" ? pi.getAllTools() : [];
      const toolNames = allTools.map((t) => t.name).sort();
      pi.appendEntry("mp_manifest", {
        tools: toolNames,
        frozen_prefix_sha256: prefixHash,
        loaded_tail_skills: [...loadedTailSkills],
        active_anchor: { ...activeAnchor },
      });
    },
  });

  // Extension command 2: /mp-sync-anchor — record 1:1 CAS <-> Pi SessionManager revision node
  pi.registerCommand("mp-sync-anchor", {
    description: "Append a 1:1 CAS revision sync anchor (or <beat_rollback> observation) to Pi session tree.",
    handler: async (args, _ctx) => {
      let parsed = {};
      try {
        parsed = args ? JSON.parse(args) : {};
      } catch {
        parsed = { raw: String(args || "") };
      }
      activeAnchor = {
        episode_id: parsed.episode_id ?? activeAnchor.episode_id,
        head_rev_id: parsed.rev_id ?? activeAnchor.head_rev_id,
        rev_label: parsed.rev_label ?? activeAnchor.rev_label,
        branch_id: parsed.branch_id ?? activeAnchor.branch_id,
      };
      pi.appendEntry("mp_cas_sync", {
        ...parsed,
        synced_at: new Date().toISOString(),
      });
    },
  });

  // Extension command 3: /mp-tree-branch — navigate Pi SessionManager leafId to historical entryId
  pi.registerCommand("mp-tree-branch", {
    description: "Rewind or branch Pi SessionManager active leafId to match a CAS rollback/fork target.",
    handler: async (args, ctx) => {
      let parsed = {};
      try {
        parsed = args ? JSON.parse(args) : {};
      } catch {
        return;
      }
      const targetId = String(parsed.target_entry_id || "").trim();
      if (!targetId || typeof ctx?.navigateTree !== "function") {
        return;
      }
      if (typeof ctx.waitForIdle === "function") {
        await ctx.waitForIdle();
      }
      await ctx.navigateTree(targetId, {
        summarize: false,
      });
    },
  });
}

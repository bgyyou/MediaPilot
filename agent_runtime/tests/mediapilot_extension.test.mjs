import assert from "node:assert/strict";
import { execSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { StringDecoder } from "node:string_decoder";
import test from "node:test";
import { fileURLToPath } from "node:url";

import mediapilotExtension, {
  CAS_OFFLOAD_THRESHOLD_BYTES,
  MEDIA_PILOT_TOOL_SPECS,
  POINTER_MAX_BYTES,
  computeFrozenPrefixHash,
  offloadLargeToolResult,
  pruneStaleToolResults,
} from "../extensions/mediapilot.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const EXT_PATH = path.resolve(__dirname, "..", "extensions", "mediapilot.mjs");

const EXPECTED_TOOLS = [
  "distill_taste_rule",
  "get_episode_pointer",
  "load_skill",
  "propose_script_forks",
  "rollback_episode_or_beat",
  "update_beat_script",
];

function createMockPi(tmpDataDir) {
  const registeredTools = new Map();
  const registeredCommands = new Map();
  const eventHandlers = new Map();
  const sessionEntries = [];

  const pi = {
    on(eventName, handler) {
      if (!eventHandlers.has(eventName)) {
        eventHandlers.set(eventName, []);
      }
      eventHandlers.get(eventName).push(handler);
    },
    registerTool(toolDef) {
      registeredTools.set(toolDef.name, toolDef);
    },
    registerCommand(name, options) {
      registeredCommands.set(name, options);
    },
    appendEntry(customType, data) {
      const entry = {
        id: `entry_${String(sessionEntries.length + 1).padStart(4, "0")}`,
        type: "custom",
        customType,
        data,
      };
      sessionEntries.push(entry);
      return entry;
    },
    getAllTools() {
      return [...registeredTools.values()].map((t) => ({
        name: t.name,
        description: t.description,
        parameters: t.parameters,
        sourceInfo: { source: "extension", scope: "temporary", origin: "top-level" },
      }));
    },
  };

  const ctx = {
    cwd: tmpDataDir,
    mode: "rpc",
    hasUI: false,
    sessionManager: {
      getEntries: () => sessionEntries,
      getLeafId: () =>
        sessionEntries.length > 0 ? sessionEntries[sessionEntries.length - 1].id : null,
    },
  };

  return { pi, ctx, registeredTools, registeredCommands, eventHandlers, sessionEntries };
}

function locatePiCliBundle() {
  const envOverride = (process.env.MEDIAPILOT_PI_CLI_JS || "").trim();
  if (envOverride && fs.existsSync(envOverride)) {
    return envOverride;
  }
  const localCandidate = path.resolve(
    __dirname,
    "..",
    "node_modules",
    "@earendil-works",
    "pi-coding-agent",
    "dist",
    "bundle",
    "cli.js"
  );
  if (fs.existsSync(localCandidate)) {
    return localCandidate;
  }
  try {
    const globalRoot = execSync("npm root -g", {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    const globalCandidate = path.join(
      globalRoot,
      "@earendil-works",
      "pi-coding-agent",
      "dist",
      "bundle",
      "cli.js"
    );
    if (fs.existsSync(globalCandidate)) {
      return globalCandidate;
    }
  } catch {
    // Graceful skip path when npm or global pi package is unavailable
  }
  return null;
}

test("registers all 6 MediaPilot tools in deterministic alphabetical order with zero kernel fork", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-unit-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const { pi, registeredTools, registeredCommands, eventHandlers } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    assert.deepEqual([...registeredTools.keys()], EXPECTED_TOOLS);
    assert.deepEqual(
      MEDIA_PILOT_TOOL_SPECS.map((s) => s.name),
      EXPECTED_TOOLS
    );
    assert.ok(eventHandlers.has("context"), "missing context (transformContext) hook");
    assert.ok(eventHandlers.has("tool_result"), "missing tool_result CAS offload hook");
    assert.ok(
      eventHandlers.has("session_before_compact"),
      "missing session_before_compact native compaction hook"
    );
    assert.ok(registeredCommands.has("mp-manifest"));
    assert.ok(registeredCommands.has("mp-sync-anchor"));
    assert.ok(registeredCommands.has("mp-tree-branch"));
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("load_skill appends expert prompt as trailing tool output without mutating frozen prefix hash", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-skill-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const memDir = path.join(tmpDir, "memory");
    fs.mkdirSync(memDir, { recursive: true });
    const initialSoul = "# PILOT SOUL\n- 只用老板听得懂的大白话讲真实单据。";
    fs.writeFileSync(path.join(memDir, "PILOT_SOUL.md"), initialSoul, "utf8");

    const { pi, ctx, registeredTools, eventHandlers } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    // Boot session -> locks frozen prefix hash
    for (const h of eventHandlers.get("session_start") || []) {
      await h({ reason: "startup" }, ctx);
    }
    const expectedHash = computeFrozenPrefixHash(initialSoul);

    const loadSkillTool = registeredTools.get("load_skill");
    const res1 = await loadSkillTool.execute(
      "call_1",
      { skill_id: "owner_plain_speech" },
      null,
      null,
      ctx
    );
    const body1 = JSON.parse(res1.content[0].text);
    assert.equal(body1.ok, true);
    assert.equal(body1.delivery, "tail_tool_result");
    assert.equal(body1.frozen_prefix_sha256, expectedHash);
    assert.match(body1.expert_prompt, /invoices/i);

    // Even if PILOT_SOUL.md is edited on disk mid-session, active session frozen prefix hash does NOT mutate
    fs.writeFileSync(
      path.join(memDir, "PILOT_SOUL.md"),
      "# PILOT SOUL\n- Mid-session edit should only be soul_delta at tail.",
      "utf8"
    );
    const res2 = await loadSkillTool.execute(
      "call_2",
      { skill_id: "a24_visual_slate" },
      null,
      null,
      ctx
    );
    const body2 = JSON.parse(res2.content[0].text);
    assert.equal(body2.ok, true);
    assert.equal(body2.frozen_prefix_sha256, expectedHash);
    assert.equal(eventHandlers.has("before_agent_start"), false);
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("tool_result hook offloads >4KB outputs to SHA-256 CAS and leaves <300B pointer", () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-cas-"));
  try {
    const casDir = path.join(tmpDir, "cas");

    // Small payload (<= 4 KB) stays inline
    const smallPatch = offloadLargeToolResult(
      {
        toolName: "get_episode_pointer",
        toolCallId: "call_small",
        content: [{ type: "text", text: "short summary" }],
      },
      casDir
    );
    assert.equal(smallPatch, undefined);

    // Large payload (> 4 KB) is offloaded to CAS with < 300B pointer
    const bigHtml = "<div>" + "HyperFrames 9:16 Ledger Frame ".repeat(220) + "</div>";
    assert.ok(Buffer.byteLength(bigHtml, "utf8") > CAS_OFFLOAD_THRESHOLD_BYTES);

    const offloaded = offloadLargeToolResult(
      {
        toolName: "hyperframes_preview",
        toolCallId: "call_big",
        content: [{ type: "text", text: bigHtml }],
        details: { beat_id: "beat-02" },
      },
      casDir
    );
    assert.ok(offloaded, "expected >4KB output to be offloaded");
    const pointerText = offloaded.content[0].text;
    const pointerBytes = Buffer.byteLength(pointerText, "utf8");
    assert.ok(
      pointerBytes < POINTER_MAX_BYTES,
      `pointer bytes (${pointerBytes}) must be < ${POINTER_MAX_BYTES}`
    );

    const parsed = JSON.parse(pointerText);
    assert.match(parsed.cas_ref, /^sha256:[0-9a-f]{64}$/);
    const digest = parsed.cas_ref.replace("sha256:", "");
    const storedPath = path.join(casDir, `${digest}.json`);
    assert.ok(fs.existsSync(storedPath), "CAS blob file must exist on disk");
    const storedObj = JSON.parse(fs.readFileSync(storedPath, "utf8"));
    assert.equal(storedObj.content[0].text, bigHtml);
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("context hook prunes >6-turn-old large toolResult messages while preserving recent turns", async () => {
  const messages = [];
  for (let turn = 1; turn <= 8; turn += 1) {
    messages.push({ role: "user", content: `Turn ${turn} instruction` });
    messages.push({
      role: "toolResult",
      toolCallId: `tc_${turn}`,
      toolName: "load_skill",
      content: [{ type: "text", text: `Turn ${turn} large payload: ` + "X".repeat(700) }],
    });
    messages.push({
      role: "assistant",
      content: [{ type: "text", text: `Turn ${turn} done` }],
    });
  }

  const pruned = pruneStaleToolResults(messages);
  assert.equal(pruned.length, messages.length);

  // Turn 1 (8 turns ago) and Turn 2 (7 turns ago) toolResults must be pruned
  const turn1ToolText = pruned[1].content[0].text;
  const turn2ToolText = pruned[4].content[0].text;
  assert.match(turn1ToolText, /\[pruned_stale_tool_result/);
  assert.match(turn2ToolText, /\[pruned_stale_tool_result/);

  // Turn 3 (6 turns ago) through Turn 8 (1 turn ago) must remain untouched
  const turn3ToolText = pruned[7].content[0].text;
  const turn8ToolText = pruned[22].content[0].text;
  assert.match(turn3ToolText, /^Turn 3 large payload:/);
  assert.match(turn8ToolText, /^Turn 8 large payload:/);
});

test("distill_taste_rule and session_before_compact hooks persist anchors cleanly", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-distill-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const { pi, ctx, registeredTools, eventHandlers, sessionEntries } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    const distillTool = registeredTools.get("distill_taste_rule");
    const res = await distillTool.execute(
      "call_distill",
      {
        summary: "用户撤销第 02 镜反问句开头并补充偏好",
        taste_rule: "以后别用反问句开头",
      },
      null,
      null,
      ctx
    );
    const parsed = JSON.parse(res.content[0].text);
    assert.equal(parsed.ok, true);

    const tasteContent = fs.readFileSync(path.join(tmpDir, "memory", "TASTE_MEMORY.md"), "utf8");
    const logContent = fs.readFileSync(path.join(tmpDir, "memory", "FLIGHT_LOG.md"), "utf8");
    assert.match(tasteContent, /-\s*\[\d{4}-\d{2}-\d{2}\]\s*以后别用反问句开头/);
    assert.match(logContent, /\[DISTILL\]/);

    // Native compaction hook must return undefined (not cancelling Pi native compaction) and append anchor
    const compactHandler = eventHandlers.get("session_before_compact")[0];
    const compactRet = await compactHandler({ reason: "threshold" }, ctx);
    assert.equal(compactRet, undefined);
    assert.ok(sessionEntries.some((e) => e.customType === "mp_compact_anchor"));
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("live Pi CLI RPC loads mediapilot.mjs via node cli.js --mode rpc with 0 stderr and full tree sync", async (t) => {
  const cliJs = locatePiCliBundle();
  if (!cliJs) {
    t.skip(
      "Pi CLI bundle (@earendil-works/pi-coding-agent) not installed in this environment; skipping live RPC subprocess test."
    );
    return;
  }

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-pi-rpc-"));
  const sessionFile = path.join(tmpDir, "ep-rpc-test.jsonl");

  const child = spawn(
    process.execPath,
    [
      cliJs,
      "--mode",
      "rpc",
      "--offline",
      "--session",
      sessionFile,
      "--no-extensions",
      "--no-skills",
      "--no-prompt-templates",
      "--no-themes",
      "--no-context-files",
      "--no-builtin-tools",
      "--no-approve",
      "-e",
      EXT_PATH,
    ],
    {
      stdio: ["pipe", "pipe", "pipe"],
      env: {
        ...process.env,
        PI_OFFLINE: "1",
        PI_TELEMETRY: "0",
        MEDIAPILOT_DATA_DIR: tmpDir,
      },
    }
  );

  let stderrBuf = "";
  child.stderr.setEncoding("utf8");
  child.stderr.on("data", (chunk) => {
    stderrBuf += chunk;
  });

  const lines = [];
  const waiters = [];
  const decoder = new StringDecoder("utf8");
  let stdoutRemainder = "";

  child.stdout.on("data", (chunk) => {
    stdoutRemainder += typeof chunk === "string" ? chunk : decoder.write(chunk);
    while (true) {
      const nl = stdoutRemainder.indexOf("\n");
      if (nl === -1) break;
      let line = stdoutRemainder.slice(0, nl);
      stdoutRemainder = stdoutRemainder.slice(nl + 1);
      if (line.endsWith("\r")) line = line.slice(0, -1);
      if (!line.trim()) continue;
      try {
        const obj = JSON.parse(line);
        lines.push(obj);
        for (let i = waiters.length - 1; i >= 0; i -= 1) {
          if (waiters[i].predicate(obj)) {
            const w = waiters.splice(i, 1)[0];
            w.resolve(obj);
          }
        }
      } catch {
        // Ignore malformed non-JSON lines if any
      }
    }
  });

  function sendRpc(payload, timeoutMs = 10000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        reject(new Error(`RPC timeout waiting for id=${payload.id} (${payload.type})`));
      }, timeoutMs);
      waiters.push({
        predicate: (msg) => msg.type === "response" && msg.id === payload.id,
        resolve: (msg) => {
          clearTimeout(timer);
          resolve(msg);
        },
      });
      child.stdin.write(`${JSON.stringify(payload)}\n`);
    });
  }

  try {
    const stateRes = await sendRpc({ id: "req_state", type: "get_state" });
    assert.equal(stateRes.success, true);

    const cmdsRes = await sendRpc({ id: "req_cmds", type: "get_commands" });
    assert.equal(cmdsRes.success, true);
    const cmdNames = (cmdsRes.data?.commands || []).map((c) => c.name);
    assert.ok(cmdNames.includes("mp-manifest"), `Expected mp-manifest in ${cmdNames}`);
    assert.ok(cmdNames.includes("mp-sync-anchor"), `Expected mp-sync-anchor in ${cmdNames}`);
    assert.ok(cmdNames.includes("mp-tree-branch"), `Expected mp-tree-branch in ${cmdNames}`);

    // Invoke /mp-manifest extension command and verify all 6 tools are active inside Pi
    const manifestPrompt = await sendRpc({
      id: "req_manifest",
      type: "prompt",
      message: "/mp-manifest",
    });
    assert.equal(manifestPrompt.success, true);

    const entriesRes = await sendRpc({ id: "req_entries_1", type: "get_entries" });
    assert.equal(entriesRes.success, true);
    const manifestEntry = (entriesRes.data?.entries || []).find(
      (e) => e.type === "custom" && e.customType === "mp_manifest"
    );
    assert.ok(manifestEntry, "Expected mp_manifest entry in Pi SessionManager");
    for (const expectedTool of EXPECTED_TOOLS) {
      assert.ok(
        manifestEntry.data.tools.includes(expectedTool),
        `Missing tool ${expectedTool} in Pi runtime: ${manifestEntry.data.tools}`
      );
    }
    assert.match(manifestEntry.data.frozen_prefix_sha256, /^[0-9a-f]{64}$/);

    // Verify 1:1 SessionManager tree branching: REV 01 -> REV 02 -> rewind leafId to REV 01
    await sendRpc({
      id: "sync_rev1",
      type: "prompt",
      message: `/mp-sync-anchor ${JSON.stringify({ episode_id: "ep-sample-ledger-01", rev_id: "rev_0001", rev_label: "REV 01" })}`,
    });
    const afterRev1 = await sendRpc({ id: "entries_rev1", type: "get_entries" });
    const rev1LeafId = afterRev1.data.leafId;
    assert.ok(rev1LeafId);

    await sendRpc({
      id: "sync_rev2",
      type: "prompt",
      message: `/mp-sync-anchor ${JSON.stringify({ episode_id: "ep-sample-ledger-01", rev_id: "rev_0002", rev_label: "REV 02" })}`,
    });
    const afterRev2 = await sendRpc({ id: "entries_rev2", type: "get_entries" });
    assert.notEqual(afterRev2.data.leafId, rev1LeafId);

    // Rewind Pi SessionManager active leaf back to REV 01 entry
    await sendRpc({
      id: "branch_back_rev1",
      type: "prompt",
      message: `/mp-tree-branch ${JSON.stringify({ target_entry_id: rev1LeafId, label: "rollback_rev_01" })}`,
    });
    const treeAfterRewind = await sendRpc({ id: "tree_rewound", type: "get_tree" });
    assert.equal(treeAfterRewind.success, true);
    assert.equal(treeAfterRewind.data.leafId, rev1LeafId);
    assert.equal(stderrBuf, "", `Expected zero stderr from Pi RPC, got: ${stderrBuf}`);
  } finally {
    child.stdin.end();
    child.kill();
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

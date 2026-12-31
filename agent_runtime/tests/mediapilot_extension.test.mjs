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
import { runComputerUseOperator } from "../specialists/computer_use_operator.mjs";
import { runRuthlessCritic } from "../specialists/ruthless_critic.mjs";
import { SPECIALIST_POINTER_MAX_BYTES } from "../specialists/session_isolation.mjs";
import { runVisualCodeArtist } from "../specialists/visual_code_artist.mjs";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const EXT_PATH = path.resolve(__dirname, "..", "extensions", "mediapilot.mjs");

const EXPECTED_TOOLS = [
  "capture_real_demo",
  "distill_taste_rule",
  "generate_topic_slates",
  "generate_visual_shot",
  "get_episode_pointer",
  "load_skill",
  "propose_script_forks",
  "propose_visual_forks",
  "rollback_episode_or_beat",
  "run_ruthless_critic",
  "scan_script_compliance",
  "search_knowledge",
  "synthesize_beat_voice",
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

test("registers all 14 MediaPilot tools in deterministic alphabetical order with zero kernel fork", () => {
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

test("search_knowledge and generate_topic_slates enforce Domain Pack isolation, exclude risk_blacklist, and hydrate 100% Parent text", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-kb-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const crypto = await import("node:crypto");
    const sha = (s) => crypto.createHash("sha256").update(s, "utf8").digest("hex");

    const entViralDir = path.join(tmpDir, "knowledge", "packs", "fde_enterprise", "viral_scripts");
    const entLedgerDir = path.join(tmpDir, "knowledge", "packs", "fde_enterprise", "delivery_ledger");
    const entRiskDir = path.join(tmpDir, "knowledge", "packs", "fde_enterprise", "risk_blacklist");
    const pmViralDir = path.join(tmpDir, "knowledge", "packs", "fde_frontier_ai_pm", "viral_scripts");
    for (const d of [entViralDir, entLedgerDir, entRiskDir, pmViralDir]) {
      fs.mkdirSync(d, { recursive: true });
    }

    const fullEntScript =
      "做外贸装柜的老板最怕月底财务抱着三张单子熬夜核对，装箱单、报关底单和货代水单箱数总差四十八箱，漏收港杂费半年能买辆商务车。我们驻场搭了多单据预核对台账，三分钟自动标红差额超过五十块的异常项交财务签字拍板。".repeat(
        2
      );
    fs.writeFileSync(
      path.join(entViralDir, "kb_ent_v1.json"),
      JSON.stringify({
        doc_id: "kb_ent_v1",
        pack_id: "fde_enterprise",
        category: "viral_scripts",
        title: "外贸货代装柜三单预核对算账",
        full_text: fullEntScript,
        sha256: sha(fullEntScript),
        win_score: 2.4,
      }),
      "utf8"
    );

    const ledgerText = "单票初核从40分钟缩至3分钟，差额超50元标红交财务终审签字；严禁承诺免人工复核。";
    fs.writeFileSync(
      path.join(entLedgerDir, "kb_ent_l1.json"),
      JSON.stringify({
        doc_id: "kb_ent_l1",
        pack_id: "fde_enterprise",
        category: "delivery_ledger",
        title: "交付账本：多源单据差异预核对工作流",
        full_text: ledgerText,
        sha256: sha(ledgerText),
        structured_meta: { sku_name: "多源单据差异预核对工作流" },
        win_score: 1.8,
      }),
      "utf8"
    );

    const negRiskText = "外贸装柜禁令：严禁宣称全网第一、百分百保底回本或加我微信领资料。";
    fs.writeFileSync(
      path.join(entRiskDir, "kb_ent_r1.json"),
      JSON.stringify({
        doc_id: "kb_ent_r1",
        pack_id: "fde_enterprise",
        category: "risk_blacklist",
        title: "外贸装柜违禁词负样本",
        full_text: negRiskText,
        sha256: sha(negRiskText),
        win_score: 5.0,
      }),
      "utf8"
    );

    const pmScript =
      "驻场 FDE 与 AI 产品经理构建外贸装柜单据解析 Harness 时，必须设计黄金回归评测集与前置冲突状态机。".repeat(3);
    fs.writeFileSync(
      path.join(pmViralDir, "kb_pm_v1.json"),
      JSON.stringify({
        doc_id: "kb_pm_v1",
        pack_id: "fde_frontier_ai_pm",
        category: "viral_scripts",
        title: "AI PM 单据状态机与评测门禁",
        full_text: pmScript,
        sha256: sha(pmScript),
        win_score: 3.0,
      }),
      "utf8"
    );

    const { pi, ctx, registeredTools } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    const searchTool = registeredTools.get("search_knowledge");
    const sRes = await searchTool.execute(
      "call_search",
      { pack_id: "fde_enterprise", query: "外贸装柜三单对账漏收港杂费" },
      null,
      null,
      ctx
    );
    const sBody = JSON.parse(sRes.content[0].text);
    assert.equal(sBody.ok, true);
    const hitIds = sBody.hits.map((h) => h.doc_id);
    assert.ok(hitIds.includes("kb_ent_v1"));
    assert.ok(!hitIds.includes("kb_ent_r1"), "risk_blacklist negative sample must never leak");
    assert.ok(!hitIds.includes("kb_pm_v1"), "cross-pack fde_frontier_ai_pm doc must never leak");
    const v1Hit = sBody.hits.find((h) => h.doc_id === "kb_ent_v1");
    assert.equal(v1Hit.full_text, fullEntScript);
    assert.equal(v1Hit.untruncated_verified, true);

    const genTool = registeredTools.get("generate_topic_slates");
    const gRes = await genTool.execute(
      "call_gen",
      { pack_id: "fde_enterprise", seed_topic: "货代月底对账差额", count: 2 },
      null,
      null,
      ctx
    );
    const gBody = JSON.parse(gRes.content[0].text);
    assert.equal(gBody.ok, true);
    assert.equal(gBody.slates.length, 2);
    assert.match(gBody.slates[0].source_material, /多源单据差异预核对工作流/);
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("scan_script_compliance and synthesize_beat_voice enforce redline spans and CAS audio hits", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-stage3-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const hkiRiskDir = path.join(tmpDir, "knowledge", "packs", "hk_insurance", "risk_blacklist");
    fs.mkdirSync(hkiRiskDir, { recursive: true });
    fs.writeFileSync(
      path.join(hkiRiskDir, "kb_hki_r1.json"),
      JSON.stringify({
        doc_id: "kb_hki_r1",
        pack_id: "hk_insurance",
        category: "risk_blacklist",
        title: "香港保险红线",
        full_text: "严禁承诺送机票返保费与稳赚七厘。",
        structured_meta: {
          severity: "block",
          banned_patterns: ["送机票返保费", "稳赚七厘"],
        },
      }),
      "utf8"
    );

    const { pi, ctx, registeredTools } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    const scanTool = registeredTools.get("scan_script_compliance");
    const sample = "这款计划保本保收益还能送机票返保费，私信领方案100%有效。";
    const scanRes = await scanTool.execute(
      "call_scan",
      { pack_id: "hk_insurance", text: sample },
      null,
      null,
      ctx
    );
    const scanBody = JSON.parse(scanRes.content[0].text);
    assert.equal(scanBody.ok, true);
    assert.equal(scanBody.clean, false);
    assert.equal(scanBody.block_count, 4);
    const hitTerms = scanBody.matches.map((m) => m.matched_text);
    assert.deepEqual(hitTerms, ["保本保收益", "送机票返保费", "私信领", "100%有效"]);
    for (const m of scanBody.matches) {
      assert.equal(sample.slice(m.start_char, m.end_char), m.matched_text);
    }

    const synthTool = registeredTools.get("synthesize_beat_voice");
    const first = JSON.parse(
      (
        await synthTool.execute(
          "call_synth_1",
          {
            episode_id: "ep-sample-ledger-01",
            beat_id: "beat-01",
            spoken_text: "少算一笔杂费，这一柜就算白跑。",
            voice_id: "voice-founder-calm",
            tone_tag: "平实算账",
          },
          null,
          null,
          ctx
        )
      ).content[0].text
    );
    assert.equal(first.ok, true);
    assert.equal(first.cache_hit, false);
    assert.match(first.audio_sha256, /^[0-9a-f]{64}$/);
    assert.ok(fs.existsSync(path.join(tmpDir, "cas", "audio", `${first.audio_sha256}.wav`)));

    const second = JSON.parse(
      (
        await synthTool.execute(
          "call_synth_2",
          {
            episode_id: "ep-sample-ledger-01",
            beat_id: "beat-01",
            spoken_text: "少算一笔杂费，这一柜就算白跑。",
            voice_id: "voice-founder-calm",
            tone_tag: "平实算账",
          },
          null,
          null,
          ctx
        )
      ).content[0].text
    );
    assert.equal(second.cache_hit, true);
    assert.equal(second.audio_sha256, first.audio_sha256);
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("VisualCodeArtist and ComputerUseOperator execute in isolated in-memory sessions and return <300B CAS pointers with 0 HTML/log leakage", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-stage4-iso-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const { pi, ctx, registeredTools, sessionEntries } = createMockPi(tmpDir);
    mediapilotExtension(pi);

    const parentEntriesBefore = sessionEntries.length;

    // 1. Direct specialist run: VisualCodeArtist
    const vcaRes = await runVisualCodeArtist({
      episode_id: "ep-sample-ledger-01",
      shot_id: "beat-02",
      source_type: "hyperframes_motion",
      template_id: "ledger_comparison_split",
      duration_sec: 2.5,
      mode: "stub",
      data_dir: tmpDir,
    });
    assert.ok(
      vcaRes.byteLen < SPECIALIST_POINTER_MAX_BYTES,
      `VisualCodeArtist payload (${vcaRes.byteLen}B) must be < 300B`
    );
    assert.equal(vcaRes.pointer.shot_id, "beat-02");
    assert.equal(vcaRes.pointer.source_type, "hyperframes_motion");
    assert.equal(vcaRes.pointer.status, "ready");
    assert.match(vcaRes.pointer.cas_sha256, /^[0-9a-f]{64}$/);
    assert.ok(!vcaRes.serialized.includes("<html"), "Must leak 0 raw HTML tags");
    assert.ok(!vcaRes.serialized.includes("<style"), "Must leak 0 raw CSS tags");
    assert.ok(!vcaRes.serialized.includes("gsap.timeline"), "Must leak 0 raw GSAP code");
    assert.ok(
      fs.existsSync(path.join(tmpDir, "cas", "visual", `${vcaRes.pointer.cas_sha256}.mp4`)),
      "Rendered MP4 must exist in CAS on disk"
    );

    // 2. Direct specialist run: ComputerUseOperator
    const cuoRes = await runComputerUseOperator({
      episode_id: "ep-sample-ledger-01",
      shot_id: "beat-04",
      capture_query: "402 差额核验",
      duration_sec: 2.5,
      mode: "stub",
      data_dir: tmpDir,
    });
    assert.ok(
      cuoRes.byteLen < SPECIALIST_POINTER_MAX_BYTES,
      `ComputerUseOperator payload (${cuoRes.byteLen}B) must be < 300B`
    );
    assert.equal(cuoRes.pointer.shot_id, "beat-04");
    assert.equal(cuoRes.pointer.source_type, "computer_use_capture");
    assert.equal(cuoRes.pointer.status, "ready");
    assert.match(cuoRes.pointer.cas_sha256, /^[0-9a-f]{64}$/);
    assert.ok(
      fs.existsSync(path.join(tmpDir, "cas", "visual", `${cuoRes.pointer.cas_sha256}.mp4`)),
      "Captured MP4 must exist in CAS on disk"
    );

    // 3. Extension tools `generate_visual_shot`, `capture_real_demo`, and `propose_visual_forks`
    const genVisTool = registeredTools.get("generate_visual_shot");
    const genToolOut = await genVisTool.execute(
      "call_gen_vis",
      {
        episode_id: "ep-sample-ledger-01",
        beat_id: "beat-03",
        source_type: "hyperframes_motion",
        template_id: "depth_parallax_receipt_reveal",
        duration_sec: 2.5,
        mode: "stub",
      },
      null,
      null,
      ctx
    );
    const genText = genToolOut.content[0].text;
    assert.ok(Buffer.byteLength(genText, "utf8") < 300);
    const genParsed = JSON.parse(genText);
    assert.equal(genParsed.shot_id, "beat-03");
    assert.equal(genParsed.status, "ready");

    const capTool = registeredTools.get("capture_real_demo");
    const capToolOut = await capTool.execute(
      "call_cap_demo",
      {
        episode_id: "ep-sample-ledger-01",
        beat_id: "beat-04",
        duration_sec: 2.5,
        mode: "stub",
      },
      null,
      null,
      ctx
    );
    const capText = capToolOut.content[0].text;
    assert.ok(Buffer.byteLength(capText, "utf8") < 300);
    const capParsed = JSON.parse(capText);
    assert.equal(capParsed.source_type, "computer_use_capture");

    // Verify ZERO specialist internal scratch entries leaked into parent Pi sessionEntries!
    assert.equal(sessionEntries.length, parentEntriesBefore);

    const forksTool = registeredTools.get("propose_visual_forks");
    const forksOut = JSON.parse(
      (
        await forksTool.execute(
          "call_vis_forks",
          { episode_id: "ep-sample-ledger-01", beat_id: "beat-02", count: 2 },
          null,
          null,
          ctx
        )
      ).content[0].text
    );
    assert.equal(forksOut.ok, true);
    assert.equal(forksOut.execution_tier, "tier2_fork");
    assert.equal(forksOut.fork_options.length, 2);
  } finally {
    delete process.env.MEDIAPILOT_DATA_DIR;
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

test("RuthlessCritic executes in cold-start isolated session, blocks redlines/emoji/telemetry errors, passes clean reel, and returns <300B pointer", async () => {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "mp-ext-stage5-critic-"));
  try {
    process.env.MEDIAPILOT_DATA_DIR = tmpDir;
    const { pi, ctx, registeredTools, sessionEntries } = createMockPi(tmpDir);
    mediapilotExtension(pi);
    const parentBefore = sessionEntries.length;

    // 1. Adversarial: risk_blacklist + emoji + black frame + loudness error + A/V desync
    const badRes = await runRuthlessCritic({
      episode_id: "ep-critic-bad",
      beats: [
        {
          beat_id: "beat-01",
          scene_index: 1,
          spoken_text: "用了这个稳赚不赔，100%零风险🔥，躺着赚钱。",
          visual_directive: "亮色实景",
        },
      ],
      telemetry: {
        width: 1080,
        height: 1920,
        fps: 30,
        black_frame_segments: 1,
        lufs: -20.5,
        video_duration_sec: 10.0,
        audio_duration_sec: 8.5,
        silence_dead_zones_count: 1,
      },
      data_dir: tmpDir,
    });
    assert.ok(badRes.byteLen < SPECIALIST_POINTER_MAX_BYTES, `Critic pointer too large: ${badRes.byteLen}B`);
    assert.equal(badRes.pointer.verdict, "block");
    assert.ok(badRes.pointer.issues_count >= 5);
    assert.ok(fs.existsSync(badRes.isolationMeta.report_path));
    const reportJson = JSON.parse(fs.readFileSync(badRes.isolationMeta.report_path, "utf8"));
    const codes = new Set(reportJson.issues.map((i) => i.code));
    assert.ok(codes.has("risk_blacklist"));
    assert.ok(codes.has("emoji_forbidden"));
    assert.ok(codes.has("black_frame_detected"));
    assert.ok(codes.has("loudness_out_of_range"));
    assert.ok(codes.has("av_desync"));
    assert.ok(codes.has("audio_silence_dead_zone"));

    // 2. Clean reel passes silently via extension tool `run_ruthless_critic`
    const criticTool = registeredTools.get("run_ruthless_critic");
    const cleanOut = await criticTool.execute(
      "call_critic_clean",
      {
        episode_id: "ep-critic-clean",
        beats: [
          {
            beat_id: "beat-01",
            scene_index: 1,
            spoken_text: "三分钟把非标采购单理顺，异常项交主管复核拍板。",
            visual_directive: "亮色现代办公室桌面",
          },
        ],
        telemetry: {
          width: 1080,
          height: 1920,
          fps: 30,
          black_frame_segments: 0,
          lufs: -14.1,
          video_duration_sec: 10.0,
          audio_duration_sec: 10.0,
          silence_dead_zones_count: 0,
        },
      },
      null,
      null,
      ctx
    );
    const cleanText = cleanOut.content[0].text;
    assert.ok(Buffer.byteLength(cleanText, "utf8") < 300);
    const cleanParsed = JSON.parse(cleanText);
    assert.equal(cleanParsed.verdict, "pass");
    assert.equal(cleanParsed.issues_count, 0);
    assert.equal(cleanParsed.status, "approved");

    // Zero leakage into parent session entries
    assert.equal(sessionEntries.length, parentBefore);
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

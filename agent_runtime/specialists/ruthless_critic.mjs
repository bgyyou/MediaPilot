/**
 * Cold-Start Isolated `RuthlessCritic` Specialist (`agent_runtime/specialists/ruthless_critic.mjs`).
 *
 * Runs inside an ephemeral `SessionManager.inMemory()` session with ZERO shared conversation
 * entries with `PilotDirector`. Audits the 5 blocking redlines:
 *   1. `risk_blacklist` / absolute claims
 *   2. Emoji characters in spoken lines or captions
 *   3. Black frames > 0 or resolution/FPS mismatch (`1080×1920 @ 30fps`)
 *   4. Loudness deviation (`-14.0 ± 1.0 LUFS`) or audio truncation / silence dead zones
 *   5. Severe A/V duration desync (`|video_dur - audio_dur| > 0.6s`)
 *
 * Persists full structured report JSON into CAS (`cas/critic_reports/<sha256>.json`)
 * and returns ONLY a compact `< 300 bytes` pointer JSON to the parent orchestrator.
 */

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {
  SPECIALIST_POINTER_MAX_BYTES,
  createIsolatedSpecialistSession,
} from "./session_isolation.mjs";

const EMOJI_RE = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u;

const DEFAULT_BLOCK_TERMS = [
  { term: "稳赚不赔", safe: "把投入和损耗账算清楚" },
  { term: "100%零风险", safe: "保留人工复核并明确业务边界" },
  { term: "百分百零风险", safe: "保留人工复核并明确业务边界" },
  { term: "100%零差错", safe: "异常标红交主管复核" },
  { term: "100%有效", safe: "经驻场实测可复现" },
  { term: "全网第一", safe: "一线驻场实测" },
  { term: "绝对保底", safe: "在真实业务边界内核算" },
  { term: "保本保收益", safe: "区分保证与非保证结构" },
  { term: "加我微信", safe: "看主页公开案例" },
  { term: "私信领", safe: "参考台面核对表" },
];

function canonicalJson(val) {
  if (val === null || typeof val !== "object") return JSON.stringify(val);
  if (Array.isArray(val)) return `[${val.map(canonicalJson).join(",")}]`;
  const keys = Object.keys(val).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonicalJson(val[k])}`).join(",")}}`;
}

function sha256Hex(text) {
  return crypto.createHash("sha256").update(text, "utf8").digest("hex");
}

function buildCompactCriticPointer({ verdict, cas_sha256, issues_count }) {
  const payload = {
    verdict: verdict === "block" ? "block" : "pass",
    cas_sha256: String(cas_sha256 || "").toLowerCase(),
    issues_count: Number(issues_count || 0),
    status: verdict === "block" ? "blocked" : "approved",
  };
  const serialized = JSON.stringify(payload);
  const byteLen = Buffer.byteLength(serialized, "utf8");
  if (byteLen >= SPECIALIST_POINTER_MAX_BYTES) {
    throw new Error(`Critic pointer exceeded ${SPECIALIST_POINTER_MAX_BYTES} bytes (${byteLen}B)`);
  }
  return { pointer: payload, serialized, byteLen };
}

/**
 * Execute an isolated cold-start `RuthlessCritic` audit.
 */
export async function runRuthlessCritic({
  episode_id = "ep-unknown",
  beats = [],
  risk_blacklist = [],
  telemetry = {},
  contact_sheet_path = null,
  data_dir = path.resolve(process.cwd(), "runtime_data"),
} = {}) {
  const session = await createIsolatedSpecialistSession(data_dir);
  session.recordScratch("critic_init", {
    episode_id,
    beats_count: Array.isArray(beats) ? beats.length : 0,
    has_contact_sheet: Boolean(contact_sheet_path),
  });

  const issues = [];
  const blockTerms = [...DEFAULT_BLOCK_TERMS];
  for (const extra of risk_blacklist || []) {
    if (typeof extra === "string" && extra.trim()) {
      blockTerms.push({ term: extra.trim(), safe: "按真实可核验口径表达" });
    } else if (extra && typeof extra.term === "string" && extra.term.trim()) {
      blockTerms.push({
        term: extra.term.trim(),
        safe: String(extra.safe || "按真实可核验口径表达"),
      });
    }
  }

  // 1 & 2: risk_blacklist / absolute claims + Emoji check across every beat
  for (const beat of Array.isArray(beats) ? beats : []) {
    const beatId = String(beat?.beat_id || "beat-01");
    const sceneIdx = Number(beat?.scene_index || 1);
    const text = String(beat?.spoken_text || "");
    const directive = String(beat?.visual_directive || "");
    const combined = `${text}\n${directive}`;

    const seenTerms = new Set();
    for (const item of blockTerms) {
      if (text.includes(item.term) && !seenTerms.has(item.term)) {
        seenTerms.add(item.term);
        issues.push({
          beat_id: beatId,
          code: "risk_blacklist",
          severity: "block",
          message_zh: `第 ${String(sceneIdx).padStart(2, "0")} 镜包含禁用或绝对化表述「${item.term}」，导出前必须修正。`,
          one_click_fix_label_zh: "一键改稳妥",
          suggested_hotfix_payload: {
            beat_id: beatId,
            mode: "script",
            new_text: text.split(item.term).join(item.safe),
          },
        });
      }
    }

    if (EMOJI_RE.test(combined)) {
      const cleaned = text.replace(new RegExp(EMOJI_RE.source, "gu"), "").trim();
      issues.push({
        beat_id: beatId,
        code: "emoji_forbidden",
        severity: "block",
        message_zh: `第 ${String(sceneIdx).padStart(2, "0")} 镜出现了表情符号，成片规范要求零表情符号。`,
        one_click_fix_label_zh: "一键去掉表情",
        suggested_hotfix_payload: {
          beat_id: beatId,
          mode: "script",
          new_text: cleaned || text,
        },
      });
    }
  }

  // 3: Black frames > 0 or resolution/FPS mismatch
  if (telemetry && typeof telemetry === "object") {
    if (Number(telemetry.black_frame_segments || 0) > 0) {
      issues.push({
        beat_id: null,
        code: "black_frame_detected",
        severity: "block",
        message_zh: `成片检测到 ${telemetry.black_frame_segments} 处黑帧片段，需要重新导出修正。`,
        one_click_fix_label_zh: "重新导出修正",
        suggested_hotfix_payload: { action: "reexport", force_rerender: true },
      });
    }
    if (
      telemetry.width !== undefined &&
      telemetry.height !== undefined &&
      (Number(telemetry.width) !== 1080 || Number(telemetry.height) !== 1920)
    ) {
      issues.push({
        beat_id: null,
        code: "resolution_mismatch",
        severity: "block",
        message_zh: `成片分辨率为 ${telemetry.width}×${telemetry.height}，不符合竖屏 1080×1920 规范。`,
        one_click_fix_label_zh: "重新导出修正",
        suggested_hotfix_payload: { action: "reexport", force_rerender: true },
      });
    }
    if (telemetry.fps !== undefined && Math.abs(Number(telemetry.fps) - 30.0) > 0.5) {
      issues.push({
        beat_id: null,
        code: "fps_mismatch",
        severity: "block",
        message_zh: `成片帧率为 ${telemetry.fps}，不符合 30fps 规范。`,
        one_click_fix_label_zh: "重新导出修正",
        suggested_hotfix_payload: { action: "reexport", force_rerender: true },
      });
    }

    // 4: Loudness outside -14.0 ± 1.0 LUFS or silence dead zones
    if (telemetry.lufs !== undefined && Number.isFinite(Number(telemetry.lufs))) {
      const lufs = Number(telemetry.lufs);
      if (lufs > -60 && Math.abs(lufs - -14.0) > 1.0) {
        issues.push({
          beat_id: null,
          code: "loudness_out_of_range",
          severity: "block",
          message_zh: `整片音量 ${lufs.toFixed(1)} 偏离标准范围，建议重新校准导出。`,
          one_click_fix_label_zh: "重新校准音量",
          suggested_hotfix_payload: { action: "reexport", force_rerender: true },
        });
      }
    }
    if (Number(telemetry.silence_dead_zones_count || 0) > 0) {
      issues.push({
        beat_id: null,
        code: "audio_silence_dead_zone",
        severity: "block",
        message_zh: `检测到 ${telemetry.silence_dead_zones_count} 处异常长静音区，建议检查配音后重导出。`,
        one_click_fix_label_zh: "重新检查导出",
        suggested_hotfix_payload: { action: "reexport", force_rerender: true },
      });
    }

    // 5: Severe A/V duration desync (|video_dur - audio_dur| > 0.6s)
    if (
      telemetry.video_duration_sec !== undefined &&
      telemetry.audio_duration_sec !== undefined &&
      Number(telemetry.audio_duration_sec) > 0
    ) {
      const diff = Math.abs(
        Number(telemetry.video_duration_sec) - Number(telemetry.audio_duration_sec)
      );
      if (diff > 0.6) {
        issues.push({
          beat_id: null,
          code: "av_desync",
          severity: "block",
          message_zh: `音画时长偏差达到 ${diff.toFixed(2)} 秒，需要重新对齐导出。`,
          one_click_fix_label_zh: "重新对齐导出",
          suggested_hotfix_payload: { action: "reexport", force_rerender: true },
        });
      }
    }
  }

  const verdict = issues.some((i) => i.severity === "block") ? "block" : "pass";
  const reportObj = {
    episode_id,
    verdict,
    issues,
    telemetry,
    contact_sheet_path,
    isolated_session_backend: session.backend,
    checked_at: new Date().toISOString(),
  };
  const serializedReport = canonicalJson(reportObj);
  const digest = sha256Hex(serializedReport);

  const reportsDir = path.join(data_dir, "cas", "critic_reports");
  fs.mkdirSync(reportsDir, { recursive: true });
  const reportPath = path.join(reportsDir, `${digest}.json`);
  if (!fs.existsSync(reportPath)) {
    fs.writeFileSync(reportPath, serializedReport, "utf8");
  }

  session.recordScratch("critic_verdict", { verdict, cas_sha256: digest, count: issues.length });
  const compact = buildCompactCriticPointer({
    verdict,
    cas_sha256: digest,
    issues_count: issues.length,
  });

  return {
    ...compact,
    isolationMeta: {
      session_backend: session.backend,
      ephemeral_entries: session.entryCount(),
      report_path: reportPath,
    },
  };
}

"""Cold-Start Isolated `RuthlessCritic` Audit Gate (`backend/app/render/critic.py`).

Checks 5 blocking redlines (`severity: "block"`):
  1. `risk_blacklist` / absolute claims (Domain Pack negative dictionary + core CN ad-law redlines)
  2. Emoji characters inside spoken lines or visual directives
  3. Black frames > 0 or resolution/FPS mismatch (`1080×1920 @ 30fps`)
  4. Loudness deviation outside `-14.0 ± 1.0 LUFS` or silence dead zones / truncated audio
  5. Severe A/V duration desync (`|video_dur - audio_dur| > 0.6s`)

Stores the full structured JSON report inside CAS (`cas/critic_reports/{sha256}.json`)
and returns a compact `< 300 bytes` pointer JSON to the orchestrator context.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from app.compliance.redline_scanner import RedlineScanner
from app.core.cas import MediaCASStore
from app.schemas import CriticIssue, CriticReport, EpisodeSnapshot, utc_now_iso

CRITIC_REPORTS_BUCKET = "critic_reports"
CRITIC_POINTER_MAX_BYTES = 300
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")

# Extra absolute-claim phrases required by Stage 5 Gate 4 adversarial audit
_EXTRA_BLOCK_TERMS: tuple[tuple[str, str], ...] = (
    ("100%零风险", "保留人工复核并明确业务边界"),
    ("百分百零风险", "保留人工复核并明确业务边界"),
    ("稳赚不赔", "把投入和损耗账算清楚"),
    ("零风险保赚", "按真实业务数据核算投入产出"),
    ("躺赚", "算清真实投入产出与执行成本"),
)


def build_compact_critic_pointer(report: CriticReport) -> str:
    """Serialize a strictly `< 300 bytes` pointer JSON for the main Director context."""
    payload = {
        "verdict": report.verdict,
        "cas_sha256": report.cas_sha256,
        "issues_count": len(report.issues),
        "status": "blocked" if report.verdict == "block" else "approved",
    }
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    byte_len = len(serialized.encode("utf-8"))
    if byte_len >= CRITIC_POINTER_MAX_BYTES:
        raise RuntimeError(f"Critic pointer exceeded {CRITIC_POINTER_MAX_BYTES} bytes ({byte_len}B)")
    return serialized


def run_ruthless_critic_audit(
    episode: EpisodeSnapshot,
    *,
    cas_dir: Path,
    redline_scanner: RedlineScanner | None = None,
    pack_id: str = "fde_enterprise",
    pack_manifest: Any | None = None,
    pack_manager: Any | None = None,
    telemetry: dict[str, Any] | None = None,
    contact_sheet_path: str | None = None,
) -> tuple[CriticReport, str]:
    """Run an isolated stateless audit over an episode + optional rendered export telemetry.

    Returns `(full_critic_report, compact_pointer_json_under_300b)`.
    When a Domain Pack manifest is supplied (directly via `pack_manifest` or looked up via
    `pack_manager.get_pack(pack_id)`), the critic also enforces:
      - `manifest.redline_policy.require_disclaimer`: missing `disclaimer_footer` is a hard `block`
      - `manifest.forbidden_cross_pack_tokens`: any cross-industry token is a hard `block`
    """
    issues: list[CriticIssue] = []
    seen_keys: set[tuple[str | None, str, str]] = set()

    resolved_manifest = pack_manifest
    if resolved_manifest is None and pack_manager is not None:
        try:
            resolved_manifest = pack_manager.get_pack(pack_id)
        except Exception:
            resolved_manifest = None

    def _add_issue(issue: CriticIssue, dedupe_tag: str = "") -> None:
        key = (issue.beat_id, issue.code, dedupe_tag or issue.message_zh)
        if key in seen_keys:
            return
        seen_keys.add(key)
        issues.append(issue)

    # 1. Domain Pack `risk_blacklist` + CN Ad-Law + extra absolute claims
    if redline_scanner is not None:
        scan = redline_scanner.scan_beats(episode.beats, pack_id=pack_id)
        for m in scan.matches:
            if m.severity == "block":
                target_beat = next((b for b in episode.beats if b.beat_id == m.beat_id), None)
                fixed_text = (
                    target_beat.spoken_text.replace(m.matched_text, m.safe_replacement)
                    if target_beat is not None
                    else m.safe_replacement
                )
                scene_no = target_beat.scene_index if target_beat else 1
                _add_issue(
                    CriticIssue(
                        beat_id=m.beat_id,
                        code="risk_blacklist",
                        severity="block",
                        message_zh=f"第 {scene_no:02d} 镜出现违禁表述「{m.matched_text}」（{m.human_label}），建议改成更稳妥的说法。",
                        one_click_fix_label_zh="一键改稳妥",
                        suggested_hotfix_payload={
                            "beat_id": m.beat_id,
                            "mode": "script",
                            "new_text": fixed_text,
                        },
                    ),
                    dedupe_tag=m.matched_text,
                )

    # 1b. Domain Pack v2 declarative compliance policy:
    #     (a) mandatory disclaimer in spoken text AND footer (missing -> block)
    #     (b) forbidden_cross_pack_tokens across spoken_text + visual_directive + rendered HTML (leak -> block)
    if resolved_manifest is not None:
        policy = dict(getattr(resolved_manifest, "redline_policy", {}) or {})
        require_disclaimer = bool(policy.get("require_disclaimer", False))
        if require_disclaimer:
            raw_mand = policy.get("mandatory_disclaimers")
            if isinstance(raw_mand, list):
                mandatory = [str(t).strip() for t in raw_mand if str(t).strip()]
            else:
                single = str(policy.get("disclaimer_footer") or "").strip()
                mandatory = [single] if single else []
            spoken_blob = "\n".join(b.spoken_text for b in episode.beats)
            for req_term in mandatory:
                if req_term not in spoken_blob:
                    _add_issue(
                        CriticIssue(
                            beat_id=None,
                            code="missing_mandatory_disclaimer",
                            severity="block",
                            message_zh=f"口播台词缺少强合规强制披露：「{req_term}」，导出前必须补齐。",
                            one_click_fix_label_zh="一键补披露",
                            suggested_hotfix_payload={
                                "action": "append_disclaimer",
                                "disclaimer_footer": req_term,
                            },
                        ),
                        dedupe_tag=f"spoken:{req_term}",
                    )
            footer_expected = str(getattr(resolved_manifest, "disclaimer_footer", "") or "").strip()
            footer_actual = str(getattr(episode, "disclaimer_footer", "") or "").strip()
            if footer_expected and footer_expected not in footer_actual:
                _add_issue(
                    CriticIssue(
                        beat_id=None,
                        code="missing_disclaimer_footer",
                        severity="block",
                        message_zh=f"画面底部缺少强制免责声明条：「{footer_expected}」，导出前必须补齐。",
                        one_click_fix_label_zh="一键补底栏披露",
                        suggested_hotfix_payload={
                            "action": "append_disclaimer_footer",
                            "disclaimer_footer": footer_expected,
                        },
                    ),
                    dedupe_tag=f"footer:{footer_expected}",
                )

        forbidden_tokens = [
            str(t).strip()
            for t in (getattr(resolved_manifest, "forbidden_cross_pack_tokens", []) or [])
            if str(t).strip()
        ]
        tel_probe = dict(telemetry or {})
        rendered_html_text = str(
            tel_probe.get("composition_html")
            or tel_probe.get("rendered_html")
            or tel_probe.get("hyperframes_html")
            or ""
        )
        if forbidden_tokens:
            for beat in episode.beats:
                haystack = " ".join(
                    p for p in (beat.spoken_text, beat.visual_directive) if p
                )
                low_spoken = beat.spoken_text.lower()
                low_directive = beat.visual_directive.lower()
                low_html = rendered_html_text.lower()
                for tok in forbidden_tokens:
                    low_tok = tok.lower()
                    if low_tok in low_spoken or low_tok in low_directive or low_tok in low_html:
                        _add_issue(
                            CriticIssue(
                                beat_id=beat.beat_id,
                                code="cross_pack_leak",
                                severity="block",
                                message_zh=(
                                    f"第 {beat.scene_index:02d} 镜出现跨行业串台词「{tok}」，"
                                    "请按当前垂类口径改写后再导出。"
                                ),
                                one_click_fix_label_zh="一键改垂类口径",
                                suggested_hotfix_payload={
                                    "beat_id": beat.beat_id,
                                    "mode": "script",
                                    "new_text": beat.spoken_text.replace(tok, "本行业真实场景"),
                                },
                            ),
                            dedupe_tag=f"token:{tok}",
                        )
                _ = haystack
            if rendered_html_text:
                low_html = rendered_html_text.lower()
                for tok in forbidden_tokens:
                    if tok.lower() in low_html:
                        _add_issue(
                            CriticIssue(
                                beat_id=None,
                                code="cross_pack_leak_html",
                                severity="block",
                                message_zh=f"渲染出的 HyperFrames 画面文案出现跨行业串台词「{tok}」。",
                                one_click_fix_label_zh="重渲染修正",
                                suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
                            ),
                            dedupe_tag=f"html:{tok}",
                        )

    for beat in episode.beats:
        for term, safe in _EXTRA_BLOCK_TERMS:
            if term in beat.spoken_text:
                fixed = beat.spoken_text.replace(term, safe)
                _add_issue(
                    CriticIssue(
                        beat_id=beat.beat_id,
                        code="risk_blacklist",
                        severity="block",
                        message_zh=f"第 {beat.scene_index:02d} 镜包含绝对化承诺「{term}」，导出前必须修正。",
                        one_click_fix_label_zh="一键改稳妥",
                        suggested_hotfix_payload={
                            "beat_id": beat.beat_id,
                            "mode": "script",
                            "new_text": fixed,
                        },
                    ),
                    dedupe_tag=term,
                )

        # 2. Zero Emoji redline in spoken text & visual directive
        if _EMOJI_RE.search(beat.spoken_text) or _EMOJI_RE.search(beat.visual_directive):
            cleaned_text = _EMOJI_RE.sub("", beat.spoken_text).strip()
            _add_issue(
                CriticIssue(
                    beat_id=beat.beat_id,
                    code="emoji_forbidden",
                    severity="block",
                    message_zh=f"第 {beat.scene_index:02d} 镜含有表情符号，成片规范要求零表情符号。",
                    one_click_fix_label_zh="一键去掉表情",
                    suggested_hotfix_payload={
                        "beat_id": beat.beat_id,
                        "mode": "script",
                        "new_text": cleaned_text or beat.spoken_text,
                    },
                ),
                dedupe_tag="emoji",
            )

    tel = dict(telemetry or {})

    # 3. Black frames > 0 or resolution/FPS mismatch
    black_segs = int(tel.get("black_frame_segments") or 0)
    if black_segs > 0:
        _add_issue(
            CriticIssue(
                beat_id=None,
                code="black_frame_detected",
                severity="block",
                message_zh=f"成片检测到 {black_segs} 处黑帧片段，需要重新导出修正。",
                one_click_fix_label_zh="重新导出修正",
                suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
            )
        )
    if "width" in tel and "height" in tel:
        w = int(tel["width"])
        h = int(tel["height"])
        if w != 1080 or h != 1920:
            _add_issue(
                CriticIssue(
                    beat_id=None,
                    code="resolution_mismatch",
                    severity="block",
                    message_zh=f"成片分辨率为 {w}×{h}，不符合竖屏 1080×1920 规范。",
                    one_click_fix_label_zh="重新导出修正",
                    suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
                )
            )
    if "fps" in tel:
        fps_val = float(tel["fps"])
        if abs(fps_val - 30.0) > 0.5:
            _add_issue(
                CriticIssue(
                    beat_id=None,
                    code="fps_mismatch",
                    severity="block",
                    message_zh=f"成片帧率为 {fps_val:.1f}，不符合 30fps 规范。",
                    one_click_fix_label_zh="重新导出修正",
                    suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
                )
            )

    # 4. Loudness deviation outside -14.0 ± 1.0 LUFS or silence dead zones
    if "lufs" in tel and tel["lufs"] is not None:
        lufs_val = float(tel["lufs"])
        if lufs_val > -60.0 and abs(lufs_val - (-14.0)) > 1.0:
            _add_issue(
                CriticIssue(
                    beat_id=None,
                    code="loudness_out_of_range",
                    severity="block",
                    message_zh=f"整片响度偏离标准范围（当前 {lufs_val:.1f}），建议重新校准导出。",
                    one_click_fix_label_zh="重新校准音量",
                    suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
                )
            )
    silence_count = int(tel.get("silence_dead_zones_count") or 0)
    if silence_count > 0:
        _add_issue(
            CriticIssue(
                beat_id=None,
                code="audio_silence_dead_zone",
                severity="block",
                message_zh=f"成片音频存在 {silence_count} 处异常长静音区，建议检查配音后重导出。",
                one_click_fix_label_zh="重新检查导出",
                suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
            )
        )

    # 5. Severe A/V duration desync (|video_dur - audio_dur| > 0.6s)
    if (
        "video_duration_sec" in tel
        and "audio_duration_sec" in tel
        and tel["audio_duration_sec"] is not None
        and float(tel["audio_duration_sec"]) > 0
    ):
        desync = abs(float(tel["video_duration_sec"]) - float(tel["audio_duration_sec"]))
        if desync > 0.6:
            _add_issue(
                CriticIssue(
                    beat_id=None,
                    code="av_desync",
                    severity="block",
                    message_zh=f"音画时长偏差达到 {desync:.2f} 秒，需要重新对齐导出。",
                    one_click_fix_label_zh="重新对齐导出",
                    suggested_hotfix_payload={"action": "reexport", "force_rerender": True},
                )
            )

    verdict = "block" if any(i.severity == "block" for i in issues) else "pass"
    report_body = {
        "episode_id": episode.episode_id,
        "verdict": verdict,
        "issues": [i.model_dump(mode="json") for i in issues],
        "telemetry": {**tel, "contact_sheet_path": contact_sheet_path},
        "isolated_session_backend": "cold_start_stateless_python",
        "checked_at": utc_now_iso(),
    }
    raw_bytes = json.dumps(report_body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    cas = MediaCASStore(cas_dir)
    digest, _, _ = cas.put_bytes(raw_bytes, bucket=CRITIC_REPORTS_BUCKET, ext=".json")

    report = CriticReport(
        report_id=f"crt_{uuid.uuid4().hex[:10]}",
        cas_sha256=digest,
        episode_id=episode.episode_id,
        verdict=verdict,  # type: ignore[arg-type]
        issues=issues,
        telemetry=report_body["telemetry"],
        isolated_session_backend="cold_start_stateless_python",
        checked_at=report_body["checked_at"],
    )
    pointer_json = build_compact_critic_pointer(report)
    return report, pointer_json

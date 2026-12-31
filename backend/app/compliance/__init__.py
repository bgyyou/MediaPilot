"""MediaPilot Stage 3 Compliance Scanner & Boss Plain-Speech Rewriter (`backend/app/compliance/`)."""

from app.compliance.plain_rewriter import (
    CORPORATE_ENGINEERING_JARGON_REPLACEMENTS,
    BossPlainSpeechRewriter,
    ScriptRewriteRequest,
    ScriptRewriteResponse,
    deterministic_boss_plain_rewrite,
    find_engineering_jargon_hits,
)
from app.compliance.redline_scanner import (
    BUILTIN_REDLINE_RULES,
    BeatComplianceResult,
    ComplianceMatch,
    ComplianceScanRequest,
    ComplianceScanResponse,
    RedlineCategory,
    RedlineRuleEntry,
    RedlineScanner,
    RedlineSeverity,
)

__all__ = [
    "BUILTIN_REDLINE_RULES",
    "BeatComplianceResult",
    "BossPlainSpeechRewriter",
    "CORPORATE_ENGINEERING_JARGON_REPLACEMENTS",
    "ComplianceMatch",
    "ComplianceScanRequest",
    "ComplianceScanResponse",
    "RedlineCategory",
    "RedlineRuleEntry",
    "RedlineScanner",
    "RedlineSeverity",
    "ScriptRewriteRequest",
    "ScriptRewriteResponse",
    "deterministic_boss_plain_rewrite",
    "find_engineering_jargon_hits",
]

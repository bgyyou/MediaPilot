"""Layer 4: Undo & Correction Auto-Distillation (`backend/app/intent/distiller.py`).

Extracts durable creator taste rules from Pilot Bar corrections and 1-click Undo
feedback, writing dated rules to `TASTE_MEMORY.md` and audit records to `FLIGHT_LOG.md`.
"""

from __future__ import annotations

import re

from app.memory.store import MemoryStore
from app.schemas import Beat, utc_today_str

_DISTILL_MARKERS: tuple[str, ...] = (
    "以后别",
    "以后不要",
    "别再用",
    "不要用",
    "记住以后",
    "严禁用",
    "开头别用",
    "开头不要",
    "结尾别用",
    "永远不要",
)

_RULE_SPLIT_RE = re.compile(r"[；;。！!\n]+")


class TasteDistiller:
    """Distills creator corrections and undo feedback into WorkBuddy explicit Markdown memory."""

    def __init__(self, memory: MemoryStore) -> None:
        self.memory = memory

    @staticmethod
    def extract_inline_rule(utterance: str) -> str | None:
        clean = utterance.strip()
        if not any(marker in clean for marker in _DISTILL_MARKERS):
            return None
        clauses = [c.strip() for c in _RULE_SPLIT_RE.split(clean) if c.strip()]
        for clause in clauses:
            if any(marker in clause for marker in _DISTILL_MARKERS):
                return clause
        return clean

    def maybe_distill_from_utterance(self, utterance: str, beat: Beat) -> str | None:
        extracted = self.extract_inline_rule(utterance)
        if not extracted:
            return None
        dated_rule = f"[{utc_today_str()}] {extracted}"
        self.memory.distill(
            summary=f"根据第 {beat.scene_index:02d} 镜修订自动提炼偏好：{extracted}",
            taste_rule=dated_rule,
            dated=True,
        )
        return f"- {dated_rule}"

    def distill_from_undo(
        self,
        *,
        episode_id: str,
        target_rev: int | None,
        beat_id: str | None,
        correction_note: str | None,
        rolled_back: bool,
    ) -> str | None:
        scope_label = f"单镜 {beat_id}" if beat_id else "整片"
        rev_part = f"至 REV {target_rev:02d}" if target_rev is not None else ""
        note = (correction_note or "").strip().lstrip("-").strip()

        if note:
            dated_rule = f"[{utc_today_str()}] {note}"
            audit_summary = (
                f"{episode_id} · 撤销/纠偏蒸馏（{scope_label}{rev_part}）：{note}"
            )
            self.memory.distill(
                summary=audit_summary,
                taste_rule=dated_rule,
                dated=True,
            )
            return f"- {dated_rule}"

        if rolled_back:
            self.memory.append_flight_log(
                "UNDO",
                f"{episode_id} · 用户一键撤销{scope_label}修改{rev_part}",
            )
        return None

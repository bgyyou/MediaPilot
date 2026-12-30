"""On-demand Skill & MCP Registry (KV-Cache safe tail-appended skill loader)."""

from __future__ import annotations

import json
from pathlib import Path

from app.schemas import SkillDefinition, SkillInjectionResult

_CATALOG_PATH = Path(__file__).resolve().parent / "catalog.json"


class SkillRegistry:
    """Declarative registry that loads specialist skills on demand at conversation tail."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillDefinition] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        raw_items = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
        for item in raw_items:
            self.register(SkillDefinition.model_validate(item))

    def register(self, skill: SkillDefinition) -> None:
        self._skills[skill.skill_id] = skill

    def list_all(self) -> list[SkillDefinition]:
        return [self._skills[k] for k in sorted(self._skills.keys())]

    def get(self, skill_id: str) -> SkillDefinition:
        if skill_id not in self._skills:
            raise KeyError(f"Skill not found: {skill_id}")
        return self._skills[skill_id]

    def static_catalog_index_text(self) -> str:
        """Deterministic sorted 1-line directory safe for inclusion in the frozen prefix."""
        lines = [
            f"- {sk.skill_id} ({sk.protocol}): {sk.summary}"
            for sk in self.list_all()
        ]
        return "\n".join(lines)

    def resolve(self, intent: str, segment_code: str | None = None, limit: int = 2) -> SkillInjectionResult:
        haystack = f"{intent} {segment_code or ''}".lower()
        scored: list[tuple[int, SkillDefinition]] = []
        for skill in self._skills.values():
            hits = sum(1 for trigger in skill.triggers if trigger.lower() in haystack)
            if hits > 0:
                scored.append((hits, skill))
        scored.sort(key=lambda item: (-item[0], item[1].skill_id))
        selected = [skill for _, skill in scored[:limit]]
        if not selected:
            selected = [self._skills["owner_plain_speech"]]
        return SkillInjectionResult(
            intent=intent,
            selected_skills=selected,
            total_token_budget=sum(s.token_budget for s in selected),
        )

"""On-demand Skill & MCP Registry (prevents permanent prompt bloat in Pilot Director)."""

from __future__ import annotations

from app.schemas import SkillDefinition, SkillInjectionResult


class SkillRegistry:
    """Declarative registry that injects only the relevant skills for the active segment."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillDefinition] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        defaults = [
            SkillDefinition(
                skill_id="owner_plain_speech",
                name="Owner Plain-Speech Ledger",
                protocol="skill",
                triggers=["script", "hook", "口播", "台词", "大白话", "rewrite", "SLATE"],
                summary="Enforces candid small-business boss phrasing with concrete invoice facts and zero AI clichés.",
                prompt_fragment=(
                    "Use short, spoken sentences grounded in concrete cartons, invoices, and freight slips. "
                    "Ban corporate buzzwords and hype openings."
                ),
                token_budget=140,
            ),
            SkillDefinition(
                skill_id="cinema_pacing_cadence",
                name="Breath & Silence Cadence",
                protocol="skill",
                triggers=["pause", "silence", "cadence", "rhythm", "气口", "节奏", "PACING"],
                summary="Places deliberate PAUSE 0.4S and SILENCE 0.9S markers before twists and proof reveals.",
                prompt_fragment=(
                    "Insert PAUSE 0.4S before tonal turns and SILENCE 0.9S before numerical ledger reveals. "
                    "Target -14.0 LUFS broadcast consistency."
                ),
                token_budget=120,
            ),
            SkillDefinition(
                skill_id="a24_visual_slate",
                name="A24 9:16 Visual Blueprint",
                protocol="mcp",
                triggers=["visual", "frame", "monitor", "9:16", "镜头", "画面", "VISUAL"],
                summary="Directs full-bleed warm obsidian (#0A0A09) frames with Instrument Serif titles and hairline grids.",
                prompt_fragment=(
                    "Compose full-bleed 9:16 frames on #0A0A09 obsidian with #F4F1EA archival ivory serif type "
                    "and sub-2% #D9381E REC vermilion signal markers. Zero emojis, zero neon gradients."
                ),
                token_budget=160,
            ),
            SkillDefinition(
                skill_id="authentic_screen_capture",
                name="Human-Paced Screen Capture",
                protocol="mcp",
                triggers=["capture", "screen", "demo", "录屏", "实操", "CAPTURE"],
                summary="Plans authentic cursor dwell and ledger walkthrough captures via ComputerUseOperator.",
                prompt_fragment=(
                    "Record genuine document comparisons with natural human dwell (650ms-1100ms) "
                    "and clean 9:16 crop regions without synthetic zooms."
                ),
                token_budget=150,
            ),
            SkillDefinition(
                skill_id="ruthless_critic_audit",
                name="Ruthless Critic Slop Gate",
                protocol="skill",
                triggers=["review", "audit", "critic", "qa", "审片", "质检", "CRITIC"],
                summary="Blocks emojis, neon slop, cliché language, and pacing drift before export.",
                prompt_fragment=(
                    "Reject any beat containing emojis, neon gradients, AI clichés, or unverified numeric claims. "
                    "Return actionable line-level fixes."
                ),
                token_budget=130,
            ),
        ]
        for skill in defaults:
            self.register(skill)

    def register(self, skill: SkillDefinition) -> None:
        self._skills[skill.skill_id] = skill

    def list_all(self) -> list[SkillDefinition]:
        return list(self._skills.values())

    def get(self, skill_id: str) -> SkillDefinition:
        if skill_id not in self._skills:
            raise KeyError(f"Skill not found: {skill_id}")
        return self._skills[skill_id]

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

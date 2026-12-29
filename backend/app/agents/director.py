"""Pilot Director: model-driven dynamic flight planner with offline deterministic fallback."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import httpx

from app.config import Settings
from app.memory.store import MemoryStore
from app.schemas import (
    EpisodeSnapshot,
    FlightPlan,
    FlightPlanActionRequest,
    FlightSegment,
    MemoryTier,
    utc_now_iso,
)
from app.skills.registry import SkillRegistry


class PilotDirector:
    """Orchestrates dynamic production segments with human-in-the-loop Checkpoints."""

    def __init__(
        self,
        settings: Settings,
        memory_store: MemoryStore,
        skill_registry: SkillRegistry,
    ) -> None:
        self.settings = settings
        self.memory_store = memory_store
        self.skill_registry = skill_registry
        self._plans_dir = settings.data_dir / "plans"
        self._plans_dir.mkdir(parents=True, exist_ok=True)

    def _plan_path(self, episode_id: str) -> Path:
        return self._plans_dir / f"{episode_id}.plan.json"

    def get_or_create_plan(self, episode: EpisodeSnapshot, intent: str | None = None) -> FlightPlan:
        path = self._plan_path(episode.episode_id)
        if path.exists() and intent is None:
            return FlightPlan.model_validate_json(path.read_text(encoding="utf-8"))
        plan = self._generate_plan(episode, intent or f"Direct {episode.title}")
        self._save_plan(plan)
        return plan

    def _save_plan(self, plan: FlightPlan) -> None:
        self._plan_path(plan.episode_id).write_text(
            plan.model_dump_json(indent=2), encoding="utf-8"
        )

    def _try_llm_rationale(self, episode: EpisodeSnapshot, intent: str, skill_names: list[str]) -> str | None:
        if not self.settings.has_live_llm:
            return None
        soul = self.memory_store.read(MemoryTier.SOUL).content[:400]
        try:
            response = httpx.post(
                f"{self.settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
                json={
                    "model": self.settings.llm_model,
                    "temperature": 0.2,
                    "max_tokens": 120,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are MediaPilot's Pilot Director. Return one concise Chinese sentence "
                                "explaining the directing plan. No emojis."
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"Episode: {episode.title}\nIntent: {intent}\nSkills: {skill_names}\nSoul: {soul}",
                        },
                    ],
                },
                timeout=6.0,
            )
            response.raise_for_status()
            data = response.json()
            text = data["choices"][0]["message"]["content"].strip()
            return text or None
        except Exception:
            return None

    def _generate_plan(self, episode: EpisodeSnapshot, intent: str) -> FlightPlan:
        first_skills = self.skill_registry.resolve(f"{intent} script pacing", "SLATE")
        visual_skills = self.skill_registry.resolve("9:16 visual frame monitor", "VISUAL")
        critic_skills = self.skill_registry.resolve("review critic audit", "CRITIC")

        segments = [
            FlightSegment(
                segment_id="seg-01",
                order=1,
                code="SLATE",
                title="台词与气口定稿",
                objective="逐句核对老板大白话台词，确认 PAUSE / SILENCE 呼吸节奏与真实单据出处。",
                specialist="PilotDirector",
                skill_ids=[s.skill_id for s in first_skills.selected_skills],
                status="active",
                checkpoint_prompt="请确认首镜钩子与停顿节奏，可直接在左栏改字生成新快照。",
            ),
            FlightSegment(
                segment_id="seg-02",
                order=2,
                code="VISUAL",
                title="9:16 全屏构图分叉",
                objective="由 VisualCodeArtist 按 DESIGN.md 暖黑暗房规范生成单镜变体并在监视器对比。",
                specialist="VisualCodeArtist",
                skill_ids=[s.skill_id for s in visual_skills.selected_skills],
                status="pending",
                checkpoint_prompt="在右侧监视器切换 A/B 构图变体并锁定视觉基调。",
            ),
            FlightSegment(
                segment_id="seg-03",
                order=3,
                code="CAPTURE",
                title="真实证据录屏编排",
                objective="由 ComputerUseOperator 规划拟人化单据核对走位，确保每条数字可溯源。",
                specialist="ComputerUseOperator",
                skill_ids=["authentic_screen_capture"],
                status="pending",
                checkpoint_prompt="核对证据源编号，决定保留实操录屏或跳过改用纯字幕卡。",
            ),
            FlightSegment(
                segment_id="seg-04",
                order=4,
                code="CRITIC",
                title="冷酷审片门禁",
                objective="由 RuthlessCritic 扫描套话、Emoji、节奏断层，通过后锁定发布快照。",
                specialist="RuthlessCritic",
                skill_ids=[s.skill_id for s in critic_skills.selected_skills],
                status="pending",
                checkpoint_prompt="确认终审无异议后即可固化当前 Revision。",
            ),
        ]

        injected = sorted({sid for seg in segments for sid in seg.skill_ids})
        llm_rationale = self._try_llm_rationale(episode, intent, injected)
        mode = "llm" if llm_rationale else "deterministic_offline"
        rationale = llm_rationale or (
            f"已依据 PILOT_SOUL 与 TASTE_MEMORY 为《{episode.title}》规划 4 段式动态航程，"
            "按需挂载专家 Skill，每段均支持人工确认、增补或跳过。"
        )
        return FlightPlan(
            plan_id=f"plan-{uuid4().hex[:8]}",
            episode_id=episode.episode_id,
            mode=mode,
            rationale=rationale,
            segments=segments,
            injected_skills=injected,
            updated_at=utc_now_iso(),
        )

    def _advance_active(self, segments: list[FlightSegment]) -> list[FlightSegment]:
        has_active = any(seg.status == "active" for seg in segments)
        if not has_active:
            for seg in segments:
                if seg.status == "pending":
                    seg.status = "active"
                    break
        for idx, seg in enumerate(segments, start=1):
            seg.order = idx
        return segments

    def apply_action(self, episode: EpisodeSnapshot, req: FlightPlanActionRequest) -> FlightPlan:
        if req.action == "generate":
            plan = self._generate_plan(episode, req.intent or f"Direct {episode.title}")
            self._save_plan(plan)
            self.memory_store.append_flight_log(
                "PLAN", f"Generated dynamic flight plan {plan.plan_id} for {episode.episode_id}"
            )
            return plan

        plan = self.get_or_create_plan(episode)
        segments = [seg.model_copy() for seg in plan.segments]

        if req.action in ("confirm", "skip"):
            target = next(
                (s for s in segments if req.segment_id and s.segment_id == req.segment_id),
                next((s for s in segments if s.status == "active"), None),
            )
            if target is None:
                raise ValueError("No active or matching segment available for this action.")
            target.status = "confirmed" if req.action == "confirm" else "skipped"
            if req.user_note:
                target.user_note = req.user_note.strip()
            segments = self._advance_active(segments)
            self.memory_store.append_flight_log(
                req.action.upper(),
                f"{episode.episode_id} · {target.code} ({target.title}) marked {target.status}",
            )
        elif req.action == "insert":
            if not req.custom_title or not req.custom_title.strip():
                raise ValueError("custom_title is required when inserting a segment.")
            active_idx = next((i for i, s in enumerate(segments) if s.status == "active"), len(segments) - 1)
            resolved = self.skill_registry.resolve(f"{req.custom_title} {req.custom_objective or ''}")
            new_seg = FlightSegment(
                segment_id=f"seg-{uuid4().hex[:6]}",
                order=active_idx + 2,
                code="CUSTOM",
                title=req.custom_title.strip(),
                objective=(req.custom_objective or "用户自定义增补导演检查环节。").strip(),
                specialist="PilotDirector",
                skill_ids=[s.skill_id for s in resolved.selected_skills],
                status="pending",
                checkpoint_prompt="完成增补环节检查后点击确认推进。",
            )
            segments.insert(active_idx + 1, new_seg)
            segments = self._advance_active(segments)
            self.memory_store.append_flight_log(
                "INSERT", f"{episode.episode_id} · inserted custom segment '{new_seg.title}'"
            )

        updated = plan.model_copy(
            update={
                "segments": segments,
                "injected_skills": sorted({sid for s in segments for sid in s.skill_ids}),
                "updated_at": utc_now_iso(),
            }
        )
        self._save_plan(updated)
        return updated

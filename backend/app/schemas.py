"""Strongly-typed Pydantic v2 domain contracts for MediaPilot."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MemoryTier(str, Enum):
    SOUL = "soul"
    TASTE = "taste"
    FLIGHT_LOG = "flight_log"


class MemoryDocument(BaseModel):
    tier: MemoryTier
    filename: str
    title: str
    description: str
    content: str
    updated_at: str


class MemoryUpdateRequest(BaseModel):
    content: str = Field(..., min_length=1, description="Full Markdown content for this tier")


class MemoryDistillRequest(BaseModel):
    summary: str = Field(..., min_length=3, max_length=600)
    taste_rule: str | None = Field(default=None, max_length=240)


class SkillDefinition(BaseModel):
    skill_id: str
    name: str
    protocol: Literal["skill", "mcp"] = "skill"
    triggers: list[str]
    summary: str
    prompt_fragment: str
    token_budget: int = Field(..., ge=32, le=2048)


class SkillResolveRequest(BaseModel):
    intent: str = Field(..., min_length=1)
    segment_code: str | None = None


class SkillInjectionResult(BaseModel):
    intent: str
    selected_skills: list[SkillDefinition]
    total_token_budget: int


class PauseCue(BaseModel):
    kind: Literal["PAUSE", "SILENCE"]
    seconds: float = Field(..., gt=0.0, le=5.0)
    position: Literal["before", "inline", "after"] = "after"


class BeatVariant(BaseModel):
    variant_id: str
    label: str
    composition: str
    camera_note: str
    headline_overlay: str
    sub_caption: str
    visual_motif: Literal["ledger_diff", "split_invoice", "macro_stamp", "quiet_slate", "receipt_proof"]


class Beat(BaseModel):
    beat_id: str
    scene_index: int = Field(..., ge=1)
    timecode: str
    duration_sec: float = Field(..., gt=0.0)
    spoken_text: str
    pause_cues: list[PauseCue] = Field(default_factory=list)
    visual_directive: str
    framing_label: str
    lufs_target: float = -14.0
    active_variant_id: str
    variants: list[BeatVariant] = Field(default_factory=list)
    source_evidence: str


class EpisodeProposal(BaseModel):
    index_code: str
    episode_id: str
    title: str
    owner_hook: str
    estimated_duration: str
    source_material: str
    angle_tag: str
    is_sample_slate: bool = True
    beat_count: int


class EpisodeSnapshot(BaseModel):
    episode_id: str
    title: str
    slate_label: str
    is_sample_slate: bool = True
    fps: int = 30
    aspect_ratio: str = "9:16"
    target_lufs: float = -14.0
    beats: list[Beat]
    updated_at: str = Field(default_factory=utc_now_iso)


class RevisionRecord(BaseModel):
    rev_number: int = Field(..., ge=1)
    rev_label: str
    blob_hash: str
    parent_hash: str | None = None
    summary: str
    changed_beat_id: str | None = None
    created_at: str = Field(default_factory=utc_now_iso)


class EpisodeDetailResponse(BaseModel):
    episode: EpisodeSnapshot
    current_revision: RevisionRecord
    revisions: list[RevisionRecord]


class BeatUpdateRequest(BaseModel):
    spoken_text: str | None = Field(default=None, min_length=1, max_length=600)
    pause_cues: list[PauseCue] | None = None
    visual_directive: str | None = Field(default=None, min_length=1, max_length=300)
    active_variant_id: str | None = None
    note: str | None = Field(default=None, max_length=200)


class RollbackRequest(BaseModel):
    target_rev: int = Field(..., ge=1)
    beat_id: str | None = Field(
        default=None,
        description="If provided, performs a single-beat rollback; otherwise rolls back the entire episode.",
    )


class FlightSegment(BaseModel):
    segment_id: str
    order: int = Field(..., ge=1)
    code: str
    title: str
    objective: str
    specialist: Literal["PilotDirector", "VisualCodeArtist", "ComputerUseOperator", "RuthlessCritic"]
    skill_ids: list[str] = Field(default_factory=list)
    status: Literal["pending", "active", "confirmed", "skipped"] = "pending"
    checkpoint_prompt: str
    user_note: str | None = None


class FlightPlan(BaseModel):
    plan_id: str
    episode_id: str
    mode: Literal["llm", "deterministic_offline"]
    rationale: str
    segments: list[FlightSegment]
    injected_skills: list[str]
    updated_at: str = Field(default_factory=utc_now_iso)


class FlightPlanActionRequest(BaseModel):
    episode_id: str
    action: Literal["generate", "confirm", "skip", "insert"] = "generate"
    intent: str | None = None
    segment_id: str | None = None
    custom_title: str | None = None
    custom_objective: str | None = None
    user_note: str | None = None


class SpecialistRequest(BaseModel):
    episode_id: str
    beat_id: str | None = None
    instruction: str = ""


class SpecialistArtifact(BaseModel):
    specialist: Literal["VisualCodeArtist", "ComputerUseOperator", "RuthlessCritic"]
    episode_id: str
    beat_id: str | None = None
    status: Literal["approved", "ready", "needs_revision"]
    headline: str
    notes: list[str]
    payload: dict[str, object] = Field(default_factory=dict)


class VaultVoicePersona(BaseModel):
    persona_id: str
    name: str
    cadence: str
    provider: str
    sample_quote: str
    lufs_profile: str


class VaultStyleDna(BaseModel):
    dna_id: str
    name: str
    origin: str
    avg_shot_sec: float
    palette_summary: str
    typography_note: str
    status: Literal["active", "v0.3_extractable"]


class VaultAmmoItem(BaseModel):
    ammo_id: str
    label: str
    source_type: str
    trace_ref: str
    excerpt: str
    verified: bool = True


class VaultResponse(BaseModel):
    voice_personas: list[VaultVoicePersona]
    style_dna_packs: list[VaultStyleDna]
    ammo_lattice: list[VaultAmmoItem]

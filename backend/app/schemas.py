"""Strongly-typed Pydantic v2 domain contracts for MediaPilot."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


StageName = Literal["topics", "script", "voice", "visual", "reel"]
BlastRadiusPolicy = Literal["auto_tier1", "propose_tier2", "confirm_tier3"]
ExecutionTier = Literal["tier1_silent", "tier2_fork", "tier3_confirm"]
VideoThemeId = Literal["editorial_bright_magazine", "clean_white_infographic", "dark_cinema"]
BgmPresetId = Literal[
    "upbeat_funk_pluck",
    "corporate_intel_pulse",
    "minimal_tech_pulse",
    "calm_financial_piano",
    "crisp_business_groove",
    "none",
]
VoicePacePreset = Literal["punchy_1.2x", "standard_1.0x", "fast_1.28x"]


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


class WordTimestamp(BaseModel):
    word: str
    start_s: float = Field(..., ge=0.0)
    end_s: float = Field(..., ge=0.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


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
    source_kind: Literal[
        "computer_use_capture",
        "hyperframes_motion",
        "ai_image_still",
        "ai_video_clip",
        "user_footage",
    ] = "hyperframes_motion"
    voice_mood: str = "平实算账"
    voice_id: str | None = None
    audio_sha256: str | None = None
    audio_url: str | None = None
    audio_provider: str | None = None
    audio_tier: str | None = None
    measured_lufs: float | None = None
    true_peak_dbfs: float | None = None
    word_timestamps: list[WordTimestamp] = Field(default_factory=list)
    visual_sha256: str | None = None
    visual_url: str | None = None
    visual_thumb_url: str | None = None
    visual_provider: str | None = None
    visual_template_id: str | None = None
    visual_fps: float | None = None
    visual_width: int | None = None
    visual_height: int | None = None
    visual_codec: str | None = None
    visual_theme: VideoThemeId | None = None
    bgm_preset: BgmPresetId | None = None
    pace_preset: VoicePacePreset | None = None
    effective_speaking_cps: float | None = None


class EpisodeProposal(BaseModel):
    index_code: str
    episode_id: str
    pack_id: str = "fde_enterprise"
    title: str
    owner_hook: str
    estimated_duration: str
    source_material: str
    angle_tag: str
    cover_image: str = "/editorial/slate-01-warehouse.webp"
    is_sample_slate: bool = True
    beat_count: int
    cited_doc_ids: list[str] = Field(default_factory=list)


class EpisodeSnapshot(BaseModel):
    episode_id: str
    title: str
    slate_label: str
    cover_image: str = "/editorial/slate-01-warehouse.webp"
    is_sample_slate: bool = True
    fps: int = 30
    aspect_ratio: str = "9:16"
    target_lufs: float = -14.0
    visual_theme: VideoThemeId = "editorial_bright_magazine"
    bgm_preset: BgmPresetId = "upbeat_funk_pluck"
    pace_preset: VoicePacePreset = "punchy_1.2x"
    beats: list[Beat]
    disclaimer_footer: str = ""
    active_export_sha256: str | None = None
    active_export_url: str | None = None
    updated_at: str = Field(default_factory=utc_now_iso)


class RevisionRecord(BaseModel):
    rev_id: str = ""
    rev_number: int = Field(..., ge=1)
    rev_label: str
    branch_id: str = "main"
    parent_rev_id: str | None = None
    pi_entry_id: str | None = None
    blob_hash: str
    parent_hash: str | None = None
    summary: str
    changed_beat_id: str | None = None
    restored_from_rev: int | None = None
    created_at: str = Field(default_factory=utc_now_iso)

    @model_validator(mode="after")
    def _ensure_rev_id(self) -> "RevisionRecord":
        if not self.rev_id:
            short_hash = self.blob_hash[:10] if self.blob_hash else "0000000000"
            self.rev_id = f"rev_{self.rev_number:04d}_{short_hash}"
        return self


class RevisionTreeNode(BaseModel):
    rev_id: str
    rev_number: int
    rev_label: str
    branch_id: str
    parent_rev_id: str | None = None
    pi_entry_id: str | None = None
    blob_hash: str
    summary: str
    changed_beat_id: str | None = None
    restored_from_rev: int | None = None
    is_head: bool = False
    created_at: str


class EpisodeTreeResponse(BaseModel):
    episode_id: str
    active_branch: str
    head_rev_id: str
    pi_session_file: str | None = None
    pi_leaf_id: str | None = None
    synced: bool = True
    branches: dict[str, str] = Field(default_factory=dict)
    nodes: list[RevisionTreeNode] = Field(default_factory=list)


class ForkBranchRequest(BaseModel):
    branch_id: str = Field(..., min_length=1, max_length=48, pattern=r"^[A-Za-z0-9_-]+$")
    from_rev: int | None = Field(default=None, ge=1)
    summary: str | None = Field(default=None, max_length=200)


class EpisodeDetailResponse(BaseModel):
    episode: EpisodeSnapshot
    current_revision: RevisionRecord
    revisions: list[RevisionRecord]


class BeatUpdateRequest(BaseModel):
    spoken_text: str | None = Field(default=None, min_length=1, max_length=600)
    pause_cues: list[PauseCue] | None = None
    visual_directive: str | None = Field(default=None, min_length=1, max_length=300)
    active_variant_id: str | None = None
    source_kind: Literal[
        "computer_use_capture",
        "hyperframes_motion",
        "ai_image_still",
        "ai_video_clip",
        "user_footage",
    ] | None = None
    voice_mood: str | None = Field(default=None, max_length=40)
    duration_sec: float | None = Field(default=None, gt=0.0, le=120.0)
    voice_id: str | None = Field(default=None, max_length=96)
    audio_sha256: str | None = Field(default=None, max_length=64)
    audio_url: str | None = Field(default=None, max_length=240)
    audio_provider: str | None = Field(default=None, max_length=64)
    audio_tier: str | None = Field(default=None, max_length=32)
    measured_lufs: float | None = None
    true_peak_dbfs: float | None = None
    word_timestamps: list[WordTimestamp] | None = None
    visual_sha256: str | None = Field(default=None, max_length=64)
    visual_url: str | None = Field(default=None, max_length=240)
    visual_thumb_url: str | None = Field(default=None, max_length=240)
    visual_provider: str | None = Field(default=None, max_length=64)
    visual_template_id: str | None = Field(default=None, max_length=80)
    visual_fps: float | None = None
    visual_width: int | None = None
    visual_height: int | None = None
    visual_codec: str | None = Field(default=None, max_length=32)
    visual_theme: VideoThemeId | None = None
    bgm_preset: BgmPresetId | None = None
    pace_preset: VoicePacePreset | None = None
    effective_speaking_cps: float | None = None
    note: str | None = Field(default=None, max_length=200)


class EpisodeCreativeProfileRequest(BaseModel):
    visual_theme: VideoThemeId | None = None
    bgm_preset: BgmPresetId | None = None
    pace_preset: VoicePacePreset | None = None
    note: str | None = Field(default=None, max_length=200)


class BeatCreateRequest(BaseModel):
    after_beat_id: str | None = Field(
        default=None,
        max_length=64,
        description="Insert after this beat_id; '__start__' inserts at scene 01; None appends at tail.",
    )
    spoken_text: str = Field(..., min_length=1, max_length=600)
    pause_cues: list[PauseCue] = Field(
        default_factory=lambda: [PauseCue(kind="PAUSE", seconds=0.22, position="after")]
    )
    voice_mood: str = Field(default="平实算账", max_length=40)
    visual_directive: str = Field(
        default="暖黑留白配象牙白衬线主标题，聚焦真实业务单据细节。",
        max_length=300,
    )
    source_evidence: str = Field(default="现场单据与台账核对记录", max_length=200)
    note: str | None = Field(default=None, max_length=200)


class BeatsReorderRequest(BaseModel):
    beat_ids: list[str] = Field(..., min_length=1)
    note: str | None = Field(default=None, max_length=200)


class RollbackRequest(BaseModel):
    target_rev: int = Field(..., ge=1)
    beat_id: str | None = Field(
        default=None,
        description="If provided, performs a single-beat rollback; otherwise rolls back the entire episode.",
    )


class FocusContext(BaseModel):
    active_stage: StageName = "script"
    focused_shot_id: str | None = None
    playback_sec: float | None = Field(default=None, ge=0.0)
    selected_text: str | None = None
    selected_range: tuple[int, int] | None = None


class IntentRequest(BaseModel):
    episode_id: str
    utterance: str = Field(..., min_length=1, max_length=600)
    focus: FocusContext = Field(default_factory=FocusContext)


class IntentConfirmRequest(BaseModel):
    episode_id: str
    confirm_token: str = Field(..., min_length=4, max_length=120)


class IntentUndoRequest(BaseModel):
    episode_id: str
    target_rev: int | None = Field(default=None, ge=1)
    beat_id: str | None = None
    correction_note: str | None = Field(
        default=None,
        max_length=240,
        description="Optional one-sentence creator correction feedback distilled into TASTE_MEMORY.md.",
    )
    skip_rollback: bool = Field(
        default=False,
        description="If true, records/distills the correction rule without repeating an already-applied rollback.",
    )


class IntentUndoResponse(BaseModel):
    episode_id: str
    rolled_back: bool
    summary: str
    distilled_rule: str | None = None
    episode_detail: EpisodeDetailResponse


class IntentResolvedTarget(BaseModel):
    beat_id: str | None = None
    scene_index: int | None = None
    scope: Literal["selected_text", "beat", "episode"] = "beat"
    active_stage: StageName = "script"


class IntentForkOption(BaseModel):
    option_id: str
    title: str
    preview_text: str
    visual_directive: str | None = None
    variant_id: str | None = None
    thumbnail_url: str | None = None
    source_kind: Literal[
        "computer_use_capture",
        "hyperframes_motion",
        "ai_image_still",
        "ai_video_clip",
        "user_footage",
    ] | None = None
    template_id: str | None = None


class IntentConfirmSpec(BaseModel):
    confirm_token: str
    message: str
    estimated_seconds: int = Field(..., ge=1)
    affected_beats: list[str] = Field(default_factory=list)
    operation: str = "capture_and_restitch"


class IntentNextCta(BaseModel):
    label: str
    target_stage: StageName
    enabled: bool = True
    quick_actions: list[str] = Field(default_factory=list)


class IntentResponse(BaseModel):
    intent_id: str
    episode_id: str
    resolved_target: IntentResolvedTarget
    execution_tier: ExecutionTier
    summary: str
    undo_rev_id: str | None = None
    undo_rev_number: int | None = None
    new_rev_id: str | None = None
    new_rev_number: int | None = None
    pi_entry_id: str | None = None
    fork_options: list[IntentForkOption] = Field(default_factory=list)
    confirm_spec: IntentConfirmSpec | None = None
    next_cta: IntentNextCta
    episode_detail: EpisodeDetailResponse | None = None


class KVCacheTelemetry(BaseModel):
    cache_mode: str = "scheme_b_dual_pipeline_implicit"
    # Pipeline 1: Fast Intent Router (short frozen instruction actually sent on /api/v1/intent)
    router_prefix_sha256: str = ""
    router_prefix_tokens_est: int = 0
    router_live_calls: int = 0
    router_active_model: str = "gemini-3-flash-preview"
    # Pipeline 2: Persistent Director Multi-Turn Session (>= 4,096 tok frozen prefix + tail skills)
    frozen_prefix_sha256: str = ""
    frozen_prefix_tokens_est: int = 0
    prefix_frozen_across_turns: bool = True
    turn_count: int = 0
    loaded_tail_skills: list[str] = Field(default_factory=list)
    prompt_tokens_total: int = 0
    cached_tokens_total: int = 0
    last_cache_hit_pct: float = 0.0
    avg_cache_hit_pct: float = 0.0
    soul_delta_count: int = 0


class DirectorTurnRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    tail_skill_id: str | None = None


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


# ---- Stage 5: Segment-Hashed Export, Single-Beat Ripple Hotfix & RuthlessCritic Gate ----


class CriticIssue(BaseModel):
    beat_id: str | None = None
    code: str
    severity: Literal["block", "warn"] = "block"
    message_zh: str
    one_click_fix_label_zh: str = "一键修复"
    suggested_hotfix_payload: dict[str, object] = Field(default_factory=dict)


class CriticReport(BaseModel):
    report_id: str
    cas_sha256: str
    episode_id: str
    verdict: Literal["pass", "block"]
    issues: list[CriticIssue] = Field(default_factory=list)
    telemetry: dict[str, object] = Field(default_factory=dict)
    isolated_session_backend: str = "python_isolated"
    checked_at: str = Field(default_factory=utc_now_iso)


class ExportSegmentRecord(BaseModel):
    beat_id: str
    scene_index: int = Field(..., ge=1)
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    duration_sec: float = Field(..., gt=0.0)
    seg_hash: str
    cache_hit: bool
    source_kind: str


class ExportArtifact(BaseModel):
    export_id: str
    episode_id: str
    revision_id: str
    video_sha256: str
    video_url: str
    contact_sheet_sha256: str
    contact_sheet_url: str
    segments: list[ExportSegmentRecord] = Field(default_factory=list)
    duration_sec: float = Field(..., gt=0.0)
    width: int = 1080
    height: int = 1920
    fps: float = 30.0
    codec: str = "h264"
    pix_fmt: str = "yuv420p"
    black_frame_segments: int = 0
    mean_luma: float = 0.0
    lufs: float = -14.0
    true_peak_dbfs: float = -1.5
    reused_beats: int = 0
    rerendered_beats: int = 0
    created_at: str = Field(default_factory=utc_now_iso)


class ExportRequest(BaseModel):
    mode: Literal["auto", "live", "stub"] = "auto"
    bypass_critic_for_test: bool = False
    force_rerender: bool = False
    pack_id: str = "fde_enterprise"


class ExportResponse(BaseModel):
    export_artifact: ExportArtifact
    critic_verdict: Literal["pass", "block"] = "pass"
    critic_pointer: str = ""
    critic_report: CriticReport | None = None
    episode_detail: EpisodeDetailResponse


class HotfixRequest(BaseModel):
    beat_id: str
    mode: Literal["script", "voice", "visual"]
    instruction: str | None = Field(default=None, max_length=300)
    new_text: str | None = Field(default=None, max_length=600)
    new_source_kind: Literal[
        "computer_use_capture",
        "hyperframes_motion",
        "ai_image_still",
        "ai_video_clip",
        "user_footage",
    ] | None = None
    new_visual_theme: VideoThemeId | None = None
    new_template_id: str | None = None
    voice_id: str | None = None
    render_mode: Literal["auto", "live", "stub"] = "auto"
    bypass_critic_for_test: bool = False
    pack_id: str = "fde_enterprise"


class HotfixResponse(BaseModel):
    episode_id: str
    beat_id: str
    mode: Literal["script", "voice", "visual"]
    hotfix_elapsed_ms: float
    reused_beat_ids: list[str]
    rerendered_beat_ids: list[str]
    previous_revision_id: str
    revision_id: str
    export_artifact: ExportArtifact
    critic_verdict: Literal["pass", "block"] = "pass"
    critic_pointer: str = ""
    episode_detail: EpisodeDetailResponse


class ExportRollbackRequest(BaseModel):
    target_revision_id: str = Field(..., min_length=4, max_length=120)


class ExportRollbackResponse(BaseModel):
    episode_id: str
    active_revision_id: str
    restored_from_revision_id: str
    video_sha256: str
    video_url: str
    pi_entry_id: str | None = None
    session_synced: bool = True
    export_artifact: ExportArtifact | None = None
    episode_detail: EpisodeDetailResponse


# ---- Stage 6: Reference-Film Style-DNA Extraction & Style Clone ----


class ShotInterval(BaseModel):
    index: int = Field(..., ge=1)
    start_sec: float = Field(..., ge=0.0)
    end_sec: float = Field(..., gt=0.0)
    duration_sec: float = Field(..., gt=0.0)


class StyleDnaExtractRequest(BaseModel):
    video_path: str | None = None
    filename: str = "reference.mp4"
    pack_id: str = "fde_enterprise"
    mode: Literal["auto", "stub"] = "auto"


class StyleDnaProfile(BaseModel):
    dna_id: str
    source_filename: str
    duration_sec: float = Field(..., gt=0.0)
    shot_count: int = Field(..., ge=1)
    avg_shot_sec: float = Field(..., gt=0.0)
    shot_intervals: list[ShotInterval] = Field(default_factory=list)
    dominant_color_temp: Literal["warm", "neutral", "cool"]
    subtitle_area_ratio: float = Field(..., ge=0.0, le=1.0)
    recommended_theme: VideoThemeId
    recommended_pace: VoicePacePreset
    transcript_segments: list[dict[str, object]] = Field(default_factory=list)
    full_transcript: str = ""
    dna_doc_id: str = ""
    script_doc_id: str = ""
    extraction_mode: Literal["ffmpeg_live", "deterministic_stub"]


class StyleDnaApplyRequest(BaseModel):
    topic_title: str = Field(..., min_length=2, max_length=120)
    pack_id: str = "fde_enterprise"
    episode_id: str | None = None


class StyleDnaApplyResponse(BaseModel):
    dna_id: str
    applied_theme: VideoThemeId
    applied_pace: VoicePacePreset
    episode_detail: EpisodeDetailResponse

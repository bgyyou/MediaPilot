export type MemoryTier = 'soul' | 'taste' | 'flight_log';

export type StageName = 'topics' | 'script' | 'voice' | 'visual' | 'reel';

export type ExecutionTier = 'tier1_silent' | 'tier2_fork' | 'tier3_confirm';

export type VisualSourceKind =
  | 'computer_use_capture'
  | 'hyperframes_motion'
  | 'ai_image_still'
  | 'ai_video_clip'
  | 'user_footage';

export type VideoThemeId =
  | 'editorial_bright_magazine'
  | 'clean_white_infographic'
  | 'dark_cinema';

export type BgmPresetId = 'upbeat_funk_pluck' | 'corporate_intel_pulse' | 'none';

export type VoicePacePreset = 'punchy_1.2x' | 'standard_1.0x' | 'fast_1.28x';

export interface MemoryDocument {
  tier: MemoryTier;
  filename: string;
  title: string;
  description: string;
  content: string;
  updated_at: string;
}

export interface SkillDefinition {
  skill_id: string;
  name: string;
  protocol: 'skill' | 'mcp';
  triggers: string[];
  summary: string;
  prompt_fragment: string;
  token_budget: number;
}

export interface PauseCue {
  kind: 'PAUSE' | 'SILENCE';
  seconds: number;
  position: 'before' | 'inline' | 'after';
}

export interface WordTimestamp {
  word: string;
  start_s: number;
  end_s: number;
  confidence?: number;
}

export type VisualMotif =
  | 'ledger_diff'
  | 'split_invoice'
  | 'macro_stamp'
  | 'quiet_slate'
  | 'receipt_proof';

export interface BeatVariant {
  variant_id: string;
  label: string;
  composition: string;
  camera_note: string;
  headline_overlay: string;
  sub_caption: string;
  visual_motif: VisualMotif;
}

export interface Beat {
  beat_id: string;
  scene_index: number;
  timecode: string;
  duration_sec: number;
  spoken_text: string;
  pause_cues: PauseCue[];
  visual_directive: string;
  framing_label: string;
  lufs_target: number;
  active_variant_id: string;
  variants: BeatVariant[];
  source_evidence: string;
  source_kind?: VisualSourceKind;
  voice_mood?: string;
  voice_id?: string | null;
  audio_sha256?: string | null;
  audio_url?: string | null;
  audio_provider?: string | null;
  audio_tier?: string | null;
  measured_lufs?: number | null;
  true_peak_dbfs?: number | null;
  word_timestamps?: WordTimestamp[];
  visual_sha256?: string | null;
  visual_url?: string | null;
  visual_thumb_url?: string | null;
  visual_provider?: string | null;
  visual_template_id?: string | null;
  visual_fps?: number | null;
  visual_width?: number | null;
  visual_height?: number | null;
  visual_codec?: string | null;
  visual_theme?: VideoThemeId | null;
  bgm_preset?: BgmPresetId | null;
  pace_preset?: VoicePacePreset | null;
  effective_speaking_cps?: number | null;
}

export interface ComplianceMatch {
  matched_text: string;
  pattern: string;
  start_char: number;
  end_char: number;
  category: 'platform_redirect' | 'ad_law_absolute' | 'financial_regulatory' | 'pack_risk_blacklist';
  severity: 'block' | 'warn';
  human_label: string;
  human_notice: string;
  reason: string;
  safe_replacement: string;
  beat_id?: string | null;
}

export interface BeatComplianceResult {
  beat_id: string;
  scene_index: number;
  clean: boolean;
  matches: ComplianceMatch[];
  safe_patched_text: string;
}

export interface ComplianceScanResponse {
  pack_id: string;
  backend_used: string;
  dictionary_size: number;
  clean: boolean;
  block_count: number;
  warn_count: number;
  matches: ComplianceMatch[];
  safe_patched_text: string;
  by_beat: BeatComplianceResult[];
  scan_ms: number;
}

export interface ScriptRewriteResponse {
  pack_id: string;
  mode_used: string;
  model_used: string;
  original_text: string;
  rewritten_text: string;
  cited_quote_ids: string[];
  redlines_before: ComplianceMatch[];
  redlines_after: ComplianceMatch[];
  jargon_terms_removed: string[];
  latency_ms: number;
}

export interface VoiceProfile {
  voice_id: string;
  display_name: string;
  cadence_label: string;
  gender: 'male' | 'female' | 'neutral';
  tier: 'prod_cloud' | 'free_zerogpu' | 'draft_edge' | 'stub_pcm';
  provider: string;
  is_cloned: boolean;
  sample_quote: string;
  ref_text?: string | null;
  has_local_sample: boolean;
  sample_duration_sec?: number | null;
  created_at: string;
}

export interface LoudnessReport {
  integrated_lufs: number;
  true_peak_dbfs: number;
  lra_lu: number;
  duration_sec: number;
  sample_rate_hz: number;
  channels: number;
  room_tone_dbfs: number;
  pause_total_sec: number;
  within_target_gate: boolean;
}

export interface BeatSynthesisOutcome {
  episode_id: string;
  beat_id: string;
  scene_index: number;
  voice_id: string;
  tone_tag: string;
  provider_tier: string;
  provider_used: string;
  audio_sha256: string;
  audio_url: string;
  cache_hit: boolean;
  loudness: LoudnessReport;
  timecode: string;
  duration_sec: number;
  synthesis_ms: number;
}

export interface BeatSynthesisResponse {
  outcome: BeatSynthesisOutcome;
  episode_detail: EpisodeDetailResponse;
}

export interface EpisodeSynthesisResponse {
  episode_id: string;
  voice_id: string;
  provider_tier: string;
  total_beats: number;
  cache_hits: number;
  synthesized_count: number;
  cache_hit_rate: number;
  total_duration_sec: number;
  outcomes: BeatSynthesisOutcome[];
  episode_detail: EpisodeDetailResponse;
}

export type KnowledgeCategory =
  | 'viral_scripts'
  | 'boss_quotes'
  | 'delivery_ledger'
  | 'risk_blacklist'
  | 'visual_rhythm_dna';

export type OutcomeStatus = 'unknown' | 'viral' | 'converted' | 'flop';

export type TargetPlatform =
  | 'douyin'
  | 'xiaohongshu'
  | 'weixin_channels'
  | 'x'
  | 'reddit';

export interface DomainPackManifest {
  pack_id: string;
  display_name: string;
  short_label: string;
  stage_tier: number;
  status: 'active' | 'template_ready';
  description: string;
  target_audience: string;
  benchmark_accounts: string[];
  tone_rules: string[];
  compliance_level: 'standard_b2b' | 'tech_editorial' | 'strict_financial' | 'cross_border_trade';
  category_counts: Record<string, number>;
  updated_at: string;
}

export interface ParentDocument {
  doc_id: string;
  pack_id: string;
  category: KnowledgeCategory;
  title: string;
  full_text: string;
  tags: string[];
  metrics: Record<string, unknown>;
  structured_meta: Record<string, unknown>;
  verified: boolean;
  sha256: string;
  win_score: number;
  adopted_count: number;
  rejected_count: number;
  outcome_status: OutcomeStatus;
  conversion_notes: string;
  outlier_multiplier: number;
  created_at: string;
  updated_at: string;
}

export interface DomainPackBundle {
  schema_version: string;
  manifest: DomainPackManifest;
  documents: ParentDocument[];
  exported_at: string;
}

export interface PlatformChannelStatus {
  platform: TargetPlatform;
  display_name: string;
  oss_default_channel: string;
  paid_optional_channel: string;
  active_mode: 'live_ready' | 'local_inbox_ready' | 'degraded_offline';
  paid_channel_configured: boolean;
  compliance_note: string;
  degradation_hint: string;
}

export interface TopicGenerateResponse {
  pack_id: string;
  pack_display_name: string;
  seed_topic: string;
  mode: string;
  retrieval_backend: string;
  proposals: EpisodeProposal[];
  ledger_boundaries_applied: string[];
  redline_violations_blocked: number;
  latency_ms: number;
}

export interface EpisodeProposal {
  index_code: string;
  episode_id: string;
  pack_id?: string;
  title: string;
  owner_hook: str_alias;
  estimated_duration: string;
  source_material: string;
  angle_tag: string;
  cover_image?: string;
  is_sample_slate: boolean;
  beat_count: number;
  cited_doc_ids?: string[];
}

type str_alias = string;

export interface EpisodeSnapshot {
  episode_id: string;
  title: string;
  slate_label: string;
  cover_image?: string;
  is_sample_slate: boolean;
  fps: number;
  aspect_ratio: string;
  target_lufs: number;
  visual_theme?: VideoThemeId;
  bgm_preset?: BgmPresetId;
  pace_preset?: VoicePacePreset;
  beats: Beat[];
  active_export_sha256?: string | null;
  active_export_url?: string | null;
  updated_at: string;
}

export interface RevisionRecord {
  rev_id: string;
  rev_number: number;
  rev_label: string;
  branch_id: string;
  parent_rev_id: string | null;
  pi_entry_id: string | null;
  blob_hash: string;
  parent_hash: string | null;
  summary: string;
  changed_beat_id: string | null;
  restored_from_rev?: number | null;
  created_at: string;
}

export interface RevisionTreeNode {
  rev_id: string;
  rev_number: number;
  rev_label: string;
  branch_id: string;
  parent_rev_id: string | null;
  pi_entry_id: string | null;
  blob_hash: string;
  summary: string;
  changed_beat_id: string | null;
  restored_from_rev?: number | null;
  is_head: boolean;
  created_at: string;
}

export interface EpisodeTreeResponse {
  episode_id: string;
  active_branch: string;
  head_rev_id: string;
  pi_session_file: string | null;
  pi_leaf_id: string | null;
  synced: boolean;
  branches: Record<string, string>;
  nodes: RevisionTreeNode[];
}

export interface EpisodeDetailResponse {
  episode: EpisodeSnapshot;
  current_revision: RevisionRecord;
  revisions: RevisionRecord[];
}

export interface FocusContext {
  active_stage: StageName;
  focused_shot_id: string | null;
  playback_sec: number | null;
  selected_text: string | null;
  selected_range: [number, number] | null;
}

export interface IntentResolvedTarget {
  beat_id: string | null;
  scene_index: number | null;
  scope: 'selected_text' | 'beat' | 'episode';
  active_stage: StageName;
}

export interface IntentForkOption {
  option_id: string;
  title: string;
  preview_text: string;
  visual_directive?: string | null;
  variant_id?: string | null;
  thumbnail_url?: string | null;
  source_kind?: VisualSourceKind | null;
  template_id?: string | null;
}

export interface VisualChannelInfo {
  source_kind: VisualSourceKind;
  label_zh: string;
  description: string;
  default_execution_tier: ExecutionTier;
  estimated_seconds: number;
}

export interface VisualAssetOutcome {
  cas_sha256: string;
  thumb_sha256: string;
  comp_html_sha256?: string | null;
  source_kind: VisualSourceKind;
  source_label_zh: string;
  provider_used: string;
  template_id?: string | null;
  playable_url: string;
  thumbnail_url: string;
  cache_hit: boolean;
  duration_sec: number;
  width: number;
  height: number;
  fps: number;
  codec: string;
  pix_fmt: string;
  render_ms: number;
}

export interface BeatVisualRenderResponse {
  episode_id: string;
  beat_id: string;
  scene_index: number;
  outcome: VisualAssetOutcome;
  episode_detail: EpisodeDetailResponse;
}

export interface IntentConfirmSpec {
  confirm_token: string;
  message: string;
  estimated_seconds: number;
  affected_beats: string[];
  operation: string;
}

export interface IntentNextCta {
  label: string;
  target_stage: StageName;
  enabled: boolean;
  quick_actions: string[];
}

export interface IntentResponse {
  intent_id: string;
  episode_id: string;
  resolved_target: IntentResolvedTarget;
  execution_tier: ExecutionTier;
  summary: string;
  undo_rev_id: string | null;
  undo_rev_number: number | null;
  new_rev_id: string | null;
  new_rev_number: number | null;
  pi_entry_id: string | null;
  fork_options: IntentForkOption[];
  confirm_spec: IntentConfirmSpec | null;
  next_cta: IntentNextCta;
  episode_detail: EpisodeDetailResponse | null;
}

export interface IntentUndoResponse {
  episode_id: string;
  rolled_back: boolean;
  summary: string;
  distilled_rule: string | null;
  episode_detail: EpisodeDetailResponse;
}

export interface FlightSegment {
  segment_id: string;
  order: number;
  code: string;
  title: string;
  objective: string;
  specialist: 'PilotDirector' | 'VisualCodeArtist' | 'ComputerUseOperator' | 'RuthlessCritic';
  skill_ids: string[];
  status: 'pending' | 'active' | 'confirmed' | 'skipped';
  checkpoint_prompt: string;
  user_note: string | null;
}

export interface FlightPlan {
  plan_id: string;
  episode_id: string;
  mode: 'llm' | 'deterministic_offline';
  rationale: string;
  segments: FlightSegment[];
  injected_skills: string[];
  updated_at: string;
}

export interface SpecialistArtifact {
  specialist: 'VisualCodeArtist' | 'ComputerUseOperator' | 'RuthlessCritic';
  episode_id: string;
  beat_id: string | null;
  status: 'approved' | 'ready' | 'needs_revision';
  headline: string;
  notes: string[];
  payload: Record<string, unknown>;
}

export interface VaultVoicePersona {
  persona_id: string;
  name: string;
  cadence: string;
  provider: string;
  sample_quote: string;
  lufs_profile: string;
}

export interface VaultStyleDna {
  dna_id: string;
  name: string;
  origin: string;
  avg_shot_sec: number;
  palette_summary: string;
  typography_note: string;
  status: 'active' | 'v0.3_extractable';
}

export interface VaultAmmoItem {
  ammo_id: string;
  label: string;
  source_type: string;
  trace_ref: string;
  excerpt: string;
  verified: boolean;
}

export interface VaultResponse {
  voice_personas: VaultVoicePersona[];
  style_dna_packs: VaultStyleDna[];
  ammo_lattice: VaultAmmoItem[];
}

export interface HealthResponse {
  status: string;
  version: string;
  director_mode: 'llm' | 'deterministic_offline';
  runtime_bridge?: string;
  llm_provider?: string;
  llm_model?: string;
  embedding_provider?: string;
  embedding_model?: string;
  embedding_dim?: number;
  credentials_configured?: boolean;
  web_dist_mounted: boolean;
}

export interface KVCacheTelemetry {
  cache_mode: string;
  router_prefix_sha256?: string;
  router_prefix_tokens_est?: number;
  router_live_calls?: number;
  router_active_model?: string;
  frozen_prefix_sha256: string;
  frozen_prefix_tokens_est: number;
  prefix_frozen_across_turns: boolean;
  turn_count: number;
  loaded_tail_skills: string[];
  prompt_tokens_total: number;
  cached_tokens_total: number;
  last_cache_hit_pct: number;
  avg_cache_hit_pct: number;
  soul_delta_count: number;
}

export interface PiRpcDiagnostics {
  active: boolean;
  process_running?: boolean;
  mode: string;
  restart_count: number;
  last_heartbeat_ok: boolean;
  last_heartbeat_ms?: number;
  registered_tools?: string[];
  extension_prefix_sha256?: string;
}

export interface RuntimeStatusResponse {
  llm_provider: string;
  llm_model: string;
  llm_lite_model: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dim: number;
  credentials_configured: boolean;
  live_llm_enabled?: boolean;
  runtime_bridge: string;
  pi_rpc?: PiRpcDiagnostics;
  kv_cache?: KVCacheTelemetry;
  recent_events: Array<{
    event: string;
    timestamp: string;
    payload: Record<string, unknown>;
  }>;
}

export interface CriticIssue {
  beat_id: string | null;
  code: string;
  severity: 'block' | 'warn';
  message_zh: string;
  one_click_fix_label_zh: string;
  suggested_hotfix_payload: Record<string, unknown>;
}

export interface CriticReport {
  report_id: string;
  cas_sha256: string;
  episode_id: string;
  verdict: 'pass' | 'block';
  issues: CriticIssue[];
  telemetry: Record<string, unknown>;
  isolated_session_backend: string;
  checked_at: string;
}

export interface ExportSegmentRecord {
  beat_id: string;
  scene_index: number;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  seg_hash: string;
  cache_hit: boolean;
  source_kind: string;
}

export interface ExportArtifact {
  export_id: string;
  episode_id: string;
  revision_id: string;
  video_sha256: string;
  video_url: string;
  contact_sheet_sha256: string;
  contact_sheet_url: string;
  segments: ExportSegmentRecord[];
  duration_sec: number;
  width: number;
  height: number;
  fps: number;
  codec: string;
  pix_fmt: string;
  black_frame_segments: number;
  mean_luma: number;
  lufs: number;
  true_peak_dbfs: number;
  reused_beats: number;
  rerendered_beats: number;
  created_at: string;
}

export interface ExportResponse {
  export_artifact: ExportArtifact;
  critic_verdict: 'pass' | 'block';
  critic_pointer: string;
  critic_report: CriticReport | null;
  episode_detail: EpisodeDetailResponse;
}

export interface HotfixResponse {
  episode_id: string;
  beat_id: string;
  mode: 'script' | 'voice' | 'visual';
  hotfix_elapsed_ms: number;
  reused_beat_ids: string[];
  rerendered_beat_ids: string[];
  previous_revision_id: string;
  revision_id: string;
  export_artifact: ExportArtifact;
  critic_verdict: 'pass' | 'block';
  critic_pointer: string;
  episode_detail: EpisodeDetailResponse;
}

export interface ExportRollbackResponse {
  episode_id: string;
  active_revision_id: string;
  restored_from_revision_id: string;
  video_sha256: string;
  video_url: string;
  pi_entry_id: string | null;
  session_synced: boolean;
  export_artifact: ExportArtifact | null;
  episode_detail: EpisodeDetailResponse;
}

// ---- Stage 6: Reference-Film Style-DNA Extract & Style Clone ----

export interface ShotInterval {
  index: number;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
}

export interface StyleDnaTranscriptSegment {
  start_sec?: number;
  end_sec?: number;
  text?: string;
  pause_after_sec?: number;
}

export interface StyleDnaProfile {
  dna_id: string;
  source_filename: string;
  duration_sec: number;
  shot_count: number;
  avg_shot_sec: number;
  shot_intervals: ShotInterval[];
  dominant_color_temp: 'warm' | 'neutral' | 'cool';
  subtitle_area_ratio: number;
  recommended_theme: VideoThemeId;
  recommended_pace: VoicePacePreset;
  transcript_segments: StyleDnaTranscriptSegment[];
  full_transcript: string;
  dna_doc_id: string;
  script_doc_id: string;
  extraction_mode: 'ffmpeg_live' | 'deterministic_stub';
}

export interface StyleDnaApplyRequest {
  topic_title: string;
  pack_id?: string;
  episode_id?: string | null;
}

export interface StyleDnaApplyResponse {
  dna_id: string;
  applied_theme: VideoThemeId;
  applied_pace: VoicePacePreset;
  episode_detail: EpisodeDetailResponse;
}

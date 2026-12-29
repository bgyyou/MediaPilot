export type MemoryTier = 'soul' | 'taste' | 'flight_log';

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
}

export interface EpisodeProposal {
  index_code: string;
  episode_id: string;
  title: string;
  owner_hook: string;
  estimated_duration: string;
  source_material: string;
  angle_tag: string;
  is_sample_slate: boolean;
  beat_count: number;
}

export interface EpisodeSnapshot {
  episode_id: string;
  title: string;
  slate_label: string;
  is_sample_slate: boolean;
  fps: number;
  aspect_ratio: string;
  target_lufs: number;
  beats: Beat[];
  updated_at: string;
}

export interface RevisionRecord {
  rev_number: number;
  rev_label: string;
  blob_hash: string;
  parent_hash: string | null;
  summary: string;
  changed_beat_id: string | null;
  created_at: string;
}

export interface EpisodeDetailResponse {
  episode: EpisodeSnapshot;
  current_revision: RevisionRecord;
  revisions: RevisionRecord[];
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
  web_dist_mounted: boolean;
}

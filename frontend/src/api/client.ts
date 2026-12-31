import type {
  BeatSynthesisResponse,
  BeatVisualRenderResponse,
  BgmPresetId,
  ComplianceScanResponse,
  DomainPackBundle,
  DomainPackManifest,
  EpisodeDetailResponse,
  EpisodeProposal,
  EpisodeSynthesisResponse,
  EpisodeTreeResponse,
  ExportArtifact,
  ExportResponse,
  ExportRollbackResponse,
  FlightPlan,
  FocusContext,
  HealthResponse,
  HotfixResponse,
  IntentForkOption,
  IntentResponse,
  IntentUndoResponse,
  KnowledgeCategory,
  MemoryDocument,
  MemoryTier,
  ParentDocument,
  PauseCue,
  PlatformChannelStatus,
  RuntimeStatusResponse,
  ScriptRewriteResponse,
  SkillDefinition,
  SpecialistArtifact,
  StyleDnaApplyRequest,
  StyleDnaApplyResponse,
  StyleDnaProfile,
  TopicGenerateResponse,
  VaultResponse,
  VideoThemeId,
  VisualChannelInfo,
  VisualSourceKind,
  VoicePacePreset,
  VoiceProfile,
} from '../types';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`请求失败 (${res.status}): ${detail || res.statusText}`);
  }
  return (await res.json()) as T;
}

async function upload<T>(path: string, formData: FormData): Promise<T> {
  const res = await fetch(path, { method: 'POST', body: formData });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`请求失败 (${res.status}): ${detail || res.statusText}`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/healthz'),
  runtimeStatus: () => request<RuntimeStatusResponse>('/api/v1/runtime/status'),
  getProposals: (packId?: string) =>
    request<EpisodeProposal[]>(
      packId ? `/api/v1/proposals?pack_id=${encodeURIComponent(packId)}` : '/api/v1/proposals',
    ),
  getPacks: () => request<DomainPackManifest[]>('/api/v1/packs'),
  exportPack: (packId: string) =>
    request<DomainPackBundle>(`/api/v1/packs/${encodeURIComponent(packId)}/export`),
  importPack: (bundle: DomainPackBundle, mergeStrategy: 'upsert' | 'skip_existing' = 'upsert') =>
    request<{
      pack_id: string;
      display_name: string;
      imported_count: number;
      deduplicated_count: number;
      category_counts: Record<string, number>;
    }>('/api/v1/packs/import', {
      method: 'POST',
      body: JSON.stringify({ bundle, merge_strategy: mergeStrategy }),
    }),
  recordPackFeedback: (
    packId: string,
    body: {
      doc_id: string;
      action: 'adopt' | 'reject' | 'mark_viral' | 'mark_converted' | 'mark_flop';
      conversion_notes?: string;
    },
  ) =>
    request<ParentDocument>(`/api/v1/packs/${encodeURIComponent(packId)}/feedback`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listParents: (packId: string, category?: KnowledgeCategory) =>
    request<ParentDocument[]>(
      `/api/v1/knowledge/parents?pack_id=${encodeURIComponent(packId)}${
        category ? `&category=${encodeURIComponent(category)}` : ''
      }`,
    ),
  ingestParent: (body: {
    pack_id: string;
    category: KnowledgeCategory;
    title: string;
    full_text: string;
    tags?: string[];
    structured_meta?: Record<string, unknown>;
  }) =>
    request<{
      created: boolean;
      deduplicated: boolean;
      document: ParentDocument;
      category_counts: Record<string, number>;
    }>('/api/v1/knowledge/ingest', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  generateTopics: (body: {
    pack_id: string;
    seed_topic?: string | null;
    count?: number;
    generation_round?: number;
  }) =>
    request<TopicGenerateResponse>('/api/v1/topics/generate', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getTrendChannels: () => request<PlatformChannelStatus[]>('/api/v1/trends/channels'),
  getEpisode: (episodeId: string) =>
    request<EpisodeDetailResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}`),
  getEpisodeTree: (episodeId: string) =>
    request<EpisodeTreeResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/tree`),
  forkEpisode: (
    episodeId: string,
    body: { branch_id: string; from_rev?: number | null; summary?: string | null },
  ) =>
    request<EpisodeDetailResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/fork`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  updateBeat: (
    episodeId: string,
    beatId: string,
    body: {
      spoken_text?: string;
      pause_cues?: PauseCue[];
      visual_directive?: string;
      active_variant_id?: string;
      source_kind?: VisualSourceKind;
      voice_mood?: string;
      note?: string;
    },
  ) =>
    request<EpisodeDetailResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  rollbackEpisode: (episodeId: string, targetRev: number, beatId?: string | null) =>
    request<EpisodeDetailResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/rollback`, {
      method: 'POST',
      body: JSON.stringify({ target_rev: targetRev, beat_id: beatId ?? null }),
    }),
  addBeat: (
    episodeId: string,
    body: {
      after_beat_id?: string | null;
      spoken_text: string;
      pause_cues?: PauseCue[];
      voice_mood?: string;
      visual_directive?: string;
      source_evidence?: string;
      note?: string;
    },
  ) =>
    request<EpisodeDetailResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/beats`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deleteBeat: (episodeId: string, beatId: string) =>
    request<EpisodeDetailResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}`,
      { method: 'DELETE' },
    ),
  reorderBeats: (episodeId: string, beatIds: string[], note?: string) =>
    request<EpisodeDetailResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/beats-reorder`,
      {
        method: 'POST',
        body: JSON.stringify({ beat_ids: beatIds, note }),
      },
    ),
  scanScriptCompliance: (body: { pack_id: string; text?: string | null; episode_id?: string | null }) =>
    request<ComplianceScanResponse>('/api/v1/scripts/compliance-scan', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  rewriteScriptPlainSpeech: (body: {
    pack_id: string;
    full_text: string;
    selected_text?: string | null;
    instruction?: string;
  }) =>
    request<ScriptRewriteResponse>('/api/v1/scripts/rewrite', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getVoices: () => request<VoiceProfile[]>('/api/v1/voices'),
  enrollVoice: (body: {
    display_name: string;
    ref_text: string;
    audio_base64: string;
    audio_mime_type?: string;
    gender?: 'male' | 'female' | 'neutral';
    cadence_label?: string;
  }) =>
    request<VoiceProfile>('/api/v1/voices/enroll', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  synthesizeBeat: (
    episodeId: string,
    beatId: string,
    body: {
      voice_id: string;
      tone_tag?: string | null;
      pace_preset?: VoicePacePreset;
      provider_tier?: 'auto' | 'prod_cloud' | 'free_zerogpu' | 'draft_edge' | 'stub_pcm';
    },
  ) =>
    request<BeatSynthesisResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}/synthesize`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  synthesizeAllBeats: (
    episodeId: string,
    body: {
      voice_id: string;
      pace_preset?: VoicePacePreset;
      provider_tier?: 'auto' | 'prod_cloud' | 'free_zerogpu' | 'draft_edge' | 'stub_pcm';
    },
  ) =>
    request<EpisodeSynthesisResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/synthesize-all`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  updateEpisodeCreativeProfile: (
    episodeId: string,
    body: {
      visual_theme?: VideoThemeId;
      bgm_preset?: BgmPresetId;
      pace_preset?: VoicePacePreset;
      note?: string;
    },
  ) =>
    request<EpisodeDetailResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/creative-profile`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  getVisualChannels: () => request<VisualChannelInfo[]>('/api/v1/visual/channels'),
  getVisualTemplates: () =>
    request<Array<{ template_id: string; title: string; description: string }>>(
      '/api/v1/visual/templates',
    ),
  renderBeatVisual: (
    episodeId: string,
    beatId: string,
    body: {
      source_kind: VisualSourceKind;
      template_id?: string | null;
      visual_theme?: VideoThemeId | null;
      bgm_preset?: BgmPresetId | null;
      visual_directive?: string | null;
      active_variant_id?: string | null;
      capture_query?: string;
      mode?: 'auto' | 'live' | 'stub';
      force_rerender?: boolean;
    },
  ) =>
    request<BeatVisualRenderResponse>(
      `/api/v1/visual/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}/render`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  proposeVisualForks: (episodeId: string, beatId: string, count = 2) =>
    request<{
      episode_id: string;
      beat_id: string;
      scene_index: number;
      summary: string;
      fork_options: IntentForkOption[];
    }>(
      `/api/v1/visual/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}/forks`,
      {
        method: 'POST',
        body: JSON.stringify({ count }),
      },
    ),
  uploadBeatUserFootage: (
    episodeId: string,
    beatId: string,
    body: { filename: string; video_base64: string; note?: string | null },
  ) =>
    request<BeatVisualRenderResponse>(
      `/api/v1/visual/episodes/${encodeURIComponent(episodeId)}/beats/${encodeURIComponent(beatId)}/upload`,
      {
        method: 'POST',
        body: JSON.stringify(body),
      },
    ),
  sendIntent: (body: { episode_id: string; utterance: string; focus: FocusContext }) =>
    request<IntentResponse>('/api/v1/intent', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  confirmIntent: (body: { episode_id: string; confirm_token: string }) =>
    request<IntentResponse>('/api/v1/intent/confirm', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  undoIntent: (body: {
    episode_id: string;
    target_rev?: number | null;
    beat_id?: string | null;
    correction_note?: string | null;
    skip_rollback?: boolean;
  }) =>
    request<IntentUndoResponse>('/api/v1/intent/undo', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getFlightPlan: (episodeId: string) =>
    request<FlightPlan>(`/api/v1/director/plan/${encodeURIComponent(episodeId)}`),
  mutateFlightPlan: (body: {
    episode_id: string;
    action: 'generate' | 'confirm' | 'skip' | 'insert';
    segment_id?: string;
    custom_title?: string;
    custom_objective?: string;
    user_note?: string;
  }) =>
    request<FlightPlan>('/api/v1/director/plan', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  runSpecialist: (
    specialist: 'VisualCodeArtist' | 'ComputerUseOperator' | 'RuthlessCritic',
    episodeId: string,
    beatId?: string,
  ) =>
    request<SpecialistArtifact>(`/api/v1/specialists/${specialist}/run`, {
      method: 'POST',
      body: JSON.stringify({ episode_id: episodeId, beat_id: beatId ?? null }),
    }),
  getMemory: () => request<MemoryDocument[]>('/api/v1/memory'),
  updateMemory: (tier: MemoryTier, content: string) =>
    request<MemoryDocument>(`/api/v1/memory/${tier}`, {
      method: 'PUT',
      body: JSON.stringify({ content }),
    }),
  getSkills: () => request<SkillDefinition[]>('/api/v1/skills'),
  loadTailSkill: (skillId: string) =>
    request<Record<string, unknown>>(`/api/v1/skills/${encodeURIComponent(skillId)}/load`, {
      method: 'POST',
    }),
  getVault: () => request<VaultResponse>('/api/v1/vault'),
  runCriticGate: (episodeId: string, packId = 'fde_enterprise') =>
    request<{
      verdict: 'pass' | 'block';
      pointer: string;
      pointer_bytes: number;
      report: import('../types').CriticReport;
    }>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/critic?pack_id=${encodeURIComponent(packId)}`, {
      method: 'POST',
    }),
  exportEpisode: (
    episodeId: string,
    body: { mode?: 'auto' | 'live' | 'stub'; force_rerender?: boolean; pack_id?: string } = {},
  ) =>
    request<ExportResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/export`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  hotfixBeat: (
    episodeId: string,
    body: {
      beat_id: string;
      mode: 'script' | 'voice' | 'visual';
      instruction?: string | null;
      new_text?: string | null;
      new_source_kind?: VisualSourceKind | null;
      new_visual_theme?: VideoThemeId | null;
      new_template_id?: string | null;
      render_mode?: 'auto' | 'live' | 'stub';
      pack_id?: string;
    },
  ) =>
    request<HotfixResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/hotfix`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  rollbackExport: (episodeId: string, targetRevisionId: string) =>
    request<ExportRollbackResponse>(
      `/api/v1/episodes/${encodeURIComponent(episodeId)}/export/rollback`,
      {
        method: 'POST',
        body: JSON.stringify({ target_revision_id: targetRevisionId }),
      },
    ),
  listExports: (episodeId: string) =>
    request<ExportArtifact[]>(`/api/v1/episodes/${encodeURIComponent(episodeId)}/exports`),
  extractStyleDna: (
    file: File,
    options: { pack_id?: string; mode?: 'auto' | 'stub' } = {},
  ) => {
    const formData = new FormData();
    formData.append('file', file, file.name);
    if (options.pack_id) {
      formData.append('pack_id', options.pack_id);
    }
    if (options.mode) {
      formData.append('mode', options.mode);
    }
    return upload<StyleDnaProfile>('/api/v1/style-dna/extract', formData);
  },
  applyStyleDna: (dnaId: string, body: StyleDnaApplyRequest) =>
    request<StyleDnaApplyResponse>(`/api/v1/style-dna/${encodeURIComponent(dnaId)}/apply`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
};

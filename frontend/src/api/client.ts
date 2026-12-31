import type {
  DomainPackBundle,
  DomainPackManifest,
  EpisodeDetailResponse,
  EpisodeProposal,
  EpisodeTreeResponse,
  FlightPlan,
  FocusContext,
  HealthResponse,
  IntentResponse,
  IntentUndoResponse,
  KnowledgeCategory,
  MemoryDocument,
  MemoryTier,
  ParentDocument,
  PauseCue,
  PlatformChannelStatus,
  RuntimeStatusResponse,
  SkillDefinition,
  SpecialistArtifact,
  TopicGenerateResponse,
  VaultResponse,
  VisualSourceKind,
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
};

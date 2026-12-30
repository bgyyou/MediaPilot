import type {
  EpisodeDetailResponse,
  EpisodeProposal,
  EpisodeTreeResponse,
  FlightPlan,
  FocusContext,
  HealthResponse,
  IntentResponse,
  IntentUndoResponse,
  MemoryDocument,
  MemoryTier,
  PauseCue,
  RuntimeStatusResponse,
  SkillDefinition,
  SpecialistArtifact,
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
  getProposals: () => request<EpisodeProposal[]>('/api/v1/proposals'),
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

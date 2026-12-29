import type {
  EpisodeDetailResponse,
  EpisodeProposal,
  FlightPlan,
  HealthResponse,
  MemoryDocument,
  MemoryTier,
  SkillDefinition,
  SpecialistArtifact,
  VaultResponse,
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
    throw new Error(`API ${res.status}: ${detail || res.statusText}`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => request<HealthResponse>('/healthz'),
  getProposals: () => request<EpisodeProposal[]>('/api/v1/proposals'),
  getEpisode: (episodeId: string) =>
    request<EpisodeDetailResponse>(`/api/v1/episodes/${encodeURIComponent(episodeId)}`),
  updateBeat: (
    episodeId: string,
    beatId: string,
    body: {
      spoken_text?: string;
      visual_directive?: string;
      active_variant_id?: string;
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
  getVault: () => request<VaultResponse>('/api/v1/vault'),
};

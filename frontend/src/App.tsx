import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import { DirectorsMonitor } from './components/DirectorsMonitor';
import { MemoryVault } from './components/MemoryVault';
import { ScreeningRoom } from './components/ScreeningRoom';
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
} from './types';

type ActiveView = 'screening' | 'monitor' | 'memory';

export default function App() {
  const [view, setView] = useState<ActiveView>('screening');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [proposals, setProposals] = useState<EpisodeProposal[]>([]);
  const [activeEpisodeId, setActiveEpisodeId] = useState<string>('ep-sample-ledger-01');
  const [episodeDetail, setEpisodeDetail] = useState<EpisodeDetailResponse | null>(null);
  const [flightPlan, setFlightPlan] = useState<FlightPlan | null>(null);
  const [memoryDocs, setMemoryDocs] = useState<MemoryDocument[]>([]);
  const [skills, setSkills] = useState<SkillDefinition[]>([]);
  const [vault, setVault] = useState<VaultResponse | null>(null);
  const [criticArtifact, setCriticArtifact] = useState<SpecialistArtifact | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const flashNotice = useCallback((msg: string) => {
    setNotice(msg);
    window.setTimeout(() => {
      setNotice((curr) => (curr === msg ? null : curr));
    }, 3200);
  }, []);

  const loadEpisodeBundle = useCallback(async (episodeId: string) => {
    const [detail, plan] = await Promise.all([
      api.getEpisode(episodeId),
      api.getFlightPlan(episodeId),
    ]);
    setActiveEpisodeId(episodeId);
    setEpisodeDetail(detail);
    setFlightPlan(plan);
    setCriticArtifact(null);
  }, []);

  useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      try {
        setLoading(true);
        const [h, props, mem, sk, v] = await Promise.all([
          api.health(),
          api.getProposals(),
          api.getMemory(),
          api.getSkills(),
          api.getVault(),
        ]);
        if (!mounted) return;
        setHealth(h);
        setProposals(props);
        setMemoryDocs(mem);
        setSkills(sk);
        setVault(v);
        const initialId = props[0]?.episode_id ?? 'ep-sample-ledger-01';
        await loadEpisodeBundle(initialId);
      } catch (err) {
        if (!mounted) return;
        setError(err instanceof Error ? err.message : 'Unable to reach MediaPilot Control Plane.');
      } finally {
        if (mounted) setLoading(false);
      }
    }
    bootstrap();
    return () => {
      mounted = false;
    };
  }, [loadEpisodeBundle]);

  const handleOpenEpisode = async (episodeId: string) => {
    try {
      setSaving(true);
      await loadEpisodeBundle(episodeId);
      setView('monitor');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load slate.');
    } finally {
      setSaving(false);
    }
  };

  const handleUpdateBeat = async (
    beatId: string,
    payload: { spoken_text?: string; active_variant_id?: string; note?: string },
  ) => {
    try {
      setSaving(true);
      const updated = await api.updateBeat(activeEpisodeId, beatId, payload);
      setEpisodeDetail(updated);
      const mem = await api.getMemory();
      setMemoryDocs(mem);
      flashNotice(`已提交不可变快照 ${updated.current_revision.rev_label}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Beat update failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleRollback = async (targetRev: number, beatId?: string | null) => {
    try {
      setSaving(true);
      const updated = await api.rollbackEpisode(activeEpisodeId, targetRev, beatId);
      setEpisodeDetail(updated);
      const mem = await api.getMemory();
      setMemoryDocs(mem);
      flashNotice(`已无损回退至 ${updated.current_revision.rev_label}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rollback failed.');
    } finally {
      setSaving(false);
    }
  };

  const handlePlanAction = async (payload: {
    action: 'confirm' | 'skip' | 'insert';
    segment_id?: string;
    custom_title?: string;
    custom_objective?: string;
  }) => {
    try {
      setSaving(true);
      const nextPlan = await api.mutateFlightPlan({
        episode_id: activeEpisodeId,
        ...payload,
      });
      setFlightPlan(nextPlan);
      const mem = await api.getMemory();
      setMemoryDocs(mem);
      flashNotice(`动态航段已更新（${payload.action.toUpperCase()}）`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Flight plan mutation failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleRunCritic = async () => {
    try {
      setSaving(true);
      const result = await api.runSpecialist('RuthlessCritic', activeEpisodeId);
      setCriticArtifact(result);
      flashNotice(`RuthlessCritic: ${result.status.toUpperCase()}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Critic audit failed.');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveMemory = async (tier: MemoryTier, content: string) => {
    try {
      setSaving(true);
      const updated = await api.updateMemory(tier, content);
      setMemoryDocs((prev) => prev.map((d) => (d.tier === tier ? updated : d)));
      flashNotice(`已写入本地磁盘 ${updated.filename}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Memory save failed.');
    } finally {
      setSaving(false);
    }
  };

  const navItems: { id: ActiveView; code: string; label: string }[] = [
    { id: 'screening', code: '01', label: 'SCREENING ROOM' },
    { id: 'monitor', code: '02', label: "DIRECTOR'S MONITOR" },
    { id: 'memory', code: '03', label: 'MEMORY & VAULT' },
  ];

  return (
    <div className="min-h-screen bg-obsidian text-ivory">
      {/* Sticky Architectural Masthead */}
      <header className="sticky top-0 z-30 hairline-b bg-obsidian/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-[1360px] flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 py-3.5 sm:px-10">
          {/* Brand Wordmark */}
          <button
            type="button"
            onClick={() => setView('screening')}
            className="flex items-center gap-2.5 text-left"
          >
            <span className="inline-block h-2 w-2 rounded-full bg-vermilion" aria-hidden="true" />
            <span className="font-editorial text-2xl tracking-tight text-ivory">MediaPilot</span>
            <span className="telemetry-label hidden text-[10px] text-telemetry sm:inline">
              V{health?.version ?? '0.1.0'}
            </span>
          </button>

          {/* Editorial Navigation */}
          <nav aria-label="Primary Views" className="flex items-center gap-4 sm:gap-7">
            {navItems.map((item) => {
              const active = view === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  data-view={item.id}
                  onClick={() => setView(item.id)}
                  className={`telemetry-label relative py-1 text-[10px] transition-colors sm:text-[11px] ${
                    active ? 'text-ivory' : 'text-editorial hover:text-ivory'
                  }`}
                >
                  <span className="mr-1.5 text-telemetry">{item.code}</span>
                  <span>{item.label}</span>
                  {active && (
                    <span className="absolute -bottom-[15px] left-0 right-0 h-[1.5px] bg-vermilion" />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Quiet Right Telemetry */}
          <div className="hidden items-center gap-3 xl:flex">
            <span className="telemetry-label text-[10px] text-telemetry">
              {health?.director_mode === 'llm' ? 'DIRECTOR · LLM LIVE' : 'DIRECTOR · OFFLINE PLANNER'}
            </span>
            <span className="text-telemetry">/</span>
            <span className="telemetry-label text-[10px] text-editorial">30FPS · -14.0 LUFS</span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main>
        {error && (
          <div className="mx-auto mt-6 max-w-[1360px] px-5 sm:px-10">
            <div className="flex items-center justify-between border border-vermilion bg-slatefilm px-4 py-3 text-xs text-ivory">
              <span>{error}</span>
              <button
                type="button"
                onClick={() => setError(null)}
                className="telemetry-label text-[10px] text-editorial hover:text-ivory"
              >
                DISMISS
              </button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="mx-auto max-w-[1360px] px-5 py-24 sm:px-10">
            <p className="telemetry-label text-xs text-editorial">
              INITIALIZING DARKROOM CONTROL PLANE...
            </p>
          </div>
        ) : (
          <>
            {view === 'screening' && (
              <ScreeningRoom
                proposals={proposals}
                activeEpisodeId={activeEpisodeId}
                onSelectEpisode={handleOpenEpisode}
              />
            )}

            {view === 'monitor' && episodeDetail && flightPlan && (
              <DirectorsMonitor
                proposals={proposals}
                detail={episodeDetail}
                plan={flightPlan}
                saving={saving}
                criticArtifact={criticArtifact}
                onSwitchEpisode={handleOpenEpisode}
                onUpdateBeat={handleUpdateBeat}
                onRollback={handleRollback}
                onPlanAction={handlePlanAction}
                onRunCritic={handleRunCritic}
              />
            )}

            {view === 'memory' && vault && (
              <MemoryVault
                memoryDocs={memoryDocs}
                vault={vault}
                skills={skills}
                saving={saving}
                onSaveMemory={handleSaveMemory}
              />
            )}
          </>
        )}
      </main>

      {/* Quiet Editorial Status Toast */}
      {notice && (
        <div className="fixed bottom-5 right-5 z-40 border border-[rgba(244,241,234,0.22)] bg-slatefilm px-4 py-2.5 text-xs text-ivory">
          <span className="mr-2 inline-block h-1.5 w-1.5 rounded-full bg-vermilion align-middle" />
          <span>{notice}</span>
        </div>
      )}
    </div>
  );
}

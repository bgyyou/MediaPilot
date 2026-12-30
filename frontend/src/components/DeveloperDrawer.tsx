import { useEffect, useState } from 'react';
import {
  Check,
  GitBranch,
  Plus,
  RotateCcw,
  Save,
  ShieldCheck,
  SkipForward,
  X,
} from 'lucide-react';
import type {
  EpisodeDetailResponse,
  EpisodeTreeResponse,
  FlightPlan,
  MemoryDocument,
  MemoryTier,
  RuntimeStatusResponse,
  SkillDefinition,
  SpecialistArtifact,
  VaultResponse,
} from '../types';

interface DeveloperDrawerProps {
  open: boolean;
  detail: EpisodeDetailResponse | null;
  episodeTree: EpisodeTreeResponse | null;
  focusedBeatId: string;
  plan: FlightPlan | null;
  memoryDocs: MemoryDocument[];
  skills: SkillDefinition[];
  vault: VaultResponse | null;
  runtimeStatus: RuntimeStatusResponse | null;
  criticArtifact: SpecialistArtifact | null;
  saving: boolean;
  onClose: () => void;
  onRollback: (targetRev: number, beatId?: string | null) => Promise<void>;
  onForkBranch: (branchId: string, fromRev?: number) => Promise<void>;
  onLoadTailSkill: (skillId: string) => Promise<void>;
  onPlanAction: (payload: {
    action: 'confirm' | 'skip' | 'insert';
    segment_id?: string;
    custom_title?: string;
    custom_objective?: string;
  }) => Promise<void>;
  onSaveMemory: (tier: MemoryTier, content: string) => Promise<void>;
  onRunCritic: () => Promise<void>;
}

type DrawerTab = 'session_cas' | 'context_skills' | 'memory_raw' | 'telemetry_critic';

export function DeveloperDrawer({
  open,
  detail,
  episodeTree,
  focusedBeatId,
  plan,
  memoryDocs,
  skills,
  vault,
  runtimeStatus,
  criticArtifact,
  saving,
  onClose,
  onRollback,
  onForkBranch,
  onLoadTailSkill,
  onPlanAction,
  onSaveMemory,
  onRunCritic,
}: DeveloperDrawerProps) {
  const [tab, setTab] = useState<DrawerTab>('session_cas');
  const [activeTier, setActiveTier] = useState<MemoryTier>('soul');
  const [customSegTitle, setCustomSegTitle] = useState<string>('');
  const [forkBranchName, setForkBranchName] = useState<string>('');
  const activeDoc = memoryDocs.find((d) => d.tier === activeTier) ?? memoryDocs[0];
  const [rawDraft, setRawDraft] = useState<string>(activeDoc?.content ?? '');

  useEffect(() => {
    if (activeDoc) {
      setRawDraft(activeDoc.content);
    }
  }, [activeDoc?.tier, activeDoc?.content]);

  // Crucial: completely unmount when closed so 0 engineering tokens exist on main stage DOM.
  if (!open) return null;

  const isMemoryDirty = activeDoc ? rawDraft !== activeDoc.content : false;
  const kvCache = runtimeStatus?.kv_cache;
  const piRpc = runtimeStatus?.pi_rpc;
  const loadedTailSet = new Set(kvCache?.loaded_tail_skills ?? []);
  const branchEntries = Object.entries(episodeTree?.branches ?? { main: detail?.current_revision.rev_id ?? '' });

  return (
    <aside
      data-testid="developer-drawer"
      aria-label="开发者抽屉"
      className="fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l border-[rgba(244,241,234,0.18)] bg-slatefilm sm:w-[420px]"
    >
      {/* Drawer Header */}
      <div className="flex items-center justify-between hairline-b px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion" />
          <span className="telemetry-label text-[11px] text-ivory">DEVELOPER DRAWER</span>
        </div>
        <button
          type="button"
          aria-label="收起开发者抽屉"
          onClick={onClose}
          className="text-editorial hover:text-ivory"
        >
          <X className="h-4 w-4" strokeWidth={1.5} />
        </button>
      </div>

      {/* 4 Required Tabs (DESIGN.md Section 5.6) — proportional flex spacing with comfortable right margin */}
      <div className="flex items-center justify-between border-b border-[rgba(244,241,234,0.12)] px-3.5 text-[9.5px] tracking-tight">
        {(
          [
            ['session_cas', 'Session & CAS'],
            ['context_skills', 'Context & Skills'],
            ['memory_raw', 'Memory Raw'],
            ['telemetry_critic', 'Telemetry & Critic'],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            data-drawer-tab={id}
            onClick={() => setTab(id)}
            className={`whitespace-nowrap px-2 py-2.5 text-center font-mono transition-colors ${
              tab === id
                ? 'border-b-[1.5px] border-b-vermilion bg-slatehover text-ivory'
                : 'text-editorial hover:text-ivory'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Drawer Content */}
      <div className="flex-1 overflow-y-auto p-4 text-xs">
        {/* TAB 1: Session & CAS */}
        {tab === 'session_cas' && detail && (
          <div className="space-y-5">
            <div
              data-testid="session-cas-head-card"
              className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[11px]"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-ivory">
                  HEAD · {detail.current_revision.rev_label} ({episodeTree?.active_branch ?? detail.current_revision.branch_id})
                </p>
                <span className="border border-[rgba(244,241,234,0.18)] px-1.5 py-0.5 text-[9.5px] text-ivory">
                  {episodeTree?.synced !== false ? '1:1 SYNCED' : 'DRIFT'}
                </span>
              </div>
              <p className="mt-1 truncate text-editorial">
                rev_id: {detail.current_revision.rev_id}
              </p>
              <p className="mt-0.5 truncate text-telemetry">
                pi_leaf_id:{' '}
                {episodeTree?.pi_leaf_id ??
                  detail.current_revision.pi_entry_id ??
                  'local (offline_stub)'}
              </p>
              {episodeTree?.pi_session_file && (
                <p className="mt-0.5 truncate text-telemetry">
                  session: {episodeTree.pi_session_file}
                </p>
              )}
              <p className="mt-0.5 truncate text-telemetry">
                sha256: {detail.current_revision.blob_hash.slice(0, 24)}...
              </p>
            </div>

            {/* Branch Heads & Live Fork Control */}
            <div className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-2.5">
              <p className="telemetry-label mb-2 text-[10px] text-editorial">
                SESSION &lt;-&gt; CAS BRANCHES ({branchEntries.length})
              </p>
              <div className="flex flex-wrap gap-1.5">
                {branchEntries.map(([bName, bRevId]) => {
                  const active = bName === (episodeTree?.active_branch ?? detail.current_revision.branch_id);
                  return (
                    <span
                      key={bName}
                      className={`inline-flex items-center gap-1 rounded-[2px] border px-2 py-0.5 font-mono text-[10px] ${
                        active
                          ? 'border-[rgba(244,241,234,0.36)] bg-slatehover text-ivory'
                          : 'border-[rgba(244,241,234,0.12)] text-editorial'
                      }`}
                    >
                      <GitBranch className="h-2.5 w-2.5" strokeWidth={1.5} />
                      <span>{bName}</span>
                      <span className="text-telemetry">({bRevId.slice(0, 8)})</span>
                    </span>
                  );
                })}
              </div>
              <div className="mt-2.5 flex items-center gap-1.5">
                <input
                  data-testid="fork-branch-input"
                  type="text"
                  value={forkBranchName}
                  onChange={(e) => setForkBranchName(e.target.value)}
                  placeholder="新分支名 (如 fork-hook-b)..."
                  className="min-w-0 flex-1 rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-slatefilm px-2 py-1 font-mono text-[10.5px] text-ivory placeholder:text-telemetry focus:outline-none"
                />
                <button
                  type="button"
                  data-testid="fork-branch-btn"
                  disabled={saving || !/^[A-Za-z0-9_-]+$/.test(forkBranchName.trim())}
                  onClick={async () => {
                    const target = forkBranchName.trim();
                    if (!target) return;
                    await onForkBranch(target, detail.current_revision.rev_number);
                    setForkBranchName('');
                  }}
                  className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-slatefilm px-2 py-1 font-mono text-[10px] text-ivory disabled:opacity-40"
                >
                  <GitBranch className="h-2.5 w-2.5" strokeWidth={1.5} />
                  <span>FORK</span>
                </button>
              </div>
            </div>

            <div>
              <p className="telemetry-label mb-2 text-[10px] text-editorial">
                CAS REVISION DAG ({detail.revisions.length})
              </p>
              <div className="space-y-2">
                {detail.revisions
                  .slice()
                  .reverse()
                  .map((rev) => {
                    const isHead = rev.rev_number === detail.current_revision.rev_number;
                    return (
                      <div
                        key={rev.rev_id || rev.rev_number}
                        className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-2.5"
                      >
                        <div className="flex items-center justify-between font-mono text-[10px]">
                          <span className="text-ivory">
                            {rev.rev_label} · {rev.branch_id}
                          </span>
                          <span className="text-telemetry">
                            pi:{rev.pi_entry_id ?? 'local'}
                          </span>
                        </div>
                        {rev.parent_rev_id && (
                          <p className="mt-0.5 truncate font-mono text-[9.5px] text-telemetry">
                            parent: {rev.parent_rev_id}
                          </p>
                        )}
                        <p className="mt-1 text-[11px] text-editorial">{rev.summary}</p>
                        {!isHead && (
                          <div className="mt-2 flex items-center gap-2">
                            <button
                              type="button"
                              disabled={saving}
                              onClick={() => onRollback(rev.rev_number, focusedBeatId)}
                              className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-slatefilm px-2 py-1 font-mono text-[10px] text-ivory"
                            >
                              <RotateCcw className="h-2.5 w-2.5" strokeWidth={1.5} />
                              <span>单镜回退 ({focusedBeatId})</span>
                            </button>
                            <button
                              type="button"
                              disabled={saving}
                              onClick={() => onRollback(rev.rev_number, null)}
                              className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-slatefilm px-2 py-1 font-mono text-[10px] text-editorial hover:text-ivory"
                            >
                              <RotateCcw className="h-2.5 w-2.5" strokeWidth={1.5} />
                              <span>整片回退</span>
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            </div>

            {plan && (
              <div className="hairline-t pt-4">
                <p className="telemetry-label mb-2 text-[10px] text-editorial">
                  DIRECTOR CHECKPOINTS ({plan.mode})
                </p>
                <div className="space-y-1.5">
                  {plan.segments.map((seg) => (
                    <div
                      key={seg.segment_id}
                      className="flex items-center justify-between border border-[rgba(244,241,234,0.10)] bg-obsidian px-2.5 py-1.5"
                    >
                      <div className="min-w-0 truncate">
                        <span className="font-mono text-[10px] text-telemetry">
                          {String(seg.order).padStart(2, '0')} {seg.code}{' '}
                        </span>
                        <span
                          className={
                            seg.status === 'skipped'
                              ? 'text-telemetry line-through'
                              : 'text-ivory'
                          }
                        >
                          {seg.title}
                        </span>
                      </div>
                      {seg.status === 'confirmed' ? (
                        <Check className="h-3 w-3 shrink-0 text-ivory" strokeWidth={1.5} />
                      ) : seg.status === 'active' ? (
                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() =>
                              onPlanAction({ action: 'confirm', segment_id: seg.segment_id })
                            }
                            className="border border-[rgba(244,241,234,0.22)] px-1.5 py-0.5 font-mono text-[9px] text-ivory"
                          >
                            CONFIRM
                          </button>
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() =>
                              onPlanAction({ action: 'skip', segment_id: seg.segment_id })
                            }
                            className="px-1 py-0.5 text-telemetry hover:text-ivory"
                            title="Skip segment"
                          >
                            <SkipForward className="h-3 w-3" strokeWidth={1.5} />
                          </button>
                        </div>
                      ) : (
                        <span className="font-mono text-[9px] text-telemetry">
                          {seg.status}
                        </span>
                      )}
                    </div>
                  ))}
                </div>

                <div className="mt-2 flex items-center gap-1.5">
                  <input
                    type="text"
                    value={customSegTitle}
                    onChange={(e) => setCustomSegTitle(e.target.value)}
                    placeholder="新增自定义检查节点..."
                    className="min-w-0 flex-1 rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-obsidian px-2.5 py-1 text-[11px] text-ivory placeholder:text-telemetry focus:outline-none"
                  />
                  <button
                    type="button"
                    disabled={saving || !customSegTitle.trim()}
                    onClick={async () => {
                      await onPlanAction({
                        action: 'insert',
                        custom_title: customSegTitle.trim(),
                      });
                      setCustomSegTitle('');
                    }}
                    className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-obsidian px-2 py-1 font-mono text-[10px] text-ivory disabled:opacity-40"
                  >
                    <Plus className="h-3 w-3" strokeWidth={1.5} />
                    <span>ADD</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 2: Context & Skills */}
        {tab === 'context_skills' && (
          <div className="space-y-4">
            {/* Runtime & Bridge Summary */}
            <div className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[11px] leading-6">
              <p className="text-ivory">
                LLM · {runtimeStatus?.llm_provider ?? 'gemini'} /{' '}
                {runtimeStatus?.llm_model ?? 'gemini-3-flash-preview'} (fallback:{' '}
                {runtimeStatus?.llm_lite_model ?? 'gemini-3.5-flash-lite'})
              </p>
              <p className="text-editorial">
                Embedding · {runtimeStatus?.embedding_provider ?? 'gemini'} /{' '}
                {runtimeStatus?.embedding_model ?? 'gemini-embedding-001'} (
                {runtimeStatus?.embedding_dim ?? 3072}d MRL)
              </p>
              <p className="text-editorial">
                Bridge · {runtimeStatus?.runtime_bridge ?? 'deterministic_stub'} (
                {piRpc?.mode ?? 'offline_stub'} · restarts:{piRpc?.restart_count ?? 0})
              </p>
              <p className="text-telemetry">
                Credentials Loaded ·{' '}
                {runtimeStatus?.credentials_configured ? 'yes (redacted)' : 'no (offline)'}
              </p>
            </div>

            {/* Pipeline 1: Fast Intent Router (Short Wire-Sent Frozen Instruction) */}
            <div
              data-testid="fast-router-telemetry-card"
              className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[10.5px] leading-5"
            >
              <p className="telemetry-label mb-1 text-[10px] text-ivory">
                1. FAST INTENT ROUTER (SHORT WIRE-SENT PREFIX)
              </p>
              <p className="truncate text-editorial" data-testid="router-prefix-hash">
                Router SHA-256 ·{' '}
                {kvCache?.router_prefix_sha256
                  ? `${kvCache.router_prefix_sha256.slice(0, 20)}...`
                  : 'pending'}
              </p>
              <p className="text-telemetry">
                Wire Size · ~{kvCache?.router_prefix_tokens_est ?? 450} tok · Active:{' '}
                {kvCache?.router_active_model ?? 'gemini-3-flash-preview'} · Live Calls:{' '}
                {kvCache?.router_live_calls ?? 0}
              </p>
            </div>

            {/* Pipeline 2: Multi-Turn Director Session (>= 4,096 tok Implicit KV-Cache) */}
            <div
              data-testid="kv-cache-telemetry-card"
              className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[10.5px] leading-5"
            >
              <p className="telemetry-label mb-1 text-[10px] text-ivory">
                2. DIRECTOR MULTI-TURN SESSION (&gt;= 4,096 TOK IMPLICIT CACHE)
              </p>
              <p className="truncate text-ivory" data-testid="frozen-prefix-hash">
                Prefix SHA-256 ·{' '}
                {kvCache?.frozen_prefix_sha256
                  ? `${kvCache.frozen_prefix_sha256.slice(0, 20)}...`
                  : 'pending'}
              </p>
              <p className="text-editorial">
                Prefix Invariant ·{' '}
                {kvCache?.prefix_frozen_across_turns !== false
                  ? `FROZEN (~${kvCache?.frozen_prefix_tokens_est ?? 9800} tok)`
                  : 'DRIFT DETECTED'}
              </p>
              <p className="text-editorial" data-testid="kv-cache-hit-stats">
                Implicit Cache Hit · {(kvCache?.last_cache_hit_pct ?? 0).toFixed(1)}% (post-warmup avg{' '}
                {(kvCache?.avg_cache_hit_pct ?? 0).toFixed(1)}% · turns:{kvCache?.turn_count ?? 0})
              </p>
              <p className="text-telemetry">
                Tokens Cached · {kvCache?.cached_tokens_total ?? 0} /{' '}
                {kvCache?.prompt_tokens_total ?? 0} · soul_deltas:{kvCache?.soul_delta_count ?? 0}
              </p>
            </div>

            <div>
              <p className="telemetry-label mb-2 text-[10px] text-editorial">
                LOADED TAIL SKILLS ({kvCache?.loaded_tail_skills.length ?? 0})
              </p>
              <div
                data-testid="loaded-tail-skills"
                className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-2.5 font-mono text-[10.5px]"
              >
                {(kvCache?.loaded_tail_skills ?? []).length === 0 ? (
                  <span className="text-telemetry">
                    No specialist skills appended at tail yet (prefix clean).
                  </span>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {(kvCache?.loaded_tail_skills ?? []).map((sid) => (
                      <span
                        key={sid}
                        className="rounded-[2px] border border-[rgba(244,241,234,0.24)] bg-slatehover px-2 py-0.5 text-ivory"
                      >
                        {sid}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div>
              <p className="telemetry-label mb-2 text-[10px] text-editorial">
                TAIL-APPENDED SKILL / MCP REGISTRY ({skills.length})
              </p>
              <div className="divide-y divide-[rgba(244,241,234,0.08)] border border-[rgba(244,241,234,0.12)] bg-obsidian">
                {skills.map((sk) => {
                  const isLoaded = loadedTailSet.has(sk.skill_id);
                  return (
                    <div key={sk.skill_id} className="p-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-ivory">{sk.name}</span>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[10px] text-telemetry">
                            {sk.protocol.toUpperCase()} · ~{sk.token_budget} tok
                          </span>
                          <button
                            type="button"
                            data-testid={`load-skill-${sk.skill_id}`}
                            disabled={saving}
                            onClick={() => onLoadTailSkill(sk.skill_id)}
                            className={`rounded-[2px] border px-1.5 py-0.5 font-mono text-[9.5px] ${
                              isLoaded
                                ? 'border-[rgba(244,241,234,0.30)] bg-slatehover text-ivory'
                                : 'border-[rgba(244,241,234,0.16)] text-editorial hover:text-ivory'
                            }`}
                          >
                            {isLoaded ? 'TAIL LOADED' : 'LOAD TAIL'}
                          </button>
                        </div>
                      </div>
                      <p className="mt-1 text-[11px] text-editorial">{sk.summary}</p>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: Memory Raw */}
        {tab === 'memory_raw' && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1">
                {memoryDocs.map((doc) => (
                  <button
                    key={doc.tier}
                    type="button"
                    onClick={() => setActiveTier(doc.tier)}
                    className={`rounded-[2px] border px-2 py-1 font-mono text-[10px] ${
                      doc.tier === activeTier
                        ? 'border-[rgba(244,241,234,0.34)] bg-slatehover text-ivory'
                        : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                    }`}
                  >
                    {doc.filename}
                  </button>
                ))}
              </div>

              {activeDoc && (
                <button
                  type="button"
                  disabled={saving || !isMemoryDirty}
                  onClick={() => onSaveMemory(activeDoc.tier, rawDraft)}
                  className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-obsidian px-2.5 py-1 font-mono text-[10px] text-ivory disabled:opacity-40"
                >
                  <Save className="h-3 w-3" strokeWidth={1.5} />
                  <span>SAVE</span>
                </button>
              )}
            </div>

            {activeDoc && (
              <textarea
                rows={20}
                spellCheck={false}
                aria-label={`Raw ${activeDoc.filename}`}
                value={rawDraft}
                onChange={(e) => setRawDraft(e.target.value)}
                className="w-full rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-obsidian p-3 font-mono text-[11.5px] leading-relaxed text-ivory focus:border-[rgba(244,241,234,0.34)] focus:outline-none"
              />
            )}
          </div>
        )}

        {/* TAB 4: Telemetry & Critic */}
        {tab === 'telemetry_critic' && detail && (
          <div className="space-y-5">
            <div className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[11px] leading-6">
              <p className="text-ivory">
                VIDEO · {detail.episode.aspect_ratio} (1080x1920) · {detail.episode.fps}FPS
              </p>
              <p className="text-editorial">
                AUDIO · {detail.episode.target_lufs.toFixed(1)} LUFS · 48kHz MONO
              </p>
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="telemetry-label text-[10px] text-editorial">
                  RUTHLESS CRITIC GATE
                </span>
                <button
                  type="button"
                  disabled={saving}
                  onClick={onRunCritic}
                  className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-obsidian px-2.5 py-1 font-mono text-[10px] text-ivory"
                >
                  <ShieldCheck className="h-3 w-3" strokeWidth={1.5} />
                  <span>RUN AUDIT</span>
                </button>
              </div>
              <pre className="overflow-x-auto border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 font-mono text-[10.5px] text-editorial">
                {JSON.stringify(
                  criticArtifact ?? { status: 'standby', note: 'Click RUN AUDIT or enter 成片' },
                  null,
                  2,
                )}
              </pre>
            </div>

            {vault && (
              <div>
                <p className="telemetry-label mb-2 text-[10px] text-editorial">
                  RAW VAULT AMMO IDS
                </p>
                <div className="space-y-1.5 font-mono text-[10.5px]">
                  {vault.ammo_lattice.map((a) => (
                    <div
                      key={a.ammo_id}
                      className="border border-[rgba(244,241,234,0.10)] bg-obsidian px-2.5 py-1.5 text-editorial"
                    >
                      <span className="text-ivory">{a.ammo_id}</span> · {a.trace_ref}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <p className="telemetry-label mb-2 text-[10px] text-editorial">
                RECENT CONTROL-PLANE SSE EVENTS
              </p>
              <div className="space-y-1 font-mono text-[10px] text-telemetry">
                {(runtimeStatus?.recent_events ?? []).length === 0 ? (
                  <p>No recent mutations recorded in this session.</p>
                ) : (
                  (runtimeStatus?.recent_events ?? [])
                    .slice()
                    .reverse()
                    .map((ev, idx) => (
                      <div
                        key={idx}
                        className="border border-[rgba(244,241,234,0.08)] bg-obsidian px-2.5 py-1.5"
                      >
                        <span className="text-ivory">{ev.event}</span> ·{' '}
                        <span>{ev.timestamp.slice(11, 19)}</span>
                      </div>
                    ))
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}

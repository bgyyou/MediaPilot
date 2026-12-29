import { useEffect, useState } from 'react';
import { Check, Pencil, Plus, RotateCcw, ShieldCheck, SkipForward } from 'lucide-react';
import type {
  EpisodeDetailResponse,
  EpisodeProposal,
  FlightPlan,
  SpecialistArtifact,
} from '../types';
import { CinemaMonitor } from './CinemaMonitor';

interface DirectorsMonitorProps {
  proposals: EpisodeProposal[];
  detail: EpisodeDetailResponse;
  plan: FlightPlan;
  saving: boolean;
  criticArtifact: SpecialistArtifact | null;
  onSwitchEpisode: (episodeId: string) => void;
  onUpdateBeat: (
    beatId: string,
    payload: { spoken_text?: string; active_variant_id?: string; note?: string },
  ) => Promise<void>;
  onRollback: (targetRev: number, beatId?: string | null) => Promise<void>;
  onPlanAction: (payload: {
    action: 'confirm' | 'skip' | 'insert';
    segment_id?: string;
    custom_title?: string;
    custom_objective?: string;
  }) => Promise<void>;
  onRunCritic: () => Promise<void>;
}

export function DirectorsMonitor({
  proposals,
  detail,
  plan,
  saving,
  criticArtifact,
  onSwitchEpisode,
  onUpdateBeat,
  onRollback,
  onPlanAction,
  onRunCritic,
}: DirectorsMonitorProps) {
  const { episode, current_revision, revisions } = detail;
  const [selectedBeatId, setSelectedBeatId] = useState<string>(episode.beats[0]?.beat_id ?? '');
  const [editingBeatId, setEditingBeatId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState<string>('');
  const [showInsert, setShowInsert] = useState(false);
  const [customTitle, setCustomTitle] = useState('');
  const [selectedRollbackRev, setSelectedRollbackRev] = useState<number | null>(null);

  useEffect(() => {
    const exists = episode.beats.some((b) => b.beat_id === selectedBeatId);
    if (!exists && episode.beats[0]) {
      setSelectedBeatId(episode.beats[0].beat_id);
      setEditingBeatId(null);
    }
  }, [episode.episode_id, episode.beats, selectedBeatId]);

  const activeBeat =
    episode.beats.find((b) => b.beat_id === selectedBeatId) ?? episode.beats[0];
  const activeSegment =
    plan.segments.find((s) => s.status === 'active') ?? plan.segments[plan.segments.length - 1];

  const beginEdit = (beatId: string, text: string) => {
    setSelectedBeatId(beatId);
    setEditingBeatId(beatId);
    setDraftText(text);
  };

  const commitBeatEdit = async (beatId: string) => {
    if (!draftText.trim()) return;
    await onUpdateBeat(beatId, {
      spoken_text: draftText.trim(),
      note: `Editorial script update on ${beatId}`,
    });
    setEditingBeatId(null);
  };

  const handleInsertSubmit = async () => {
    if (!customTitle.trim()) return;
    await onPlanAction({
      action: 'insert',
      custom_title: customTitle.trim(),
      custom_objective: '导演临场增补审片核对节点。',
    });
    setCustomTitle('');
    setShowInsert(false);
  };

  return (
    <section className="mx-auto max-w-[1360px] px-5 pb-20 pt-6 sm:px-10 sm:pt-8">
      {/* Top Bar: Dynamic Flight Plan + CAS Revision Stack */}
      <div className="hairline-b pb-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          {/* Dynamic Flight Plan Segments */}
          <div className="min-w-0 flex-1">
            <div className="mb-2 flex flex-wrap items-center gap-3">
              <span className="telemetry-label text-[10px] text-editorial">
                DYNAMIC FLIGHT PLAN · {plan.mode === 'llm' ? 'LLM LIVE' : 'OFFLINE PLANNER'}
              </span>
              <span className="telemetry-label text-[10px] text-telemetry">
                SKILLS INJECTED ({plan.injected_skills.length})
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {plan.segments.map((seg) => {
                const isActive = seg.status === 'active';
                const isDone = seg.status === 'confirmed';
                const isSkipped = seg.status === 'skipped';
                return (
                  <div
                    key={seg.segment_id}
                    className={`flex items-center gap-2 border px-3 py-1.5 text-xs transition-colors ${
                      isActive
                        ? 'border-[rgba(244,241,234,0.28)] border-b-2 border-b-vermilion bg-slatefilm text-ivory'
                        : isDone
                          ? 'border-[rgba(244,241,234,0.14)] bg-obsidian text-ivory/75'
                          : 'border-[rgba(244,241,234,0.08)] bg-obsidian text-telemetry'
                    }`}
                  >
                    {isActive && <span className="h-1.5 w-1.5 rounded-full bg-vermilion" />}
                    {isDone && <Check className="h-3 w-3 text-ivory/75" strokeWidth={1.5} />}
                    <span className="telemetry-label text-[10px]">
                      {String(seg.order).padStart(2, '0')} {seg.code}
                    </span>
                    <span className={isSkipped ? 'line-through' : ''}>{seg.title}</span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Immutable REV 01..NN Snapshot Stack */}
          <div className="shrink-0 lg:text-right">
            <p className="telemetry-label mb-2 text-[10px] text-editorial">
              CAS REVISION STACK · HEAD {current_revision.rev_label}
            </p>
            <div className="flex flex-wrap items-center gap-1.5 lg:justify-end">
              {revisions.slice(-6).map((rev) => {
                const isHead = rev.rev_number === current_revision.rev_number;
                const isPicked = selectedRollbackRev === rev.rev_number;
                return (
                  <button
                    key={rev.rev_number}
                    type="button"
                    onClick={() =>
                      setSelectedRollbackRev(isHead ? null : isPicked ? null : rev.rev_number)
                    }
                    className={`telemetry-label border px-2.5 py-1 text-[10px] transition-colors ${
                      isHead
                        ? 'border-[rgba(244,241,234,0.34)] bg-slatefilm text-ivory'
                        : isPicked
                          ? 'border-vermilion bg-slatefilm text-ivory'
                          : 'border-[rgba(244,241,234,0.12)] text-editorial hover:border-[rgba(244,241,234,0.28)] hover:text-ivory'
                    }`}
                    title={`${rev.rev_label}: ${rev.summary}`}
                  >
                    {rev.rev_label}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Rollback Confirmation Strip (appears only when user picks an older REV) */}
        {selectedRollbackRev !== null && activeBeat && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border border-[rgba(244,241,234,0.18)] bg-slatefilm px-4 py-2.5">
            <span className="text-xs text-ivory">
              已选中历史快照 <span className="font-mono">REV {String(selectedRollbackRev).padStart(2, '0')}</span>
              ：可无损回退当前单镜（{activeBeat.beat_id.toUpperCase()}）或整片状态，旧版本永久保留在 CAS 池中。
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={saving}
                onClick={async () => {
                  await onRollback(selectedRollbackRev, activeBeat.beat_id);
                  setSelectedRollbackRev(null);
                }}
                className="hairline-interactive inline-flex items-center gap-1.5 bg-obsidian px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-ivory"
              >
                <RotateCcw className="h-3 w-3" strokeWidth={1.5} />
                <span>ROLLBACK BEAT</span>
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={async () => {
                  await onRollback(selectedRollbackRev, null);
                  setSelectedRollbackRev(null);
                }}
                className="hairline-interactive inline-flex items-center gap-1.5 bg-obsidian px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-editorial hover:text-ivory"
              >
                <RotateCcw className="h-3 w-3" strokeWidth={1.5} />
                <span>ROLLBACK EPISODE</span>
              </button>
              <button
                type="button"
                onClick={() => setSelectedRollbackRev(null)}
                className="px-2 py-1 font-mono text-[10px] uppercase tracking-[0.08em] text-telemetry hover:text-ivory"
              >
                CANCEL
              </button>
            </div>
          </div>
        )}

        {/* Active Director Checkpoint Controls */}
        {activeSegment && (
          <div className="mt-4 flex flex-col gap-3 border-t border-[rgba(244,241,234,0.08)] pt-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-xs leading-relaxed text-ivory">
                <span className="telemetry-label mr-2 text-[10px] text-editorial">
                  CHECKPOINT · {activeSegment.specialist}
                </span>
                {activeSegment.checkpoint_prompt}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                disabled={saving || activeSegment.status !== 'active'}
                onClick={() => onPlanAction({ action: 'confirm', segment_id: activeSegment.segment_id })}
                className="hairline-interactive inline-flex items-center gap-2 bg-slatefilm px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-ivory disabled:opacity-40"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-vermilion" />
                <span>CONFIRM STEP</span>
              </button>
              <button
                type="button"
                disabled={saving || activeSegment.status !== 'active'}
                onClick={() => onPlanAction({ action: 'skip', segment_id: activeSegment.segment_id })}
                className="hairline-interactive inline-flex items-center gap-1.5 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-editorial hover:text-ivory disabled:opacity-40"
              >
                <SkipForward className="h-3 w-3" strokeWidth={1.5} />
                <span>SKIP</span>
              </button>
              <button
                type="button"
                onClick={() => setShowInsert((v) => !v)}
                className="hairline-interactive inline-flex items-center gap-1.5 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-editorial hover:text-ivory"
              >
                <Plus className="h-3 w-3" strokeWidth={1.5} />
                <span>INSERT</span>
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={onRunCritic}
                className="hairline-interactive inline-flex items-center gap-1.5 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-editorial hover:text-ivory"
              >
                <ShieldCheck className="h-3 w-3" strokeWidth={1.5} />
                <span>RUN CRITIC</span>
              </button>
            </div>
          </div>
        )}

        {showInsert && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border border-[rgba(244,241,234,0.14)] bg-slatefilm p-3">
            <input
              type="text"
              value={customTitle}
              onChange={(e) => setCustomTitle(e.target.value)}
              placeholder="输入增补航段名称，例如：货代水单特写复核"
              className="min-w-0 flex-1 border border-[rgba(244,241,234,0.12)] bg-obsidian px-3 py-1.5 text-xs text-ivory placeholder:text-telemetry focus:border-[rgba(244,241,234,0.32)] focus:outline-none"
            />
            <button
              type="button"
              disabled={saving || !customTitle.trim()}
              onClick={handleInsertSubmit}
              className="hairline-interactive bg-obsidian px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-ivory disabled:opacity-40"
            >
              ADD SEGMENT
            </button>
          </div>
        )}

        {criticArtifact && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-l-2 border-vermilion bg-slatefilm/80 px-4 py-2 text-xs">
            <div>
              <span className="telemetry-label mr-2 text-[10px] text-editorial">
                RUTHLESS CRITIC · {criticArtifact.status.toUpperCase()}
              </span>
              <span className="text-ivory">{criticArtifact.headline}</span>
              {criticArtifact.notes[0] && (
                <span className="ml-2 text-editorial">— {criticArtifact.notes[0]}</span>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Main Split Workspace: Left Editorial Script (7) + Right 9:16 Cinema Monitor (5) */}
      <div className="mt-8 grid grid-cols-1 gap-10 lg:grid-cols-12">
        {/* Left Column: Live Editorial Script */}
        <div className="lg:col-span-7">
          <div className="hairline-b pb-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="telemetry-label text-[10px] text-editorial">
                {episode.slate_label}
              </span>
              <div className="flex items-center gap-1.5">
                {proposals.map((p) => (
                  <button
                    key={p.episode_id}
                    type="button"
                    onClick={() => onSwitchEpisode(p.episode_id)}
                    className={`telemetry-label border px-2 py-0.5 text-[10px] transition-colors ${
                      p.episode_id === episode.episode_id
                        ? 'border-[rgba(244,241,234,0.34)] bg-slatefilm text-ivory'
                        : 'border-[rgba(244,241,234,0.10)] text-telemetry hover:text-ivory'
                    }`}
                  >
                    SLATE {p.index_code}
                  </button>
                ))}
              </div>
            </div>
            <h1 className="font-editorial mt-3 text-3xl font-normal leading-tight text-ivory sm:text-4xl">
              {episode.title}
            </h1>
            <p className="mt-2 text-xs text-editorial">
              点击任意分镜联动右侧 9:16 监视器；原地修改台词即自动压入新 CAS 不可变快照。
            </p>
          </div>

          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat) => {
              const isSelected = beat.beat_id === activeBeat?.beat_id;
              const isEditing = editingBeatId === beat.beat_id;

              return (
                <div
                  key={beat.beat_id}
                  onClick={() => setSelectedBeatId(beat.beat_id)}
                  className={`group cursor-pointer py-5 pl-4 pr-3 transition-colors ${
                    isSelected
                      ? 'border-l-2 border-l-vermilion bg-slatefilm'
                      : 'border-l-2 border-l-transparent hover:bg-slatefilm/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-3">
                      <span className="font-editorial text-2xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <span className="telemetry-label text-[10px] text-editorial">
                        {beat.timecode} · {beat.duration_sec.toFixed(1)}S · {beat.framing_label}
                      </span>
                    </div>

                    {!isEditing && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          beginEdit(beat.beat_id, beat.spoken_text);
                        }}
                        className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-telemetry opacity-80 transition-opacity hover:text-ivory group-hover:opacity-100"
                      >
                        <Pencil className="h-3 w-3" strokeWidth={1.5} />
                        <span>EDIT LINE</span>
                      </button>
                    )}
                  </div>

                  {/* Spoken Dialogue or Live Editor */}
                  <div className="mt-3">
                    {isEditing ? (
                      <div
                        className="space-y-2.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <textarea
                          rows={3}
                          value={draftText}
                          onChange={(e) => setDraftText(e.target.value)}
                          className="w-full border border-[rgba(244,241,234,0.24)] bg-obsidian p-3 text-sm leading-relaxed text-ivory focus:border-ivory focus:outline-none"
                        />
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={saving || !draftText.trim()}
                            onClick={() => commitBeatEdit(beat.beat_id)}
                            className="hairline-interactive inline-flex items-center gap-2 bg-obsidian px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-ivory"
                          >
                            <span className="h-1.5 w-1.5 rounded-full bg-vermilion" />
                            <span>{saving ? 'SAVING...' : 'COMMIT NEW REV'}</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingBeatId(null)}
                            className="px-2.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-telemetry hover:text-ivory"
                          >
                            CANCEL
                          </button>
                        </div>
                      </div>
                    ) : (
                      <p className="text-[15px] leading-relaxed text-ivory">
                        {beat.spoken_text}
                        {beat.pause_cues.map((cue, idx) => (
                          <span
                            key={`${beat.beat_id}-cue-${idx}`}
                            className="telemetry-label ml-2 inline-block border border-[rgba(244,241,234,0.16)] bg-obsidian px-1.5 py-0.5 align-middle text-[9px] text-editorial"
                          >
                            {cue.kind} {cue.seconds.toFixed(1)}S
                          </span>
                        ))}
                      </p>
                    )}
                  </div>

                  {/* Visual Directive & Evidence Ref */}
                  <div className="mt-3 flex flex-col gap-1 border-t border-[rgba(244,241,234,0.06)] pt-2.5 text-xs text-editorial">
                    <p>{beat.visual_directive}</p>
                    <p className="telemetry-label text-[9px] text-telemetry">
                      EVIDENCE · {beat.source_evidence}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right Column: Sticky 9:16 Cinema Monitor */}
        <div className="lg:col-span-5">
          {activeBeat && (
            <CinemaMonitor
              beat={activeBeat}
              totalBeats={episode.beats.length}
              fps={episode.fps}
              saving={saving}
              onSelectVariant={async (variantId) => {
                await onUpdateBeat(activeBeat.beat_id, {
                  active_variant_id: variantId,
                  note: `Switched ${activeBeat.beat_id} variant to ${variantId}`,
                });
              }}
            />
          )}
        </div>
      </div>
    </section>
  );
}

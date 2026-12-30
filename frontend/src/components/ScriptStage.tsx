import { useState } from 'react';
import { History, Pencil, RotateCcw } from 'lucide-react';
import type { Beat, EpisodeDetailResponse, EpisodeProposal, PauseCue } from '../types';
import {
  formatMmSs,
  getBeatStartSec,
  getTotalDurationSec,
  sanitizeMainStageText,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface ScriptStageProps {
  proposals: EpisodeProposal[];
  detail: EpisodeDetailResponse;
  focusedBeatId: string;
  selectedText: string | null;
  saving: boolean;
  onSwitchEpisode: (episodeId: string) => void;
  onFocusBeat: (beat: Beat) => void;
  onSelectText: (beat: Beat, text: string | null, range: [number, number] | null) => void;
  onUpdateBeat: (
    beatId: string,
    payload: { spoken_text?: string; pause_cues?: PauseCue[]; note?: string },
  ) => Promise<void>;
  onRollback: (targetRev: number, beatId?: string | null) => Promise<void>;
}

const PAUSE_CYCLE = [0.4, 0.6, 0.9, 0.3];

export function ScriptStage({
  proposals,
  detail,
  focusedBeatId,
  selectedText,
  saving,
  onSwitchEpisode,
  onFocusBeat,
  onSelectText,
  onUpdateBeat,
  onRollback,
}: ScriptStageProps) {
  const { episode, current_revision, revisions } = detail;
  const [editingBeatId, setEditingBeatId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState<string>('');
  const [historyOpen, setHistoryOpen] = useState<boolean>(false);

  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ?? episode.beats[0];
  const totalSec = getTotalDurationSec(episode.beats);
  const currentSec = activeBeat ? getBeatStartSec(episode.beats, activeBeat.beat_id) : 0;

  const handleMouseSelection = (beat: Beat) => {
    const sel = window.getSelection();
    const text = sel ? sel.toString().trim() : '';
    if (text && beat.spoken_text.includes(text)) {
      const start = beat.spoken_text.indexOf(text);
      onSelectText(beat, text, [start, start + text.length]);
    }
  };

  const handleCycleCue = async (beat: Beat, cueIdx: number) => {
    const targetCue = beat.pause_cues[cueIdx];
    if (!targetCue) return;
    const curPos = PAUSE_CYCLE.findIndex((v) => Math.abs(v - targetCue.seconds) < 0.05);
    const nextSec = PAUSE_CYCLE[(curPos + 1) % PAUSE_CYCLE.length];
    const nextKind: PauseCue['kind'] = nextSec >= 0.85 ? 'SILENCE' : 'PAUSE';
    const nextCues = beat.pause_cues.map((c, i) =>
      i === cueIdx ? { ...c, seconds: nextSec, kind: nextKind } : c,
    );
    await onUpdateBeat(beat.beat_id, {
      pause_cues: nextCues,
      note: `调整第 ${String(beat.scene_index).padStart(2, '0')} 镜停顿至 ${nextSec.toFixed(1)} 秒`,
    });
  };

  const commitInlineEdit = async (beat: Beat) => {
    const trimmed = draftText.trim();
    if (!trimmed) return;
    await onUpdateBeat(beat.beat_id, {
      spoken_text: trimmed,
      note: `修改第 ${String(beat.scene_index).padStart(2, '0')} 镜口播台词`,
    });
    setEditingBeatId(null);
  };

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      <div className="grid grid-cols-1 gap-9 lg:grid-cols-12">
        {/* Left 7 Columns: Candid Boss Spoken Script */}
        <div className="lg:col-span-7">
          <div className="hairline-b pb-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-1.5">
                {proposals.map((p, idx) => {
                  const isCur = p.episode_id === episode.episode_id;
                  return (
                    <button
                      key={p.episode_id}
                      type="button"
                      onClick={() => onSwitchEpisode(p.episode_id)}
                      className={`rounded-[2px] border px-2.5 py-1 text-xs transition-colors ${
                        isCur
                          ? 'border-[rgba(244,241,234,0.34)] bg-slatefilm text-ivory'
                          : 'border-[rgba(244,241,234,0.10)] text-telemetry hover:text-ivory'
                      }`}
                    >
                      选题 {String(idx + 1).padStart(2, '0')}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center gap-2">
                {revisions.length > 1 && (
                  <button
                    type="button"
                    disabled={saving}
                    onClick={() =>
                      onRollback(revisions[revisions.length - 2].rev_number, null)
                    }
                    className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-2.5 py-1 text-xs text-editorial hover:text-ivory disabled:opacity-40"
                  >
                    <RotateCcw className="h-3 w-3" strokeWidth={1.5} />
                    <span>撤销</span>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => setHistoryOpen((v) => !v)}
                  className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-2.5 py-1 text-xs text-editorial hover:text-ivory"
                >
                  <History className="h-3 w-3" strokeWidth={1.5} />
                  <span>历史版本 ({revisions.length})</span>
                </button>
              </div>
            </div>

            {historyOpen && (
              <div className="mt-3 divide-y divide-[rgba(244,241,234,0.08)] border border-[rgba(244,241,234,0.16)] bg-slatefilm px-3.5 py-2">
                {revisions
                  .slice()
                  .reverse()
                  .slice(0, 6)
                  .map((rev) => {
                    const isHead = rev.rev_number === current_revision.rev_number;
                    const cleanSummary = sanitizeMainStageText(
                      rev.summary.replace(/REV\s*(\d+)/gi, '版本 $1'),
                    );
                    return (
                      <div
                        key={rev.rev_id || rev.rev_number}
                        className="flex items-center justify-between gap-3 py-2 text-xs"
                      >
                        <div className="min-w-0 truncate">
                          <span className="timecode-mono mr-2 text-ivory">
                            版本 {String(rev.rev_number).padStart(2, '0')}
                          </span>
                          <span className="text-editorial">{cleanSummary}</span>
                        </div>
                        {isHead ? (
                          <span className="shrink-0 text-[11px] text-telemetry">当前稿</span>
                        ) : (
                          <button
                            type="button"
                            disabled={saving}
                            onClick={async () => {
                              await onRollback(rev.rev_number, null);
                              setHistoryOpen(false);
                            }}
                            className="shrink-0 text-[11px] text-ivory underline-offset-4 hover:underline"
                          >
                            还原此版
                          </button>
                        )}
                      </div>
                    );
                  })}
              </div>
            )}

            <h1 className="font-editorial mt-4 text-3xl font-normal leading-tight text-ivory sm:text-4xl">
              {episode.title}
            </h1>
            <p className="mt-2 text-xs text-editorial">
              划选任意一句台词即可通过底部指令条局部改写；点击行内气口可微调停顿秒数。
            </p>
          </div>

          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat) => {
              const isSelected = beat.beat_id === activeBeat?.beat_id;
              const isEditing = editingBeatId === beat.beat_id;
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);
              const cleanEvidence = sanitizeMainStageText(beat.source_evidence);

              return (
                <article
                  key={beat.beat_id}
                  data-beat-id={beat.beat_id}
                  onClick={() => onFocusBeat(beat)}
                  className={`group cursor-pointer py-5 pl-4 pr-3 transition-colors ${
                    isSelected
                      ? 'border-l-2 border-l-vermilion bg-slatefilm'
                      : 'border-l-2 border-l-transparent hover:bg-slatefilm/50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-baseline gap-3">
                      <span className="font-editorial text-2xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <span className="timecode-mono text-xs text-telemetry">
                        {formatMmSs(beatStart)} · {beat.duration_sec.toFixed(1)}s
                      </span>
                    </div>

                    {!isEditing && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onFocusBeat(beat);
                          setEditingBeatId(beat.beat_id);
                          setDraftText(beat.spoken_text);
                        }}
                        className="inline-flex items-center gap-1 text-xs text-telemetry opacity-80 transition-opacity hover:text-ivory group-hover:opacity-100"
                      >
                        <Pencil className="h-3 w-3" strokeWidth={1.5} />
                        <span>改字</span>
                      </button>
                    )}
                  </div>

                  {/* Spoken Line + Clickable Breath Pause Markers */}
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
                          className="w-full rounded-[2px] border border-[rgba(244,241,234,0.26)] bg-obsidian p-3 text-[15px] leading-relaxed text-ivory focus:border-ivory focus:outline-none"
                        />
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={saving || !draftText.trim()}
                            onClick={() => commitInlineEdit(beat)}
                            className="hairline-interactive rounded-[2px] bg-slatehover px-3.5 py-1.5 text-xs text-ivory"
                          >
                            {saving ? '保存中...' : '保存修改'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingBeatId(null)}
                            className="px-2.5 py-1.5 text-xs text-telemetry hover:text-ivory"
                          >
                            取消
                          </button>
                        </div>
                      </div>
                    ) : (
                      <div
                        onMouseUp={() => handleMouseSelection(beat)}
                        onKeyUp={() => handleMouseSelection(beat)}
                        className="text-[15.5px] leading-[1.75] text-ivory"
                      >
                        <span data-beat-spoken={beat.beat_id}>{beat.spoken_text}</span>
                        {beat.pause_cues.map((cue, idx) => (
                          <button
                            key={`${beat.beat_id}-cue-${idx}`}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleCycleCue(beat, idx);
                            }}
                            title="点击切换停顿时长"
                            className="mx-1.5 inline-block rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-obsidian px-2 py-0.5 align-middle text-[11px] text-editorial transition-colors hover:border-[rgba(244,241,234,0.32)] hover:text-ivory"
                          >
                            · {cue.kind === 'SILENCE' ? '静默' : '停'} {cue.seconds.toFixed(1)}s ·
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {isSelected && selectedText && beat.spoken_text.includes(selectedText) && (
                    <p className="mt-2 text-xs text-editorial">
                      已划选「<span className="text-ivory">{selectedText}</span>」
                    </p>
                  )}

                  {/* Minimal 1-Line Traceable Basis */}
                  <p className="mt-3 text-xs text-telemetry">依据：{cleanEvidence}</p>
                </article>
              );
            })}
          </div>
        </div>

        {/* Right 5 Columns: Sticky Clean 9:16 Preview Canvas */}
        <div className="lg:col-span-5">
          {activeBeat && (
            <div className="lg:sticky lg:top-16">
              <StagePreviewCanvas
                episodeId={episode.episode_id}
                episodeCover={episode.cover_image}
                beat={activeBeat}
                currentSec={currentSec}
                totalSec={totalSec}
                size="compact"
              />
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

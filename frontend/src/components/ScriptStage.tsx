import { useEffect, useMemo, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  History,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  Beat,
  BeatComplianceResult,
  ComplianceMatch,
  EpisodeDetailResponse,
  EpisodeProposal,
  PauseCue,
} from '../types';
import {
  formatMmSs,
  getBeatStartSec,
  getTotalDurationSec,
  sanitizeMainStageText,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface ScriptStageProps {
  activePackId: string;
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
  onAddBeat: (payload: {
    after_beat_id?: string | null;
    spoken_text: string;
    pause_cues?: PauseCue[];
    source_evidence?: string;
  }) => Promise<void>;
  onDeleteBeat: (beatId: string) => Promise<void>;
  onReorderBeats: (beatIds: string[]) => Promise<void>;
  onRollback: (targetRev: number, beatId?: string | null) => Promise<void>;
  onNotice: (msg: string) => void;
}

const PAUSE_PRESET_SECONDS = [0.2, 0.4, 0.6, 0.9, 1.2, 1.5];

function kindForSeconds(sec: number): PauseCue['kind'] {
  return sec >= 0.8 ? 'SILENCE' : 'PAUSE';
}

export function ScriptStage({
  activePackId,
  proposals,
  detail,
  focusedBeatId,
  selectedText,
  saving,
  onSwitchEpisode,
  onFocusBeat,
  onSelectText,
  onUpdateBeat,
  onAddBeat,
  onDeleteBeat,
  onReorderBeats,
  onRollback,
  onNotice,
}: ScriptStageProps) {
  const { episode, current_revision, revisions } = detail;
  const [editingBeatId, setEditingBeatId] = useState<string | null>(null);
  const [draftText, setDraftText] = useState<string>('');
  const [historyOpen, setHistoryOpen] = useState<boolean>(false);
  const [openPauseEditor, setOpenPauseEditor] = useState<{
    beatId: string;
    cueIdx: number;
  } | null>(null);
  const [addingBeat, setAddingBeat] = useState<boolean>(false);
  const [newBeatText, setNewBeatText] = useState<string>('');
  const [newBeatEvidence, setNewBeatEvidence] = useState<string>('现场单据与台账核对记录');
  const [dragBeatId, setDragBeatId] = useState<string | null>(null);
  const [complianceByBeat, setComplianceByBeat] = useState<Record<string, BeatComplianceResult>>(
    {},
  );
  const [draftMatches, setDraftMatches] = useState<{
    matches: ComplianceMatch[];
    patched: string;
  }>({ matches: [], patched: '' });
  const [rewritingBeatId, setRewritingBeatId] = useState<string | null>(null);

  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ?? episode.beats[0];
  const totalSec = getTotalDurationSec(episode.beats);
  const currentSec = activeBeat ? getBeatStartSec(episode.beats, activeBeat.beat_id) : 0;

  const beatsSignature = useMemo(
    () => episode.beats.map((b) => `${b.beat_id}:${b.spoken_text}`).join('|'),
    [episode.beats],
  );

  // Real-time compliance scan across all episode beats
  useEffect(() => {
    let cancelled = false;
    async function runScan() {
      try {
        const res = await api.scanScriptCompliance({
          pack_id: activePackId,
          episode_id: episode.episode_id,
        });
        if (cancelled) return;
        const nextMap: Record<string, BeatComplianceResult> = {};
        for (const item of res.by_beat) {
          nextMap[item.beat_id] = item;
        }
        setComplianceByBeat(nextMap);
      } catch {
        // Non-blocking compliance check
      }
    }
    void runScan();
    return () => {
      cancelled = true;
    };
  }, [activePackId, episode.episode_id, beatsSignature]);

  // Live scan while typing inside inline editor
  useEffect(() => {
    if (!editingBeatId || !draftText.trim()) {
      setDraftMatches({ matches: [], patched: '' });
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const res = await api.scanScriptCompliance({
          pack_id: activePackId,
          text: draftText,
        });
        if (!cancelled) {
          setDraftMatches({ matches: res.matches, patched: res.safe_patched_text });
        }
      } catch {
        // Ignore transient network errors during typing
      }
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activePackId, editingBeatId, draftText]);

  const handleMouseSelection = (beat: Beat) => {
    const sel = window.getSelection();
    const text = sel ? sel.toString().trim() : '';
    if (text && beat.spoken_text.includes(text)) {
      const start = beat.spoken_text.indexOf(text);
      onSelectText(beat, text, [start, start + text.length]);
    }
  };

  const applyPauseSeconds = async (beat: Beat, cueIdx: number, rawSec: number) => {
    const clamped = Number(Math.min(1.5, Math.max(0.2, rawSec)).toFixed(1));
    const nextKind = kindForSeconds(clamped);
    const nextCues = beat.pause_cues.map((c, i) =>
      i === cueIdx ? { ...c, seconds: clamped, kind: nextKind } : c,
    );
    await onUpdateBeat(beat.beat_id, {
      pause_cues: nextCues,
      note: `调整第 ${String(beat.scene_index).padStart(2, '0')} 镜停顿至 ${clamped.toFixed(1)} 秒`,
    });
  };

  const handleAddPauseCue = async (beat: Beat) => {
    const nextCues: PauseCue[] = [
      ...beat.pause_cues,
      { kind: 'PAUSE', seconds: 0.4, position: beat.pause_cues.length === 0 ? 'after' : 'inline' },
    ];
    await onUpdateBeat(beat.beat_id, {
      pause_cues: nextCues,
      note: `为第 ${String(beat.scene_index).padStart(2, '0')} 镜新增 0.4 秒气口`,
    });
  };

  const handleRemovePauseCue = async (beat: Beat, cueIdx: number) => {
    const nextCues = beat.pause_cues.filter((_, i) => i !== cueIdx);
    setOpenPauseEditor(null);
    await onUpdateBeat(beat.beat_id, {
      pause_cues: nextCues,
      note: `移除第 ${String(beat.scene_index).padStart(2, '0')} 镜一处停顿标记`,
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

  const handleOneClickSafeFix = async (beat: Beat, safeText: string) => {
    if (!safeText.trim() || safeText.trim() === beat.spoken_text.trim()) return;
    await onUpdateBeat(beat.beat_id, {
      spoken_text: safeText.trim(),
      note: `已将第 ${String(beat.scene_index).padStart(2, '0')} 镜敏感词改稳妥`,
    });
    onNotice(`已将第 ${String(beat.scene_index).padStart(2, '0')} 镜敏感表述替换为稳妥说法`);
  };

  const handleSelectionPlainRewrite = async (beat: Beat, phrase: string | null) => {
    try {
      setRewritingBeatId(beat.beat_id);
      const res = await api.rewriteScriptPlainSpeech({
        pack_id: activePackId,
        full_text: beat.spoken_text,
        selected_text: phrase,
        instruction: '改成老板站在仓库车间门口脱口而出的大白话，去掉黑话与敏感词',
      });
      if (res.rewritten_text && res.rewritten_text !== beat.spoken_text) {
        await onUpdateBeat(beat.beat_id, {
          spoken_text: res.rewritten_text,
          note: `已把第 ${String(beat.scene_index).padStart(2, '0')} 镜改得更口语`,
        });
        onSelectText(beat, null, null);
      }
    } catch {
      onNotice('改写暂不可用，请稍后重试');
    } finally {
      setRewritingBeatId(null);
    }
  };

  const handleMoveBeat = async (index: number, direction: -1 | 1) => {
    const targetIdx = index + direction;
    if (targetIdx < 0 || targetIdx >= episode.beats.length) return;
    const ids = episode.beats.map((b) => b.beat_id);
    const [moved] = ids.splice(index, 1);
    ids.splice(targetIdx, 0, moved);
    await onReorderBeats(ids);
  };

  const handleDropOnBeat = async (targetBeatId: string) => {
    if (!dragBeatId || dragBeatId === targetBeatId) {
      setDragBeatId(null);
      return;
    }
    const ids = episode.beats.map((b) => b.beat_id);
    const fromIdx = ids.indexOf(dragBeatId);
    const toIdx = ids.indexOf(targetBeatId);
    setDragBeatId(null);
    if (fromIdx === -1 || toIdx === -1) return;
    ids.splice(fromIdx, 1);
    ids.splice(toIdx, 0, dragBeatId);
    await onReorderBeats(ids);
  };

  const handleCreateNewBeat = async () => {
    const clean = newBeatText.trim();
    if (!clean) return;
    await onAddBeat({
      after_beat_id: activeBeat?.beat_id ?? null,
      spoken_text: clean,
      pause_cues: [{ kind: 'PAUSE', seconds: 0.4, position: 'after' }],
      source_evidence: newBeatEvidence.trim() || '现场单据与台账核对记录',
    });
    setNewBeatText('');
    setAddingBeat(false);
  };

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      <div className="grid grid-cols-1 gap-9 lg:grid-cols-12">
        {/* Left 7 Columns: Candid Boss Spoken Script Workshop */}
        <div className="lg:col-span-7">
          <div className="hairline-b pb-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-1.5">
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
              划选任意一句台词即可改成老板大白话；点击行内气口可在 0.2 至 1.5 秒间微调呼吸停顿。
            </p>
          </div>

          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat, beatIdx) => {
              const isSelected = beat.beat_id === activeBeat?.beat_id;
              const isEditing = editingBeatId === beat.beat_id;
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);
              const cleanEvidence = sanitizeMainStageText(beat.source_evidence);
              const beatScan = complianceByBeat[beat.beat_id];
              const activeRedlines = isEditing
                ? draftMatches.matches
                : (beatScan?.matches ?? []);
              const safeReplacementFull = isEditing
                ? draftMatches.patched
                : (beatScan?.safe_patched_text ?? '');

              return (
                <article
                  key={beat.beat_id}
                  data-beat-id={beat.beat_id}
                  draggable={!isEditing}
                  onDragStart={() => setDragBeatId(beat.beat_id)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => void handleDropOnBeat(beat.beat_id)}
                  onClick={() => onFocusBeat(beat)}
                  className={`group cursor-pointer py-5 pl-4 pr-3 transition-colors ${
                    isSelected
                      ? 'border-l-2 border-l-vermilion bg-slatefilm'
                      : 'border-l-2 border-l-transparent hover:bg-slatefilm/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-baseline gap-3">
                      <span className="font-editorial text-2xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <span className="timecode-mono text-xs text-telemetry">
                        {formatMmSs(beatStart)} · {beat.duration_sec.toFixed(1)}s
                      </span>
                    </div>

                    {!isEditing && (
                      <div
                        className="flex items-center gap-1.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <button
                          type="button"
                          disabled={saving || beatIdx === 0}
                          aria-label="上移分镜"
                          title="上移分镜"
                          onClick={() => void handleMoveBeat(beatIdx, -1)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-[2px] text-telemetry transition-colors hover:text-ivory disabled:opacity-25"
                        >
                          <ArrowUp className="h-3.5 w-3.5" strokeWidth={1.5} />
                        </button>
                        <button
                          type="button"
                          disabled={saving || beatIdx === episode.beats.length - 1}
                          aria-label="下移分镜"
                          title="下移分镜"
                          onClick={() => void handleMoveBeat(beatIdx, 1)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-[2px] text-telemetry transition-colors hover:text-ivory disabled:opacity-25"
                        >
                          <ArrowDown className="h-3.5 w-3.5" strokeWidth={1.5} />
                        </button>
                        {beat.pause_cues.length < 2 && (
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => void handleAddPauseCue(beat)}
                            className="rounded-[2px] px-1.5 py-0.5 text-[11px] text-telemetry transition-colors hover:text-ivory"
                          >
                            + 气口
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            onFocusBeat(beat);
                            setEditingBeatId(beat.beat_id);
                            setDraftText(beat.spoken_text);
                          }}
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 text-xs text-telemetry transition-colors hover:text-ivory"
                        >
                          <Pencil className="h-3 w-3" strokeWidth={1.5} />
                          <span>改字</span>
                        </button>
                        <button
                          type="button"
                          disabled={saving || episode.beats.length <= 1}
                          aria-label="删除此镜"
                          title={episode.beats.length <= 1 ? '至少保留一个分镜' : '删除此镜'}
                          onClick={() => void onDeleteBeat(beat.beat_id)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-[2px] text-telemetry transition-colors hover:text-ivory disabled:opacity-25"
                        >
                          <Trash2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Spoken Line + Clickable Breath Pause Markers (0.2s - 1.5s) */}
                  <div className="mt-3">
                    {isEditing ? (
                      <div
                        className="space-y-2.5"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <textarea
                          rows={3}
                          data-testid={`edit-textarea-${beat.beat_id}`}
                          value={draftText}
                          onChange={(e) => setDraftText(e.target.value)}
                          className="w-full rounded-[2px] border border-[rgba(244,241,234,0.26)] bg-obsidian p-3 text-[15px] leading-relaxed text-ivory focus:border-ivory focus:outline-none"
                        />
                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={saving || !draftText.trim()}
                            onClick={() => void commitInlineEdit(beat)}
                            className="hairline-interactive rounded-[2px] bg-slatehover px-3.5 py-1.5 text-xs text-ivory"
                          >
                            {saving ? '保存中...' : '保存修改'}
                          </button>
                          {activeRedlines.length > 0 && safeReplacementFull && (
                            <button
                              type="button"
                              onClick={() => setDraftText(safeReplacementFull)}
                              className="rounded-[2px] border border-[rgba(244,241,234,0.22)] px-2.5 py-1.5 text-xs text-ivory hover:bg-slatehover"
                            >
                              替换敏感词
                            </button>
                          )}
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
                        {beat.pause_cues.map((cue, idx) => {
                          const isCueOpen =
                            openPauseEditor?.beatId === beat.beat_id &&
                            openPauseEditor?.cueIdx === idx;
                          return (
                            <button
                              key={`${beat.beat_id}-cue-${idx}`}
                              type="button"
                              data-testid={`pause-pill-${beat.beat_id}-${idx}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                setOpenPauseEditor(
                                  isCueOpen ? null : { beatId: beat.beat_id, cueIdx: idx },
                                );
                              }}
                              title="点击在 0.2s 至 1.5s 间微调停顿秒数"
                              className={`mx-1.5 inline-block rounded-[2px] border px-2 py-0.5 align-middle text-[11px] transition-colors ${
                                isCueOpen
                                  ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                                  : 'border-[rgba(244,241,234,0.14)] bg-obsidian text-editorial hover:border-[rgba(244,241,234,0.32)] hover:text-ivory'
                              }`}
                            >
                              · {cue.kind === 'SILENCE' ? '静默' : '停'} {cue.seconds.toFixed(1)}s ·
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Inline 0.2s - 1.5s Fine-Grained Breath Pause Strip */}
                  {!isEditing &&
                    openPauseEditor &&
                    openPauseEditor.beatId === beat.beat_id &&
                    beat.pause_cues[openPauseEditor.cueIdx] && (
                      <div
                        data-testid={`pause-editor-${beat.beat_id}`}
                        onClick={(e) => e.stopPropagation()}
                        className="mt-2.5 flex flex-wrap items-center gap-1.5 border border-[rgba(244,241,234,0.16)] bg-obsidian px-3 py-2 text-xs"
                      >
                        <span className="mr-1 text-[11px] text-telemetry">气口秒数：</span>
                        {PAUSE_PRESET_SECONDS.map((sec) => {
                          const curSec = beat.pause_cues[openPauseEditor.cueIdx].seconds;
                          const active = Math.abs(curSec - sec) < 0.05;
                          return (
                            <button
                              key={sec}
                              type="button"
                              disabled={saving}
                              onClick={() =>
                                void applyPauseSeconds(beat, openPauseEditor.cueIdx, sec)
                              }
                              className={`rounded-[2px] border px-2 py-0.5 text-[11px] transition-colors ${
                                active
                                  ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                                  : 'border-[rgba(244,241,234,0.12)] text-editorial hover:text-ivory'
                              }`}
                            >
                              {sec.toFixed(1)}s
                            </button>
                          );
                        })}
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() =>
                            void applyPauseSeconds(
                              beat,
                              openPauseEditor.cueIdx,
                              beat.pause_cues[openPauseEditor.cueIdx].seconds - 0.1,
                            )
                          }
                          className="rounded-[2px] border border-[rgba(244,241,234,0.12)] px-1.5 py-0.5 text-[11px] text-editorial hover:text-ivory"
                        >
                          -0.1s
                        </button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() =>
                            void applyPauseSeconds(
                              beat,
                              openPauseEditor.cueIdx,
                              beat.pause_cues[openPauseEditor.cueIdx].seconds + 0.1,
                            )
                          }
                          className="rounded-[2px] border border-[rgba(244,241,234,0.12)] px-1.5 py-0.5 text-[11px] text-editorial hover:text-ivory"
                        >
                          +0.1s
                        </button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void handleRemovePauseCue(beat, openPauseEditor.cueIdx)}
                          className="ml-auto text-[11px] text-telemetry hover:text-ivory"
                        >
                          移除
                        </button>
                      </div>
                    )}

                  {/* Vermilion Hairline Compliance Warning + 1-Click Safe Rewrite */}
                  {activeRedlines.length > 0 && (
                    <div
                      data-testid={`redline-alert-${beat.beat_id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="mt-3 flex flex-wrap items-center justify-between gap-2 border-l-2 border-vermilion bg-obsidian/90 py-1.5 pl-3 pr-2.5 text-xs"
                    >
                      <span className="text-ivory/90">
                        {activeRedlines.map((m) => m.human_notice).join(' · ')}
                      </span>
                      {!isEditing && safeReplacementFull && (
                        <button
                          type="button"
                          disabled={saving}
                          data-testid={`fix-redline-${beat.beat_id}`}
                          onClick={() => void handleOneClickSafeFix(beat, safeReplacementFull)}
                          className="shrink-0 text-xs text-ivory underline decoration-[rgba(244,241,234,0.45)] underline-offset-4 hover:decoration-ivory"
                        >
                          一键改稳妥
                        </button>
                      )}
                    </div>
                  )}

                  {isSelected && selectedText && beat.spoken_text.includes(selectedText) && (
                    <div
                      onClick={(e) => e.stopPropagation()}
                      className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-editorial"
                    >
                      <span>
                        已划选「<span className="text-ivory">{selectedText}</span>」
                      </span>
                      <button
                        type="button"
                        disabled={saving || rewritingBeatId === beat.beat_id}
                        onClick={() => void handleSelectionPlainRewrite(beat, selectedText)}
                        className="text-ivory underline decoration-[rgba(244,241,234,0.45)] underline-offset-4 hover:decoration-ivory"
                      >
                        {rewritingBeatId === beat.beat_id ? '正在改写...' : '改老板大白话'}
                      </button>
                    </div>
                  )}

                  {/* Minimal 1-Line Traceable Basis */}
                  <p className="mt-3 text-xs text-telemetry">依据：{cleanEvidence}</p>
                </article>
              );
            })}
          </div>

          {/* Add New Beat Minimalist Strip */}
          <div className="mt-4">
            {addingBeat ? (
              <div className="space-y-3 border border-[rgba(244,241,234,0.18)] bg-slatefilm p-4">
                <p className="text-xs text-ivory">新增一镜口播</p>
                <textarea
                  rows={2}
                  data-testid="new-beat-textarea"
                  placeholder="写一句老板站在现场算账的大白话，例如：财务把半年水单拉出来一核，光漏收的改单费就差了三万多。"
                  value={newBeatText}
                  onChange={(e) => setNewBeatText(e.target.value)}
                  className="w-full rounded-[2px] border border-[rgba(244,241,234,0.22)] bg-obsidian p-2.5 text-sm text-ivory placeholder:text-telemetry focus:border-ivory focus:outline-none"
                />
                <input
                  type="text"
                  value={newBeatEvidence}
                  onChange={(e) => setNewBeatEvidence(e.target.value)}
                  placeholder="单行真实依据（如：半年港杂费核对表）"
                  className="w-full rounded-[2px] border border-[rgba(244,241,234,0.16)] bg-obsidian px-2.5 py-1.5 text-xs text-editorial focus:border-ivory focus:text-ivory focus:outline-none"
                />
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={saving || !newBeatText.trim()}
                    data-testid="confirm-add-beat"
                    onClick={() => void handleCreateNewBeat()}
                    className="hairline-interactive rounded-[2px] bg-ivory px-3.5 py-1.5 text-xs font-medium text-obsidian disabled:opacity-40"
                  >
                    加入分镜
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAddingBeat(false);
                      setNewBeatText('');
                    }}
                    className="px-2.5 py-1.5 text-xs text-telemetry hover:text-ivory"
                  >
                    取消
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                data-testid="open-add-beat"
                onClick={() => setAddingBeat(true)}
                className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-3 py-1.5 text-xs text-editorial hover:text-ivory"
              >
                <Plus className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>新增一镜</span>
              </button>
            )}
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

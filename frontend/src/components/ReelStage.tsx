import { useEffect, useRef, useState } from 'react';
import { Download, Film, Pause, Play, RotateCcw, Wand2 } from 'lucide-react';
import type {
  Beat,
  CriticIssue,
  EpisodeSnapshot,
  ExportArtifact,
  VisualSourceKind,
} from '../types';
import {
  EDITORIAL_STILLS,
  findBeatAtSec,
  formatMmSs,
  formatSourceKindLabel,
  getBeatStartSec,
  getTotalDurationSec,
} from '../utils/editorial';

interface ReelStageProps {
  episode: EpisodeSnapshot;
  focusedBeatId: string;
  playbackSec: number;
  exportArtifact: ExportArtifact | null;
  previousExportRevId: string | null;
  hotfixSummary: string | null;
  criticVerdict: 'pass' | 'block' | null;
  criticIssues: CriticIssue[];
  busy: boolean;
  hotfixLockedBeatId: string | null;
  onFocusBeat: (beat: Beat, playbackSec?: number) => void;
  onSeekSec: (sec: number) => void;
  onToggleHotfixBeat: (beat: Beat | null) => void;
  onExportReel: () => Promise<void>;
  onHotfixBeat: (payload: {
    beat_id: string;
    mode: 'script' | 'voice' | 'visual';
    new_text?: string;
    instruction?: string;
    new_source_kind?: VisualSourceKind;
  }) => Promise<void>;
  onRollbackExport: (targetRevisionId: string) => Promise<void>;
  onOneClickFixIssue: (issue: CriticIssue) => Promise<void>;
}

export function ReelStage({
  episode,
  focusedBeatId,
  playbackSec,
  exportArtifact,
  previousExportRevId,
  hotfixSummary,
  criticVerdict,
  criticIssues,
  busy,
  hotfixLockedBeatId,
  onFocusBeat,
  onSeekSec,
  onToggleHotfixBeat,
  onExportReel,
  onHotfixBeat,
  onRollbackExport,
  onOneClickFixIssue,
}: ReelStageProps) {
  const [playing, setPlaying] = useState<boolean>(false);
  const [hotfixOpen, setHotfixOpen] = useState<boolean>(false);
  const [hotfixMode, setHotfixMode] = useState<'script' | 'visual'>('script');
  const [hotfixDraft, setHotfixDraft] = useState<string>('');
  const [hotfixSource, setHotfixSource] = useState<VisualSourceKind>('ai_image_still');
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const exportUrl = exportArtifact?.video_url ?? episode.active_export_url ?? null;
  const totalSec = exportArtifact?.duration_sec ?? getTotalDurationSec(episode.beats);
  const safeTotal = Math.max(1, totalSec);
  const progressPct = Math.min(100, Math.max(0, (playbackSec / safeTotal) * 100));

  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ??
    findBeatAtSec(episode.beats, playbackSec) ??
    episode.beats[0];

  useEffect(() => {
    if (activeBeat && hotfixOpen) {
      setHotfixDraft(
        hotfixMode === 'script' ? activeBeat.spoken_text : activeBeat.visual_directive,
      );
      setHotfixSource(activeBeat.source_kind ?? 'hyperframes_motion');
    }
  }, [activeBeat?.beat_id, hotfixMode, hotfixOpen]);

  // Fallback synthetic playback timer when unexported (poster mode)
  useEffect(() => {
    if (!playing || exportUrl) return;
    const timer = window.setInterval(() => {
      const next = playbackSec + 0.25;
      if (next >= totalSec) {
        setPlaying(false);
        onSeekSec(0);
        return;
      }
      onSeekSec(Number(next.toFixed(2)));
    }, 250);
    return () => window.clearInterval(timer);
  }, [playing, exportUrl, playbackSec, totalSec, onSeekSec]);

  // Sync HTML5 video play/pause and external timeline seeks
  useEffect(() => {
    const vid = videoRef.current;
    if (!vid || !exportUrl) return;
    if (Math.abs((vid.currentTime || 0) - playbackSec) > 0.35 && vid.readyState >= 1) {
      try {
        vid.currentTime = Math.min(playbackSec, Math.max(0, (vid.duration || totalSec) - 0.05));
      } catch {
        // Ignore seek before metadata ready
      }
    }
    if (playing) {
      void vid.play().catch(() => {});
    } else {
      vid.pause();
    }
  }, [playing, exportUrl, playbackSec, totalSec]);

  const jumpToBeat = (beat: Beat) => {
    const segMatch = exportArtifact?.segments.find((s) => s.beat_id === beat.beat_id);
    const startSec = segMatch ? segMatch.start_sec : getBeatStartSec(episode.beats, beat.beat_id);
    setPlaying(false);
    if (videoRef.current) {
      try {
        videoRef.current.currentTime = startSec;
      } catch {
        // Ignore early seek
      }
    }
    onToggleHotfixBeat(null);
    onFocusBeat(beat, Number(startSec.toFixed(2)));
  };

  const handleOpenHotfix = () => {
    if (!activeBeat) return;
    setPlaying(false);
    const nextOpen = !hotfixOpen;
    setHotfixOpen(nextOpen);
    onToggleHotfixBeat(nextOpen ? activeBeat : null);
    if (nextOpen) {
      setHotfixDraft(activeBeat.spoken_text);
      setHotfixMode('script');
      setHotfixSource(activeBeat.source_kind ?? 'hyperframes_motion');
    }
  };

  const handleSubmitHotfix = async () => {
    if (!activeBeat) return;
    await onHotfixBeat({
      beat_id: activeBeat.beat_id,
      mode: hotfixMode,
      new_text: hotfixMode === 'script' ? hotfixDraft.trim() : undefined,
      instruction: hotfixMode === 'visual' ? hotfixDraft.trim() : undefined,
      new_source_kind: hotfixMode === 'visual' ? hotfixSource : undefined,
    });
    setHotfixOpen(false);
    onToggleHotfixBeat(null);
  };

  const isBlocked = criticVerdict === 'block' && criticIssues.length > 0;

  return (
    <section
      data-testid="reel-stage"
      className="mx-auto w-full max-w-[1240px] px-4 pb-28 pt-4 sm:px-8 sm:pt-5"
    >
      <div className="grid grid-cols-1 gap-7 lg:grid-cols-12 lg:items-start">
        {/* Left 6 Columns: 9:16 Delivery Monitor + Cut-Point Timeline */}
        <div className="flex min-w-0 flex-col items-center lg:col-span-6">
          <div
            data-testid="reel-monitor-frame"
            className="mx-auto w-full max-w-[264px] border border-[rgba(244,241,234,0.16)] bg-slatefilm p-1.5 sm:max-w-[272px] lg:max-w-[258px]"
          >
            {/* Opaque top tally bezel (Stage 4 R2 rule: symmetrical, zero overlap) */}
            <div className="flex items-center justify-between border-x border-t border-[rgba(244,241,234,0.10)] bg-obsidian px-3 py-1.5 text-[11px] text-ivory/85">
              <span>{exportUrl ? '成片预览' : '待导出'}</span>
              <span className="text-ivory/70">
                第 {String(activeBeat?.scene_index ?? 1).padStart(2, '0')} 镜
              </span>
            </div>

            <div className="relative aspect-[9/16] w-full overflow-hidden border border-[rgba(244,241,234,0.10)] bg-obsidian">
              {exportUrl ? (
                <video
                  ref={videoRef}
                  key={exportUrl}
                  data-testid="reel-export-video"
                  src={exportUrl}
                  poster={EDITORIAL_STILLS.exportPoster}
                  playsInline
                  preload="metadata"
                  onTimeUpdate={(e) => {
                    if (playing) {
                      onSeekSec(Number(e.currentTarget.currentTime.toFixed(2)));
                    }
                  }}
                  onEnded={() => setPlaying(false)}
                  className="h-full w-full object-cover"
                />
              ) : (
                <>
                  <img
                    src={EDITORIAL_STILLS.exportPoster}
                    alt="成片放映台封面"
                    data-testid="reel-empty-poster"
                    className="h-full w-full object-cover opacity-90"
                  />
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-obsidian via-obsidian/70 to-transparent px-4 pb-5 pt-16 text-center">
                    <p className="font-editorial text-lg text-ivory">成片已就绪</p>
                    <p className="mt-1 text-[11px] text-ivory/75">
                      点击右侧「生成成片」合成完整竖屏视频
                    </p>
                  </div>
                </>
              )}
            </div>

            {/* Opaque bottom transport bar (symmetrical with top bezel) */}
            <div className="border-x border-b border-t border-[rgba(244,241,234,0.12)] bg-obsidian px-3 py-2">
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  data-testid="reel-play-toggle"
                  onClick={() => setPlaying((v) => !v)}
                  aria-label={playing ? '暂停播放' : '播放预览'}
                  className="flex h-5 w-5 shrink-0 items-center justify-center text-ivory/90 hover:text-ivory"
                >
                  {playing ? (
                    <Pause className="h-3.5 w-3.5" strokeWidth={1.5} />
                  ) : (
                    <Play className="h-3.5 w-3.5" strokeWidth={1.5} />
                  )}
                </button>
                <div
                  role="slider"
                  aria-label="成片播放进度"
                  aria-valuemin={0}
                  aria-valuemax={Math.round(safeTotal)}
                  aria-valuenow={Math.round(playbackSec)}
                  tabIndex={0}
                  onClick={(e) => {
                    const rect = e.currentTarget.getBoundingClientRect();
                    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
                    const nextSec = Number((ratio * safeTotal).toFixed(2));
                    setPlaying(false);
                    onSeekSec(nextSec);
                    if (videoRef.current) {
                      try {
                        videoRef.current.currentTime = nextSec;
                      } catch {
                        // Ignore early seek
                      }
                    }
                  }}
                  className="relative h-2 flex-1 cursor-pointer py-[3.5px]"
                >
                  <div className="h-px w-full bg-[rgba(244,241,234,0.20)]">
                    <div
                      className="h-px bg-ivory transition-all duration-150"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                </div>
                <span className="timecode-mono shrink-0 text-[11px] text-ivory/85">
                  {formatMmSs(playbackSec)} / {formatMmSs(safeTotal)}
                </span>
              </div>
            </div>
          </div>

          {/* Minimalist Shot Cut-Point Timeline */}
          <div
            data-testid="reel-cut-timeline"
            className="mt-3.5 w-full max-w-[340px] sm:max-w-[380px]"
          >
            <div className="flex items-center gap-1">
              {episode.beats.map((beat) => {
                const seg = exportArtifact?.segments.find((s) => s.beat_id === beat.beat_id);
                const dur = seg?.duration_sec ?? beat.duration_sec;
                const widthPct = (dur / Math.max(1, totalSec)) * 100;
                const isActive = beat.beat_id === activeBeat?.beat_id;
                return (
                  <button
                    key={beat.beat_id}
                    type="button"
                    data-testid={`reel-cut-${beat.beat_id}`}
                    style={{ width: `${widthPct}%` }}
                    onClick={() => jumpToBeat(beat)}
                    className={`group flex min-w-0 flex-col items-start pt-1 text-left transition-colors ${
                      isActive ? 'text-ivory' : 'text-telemetry hover:text-editorial'
                    }`}
                  >
                    <span
                      className={`block h-[2px] w-full transition-colors ${
                        isActive
                          ? 'bg-ivory'
                          : 'bg-[rgba(244,241,234,0.18)] group-hover:bg-ivory/40'
                      }`}
                    />
                    <span className="timecode-mono mt-1 text-[10px]">
                      {String(beat.scene_index).padStart(2, '0')}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right 6 Columns: Delivery Controls, Single-Beat Hotfix, Silent Review Banner */}
        <div className="min-w-0 space-y-4 lg:col-span-6 lg:pt-2">
          <div className="hairline-b pb-4">
            <h1 className="font-editorial text-2xl font-normal leading-snug text-ivory sm:text-3xl">
              {episode.title}
            </h1>
            <p className="timecode-mono mt-1.5 text-xs text-editorial">
              全片 {formatMmSs(totalSec)} · 共 {episode.beats.length} 个镜头 · 竖屏 9:16
            </p>
          </div>

          {/* Compliance Gate Alert — ONLY shown when verdict === 'block'; completely silent on 'pass' */}
          {isBlocked && (
            <div
              data-testid="reel-critic-block-banner"
              className="space-y-2.5 border-l-2 border-vermilion bg-slatefilm px-4 py-3"
            >
              <p className="text-sm font-medium text-ivory">
                合规检查发现 {criticIssues.length} 处风险，已暂停导出
              </p>
              <ul className="space-y-2 text-xs text-editorial">
                {criticIssues.map((issue, idx) => (
                  <li
                    key={`${issue.code}-${issue.beat_id ?? idx}`}
                    className="flex flex-wrap items-center justify-between gap-2"
                  >
                    <span className="min-w-0 flex-1 text-ivory/90">{issue.message_zh}</span>
                    <button
                      type="button"
                      disabled={busy}
                      data-testid={`reel-one-click-fix-${idx}`}
                      onClick={() => void onOneClickFixIssue(issue)}
                      className="hairline-interactive shrink-0 rounded-[2px] bg-obsidian px-2.5 py-1 text-[11px] text-ivory hover:bg-slatehover disabled:opacity-50"
                    >
                      {issue.one_click_fix_label_zh || '一键修复'}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Primary Action Bar: Export / Download / Hotfix / Rollback */}
          <div
            data-testid="reel-action-bar"
            className="flex flex-wrap items-center gap-2.5"
          >
            <button
              type="button"
              disabled={busy}
              data-testid="reel-export-btn"
              onClick={() => void onExportReel()}
              className="inline-flex items-center gap-1.5 rounded-[2px] bg-ivory px-4 py-2 text-xs font-medium text-obsidian transition-colors hover:bg-ivory/90 disabled:opacity-50"
            >
              <Film className="h-3.5 w-3.5" strokeWidth={1.6} />
              <span>{busy ? '正在合成…' : exportUrl ? '重新生成成片' : '生成成片'}</span>
            </button>

            {exportUrl && (
              <a
                href={exportUrl}
                download={`${episode.episode_id}.mp4`}
                data-testid="reel-download-btn"
                className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-slatefilm px-3.5 py-2 text-xs text-ivory hover:bg-slatehover"
              >
                <Download className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>下载 MP4</span>
              </a>
            )}

            {activeBeat && (
              <button
                type="button"
                disabled={busy}
                data-testid="reel-hotfix-toggle-btn"
                onClick={handleOpenHotfix}
                className={`hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-3.5 py-2 text-xs ${
                  hotfixOpen || hotfixLockedBeatId === activeBeat.beat_id
                    ? 'border-[rgba(244,241,234,0.40)] bg-slatehover text-ivory'
                    : 'bg-slatefilm text-ivory hover:bg-slatehover'
                }`}
              >
                <Wand2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>只改这一镜</span>
              </button>
            )}

            {previousExportRevId && (
              <button
                type="button"
                disabled={busy}
                data-testid="reel-rollback-btn"
                onClick={() => void onRollbackExport(previousExportRevId)}
                className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-obsidian px-3.5 py-2 text-xs text-editorial hover:text-ivory disabled:opacity-50"
              >
                <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>对比/回退热修前版本</span>
              </button>
            )}
          </div>

          {/* Subtle Human Summary After Hotfix / Export (only when present, zero jargon) */}
          {(hotfixSummary || exportArtifact) && (
            <p className="text-xs text-editorial" data-testid="reel-export-summary">
              {hotfixSummary
                ? hotfixSummary
                : `已合成成片：复用未改镜头 ${exportArtifact?.reused_beats ?? 0} 个，新渲染 ${exportArtifact?.rerendered_beats ?? 0} 个。`}
            </p>
          )}

          {/* Focused Beat Card / Inline Ripple Hotfix Composer */}
          {activeBeat && (
            <div className="space-y-3 border border-[rgba(244,241,234,0.12)] bg-slatefilm p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-ivory">
                  当前镜头：第 {String(activeBeat.scene_index).padStart(2, '0')} 镜
                </span>
                <span className="text-editorial">
                  {formatSourceKindLabel(activeBeat.source_kind)} · {formatMmSs(playbackSec)}
                </span>
              </div>

              {!hotfixOpen ? (
                <p className="text-xs leading-relaxed text-ivory/80">
                  “{activeBeat.spoken_text}”
                </p>
              ) : (
                <div className="space-y-2.5" data-testid="reel-hotfix-composer">
                  <div className="flex items-center gap-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setHotfixMode('script')}
                      className={`rounded-[2px] px-2.5 py-1 ${
                        hotfixMode === 'script'
                          ? 'bg-ivory text-obsidian'
                          : 'bg-obsidian text-editorial hover:text-ivory'
                      }`}
                    >
                      改台词
                    </button>
                    <button
                      type="button"
                      onClick={() => setHotfixMode('visual')}
                      className={`rounded-[2px] px-2.5 py-1 ${
                        hotfixMode === 'visual'
                          ? 'bg-ivory text-obsidian'
                          : 'bg-obsidian text-editorial hover:text-ivory'
                      }`}
                    >
                      换画面
                    </button>
                  </div>

                  {hotfixMode === 'visual' && (
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      {(
                        [
                          ['ai_image_still', '实景静帧'],
                          ['hyperframes_motion', '电影动效'],
                          ['computer_use_capture', '真机录屏'],
                        ] as const
                      ).map(([kind, label]) => (
                        <button
                          key={kind}
                          type="button"
                          onClick={() => setHotfixSource(kind)}
                          className={`rounded-[2px] border px-2 py-0.5 ${
                            hotfixSource === kind
                              ? 'border-ivory bg-slatehover text-ivory'
                              : 'border-[rgba(244,241,234,0.14)] bg-obsidian text-editorial'
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  )}

                  <textarea
                    value={hotfixDraft}
                    onChange={(e) => setHotfixDraft(e.target.value)}
                    rows={2}
                    placeholder={
                      hotfixMode === 'script' ? '输入这一镜新的口播台词…' : '补充画面调整要求…'
                    }
                    className="w-full resize-none rounded-[2px] border border-[rgba(244,241,234,0.18)] bg-obsidian px-3 py-2 text-xs text-ivory placeholder:text-telemetry focus:border-ivory/50 focus:outline-none"
                  />

                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        setHotfixOpen(false);
                        onToggleHotfixBeat(null);
                      }}
                      className="px-3 py-1.5 text-xs text-editorial hover:text-ivory"
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      data-testid="reel-hotfix-submit-btn"
                      onClick={() => void handleSubmitHotfix()}
                      className="rounded-[2px] bg-ivory px-3.5 py-1.5 text-xs font-medium text-obsidian hover:bg-ivory/90 disabled:opacity-50"
                    >
                      立即更新这一镜
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

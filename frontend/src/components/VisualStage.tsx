import { useEffect, useState } from 'react';
import type { Beat, EpisodeSnapshot, VisualSourceKind } from '../types';
import {
  findBeatAtSec,
  formatMmSs,
  formatSourceKindLabel,
  getBeatStartSec,
  getTotalDurationSec,
  resolveBeatBackdrop,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface VisualStageProps {
  episode: EpisodeSnapshot;
  focusedBeatId: string;
  playbackSec: number;
  saving: boolean;
  onFocusBeat: (beat: Beat, playbackSec?: number) => void;
  onSeekSec: (sec: number) => void;
  onUpdateBeatVisual: (
    beatId: string,
    payload: { active_variant_id?: string; source_kind?: VisualSourceKind; note?: string },
  ) => Promise<void>;
}

const SOURCE_OPTIONS: Array<{ kind: VisualSourceKind; label: string }> = [
  { kind: 'computer_use_capture', label: '真机录屏' },
  { kind: 'hyperframes_motion', label: '动效卡' },
  { kind: 'ai_image_still', label: '实拍静帧' },
];

export function VisualStage({
  episode,
  focusedBeatId,
  playbackSec,
  saving,
  onFocusBeat,
  onSeekSec,
  onUpdateBeatVisual,
}: VisualStageProps) {
  const [playing, setPlaying] = useState<boolean>(false);
  const totalSec = getTotalDurationSec(episode.beats);
  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ??
    findBeatAtSec(episode.beats, playbackSec) ??
    episode.beats[0];

  useEffect(() => {
    if (!playing) return;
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
  }, [playing, playbackSec, totalSec, onSeekSec]);

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Left 4 Columns: Minimalist Vertical Filmstrip */}
        <div className="lg:col-span-4">
          <div className="mb-3 flex items-center justify-between hairline-b pb-3">
            <span className="text-xs font-medium text-ivory">分镜胶片条</span>
            <span className="timecode-mono text-xs text-telemetry">
              共 {episode.beats.length} 镜 · {formatMmSs(totalSec)}
            </span>
          </div>

          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat) => {
              const isSelected = beat.beat_id === activeBeat?.beat_id;
              const thumbUrl = resolveBeatBackdrop(
                episode.episode_id,
                beat.scene_index,
                episode.cover_image,
              );
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);

              return (
                <button
                  key={beat.beat_id}
                  type="button"
                  onClick={() => {
                    setPlaying(false);
                    onFocusBeat(beat, beatStart);
                  }}
                  className={`flex w-full items-start gap-3.5 py-3.5 pl-3 pr-2 text-left transition-colors ${
                    isSelected
                      ? 'border-l-2 border-l-vermilion bg-slatefilm'
                      : 'border-l-2 border-l-transparent hover:bg-slatefilm/50'
                  }`}
                >
                  <div className="relative aspect-[9/16] w-12 shrink-0 overflow-hidden border border-[rgba(244,241,234,0.16)] bg-obsidian">
                    <img
                      src={thumbUrl}
                      alt={beat.framing_label}
                      className="h-full w-full object-cover"
                    />
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-editorial text-xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <span className="text-[11px] text-editorial">
                        {formatSourceKindLabel(beat.source_kind)}
                      </span>
                    </div>
                    <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-ivory/80">
                      {beat.spoken_text}
                    </p>
                    <span className="timecode-mono mt-1.5 inline-block text-[10px] text-telemetry">
                      {formatMmSs(beatStart)} · {beat.duration_sec.toFixed(1)}s
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Right 8 Columns: High-Proportion Centered 9:16 Playback Canvas */}
        <div className="lg:col-span-8">
          {activeBeat && (
            <div className="flex flex-col items-center">
              <StagePreviewCanvas
                episodeId={episode.episode_id}
                episodeCover={episode.cover_image}
                beat={activeBeat}
                currentSec={playbackSec}
                totalSec={totalSec}
                playing={playing}
                onTogglePlay={() => setPlaying((v) => !v)}
                onSeekSec={(sec) => {
                  setPlaying(false);
                  onSeekSec(sec);
                }}
                size="large"
              />

              {/* Single Thin Shot Quick-Switch Strip Underneath Canvas */}
              <div className="mt-4 w-full max-w-[520px] border-t border-[rgba(244,241,234,0.12)] pt-3.5">
                <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mr-1 text-telemetry">素材来源：</span>
                    {SOURCE_OPTIONS.map((opt) => {
                      const active =
                        (activeBeat.source_kind ?? 'hyperframes_motion') === opt.kind;
                      return (
                        <button
                          key={opt.kind}
                          type="button"
                          disabled={saving}
                          onClick={() =>
                            onUpdateBeatVisual(activeBeat.beat_id, {
                              source_kind: opt.kind,
                              note: `第 ${String(activeBeat.scene_index).padStart(2, '0')} 镜切换为${opt.label}`,
                            })
                          }
                          className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                            active
                              ? 'border-[rgba(244,241,234,0.36)] bg-slatehover text-ivory'
                              : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}
                  </div>

                  {activeBeat.variants.length > 1 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {activeBeat.variants.map((variant) => {
                        const isCur = variant.variant_id === activeBeat.active_variant_id;
                        return (
                          <button
                            key={variant.variant_id}
                            type="button"
                            disabled={saving}
                            onClick={() => {
                              if (!isCur) {
                                onUpdateBeatVisual(activeBeat.beat_id, {
                                  active_variant_id: variant.variant_id,
                                  note: `切换第 ${String(activeBeat.scene_index).padStart(2, '0')} 镜画面版式`,
                                });
                              }
                            }}
                            className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                              isCur
                                ? 'border-[rgba(244,241,234,0.34)] bg-slatefilm text-ivory'
                                : 'border-[rgba(244,241,234,0.10)] text-telemetry hover:text-ivory'
                            }`}
                          >
                            {variant.label.split(' · ')[0]}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

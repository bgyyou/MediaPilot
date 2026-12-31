import { useEffect, useRef, useState } from 'react';
import { Film, Upload } from 'lucide-react';
import type {
  Beat,
  BgmPresetId,
  EpisodeSnapshot,
  VideoThemeId,
  VisualSourceKind,
} from '../types';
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
  onRenderBeatVisual: (
    beatId: string,
    payload: {
      source_kind: VisualSourceKind;
      template_id?: string | null;
      visual_theme?: VideoThemeId | null;
      bgm_preset?: BgmPresetId | null;
      active_variant_id?: string | null;
    },
  ) => Promise<void>;
  onUpdateCreativeProfile: (payload: {
    visual_theme?: VideoThemeId;
    bgm_preset?: BgmPresetId;
  }) => Promise<void>;
  onUploadUserFootage: (beatId: string, file: File) => Promise<void>;
}

const SOURCE_OPTIONS: Array<{ kind: VisualSourceKind; label: string }> = [
  { kind: 'computer_use_capture', label: '真机录屏' },
  { kind: 'hyperframes_motion', label: '电影动效' },
  { kind: 'ai_image_still', label: '实景静帧' },
  { kind: 'ai_video_clip', label: 'AI 镜头' },
];

const THEME_OPTIONS: Array<{ id: VideoThemeId; label: string }> = [
  { id: 'editorial_bright_magazine', label: '明亮杂志' },
  { id: 'clean_white_infographic', label: '商业白板' },
  { id: 'dark_cinema', label: '暗房质感' },
];

const BGM_OPTIONS: Array<{ id: BgmPresetId; label: string }> = [
  { id: 'upbeat_funk_pluck', label: '轻快节奏' },
  { id: 'corporate_intel_pulse', label: '商业情报' },
  { id: 'none', label: '无配乐' },
];

export function VisualStage({
  episode,
  focusedBeatId,
  playbackSec,
  saving,
  onFocusBeat,
  onSeekSec,
  onUpdateBeatVisual,
  onRenderBeatVisual,
  onUpdateCreativeProfile,
  onUploadUserFootage,
}: VisualStageProps) {
  const [playing, setPlaying] = useState<boolean>(false);
  const [renderingBeatId, setRenderingBeatId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const totalSec = getTotalDurationSec(episode.beats);
  const activeBeat =
    findBeatAtSec(episode.beats, playbackSec) ??
    episode.beats.find((b) => b.beat_id === focusedBeatId) ??
    episode.beats[0];
  const activeBeatStart = activeBeat ? getBeatStartSec(episode.beats, activeBeat.beat_id) : 0;
  const activeHasRealVideo = Boolean(activeBeat?.visual_url);

  // Fallback wall-clock ticker ONLY for beats that have not yet rendered a real <video> clip
  useEffect(() => {
    if (!playing || activeHasRealVideo) return;
    const timer = window.setInterval(() => {
      const next = Number((playbackSec + 0.2).toFixed(2));
      if (next >= totalSec) {
        setPlaying(false);
        onSeekSec(0);
        return;
      }
      onSeekSec(next);
    }, 200);
    return () => window.clearInterval(timer);
  }, [playing, activeHasRealVideo, playbackSec, totalSec, onSeekSec]);

  const handleVideoEnded = () => {
    if (!activeBeat) {
      setPlaying(false);
      return;
    }
    const idx = episode.beats.findIndex((b) => b.beat_id === activeBeat.beat_id);
    const nextBeat = idx >= 0 && idx + 1 < episode.beats.length ? episode.beats[idx + 1] : null;
    if (nextBeat) {
      const nextStart = getBeatStartSec(episode.beats, nextBeat.beat_id);
      onFocusBeat(nextBeat, nextStart);
    } else {
      setPlaying(false);
      onSeekSec(0);
    }
  };

  const handleSelectChannel = async (beat: Beat, kind: VisualSourceKind) => {
    setPlaying(false);
    try {
      setRenderingBeatId(beat.beat_id);
      await onRenderBeatVisual(beat.beat_id, {
        source_kind: kind,
        active_variant_id: beat.active_variant_id,
      });
    } finally {
      setRenderingBeatId(null);
    }
  };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !activeBeat) return;
    setPlaying(false);
    try {
      setRenderingBeatId(activeBeat.beat_id);
      await onUploadUserFootage(activeBeat.beat_id, file);
    } finally {
      setRenderingBeatId(null);
    }
  };

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-5 sm:px-10 sm:pt-6">
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Left 4 Columns: Minimalist Vertical Filmstrip Shot Rail */}
        <div className="lg:col-span-4">
          <div className="mb-3 flex items-center justify-between hairline-b pb-3">
            <span className="text-xs font-medium text-ivory">分镜胶片条</span>
            <span className="timecode-mono text-xs text-telemetry">
              共 {episode.beats.length} 镜 · {formatMmSs(totalSec)}
            </span>
          </div>

          <div
            data-testid="visual-filmstrip-rail"
            className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b"
          >
            {episode.beats.map((beat) => {
              const isSelected = beat.beat_id === activeBeat?.beat_id;
              const thumbUrl =
                beat.visual_thumb_url ||
                resolveBeatBackdrop(
                  episode.episode_id,
                  beat.scene_index,
                  episode.cover_image,
                );
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);
              const isReadyClip = Boolean(beat.visual_url);

              return (
                <button
                  key={beat.beat_id}
                  type="button"
                  data-testid={`filmstrip-shot-${beat.beat_id}`}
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
                    {isReadyClip && (
                      <span
                        title="已生成可播画面"
                        className="absolute bottom-1 right-1 h-1.5 w-1.5 rounded-full bg-ivory"
                      />
                    )}
                  </div>

                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-editorial text-xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <span
                        data-testid={`shot-source-pill-${beat.beat_id}`}
                        className="rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-obsidian px-1.5 py-0.5 text-[10.5px] text-ivory/85"
                      >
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

        {/* Right 8 Columns: High-Proportion Centered 9:16 Real Video + Voice Preview Canvas */}
        <div className="lg:col-span-8">
          {activeBeat && (
            <div className="flex flex-col items-center">
              <StagePreviewCanvas
                episodeId={episode.episode_id}
                episodeCover={episode.cover_image}
                beat={activeBeat}
                beatStartSec={activeBeatStart}
                currentSec={playbackSec}
                totalSec={totalSec}
                playing={playing}
                onTogglePlay={() => setPlaying((v) => !v)}
                onSeekSec={(sec) => {
                  setPlaying(false);
                  onSeekSec(sec);
                }}
                onVideoTimeSec={(sec) => {
                  onSeekSec(sec);
                }}
                onVideoEnded={handleVideoEnded}
                size="large"
              />

              {/* Shot Channel, Bright Theme & BGM Strip Underneath Canvas */}
              <div
                data-testid="visual-controls-strip"
                className="mt-3 w-full max-w-[720px] space-y-2 border-t border-[rgba(244,241,234,0.12)] pt-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mr-0.5 text-telemetry">成片风格：</span>
                    {THEME_OPTIONS.map((th) => {
                      const curTheme = episode.visual_theme ?? 'editorial_bright_magazine';
                      const isThemeActive = curTheme === th.id;
                      return (
                        <button
                          key={th.id}
                          type="button"
                          data-testid={`theme-pill-${th.id}`}
                          disabled={saving || Boolean(renderingBeatId)}
                          onClick={async () => {
                            await onUpdateCreativeProfile({ visual_theme: th.id });
                            if (activeBeat.visual_url) {
                              await onRenderBeatVisual(activeBeat.beat_id, {
                                source_kind: activeBeat.source_kind ?? 'hyperframes_motion',
                                visual_theme: th.id,
                                active_variant_id: activeBeat.active_variant_id,
                              });
                            }
                          }}
                          className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                            isThemeActive
                              ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                              : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                          }`}
                        >
                          {th.label}
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mr-0.5 text-telemetry">配乐：</span>
                    {BGM_OPTIONS.map((bgm) => {
                      const curBgm = episode.bgm_preset ?? 'upbeat_funk_pluck';
                      const isBgmActive = curBgm === bgm.id;
                      return (
                        <button
                          key={bgm.id}
                          type="button"
                          data-testid={`bgm-pill-${bgm.id}`}
                          disabled={saving || Boolean(renderingBeatId)}
                          onClick={async () => {
                            await onUpdateCreativeProfile({ bgm_preset: bgm.id });
                            if (activeBeat.visual_url && activeBeat.audio_sha256) {
                              await onRenderBeatVisual(activeBeat.beat_id, {
                                source_kind: activeBeat.source_kind ?? 'hyperframes_motion',
                                bgm_preset: bgm.id,
                                active_variant_id: activeBeat.active_variant_id,
                              });
                            }
                          }}
                          className={`rounded-[2px] border px-2 py-1 transition-colors ${
                            isBgmActive
                              ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                              : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                          }`}
                        >
                          {bgm.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mr-0.5 text-telemetry">本镜画面：</span>
                    {SOURCE_OPTIONS.map((opt) => {
                      const active =
                        (activeBeat.source_kind ?? 'hyperframes_motion') === opt.kind;
                      return (
                        <button
                          key={opt.kind}
                          type="button"
                          data-testid={`channel-btn-${opt.kind}`}
                          disabled={saving || Boolean(renderingBeatId)}
                          onClick={() => void handleSelectChannel(activeBeat, opt.kind)}
                          className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                            active
                              ? 'border-[rgba(244,241,234,0.38)] bg-slatehover text-ivory'
                              : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                          }`}
                        >
                          {opt.label}
                        </button>
                      );
                    })}

                    <input
                      ref={fileInputRef}
                      data-testid="user-footage-file-input"
                      type="file"
                      accept="video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm"
                      onChange={(e) => void handleFileChange(e)}
                      className="hidden"
                    />
                    <button
                      type="button"
                      data-testid="upload-user-footage-btn"
                      disabled={saving || Boolean(renderingBeatId)}
                      onClick={() => fileInputRef.current?.click()}
                      className={`inline-flex items-center gap-1 rounded-[2px] border px-2.5 py-1 transition-colors ${
                        activeBeat.source_kind === 'user_footage'
                          ? 'border-[rgba(244,241,234,0.38)] bg-slatehover text-ivory'
                          : 'border-[rgba(244,241,234,0.12)] text-editorial hover:text-ivory'
                      }`}
                    >
                      <Upload className="h-3 w-3" strokeWidth={1.5} />
                      <span>实拍上传</span>
                    </button>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {!activeHasRealVideo && (
                      <button
                        type="button"
                        data-testid="generate-current-shot-btn"
                        disabled={saving || Boolean(renderingBeatId)}
                        onClick={() =>
                          void handleSelectChannel(
                            activeBeat,
                            activeBeat.source_kind ?? 'hyperframes_motion',
                          )
                        }
                        className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-slatefilm px-2.5 py-1 text-ivory"
                      >
                        <Film className="h-3 w-3" strokeWidth={1.5} />
                        <span>
                          {renderingBeatId === activeBeat.beat_id ? '正在合成...' : '合成此镜'}
                        </span>
                      </button>
                    )}

                    {activeBeat.variants.length > 1 &&
                      activeBeat.variants.map((variant) => {
                        const isCur = variant.variant_id === activeBeat.active_variant_id;
                        return (
                          <button
                            key={variant.variant_id}
                            type="button"
                            disabled={saving || Boolean(renderingBeatId)}
                            onClick={() => {
                              if (!isCur) {
                                void onUpdateBeatVisual(activeBeat.beat_id, {
                                  active_variant_id: variant.variant_id,
                                  note: `切换第 ${String(activeBeat.scene_index).padStart(2, '0')} 镜画面版式`,
                                });
                              }
                            }}
                            className={`rounded-[2px] border px-2 py-1 transition-colors ${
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
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

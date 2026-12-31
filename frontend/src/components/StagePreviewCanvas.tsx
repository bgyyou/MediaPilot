import { useEffect, useRef } from 'react';
import { Pause, Play } from 'lucide-react';
import type { Beat, BeatVariant } from '../types';
import {
  formatMmSs,
  formatSourceKindLabel,
  resolveBeatBackdrop,
  sanitizeMainStageText,
} from '../utils/editorial';

interface StagePreviewCanvasProps {
  episodeId: string;
  episodeCover?: string;
  beat: Beat;
  beatStartSec?: number;
  currentSec: number;
  totalSec: number;
  playing?: boolean;
  activeWord?: string | null;
  beatElapsedSec?: number;
  onTogglePlay?: () => void;
  onSeekSec?: (sec: number) => void;
  onVideoTimeSec?: (episodeSec: number) => void;
  onVideoEnded?: () => void;
  size?: 'compact' | 'large';
}

function CornerCrosshairs() {
  return (
    <>
      <svg
        className="pointer-events-none absolute left-3 top-3 z-20 h-2.5 w-2.5 text-ivory/40"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute right-3 top-3 z-20 h-2.5 w-2.5 text-ivory/40"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute bottom-11 left-3 z-20 h-2.5 w-2.5 text-ivory/40"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute bottom-11 right-3 z-20 h-2.5 w-2.5 text-ivory/40"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
    </>
  );
}

function CleanMotifOverlay({ variant, beat }: { variant: BeatVariant; beat: Beat }) {
  const subCaption = sanitizeMainStageText(variant.sub_caption);

  switch (variant.visual_motif) {
    case 'ledger_diff':
      return (
        <div className="w-full space-y-4 px-6">
          <div className="border-y border-[rgba(244,241,234,0.18)] bg-obsidian/70 px-3.5 py-2.5 text-[11px] text-editorial">
            <div className="flex justify-between py-0.5">
              <span>出厂装箱单 #402</span>
              <span className="timecode-mono text-ivory">620 箱</span>
            </div>
            <div className="flex justify-between py-0.5">
              <span>码头实收回执</span>
              <span className="timecode-mono text-ivory">572 箱</span>
            </div>
            <div className="mt-1 flex justify-between border-t border-[rgba(244,241,234,0.12)] pt-1.5">
              <span className="text-ivory">账面差额</span>
              <span className="timecode-mono border-l-2 border-vermilion pl-2 text-ivory">
                少 48 箱 / 两板货
              </span>
            </div>
          </div>
          <div>
            <p className="font-editorial text-3xl leading-[1.1] text-ivory sm:text-4xl">
              {variant.headline_overlay}
            </p>
            {subCaption && <p className="mt-2 text-[11px] text-ivory/70">{subCaption}</p>}
          </div>
        </div>
      );

    case 'split_invoice':
      return (
        <div className="w-full px-5">
          <div className="grid grid-cols-3 divide-x divide-[rgba(244,241,234,0.14)] border border-[rgba(244,241,234,0.16)] bg-obsidian/75">
            <div className="p-2.5">
              <p className="text-[10px] text-editorial">工厂手写</p>
              <p className="timecode-mono mt-1.5 text-sm text-ivory">620</p>
            </div>
            <div className="p-2.5">
              <p className="text-[10px] text-editorial">货代水单</p>
              <p className="timecode-mono mt-1.5 text-sm text-ivory">572</p>
            </div>
            <div className="p-2.5">
              <p className="text-[10px] text-ivory">群内改数</p>
              <p className="timecode-mono mt-1.5 border-l-2 border-vermilion pl-1.5 text-sm text-ivory">
                +48
              </p>
            </div>
          </div>
          <div className="mt-5 text-center">
            <p className="font-editorial text-3xl leading-[1.1] text-ivory sm:text-4xl">
              {variant.headline_overlay}
            </p>
            {subCaption && <p className="mt-2 text-[11px] text-ivory/70">{subCaption}</p>}
          </div>
        </div>
      );

    case 'receipt_proof':
      return (
        <div className="w-full px-6">
          <div className="border-l border-[rgba(244,241,234,0.28)] bg-obsidian/65 py-2 pl-3.5 text-[11px] leading-6 text-ivory/75">
            <p className="timecode-mono">00:48 · 单号 2041 · 已平账</p>
            <p className="timecode-mono text-ivory">01:14 · 单号 2043 · 尾数不符</p>
            <p className="timecode-mono">01:22 · 单号 2044 · 待复核</p>
          </div>
          <p className="font-editorial mt-5 text-3xl leading-[1.1] text-ivory sm:text-4xl">
            {variant.headline_overlay}
          </p>
          {subCaption && <p className="mt-2 text-[11px] text-ivory/70">{subCaption}</p>}
        </div>
      );

    case 'macro_stamp':
      return (
        <div className="w-full px-6 text-center">
          <span className="inline-block border border-[rgba(244,241,234,0.26)] bg-obsidian/70 px-3 py-1 text-[10px] tracking-[0.12em] text-ivory/85">
            第 {String(beat.scene_index).padStart(2, '0')} 镜 · 细节定格
          </span>
          <p className="font-editorial mt-5 text-3xl leading-[1.1] text-ivory sm:text-4xl">
            {variant.headline_overlay}
          </p>
          <div className="mx-auto my-4 h-px w-10 bg-ivory/35" />
          {subCaption && <p className="text-[11px] text-ivory/70">{subCaption}</p>}
        </div>
      );

    case 'quiet_slate':
    default:
      return (
        <div className="w-full px-7 text-left">
          <p className="text-[10px] tracking-[0.14em] text-ivory/65">
            第 {String(beat.scene_index).padStart(2, '0')} 镜 · {formatSourceKindLabel(beat.source_kind)}
          </p>
          <p className="font-editorial mt-3 text-3xl leading-[1.12] text-ivory sm:text-4xl">
            {variant.headline_overlay}
          </p>
          <div className="mt-4 h-px w-10 bg-[rgba(244,241,234,0.28)]" />
          {subCaption && <p className="mt-2.5 text-[11px] text-ivory/75">{subCaption}</p>}
        </div>
      );
  }
}

export function StagePreviewCanvas({
  episodeId,
  episodeCover,
  beat,
  beatStartSec = 0,
  currentSec,
  totalSec,
  playing = false,
  activeWord = null,
  onTogglePlay,
  onSeekSec,
  onVideoTimeSec,
  onVideoEnded,
  size = 'compact',
}: StagePreviewCanvasProps) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const activeVariant =
    beat.variants.find((v) => v.variant_id === beat.active_variant_id) ?? beat.variants[0];
  const backdropUrl = resolveBeatBackdrop(episodeId, beat.scene_index, episodeCover);
  const posterUrl = beat.visual_thumb_url || backdropUrl;
  const hasRealVideo = Boolean(beat.visual_url);
  const hasBakedMotionCaption =
    hasRealVideo && (beat.source_kind ?? 'hyperframes_motion') === 'hyperframes_motion';
  const showExternalSubtitleTray = hasRealVideo && !hasBakedMotionCaption;

  const safeTotal = Math.max(1, totalSec);
  const progressPct = Math.min(100, Math.max(0, (currentSec / safeTotal) * 100));
  const localOffsetSec = Math.max(0, Math.min(beat.duration_sec, currentSec - beatStartSec));
  const maxWidthClass =
    size === 'large'
      ? 'max-w-[272px] lg:max-w-[280px] 2xl:max-w-[320px]'
      : 'max-w-[264px] sm:max-w-[292px]';

  // Sync HTML5 <video> (which already carries mixed -14 LUFS voice + ducked BGM + SFX when muxed!)
  // and fallback standalone <audio> (used only when beat does not yet have a rendered video clip)
  useEffect(() => {
    const vid = videoRef.current;
    const aud = audioRef.current;

    if (vid && hasRealVideo) {
      if (Math.abs((vid.currentTime || 0) - localOffsetSec) > 0.35 && vid.readyState >= 1) {
        try {
          vid.currentTime = localOffsetSec;
        } catch {
          // Ignore seek before metadata ready
        }
      }
      if (playing) {
        void vid.play().catch(() => {});
      } else {
        vid.pause();
      }
    }

    if (aud && beat.audio_url && !hasRealVideo) {
      if (Math.abs((aud.currentTime || 0) - localOffsetSec) > 0.35 && aud.readyState >= 1) {
        try {
          aud.currentTime = localOffsetSec;
        } catch {
          // Ignore seek before metadata ready
        }
      }
      if (playing) {
        void aud.play().catch(() => {});
      } else {
        aud.pause();
      }
    } else if (aud && hasRealVideo) {
      aud.pause();
    }
  }, [playing, beat.beat_id, beat.visual_url, beat.audio_url, hasRealVideo, localOffsetSec]);

  return (
    <div
      data-testid="stage-preview-canvas"
      className={`mx-auto w-full ${maxWidthClass} border border-[rgba(244,241,234,0.16)] bg-slatefilm p-1.5`}
    >
      {/* Dedicated Top Monitor Tally Bezel — ZERO overlap with bright SaaS or magazine video top bars! */}
      <div className="flex items-center justify-between border-x border-t border-[rgba(244,241,234,0.10)] bg-obsidian px-3.5 py-1.5 text-[11px] text-ivory/85">
        <span data-testid="preview-current-beat">
          第 {String(beat.scene_index).padStart(2, '0')} 镜
        </span>
        <span data-testid="preview-source-pill" className="text-ivory/70">
          {formatSourceKindLabel(beat.source_kind)}
        </span>
      </div>

      <div className="relative flex aspect-[9/16] w-full flex-col justify-between overflow-hidden border border-[rgba(244,241,234,0.10)] bg-obsidian">
        {hasRealVideo && beat.visual_url ? (
          <video
            ref={videoRef}
            key={beat.visual_url}
            data-testid="stage-preview-video"
            src={beat.visual_url}
            poster={posterUrl}
            playsInline
            preload="metadata"
            onLoadedMetadata={(e) => {
              const v = e.currentTarget;
              if (localOffsetSec > 0.05 && localOffsetSec < (v.duration || beat.duration_sec)) {
                try {
                  v.currentTime = localOffsetSec;
                } catch {
                  // Ignore early seek
                }
              }
              if (playing) {
                void v.play().catch(() => {});
              }
            }}
            onTimeUpdate={(e) => {
              if (playing && onVideoTimeSec) {
                const nextEpSec = Number((beatStartSec + e.currentTarget.currentTime).toFixed(2));
                onVideoTimeSec(nextEpSec);
              }
            }}
            onEnded={() => {
              if (onVideoEnded) {
                onVideoEnded();
              }
            }}
            className="absolute inset-0 h-full w-full object-cover"
          />
        ) : (
          <img
            src={posterUrl}
            alt={beat.framing_label}
            className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-65 transition-opacity duration-200"
          />
        )}

        {beat.audio_url && !hasRealVideo && (
          <audio
            ref={audioRef}
            key={beat.audio_url}
            src={beat.audio_url}
            preload="metadata"
            className="hidden"
          />
        )}

        {/* Editorial Readability Mask ONLY when displaying unrendered dark storyboard poster */}
        {!hasRealVideo && (
          <div
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                'linear-gradient(180deg, rgba(10,10,9,0.80) 0%, rgba(10,10,9,0.34) 38%, rgba(10,10,9,0.52) 66%, rgba(10,10,9,0.92) 100%)',
            }}
          />
        )}

        {!hasRealVideo && <CornerCrosshairs />}

        {/* Center Visual Composition (shown only when real rendered video clip is not yet active) */}
        <div className="relative z-10 my-auto flex flex-col items-center justify-center py-4">
          {!hasRealVideo && activeVariant && (
            <CleanMotifOverlay variant={activeVariant} beat={beat} />
          )}
        </div>

        {/* Lower-Third Spoken Subtitle Overlay ONLY for unrendered dark poster state */}
        {!hasRealVideo && (
          <div className="relative z-10 px-4 pb-3">
            <p
              className={`border-l-2 bg-obsidian/95 px-2.5 py-1.5 text-[12px] leading-relaxed shadow-sm transition-colors ${
                playing
                  ? 'border-vermilion text-ivory'
                  : 'border-[rgba(244,241,234,0.42)] text-ivory/95'
              }`}
            >
              {playing && activeWord && beat.spoken_text.includes(activeWord) ? (
                <>
                  {beat.spoken_text.split(activeWord)[0]}
                  <span className="bg-ivory/15 px-0.5 text-ivory underline decoration-vermilion decoration-1 underline-offset-4">
                    {activeWord}
                  </span>
                  {beat.spoken_text.slice(
                    beat.spoken_text.indexOf(activeWord) + activeWord.length,
                  )}
                </>
              ) : (
                beat.spoken_text
              )}
            </p>
          </div>
        )}
      </div>

      {/* External Subtitle Tray for real non-HyperFrames videos (computer-use capture, stills, AI b-roll, uploads) — ZERO overlap with bottom video cards */}
      {showExternalSubtitleTray && (
        <div
          data-testid="preview-external-subtitle-tray"
          className="border-x border-t border-[rgba(244,241,234,0.10)] bg-obsidian px-3 py-1.5"
        >
          <p
            className={`line-clamp-2 border-l-2 pl-2 text-[11px] leading-[1.45] transition-colors ${
              playing
                ? 'border-vermilion text-ivory'
                : 'border-[rgba(244,241,234,0.42)] text-ivory/95'
            }`}
          >
            {playing && activeWord && beat.spoken_text.includes(activeWord) ? (
              <>
                {beat.spoken_text.split(activeWord)[0]}
                <span className="bg-ivory/15 px-0.5 text-ivory underline decoration-vermilion decoration-1 underline-offset-2">
                  {activeWord}
                </span>
                {beat.spoken_text.slice(
                  beat.spoken_text.indexOf(activeWord) + activeWord.length,
                )}
              </>
            ) : (
              beat.spoken_text
            )}
          </p>
        </div>
      )}

      {/* Dedicated External Bottom Monitor Transport Bar — opaque bg-obsidian, symmetrical with top tally bezel */}
      <div
        data-testid="preview-transport-bar"
        className="border-x border-b border-t border-[rgba(244,241,234,0.12)] bg-obsidian px-3.5 py-2"
      >
        <div className="flex items-center gap-2.5">
          {onTogglePlay && (
            <button
              type="button"
              data-testid="preview-play-toggle"
              onClick={onTogglePlay}
              aria-label={playing ? '暂停预览' : '播放预览'}
              className="flex h-5 w-5 shrink-0 items-center justify-center text-ivory/90 hover:text-ivory"
            >
              {playing ? (
                <Pause className="h-3.5 w-3.5" strokeWidth={1.5} />
              ) : (
                <Play className="h-3.5 w-3.5" strokeWidth={1.5} />
              )}
            </button>
          )}

          <div
            role={onSeekSec ? 'slider' : undefined}
            data-testid="preview-progress-scrubber"
            aria-label="播放进度"
            aria-valuemin={0}
            aria-valuemax={Math.round(safeTotal)}
            aria-valuenow={Math.round(currentSec)}
            tabIndex={onSeekSec ? 0 : undefined}
            onClick={(e) => {
              if (!onSeekSec) return;
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
              onSeekSec(Number((ratio * safeTotal).toFixed(1)));
            }}
            className={`relative h-2 flex-1 py-[3.5px] ${onSeekSec ? 'cursor-pointer' : ''}`}
          >
            <div className="h-px w-full bg-[rgba(244,241,234,0.20)]">
              <div
                className="h-px bg-ivory transition-all duration-150"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          <span
            data-testid="preview-timecode"
            className="timecode-mono shrink-0 text-[11px] text-ivory/85"
          >
            {formatMmSs(currentSec)} / {formatMmSs(safeTotal)}
          </span>
        </div>
      </div>
    </div>
  );
}

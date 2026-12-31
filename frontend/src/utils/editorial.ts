import type { Beat, StageName, VisualSourceKind } from '../types';

export const EDITORIAL_STILLS = {
  warehouse: '/editorial/slate-01-warehouse.webp',
  swatch: '/editorial/slate-02-swatch.webp',
  dispatch: '/editorial/slate-03-dispatch.webp',
  emptyDesk: '/editorial/empty-screening-desk.webp',
  voiceBooth: '/editorial/voice-booth-still.webp',
  exportPoster: '/editorial/export-reel-poster.webp',
} as const;

const STILLS_BY_EPISODE: Record<string, string> = {
  'ep-sample-ledger-01': EDITORIAL_STILLS.warehouse,
  'ep-sample-swatch-02': EDITORIAL_STILLS.swatch,
  'ep-sample-dispatch-03': EDITORIAL_STILLS.dispatch,
};

const ALL_PORTRAIT_STILLS = [
  EDITORIAL_STILLS.warehouse,
  EDITORIAL_STILLS.swatch,
  EDITORIAL_STILLS.dispatch,
];

export function resolveEpisodeCover(episodeId: string, explicitCover?: string): string {
  if (explicitCover && explicitCover.trim()) {
    return explicitCover;
  }
  return STILLS_BY_EPISODE[episodeId] ?? EDITORIAL_STILLS.warehouse;
}

export function resolveBeatBackdrop(
  episodeId: string,
  sceneIndex: number,
  explicitCover?: string,
): string {
  const base = resolveEpisodeCover(episodeId, explicitCover);
  const baseIdx = Math.max(0, ALL_PORTRAIT_STILLS.indexOf(base as typeof ALL_PORTRAIT_STILLS[number]));
  return ALL_PORTRAIT_STILLS[(baseIdx + Math.max(0, sceneIndex - 1)) % ALL_PORTRAIT_STILLS.length];
}

export function formatMmSs(seconds: number): string {
  const clamped = Math.max(0, Math.round(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function getTotalDurationSec(beats: Beat[]): number {
  return beats.reduce((acc, b) => acc + b.duration_sec, 0);
}

export function getBeatStartSec(beats: Beat[], beatId: string): number {
  let cursor = 0;
  for (const beat of beats) {
    if (beat.beat_id === beatId) {
      return cursor;
    }
    cursor += beat.duration_sec;
  }
  return 0;
}

export function findBeatAtSec(beats: Beat[], playbackSec: number): Beat | undefined {
  if (beats.length === 0) return undefined;
  let cursor = 0;
  for (const beat of beats) {
    if (playbackSec >= cursor && playbackSec < cursor + beat.duration_sec) {
      return beat;
    }
    cursor += beat.duration_sec;
  }
  return beats[beats.length - 1];
}

export function formatSourceKindLabel(kind?: VisualSourceKind): string {
  switch (kind) {
    case 'computer_use_capture':
      return '真机录屏';
    case 'ai_image_still':
      return '实景静帧';
    case 'ai_video_clip':
      return 'AI 镜头';
    case 'user_footage':
      return '实拍上传';
    case 'hyperframes_motion':
    default:
      return '电影动效';
  }
}

export function sanitizeMainStageText(raw: string): string {
  return raw
    .replace(/\bAMMO-\d+\s*[·•-]?\s*/gi, '')
    .replace(/\b-?\d+(?:\.\d+)?\s*LUFS\b/gi, '')
    .replace(/\b\d+\s*FPS\b/gi, '')
    .replace(/（Sample Slate）|\(Sample Slate\)/gi, '')
    .trim();
}

export interface StageCtaSpec {
  label: string;
  nextStage: StageName;
}

export function getPrimaryNextCta(stage: StageName, reelFocusedSingleBeat = false): StageCtaSpec {
  switch (stage) {
    case 'topics':
      return { label: '开始写脚本 →', nextStage: 'script' };
    case 'script':
      return { label: '去配音 →', nextStage: 'voice' };
    case 'voice':
      return { label: '配画面 →', nextStage: 'visual' };
    case 'visual':
      return { label: '看成片 →', nextStage: 'reel' };
    case 'reel':
      return {
        label: reelFocusedSingleBeat ? '热修这一镜 →' : '导出成片 →',
        nextStage: 'reel',
      };
  }
}

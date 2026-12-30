import { useEffect, useState } from 'react';
import { FolderOpen, Wand2 } from 'lucide-react';
import { getPlatformBridge } from '../platform/bridge';
import type { Beat, EpisodeSnapshot, SpecialistArtifact } from '../types';
import {
  findBeatAtSec,
  formatMmSs,
  getBeatStartSec,
  getTotalDurationSec,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface ReelStageProps {
  episode: EpisodeSnapshot;
  focusedBeatId: string;
  playbackSec: number;
  criticArtifact: SpecialistArtifact | null;
  hotfixLockedBeatId: string | null;
  onFocusBeat: (beat: Beat, playbackSec?: number) => void;
  onSeekSec: (sec: number) => void;
  onToggleHotfixBeat: (beat: Beat | null) => void;
  onQuickFixIssue: (beatId: string) => Promise<void>;
  onNotice: (msg: string) => void;
}

export function ReelStage({
  episode,
  focusedBeatId,
  playbackSec,
  criticArtifact,
  hotfixLockedBeatId,
  onFocusBeat,
  onSeekSec,
  onToggleHotfixBeat,
  onQuickFixIssue,
  onNotice,
}: ReelStageProps) {
  const [playing, setPlaying] = useState<boolean>(false);
  const [exportDir, setExportDir] = useState<string>('runtime_data/exports');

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

  const handlePickExportDirectory = async () => {
    const picked = await getPlatformBridge().pickDirectory();
    if (picked) {
      setExportDir(picked);
      onNotice(`已设定成片导出目录：${picked}`);
    }
  };

  const hasIssues = criticArtifact?.status === 'needs_revision';

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      <div className="grid grid-cols-1 gap-9 lg:grid-cols-12 lg:items-start">
        {/* Center-Left 7 Columns: Full-Reel 9:16 Player + Beat Cut-Point Timeline */}
        <div className="flex flex-col items-center lg:col-span-7">
          {activeBeat && (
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
          )}

          {/* Minimalist Timeline with Shot Cut-Point Ticks */}
          <div className="mt-5 w-full max-w-[440px]">
            <div className="flex items-center gap-1">
              {episode.beats.map((beat) => {
                const startSec = getBeatStartSec(episode.beats, beat.beat_id);
                const widthPct = (beat.duration_sec / Math.max(1, totalSec)) * 100;
                const isActive = beat.beat_id === activeBeat?.beat_id;
                return (
                  <button
                    key={beat.beat_id}
                    type="button"
                    style={{ width: `${widthPct}%` }}
                    onClick={() => {
                      setPlaying(false);
                      onToggleHotfixBeat(null);
                      onFocusBeat(beat, startSec);
                    }}
                    className={`group flex flex-col items-start pt-1.5 text-left transition-colors ${
                      isActive ? 'text-ivory' : 'text-telemetry hover:text-editorial'
                    }`}
                  >
                    <span
                      className={`block h-[2px] w-full transition-colors ${
                        isActive ? 'bg-ivory' : 'bg-[rgba(244,241,234,0.16)] group-hover:bg-ivory/40'
                      }`}
                    />
                    <span className="timecode-mono mt-1.5 text-[10px]">
                      {String(beat.scene_index).padStart(2, '0')}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right 5 Columns: Quiet Review Status & Single-Beat Hotfix Entry */}
        <div className="space-y-6 lg:col-span-5 lg:pt-4">
          <div className="hairline-b pb-5">
            <h1 className="font-editorial text-3xl font-normal text-ivory">
              {episode.title}
            </h1>
            <p className="timecode-mono mt-2 text-xs text-editorial">
              全片时长 {formatMmSs(totalSec)} · 共 {episode.beats.length} 个镜头 · 竖屏 9:16
            </p>
          </div>

          {/* Silent Review Verdict */}
          {!hasIssues ? (
            <div className="border border-[rgba(244,241,234,0.14)] bg-slatefilm px-4 py-3.5 text-sm text-ivory">
              画面、口播与风控检查均已通过，可导出。
            </div>
          ) : (
            <div className="space-y-3 border-l-2 border-vermilion bg-slatefilm px-4 py-3.5">
              <p className="text-sm font-medium text-ivory">
                导出前发现 {criticArtifact?.notes.length ?? 1} 处需要顺一下的细节：
              </p>
              <ul className="space-y-2 text-xs text-editorial">
                {(criticArtifact?.notes ?? []).map((note, idx) => {
                  const beatMatch = note.match(/^(beat-\d+)/i);
                  const targetBeatId = beatMatch ? beatMatch[1] : episode.beats[0]?.beat_id;
                  const targetBeat = episode.beats.find((b) => b.beat_id === targetBeatId);
                  const humanNote = note
                    .replace(/^beat-(\d+):\s*/i, (_, n) => `第 ${n} 镜：`)
                    .replace('contains prohibited emoji character.', '出现了表情符号，建议删掉保持克制。')
                    .replace(/contains banned cliché '(.+)'\./, '出现了套话「$1」，建议改成老板日常大白话。')
                    .replace(
                      'long spoken beat missing PAUSE/SILENCE breath cue.',
                      '句子偏长但缺少停顿气口，建议补一个 0.4 秒停顿。',
                    );
                  return (
                    <li key={idx} className="flex items-start justify-between gap-3">
                      <span>{humanNote}</span>
                      {targetBeat && (
                        <button
                          type="button"
                          onClick={() => onQuickFixIssue(targetBeat.beat_id)}
                          className="shrink-0 text-ivory underline-offset-4 hover:underline"
                        >
                          点此改顺口
                        </button>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {/* Targeted Single-Beat Hotfix & Export Directory Controls */}
          {activeBeat && (
            <div className="space-y-3 border border-[rgba(244,241,234,0.12)] bg-slatefilm p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-editorial">
                  当前停在第 {String(activeBeat.scene_index).padStart(2, '0')} 镜（{formatMmSs(playbackSec)}）
                </span>
                {hotfixLockedBeatId === activeBeat.beat_id && (
                  <span className="text-xs text-ivory">已锁定单镜热修</span>
                )}
              </div>

              <p className="text-xs leading-relaxed text-ivory/80">
                “{activeBeat.spoken_text}”
              </p>

              <div className="flex flex-wrap items-center gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={() => {
                    const nextLock =
                      hotfixLockedBeatId === activeBeat.beat_id ? null : activeBeat;
                    onToggleHotfixBeat(nextLock);
                  }}
                  className={`hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-3.5 py-2 text-xs ${
                    hotfixLockedBeatId === activeBeat.beat_id
                      ? 'border-[rgba(244,241,234,0.38)] bg-slatehover text-ivory'
                      : 'bg-obsidian text-ivory'
                  }`}
                >
                  <Wand2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                  <span>只改这一镜</span>
                </button>

                <button
                  type="button"
                  onClick={handlePickExportDirectory}
                  className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-obsidian px-3.5 py-2 text-xs text-editorial hover:text-ivory"
                >
                  <FolderOpen className="h-3.5 w-3.5" strokeWidth={1.5} />
                  <span>导出目录</span>
                </button>
              </div>

              <p className="timecode-mono pt-1 text-[11px] text-telemetry">
                目标路径：{exportDir}/{episode.episode_id}.mp4
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

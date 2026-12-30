import { useEffect, useState } from 'react';
import { Mic, Pause, Play, RotateCw } from 'lucide-react';
import type { Beat, EpisodeSnapshot, VaultVoicePersona } from '../types';
import {
  formatMmSs,
  getBeatStartSec,
  getTotalDurationSec,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface VoiceStageProps {
  episode: EpisodeSnapshot;
  personas: VaultVoicePersona[];
  focusedBeatId: string;
  saving: boolean;
  onFocusBeat: (beat: Beat, playbackSec?: number) => void;
  onUpdateVoiceMood: (beatId: string, voiceMood: string) => Promise<void>;
  onNotice: (msg: string) => void;
}

const VOICE_MOODS = ['平实算账', '略带无奈', '冷静复盘', '干脆收尾'];

export function VoiceStage({
  episode,
  personas,
  focusedBeatId,
  saving,
  onFocusBeat,
  onUpdateVoiceMood,
  onNotice,
}: VoiceStageProps) {
  const [activePersonaId, setActivePersonaId] = useState<string>(
    personas[0]?.persona_id ?? 'voice-founder-calm',
  );
  const [playingBeatId, setPlayingBeatId] = useState<string | null>(null);
  const [localProgress, setLocalProgress] = useState<number>(0);
  const [showCloneNote, setShowCloneNote] = useState<boolean>(false);

  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ?? episode.beats[0];
  const totalSec = getTotalDurationSec(episode.beats);

  useEffect(() => {
    if (!playingBeatId) return;
    const beat = episode.beats.find((b) => b.beat_id === playingBeatId);
    if (!beat) {
      setPlayingBeatId(null);
      return;
    }
    const startBase = getBeatStartSec(episode.beats, beat.beat_id);
    const startedAt = performance.now();
    const timer = window.setInterval(() => {
      const elapsed = (performance.now() - startedAt) / 1000;
      if (elapsed >= beat.duration_sec) {
        setLocalProgress(0);
        setPlayingBeatId(null);
        window.clearInterval(timer);
        return;
      }
      setLocalProgress(elapsed / beat.duration_sec);
      onFocusBeat(beat, Number((startBase + elapsed).toFixed(1)));
    }, 120);
    return () => window.clearInterval(timer);
  }, [playingBeatId, episode.beats, onFocusBeat]);

  const toggleAudition = (beat: Beat) => {
    if (playingBeatId === beat.beat_id) {
      setPlayingBeatId(null);
      setLocalProgress(0);
    } else {
      onFocusBeat(beat, getBeatStartSec(episode.beats, beat.beat_id));
      setLocalProgress(0);
      setPlayingBeatId(beat.beat_id);
    }
  };

  const cycleMood = async (beat: Beat) => {
    const current = beat.voice_mood ?? '平实算账';
    const next = VOICE_MOODS[(VOICE_MOODS.indexOf(current) + 1) % VOICE_MOODS.length];
    await onUpdateVoiceMood(beat.beat_id, next);
  };

  const currentSec = activeBeat
    ? getBeatStartSec(episode.beats, activeBeat.beat_id) +
      (playingBeatId === activeBeat.beat_id ? localProgress * activeBeat.duration_sec : 0)
    : 0;

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      {/* Top Single-Row Voice Capsule Strip */}
      <div className="hairline-b pb-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {personas.map((vp) => {
              const selected = vp.persona_id === activePersonaId;
              return (
                <button
                  key={vp.persona_id}
                  type="button"
                  onClick={() => {
                    setActivePersonaId(vp.persona_id);
                    onNotice(`已切换试听声线：${vp.name}`);
                  }}
                  className={`rounded-[2px] border px-3.5 py-2 text-left text-xs transition-colors ${
                    selected
                      ? 'border-[rgba(244,241,234,0.38)] bg-slatehover text-ivory'
                      : 'border-[rgba(244,241,234,0.12)] bg-slatefilm text-editorial hover:text-ivory'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    {selected && (
                      <span className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion" />
                    )}
                    <span className="font-medium">{vp.name}</span>
                  </div>
                  <p className="mt-0.5 text-[11px] text-telemetry">{vp.cadence}</p>
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => setShowCloneNote((v) => !v)}
            className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-obsidian px-3.5 py-2 text-xs text-editorial hover:text-ivory"
          >
            <Mic className="h-3.5 w-3.5" strokeWidth={1.5} />
            <span>+ 录一段样本克隆我的声音</span>
          </button>
        </div>

        {showCloneNote && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border border-[rgba(244,241,234,0.16)] bg-slatefilm px-4 py-3 text-xs text-editorial">
            <span>
              准备 10 至 15 秒安静环境下的自然聊天干声即可建立个人声线胶囊（语音克隆合成引擎在第三阶段正式激活）。
            </span>
            <button
              type="button"
              onClick={() => setShowCloneNote(false)}
              className="text-ivory hover:underline"
            >
              收起
            </button>
          </div>
        )}
      </div>

      {/* Main 7:5 Audition Stage */}
      <div className="mt-8 grid grid-cols-1 gap-9 lg:grid-cols-12">
        {/* Left: Per-Beat WeChat-Style Minimalist Audition Strips */}
        <div className="lg:col-span-7">
          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat) => {
              const isFocused = beat.beat_id === activeBeat?.beat_id;
              const isPlaying = playingBeatId === beat.beat_id;
              const mood = beat.voice_mood ?? '平实算账';
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);

              return (
                <div
                  key={beat.beat_id}
                  onClick={() => onFocusBeat(beat, beatStart)}
                  className={`cursor-pointer py-5 pl-4 pr-3 transition-colors ${
                    isFocused
                      ? 'border-l-2 border-l-vermilion bg-slatefilm'
                      : 'border-l-2 border-l-transparent hover:bg-slatefilm/50'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-3">
                      <span className="font-editorial text-2xl leading-none text-ivory">
                        {String(beat.scene_index).padStart(2, '0')}
                      </span>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={(e) => {
                          e.stopPropagation();
                          cycleMood(beat);
                        }}
                        className="rounded-[2px] border border-[rgba(244,241,234,0.16)] bg-obsidian px-2.5 py-0.5 text-[11px] text-editorial transition-colors hover:border-[rgba(244,241,234,0.32)] hover:text-ivory"
                      >
                        语气：{mood}
                      </button>
                    </div>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onFocusBeat(beat, beatStart);
                        onNotice(`已按「${mood}」语气刷新第 ${String(beat.scene_index).padStart(2, '0')} 镜试听节奏`);
                      }}
                      className="inline-flex items-center gap-1 text-xs text-telemetry hover:text-ivory"
                    >
                      <RotateCw className="h-3 w-3" strokeWidth={1.5} />
                      <span>重配这句</span>
                    </button>
                  </div>

                  <p className="mt-2.5 text-[15px] leading-relaxed text-ivory">
                    {beat.spoken_text}
                  </p>

                  {/* Single-Line Minimalist Voice Bar */}
                  <div
                    onClick={(e) => {
                      e.stopPropagation();
                      toggleAudition(beat);
                    }}
                    className="mt-3.5 flex items-center gap-3 rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-obsidian px-3.5 py-2 transition-colors hover:border-[rgba(244,241,234,0.30)]"
                  >
                    <button
                      type="button"
                      aria-label={isPlaying ? '暂停单句试听' : '播放单句试听'}
                      className="flex h-6 w-6 shrink-0 items-center justify-center text-ivory"
                    >
                      {isPlaying ? (
                        <Pause className="h-3.5 w-3.5" strokeWidth={1.5} />
                      ) : (
                        <Play className="h-3.5 w-3.5" strokeWidth={1.5} />
                      )}
                    </button>

                    <div className="h-px flex-1 bg-[rgba(244,241,234,0.16)]">
                      <div
                        className="h-px bg-ivory transition-all duration-100"
                        style={{
                          width: `${isPlaying ? Math.round(localProgress * 100) : isFocused ? 18 : 0}%`,
                        }}
                      />
                    </div>

                    <span className="timecode-mono shrink-0 text-xs text-editorial">
                      {beat.duration_sec.toFixed(1)}s
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Right: Synced 9:16 Canvas */}
        <div className="lg:col-span-5">
          {activeBeat && (
            <div className="lg:sticky lg:top-16">
              <StagePreviewCanvas
                episodeId={episode.episode_id}
                episodeCover={episode.cover_image}
                beat={activeBeat}
                currentSec={currentSec}
                totalSec={totalSec}
                playing={playingBeatId !== null}
                onTogglePlay={() => activeBeat && toggleAudition(activeBeat)}
                size="compact"
              />
              <p className="mt-3 text-center text-xs text-telemetry">
                当前时间码 {formatMmSs(currentSec)} · 气口停顿已自动计入镜长
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

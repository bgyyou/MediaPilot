import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Mic, Pause, Play, RotateCw, Upload, Volume2, X } from 'lucide-react';
import { api } from '../api/client';
import type {
  Beat,
  BgmPresetId,
  EpisodeDetailResponse,
  EpisodeSnapshot,
  VaultVoicePersona,
  VoicePacePreset,
  VoiceProfile,
} from '../types';
import {
  EDITORIAL_STILLS,
  formatMmSs,
  getBeatStartSec,
  getTotalDurationSec,
} from '../utils/editorial';
import { StagePreviewCanvas } from './StagePreviewCanvas';

interface VoiceStageProps {
  episode: EpisodeSnapshot;
  voices: VoiceProfile[];
  personas: VaultVoicePersona[];
  focusedBeatId: string;
  saving: boolean;
  playAllSignal?: number;
  onFocusBeat: (beat: Beat, playbackSec?: number) => void;
  onUpdateVoiceMood: (beatId: string, voiceMood: string) => Promise<void>;
  onEpisodeUpdated: (detail: EpisodeDetailResponse) => void;
  onVoicesChanged: () => Promise<void>;
  onNotice: (msg: string) => void;
}

const VOICE_MOODS = ['平实算账', '略带无奈', '冷静复盘', '干脆收尾'];

const PACE_OPTIONS: Array<{ id: VoicePacePreset; label: string }> = [
  { id: 'punchy_1.2x', label: '紧凑干脆 1.2x' },
  { id: 'standard_1.0x', label: '自然常速 1.0x' },
  { id: 'fast_1.28x', label: '高能快嘴 1.28x' },
];

const VOICE_BGM_OPTIONS: Array<{ id: BgmPresetId; label: string }> = [
  { id: 'upbeat_funk_pluck', label: '轻快节奏' },
  { id: 'corporate_intel_pulse', label: '商业情报' },
  { id: 'none', label: '无配乐' },
];

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(new Error('读取录音文件失败'));
    reader.readAsDataURL(file);
  });
}

export function VoiceStage({
  episode,
  voices,
  personas,
  focusedBeatId,
  saving,
  playAllSignal = 0,
  onFocusBeat,
  onUpdateVoiceMood,
  onEpisodeUpdated,
  onVoicesChanged,
  onNotice,
}: VoiceStageProps) {
  const voiceItems = useMemo(() => {
    if (voices.length > 0) {
      return voices.map((v) => ({
        id: v.voice_id,
        name: v.display_name,
        cadence: v.cadence_label,
        isCloned: v.is_cloned,
      }));
    }
    return personas.map((p) => ({
      id: p.persona_id,
      name: p.name,
      cadence: p.cadence,
      isCloned: false,
    }));
  }, [voices, personas]);

  const [activeVoiceId, setActiveVoiceId] = useState<string>(
    voiceItems[0]?.id ?? 'voice-founder-calm',
  );
  const [playingBeatId, setPlayingBeatId] = useState<string | null>(null);
  const [continuousMode, setContinuousMode] = useState<boolean>(false);
  const [localProgress, setLocalProgress] = useState<number>(0);
  const [beatElapsedSec, setBeatElapsedSec] = useState<number>(0);
  const [synthesizingBeatId, setSynthesizingBeatId] = useState<string | null>(null);
  const [synthesizingAll, setSynthesizingAll] = useState<boolean>(false);

  // Voice Cloning lightweight dialog state
  const [cloneModalOpen, setCloneModalOpen] = useState<boolean>(false);
  const [cloneName, setCloneName] = useState<string>('');
  const [cloneGender, setCloneGender] = useState<'male' | 'female'>('male');
  const [cloneRefText, setCloneRefText] = useState<string>('');
  const [cloneFile, setCloneFile] = useState<File | null>(null);
  const [enrolling, setEnrolling] = useState<boolean>(false);
  const [cloneError, setCloneError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const latestBeatsRef = useRef<Beat[]>(episode.beats);
  latestBeatsRef.current = episode.beats;

  const activeBeat =
    episode.beats.find((b) => b.beat_id === focusedBeatId) ?? episode.beats[0];
  const totalSec = getTotalDurationSec(episode.beats);

  const stopPlayback = useCallback(() => {
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
    }
    setPlayingBeatId(null);
    setContinuousMode(false);
    setLocalProgress(0);
    setBeatElapsedSec(0);
  }, []);

  useEffect(() => {
    return () => {
      stopPlayback();
    };
  }, [episode.episode_id, stopPlayback]);

  const playAudioForBeat = useCallback(
    async (beat: Beat, keepChain = false) => {
      let targetBeat = beat;
      if (!targetBeat.audio_url || targetBeat.voice_id !== activeVoiceId) {
        try {
          setSynthesizingBeatId(targetBeat.beat_id);
          const res = await api.synthesizeBeat(episode.episode_id, targetBeat.beat_id, {
            voice_id: activeVoiceId,
            tone_tag: targetBeat.voice_mood ?? '平实算账',
            pace_preset: episode.pace_preset ?? 'punchy_1.2x',
          });
          onEpisodeUpdated(res.episode_detail);
          targetBeat =
            res.episode_detail.episode.beats.find((b) => b.beat_id === beat.beat_id) ??
            targetBeat;
        } catch (err) {
          onNotice(err instanceof Error ? err.message : '生成这一句配音失败');
          setContinuousMode(false);
          return;
        } finally {
          setSynthesizingBeatId(null);
        }
      }

      const el = audioRef.current;
      if (!el || !targetBeat.audio_url) return;

      onFocusBeat(
        targetBeat,
        getBeatStartSec(latestBeatsRef.current, targetBeat.beat_id),
      );
      setContinuousMode(keepChain);
      setPlayingBeatId(targetBeat.beat_id);
      setLocalProgress(0);
      setBeatElapsedSec(0);

      el.src = targetBeat.audio_url;
      el.currentTime = 0;
      try {
        await el.play();
      } catch {
        // Browser autoplay guard fallback: progress still reflects selected state cleanly
        onNotice('浏览器拦截了自动播放，请再点一次播放键');
        setPlayingBeatId(null);
        setContinuousMode(false);
      }
    },
    [activeVoiceId, episode.episode_id, onEpisodeUpdated, onFocusBeat, onNotice],
  );

  const handleToggleBeatPlay = async (beat: Beat) => {
    if (playingBeatId === beat.beat_id) {
      stopPlayback();
      return;
    }
    stopPlayback();
    await playAudioForBeat(beat, false);
  };

  const handleResynthesizeSingle = async (beat: Beat) => {
    stopPlayback();
    try {
      setSynthesizingBeatId(beat.beat_id);
      const mood = beat.voice_mood ?? '平实算账';
      const res = await api.synthesizeBeat(episode.episode_id, beat.beat_id, {
        voice_id: activeVoiceId,
        tone_tag: mood,
        pace_preset: episode.pace_preset ?? 'punchy_1.2x',
      });
      onEpisodeUpdated(res.episode_detail);
      onNotice(
        res.outcome.cache_hit
          ? `第 ${String(beat.scene_index).padStart(2, '0')} 镜台词未变，已秒级复用配音`
          : `已按「${mood}」重配第 ${String(beat.scene_index).padStart(2, '0')} 镜（${res.outcome.duration_sec.toFixed(1)}s）`,
      );
      const refreshed = res.episode_detail.episode.beats.find(
        (b) => b.beat_id === beat.beat_id,
      );
      if (refreshed) {
        await playAudioForBeat(refreshed, false);
      }
    } catch (err) {
      onNotice(err instanceof Error ? err.message : '单句重配失败');
    } finally {
      setSynthesizingBeatId(null);
    }
  };

  const handlePlayFullEpisode = useCallback(async () => {
    if (continuousMode && playingBeatId) {
      stopPlayback();
      return;
    }
    stopPlayback();
    let beatsToPlay = latestBeatsRef.current;
    const needsBatch = beatsToPlay.some(
      (b) => !b.audio_url || b.voice_id !== activeVoiceId,
    );
    if (needsBatch) {
      try {
        setSynthesizingAll(true);
        const batch = await api.synthesizeAllBeats(episode.episode_id, {
          voice_id: activeVoiceId,
          pace_preset: episode.pace_preset ?? 'punchy_1.2x',
        });
        onEpisodeUpdated(batch.episode_detail);
        beatsToPlay = batch.episode_detail.episode.beats;
      } catch (err) {
        onNotice(err instanceof Error ? err.message : '准备全片配音失败');
        return;
      } finally {
        setSynthesizingAll(false);
      }
    }
    if (beatsToPlay[0]) {
      await playAudioForBeat(beatsToPlay[0], true);
    }
  }, [
    activeVoiceId,
    continuousMode,
    episode.episode_id,
    onEpisodeUpdated,
    onNotice,
    playAudioForBeat,
    playingBeatId,
    stopPlayback,
  ]);

  // Respond to external top-bar quick action signal if triggered
  const prevSignalRef = useRef<number>(playAllSignal);
  useEffect(() => {
    if (playAllSignal !== prevSignalRef.current) {
      prevSignalRef.current = playAllSignal;
      void handlePlayFullEpisode();
    }
  }, [playAllSignal, handlePlayFullEpisode]);

  const handleAudioTimeUpdate = () => {
    const el = audioRef.current;
    if (!el || !playingBeatId) return;
    const curBeat = latestBeatsRef.current.find((b) => b.beat_id === playingBeatId);
    if (!curBeat) return;
    const dur = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : curBeat.duration_sec;
    const ratio = Math.min(1, Math.max(0, el.currentTime / Math.max(0.1, dur)));
    setLocalProgress(ratio);
    setBeatElapsedSec(el.currentTime);
    const startBase = getBeatStartSec(latestBeatsRef.current, curBeat.beat_id);
    onFocusBeat(curBeat, Number((startBase + el.currentTime).toFixed(2)));
  };

  const handleAudioEnded = () => {
    if (!playingBeatId) return;
    const beats = latestBeatsRef.current;
    const idx = beats.findIndex((b) => b.beat_id === playingBeatId);
    if (continuousMode && idx >= 0 && idx + 1 < beats.length) {
      void playAudioForBeat(beats[idx + 1], true);
      return;
    }
    setPlayingBeatId(null);
    setContinuousMode(false);
    setLocalProgress(0);
    setBeatElapsedSec(0);
  };

  const cycleMood = async (beat: Beat) => {
    const current = beat.voice_mood ?? '平实算账';
    const next = VOICE_MOODS[(VOICE_MOODS.indexOf(current) + 1) % VOICE_MOODS.length];
    await onUpdateVoiceMood(beat.beat_id, next);
  };

  const handleEnrollSubmit = async () => {
    setCloneError(null);
    if (!cloneName.trim()) {
      setCloneError('请填写这条声线的名字，例如「周厂长 · 车间原声」');
      return;
    }
    if (!cloneFile) {
      setCloneError('请选择一段 3 至 15 秒的干净说话录音文件');
      return;
    }
    if (cloneRefText.trim().length < 4) {
      setCloneError('请填写录音里说的那句原话，方便对齐口音与停顿');
      return;
    }
    try {
      setEnrolling(true);
      const dataUri = await readFileAsDataUrl(cloneFile);
      const created = await api.enrollVoice({
        display_name: cloneName.trim(),
        ref_text: cloneRefText.trim(),
        audio_base64: dataUri,
        audio_mime_type: cloneFile.type || 'audio/wav',
        gender: cloneGender,
      });
      await onVoicesChanged();
      setActiveVoiceId(created.voice_id);
      setCloneModalOpen(false);
      setCloneName('');
      setCloneRefText('');
      setCloneFile(null);
      onNotice(`已建好专属声音胶囊：${created.display_name}`);
    } catch (err) {
      setCloneError(err instanceof Error ? err.message : '建立声音胶囊失败，请检查录音时长是否在 3 至 15 秒之间');
    } finally {
      setEnrolling(false);
    }
  };

  const activeWord = useMemo(() => {
    if (!playingBeatId || !activeBeat || activeBeat.beat_id !== playingBeatId) {
      return null;
    }
    const stamps = activeBeat.word_timestamps ?? [];
    const hit = stamps.find(
      (w) => beatElapsedSec >= w.start_s && beatElapsedSec <= w.end_s + 0.08,
    );
    return hit?.word ?? null;
  }, [activeBeat, beatElapsedSec, playingBeatId]);

  const currentSec = activeBeat
    ? getBeatStartSec(episode.beats, activeBeat.beat_id) +
      (playingBeatId === activeBeat.beat_id ? beatElapsedSec : 0)
    : 0;

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-32 pt-7 sm:px-10 sm:pt-9">
      {/* Hidden Real HTML5 Audio Element Bound to Backend CAS WAV Stream */}
      <audio
        ref={audioRef}
        data-testid="cas-voice-audio-player"
        preload="auto"
        onTimeUpdate={handleAudioTimeUpdate}
        onEnded={handleAudioEnded}
        className="hidden"
      />

      {/* Editorial Darkroom Voice Booth Header mounting IMG-05 (`voice-booth-still.webp`) */}
      <div className="relative overflow-hidden border border-[rgba(244,241,234,0.14)] bg-slatefilm">
        <img
          src={EDITORIAL_STILLS.voiceBooth}
          alt="暗房配音间电容麦静帧"
          data-testid="voice-booth-hero-img"
          className="pointer-events-none absolute inset-0 h-full w-full object-cover object-left opacity-55"
        />
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'linear-gradient(90deg, rgba(10,10,9,0.82) 0%, rgba(10,10,9,0.56) 42%, rgba(10,10,9,0.92) 100%)',
          }}
        />

        <div className="relative z-10 flex flex-col justify-between gap-5 px-5 py-6 sm:px-7 sm:py-7">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="text-xs text-editorial">声音暗房 · 零播音腔真人口语试听</p>
              <h1 className="font-editorial mt-1.5 text-2xl font-normal text-ivory sm:text-3xl">
                像听一条日常语音那样，挑顺耳的声线与呼吸气口
              </h1>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                data-testid="play-all-voices"
                disabled={synthesizingAll || saving}
                onClick={() => void handlePlayFullEpisode()}
                className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-ivory px-3.5 py-2 text-xs font-medium text-obsidian transition-colors hover:bg-ivory/90 disabled:opacity-50"
              >
                {continuousMode && playingBeatId ? (
                  <>
                    <Pause className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>停止连播</span>
                  </>
                ) : (
                  <>
                    <Volume2 className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>{synthesizingAll ? '正在配齐语音...' : '全片连播'}</span>
                  </>
                )}
              </button>

              <button
                type="button"
                data-testid="open-voice-clone-modal"
                onClick={() => {
                  setCloneError(null);
                  setCloneModalOpen(true);
                }}
                className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-obsidian/90 px-3.5 py-2 text-xs text-ivory hover:bg-slatehover"
              >
                <Mic className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>+ 克隆我的声音</span>
              </button>
            </div>
          </div>

          {/* Pace Preset & Background Music Quick Selector */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[rgba(244,241,234,0.12)] pt-3 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-editorial">口播语速：</span>
              {PACE_OPTIONS.map((po) => {
                const activePace = (episode.pace_preset ?? 'punchy_1.2x') === po.id;
                return (
                  <button
                    key={po.id}
                    type="button"
                    data-testid={`pace-pill-${po.id}`}
                    disabled={synthesizingAll || saving}
                    onClick={async () => {
                      stopPlayback();
                      const updated = await api.updateEpisodeCreativeProfile(
                        episode.episode_id,
                        { pace_preset: po.id, note: `切换口播节奏为${po.label}` },
                      );
                      onEpisodeUpdated(updated);
                      onNotice(`已切换口播节奏：${po.label}`);
                    }}
                    className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                      activePace
                        ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                        : 'border-[rgba(244,241,234,0.14)] bg-obsidian/85 text-editorial hover:text-ivory'
                    }`}
                  >
                    {po.label}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-editorial">配乐：</span>
              {VOICE_BGM_OPTIONS.map((bo) => {
                const activeBgm = (episode.bgm_preset ?? 'upbeat_funk_pluck') === bo.id;
                return (
                  <button
                    key={bo.id}
                    type="button"
                    data-testid={`voice-bgm-pill-${bo.id}`}
                    disabled={synthesizingAll || saving}
                    onClick={async () => {
                      const updated = await api.updateEpisodeCreativeProfile(
                        episode.episode_id,
                        { bgm_preset: bo.id, note: `切换配乐为${bo.label}` },
                      );
                      onEpisodeUpdated(updated);
                      onNotice(`已切换配乐：${bo.label}`);
                    }}
                    className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                      activeBgm
                        ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                        : 'border-[rgba(244,241,234,0.14)] bg-obsidian/85 text-editorial hover:text-ivory'
                    }`}
                  >
                    {bo.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Single-Row Minimalist Voice Capsule Selector */}
          <div className="flex flex-wrap items-center gap-2 pt-1">
            {voiceItems.map((vp) => {
              const selected = vp.id === activeVoiceId;
              return (
                <button
                  key={vp.id}
                  type="button"
                  data-testid={`voice-capsule-${vp.id}`}
                  onClick={() => {
                    stopPlayback();
                    setActiveVoiceId(vp.id);
                    onNotice(`已切换试听声线：${vp.name}`);
                  }}
                  className={`rounded-[2px] border px-3.5 py-2 text-left text-xs transition-colors ${
                    selected
                      ? 'border-[rgba(244,241,234,0.42)] bg-slatehover text-ivory'
                      : 'border-[rgba(244,241,234,0.14)] bg-obsidian/85 text-editorial hover:text-ivory'
                  }`}
                >
                  <div className="flex items-center gap-2">
                    {selected && (
                      <span className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion" />
                    )}
                    <span className="font-medium">{vp.name}</span>
                    {vp.isCloned && (
                      <span className="border border-[rgba(244,241,234,0.18)] px-1.5 py-0.2 text-[10px] text-ivory/80">
                        专属原声
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] text-telemetry">{vp.cadence}</p>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Lightweight Voice Cloning Dialog (mounts IMG-05 darkroom atmosphere) */}
      {cloneModalOpen && (
        <div
          data-testid="voice-clone-dialog"
          className="mt-5 overflow-hidden border border-[rgba(244,241,234,0.22)] bg-slatefilm"
        >
          <div className="grid grid-cols-1 lg:grid-cols-12">
            <div className="relative min-h-[160px] lg:col-span-4">
              <img
                src={EDITORIAL_STILLS.voiceBooth}
                alt="录音采样引导静帧"
                className="h-full w-full object-cover opacity-75"
              />
              <div
                className="pointer-events-none absolute inset-0"
                style={{
                  background:
                    'linear-gradient(180deg, rgba(10,10,9,0.35) 0%, rgba(10,10,9,0.88) 100%)',
                }}
              />
              <div className="absolute bottom-4 left-4 right-4">
                <p className="font-editorial text-xl text-ivory">录制或上传一段自然原声</p>
                <p className="mt-1 text-xs leading-relaxed text-ivory/80">
                  无需专业棚录，在安静房间用平时跟客户算账的语气读 5 到 12 秒即可；录音仅保存在本机私有目录。
                </p>
              </div>
            </div>

            <div className="space-y-4 p-5 lg:col-span-8">
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-ivory">新建个人声线胶囊</p>
                <button
                  type="button"
                  aria-label="关闭声音克隆面板"
                  onClick={() => setCloneModalOpen(false)}
                  className="text-editorial hover:text-ivory"
                >
                  <X className="h-4 w-4" strokeWidth={1.5} />
                </button>
              </div>

              {cloneError && (
                <p className="border-l-2 border-vermilion bg-obsidian px-3 py-2 text-xs text-ivory">
                  {cloneError}
                </p>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label className="block text-xs text-editorial">声线名称</label>
                  <input
                    type="text"
                    data-testid="clone-voice-name"
                    value={cloneName}
                    onChange={(e) => setCloneName(e.target.value)}
                    placeholder="例如：周厂长 · 车间原声"
                    className="mt-1 w-full rounded-[2px] border border-[rgba(244,241,234,0.20)] bg-obsidian px-3 py-2 text-xs text-ivory placeholder:text-telemetry focus:border-ivory focus:outline-none"
                  />
                </div>

                <div>
                  <label className="block text-xs text-editorial">声线基底</label>
                  <div className="mt-1 grid grid-cols-2 gap-1.5">
                    {(
                      [
                        { id: 'male', label: '沉稳男声' },
                        { id: 'female', label: '温润女声' },
                      ] as const
                    ).map((g) => (
                      <button
                        key={g.id}
                        type="button"
                        onClick={() => setCloneGender(g.id)}
                        className={`rounded-[2px] border py-2 text-xs transition-colors ${
                          cloneGender === g.id
                            ? 'border-[rgba(244,241,234,0.40)] bg-slatehover text-ivory'
                            : 'border-[rgba(244,241,234,0.14)] bg-obsidian text-editorial'
                        }`}
                      >
                        {g.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-xs text-editorial">
                  干声样本文件（3 至 15 秒，支持 WAV / MP3 / M4A）
                </label>
                <label className="mt-1 flex cursor-pointer items-center justify-between rounded-[2px] border border-dashed border-[rgba(244,241,234,0.24)] bg-obsidian px-3.5 py-2.5 text-xs text-editorial hover:border-[rgba(244,241,234,0.42)] hover:text-ivory">
                  <span className="truncate">
                    {cloneFile ? `已选音频：${cloneFile.name}` : '点击选择本地干净干声录音...'}
                  </span>
                  <span className="ml-2 inline-flex shrink-0 items-center gap-1 text-ivory">
                    <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>选择文件</span>
                  </span>
                  <input
                    type="file"
                    data-testid="clone-audio-file-input"
                    accept="audio/*"
                    onChange={(e) => setCloneFile(e.target.files?.[0] ?? null)}
                    className="hidden"
                  />
                </label>
              </div>

              <div>
                <label className="block text-xs text-editorial">
                  样本里说的原话（请与录音逐字保持一致）
                </label>
                <textarea
                  rows={2}
                  data-testid="clone-ref-text"
                  value={cloneRefText}
                  onChange={(e) => setCloneRefText(e.target.value)}
                  placeholder="例如：每天三成优质询盘，其实都死在报价员翻老表格那三个小时里。"
                  className="mt-1 w-full rounded-[2px] border border-[rgba(244,241,234,0.20)] bg-obsidian p-2.5 text-xs leading-relaxed text-ivory placeholder:text-telemetry focus:border-ivory focus:outline-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setCloneModalOpen(false)}
                  className="px-3 py-1.5 text-xs text-telemetry hover:text-ivory"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={enrolling}
                  data-testid="submit-voice-clone"
                  onClick={() => void handleEnrollSubmit()}
                  className="rounded-[2px] bg-ivory px-4 py-1.5 text-xs font-medium text-obsidian transition-colors hover:bg-ivory/90 disabled:opacity-50"
                >
                  {enrolling ? '正在生成声线...' : '建立声音胶囊'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main 7:5 WeChat-Style Audition Stage (Zero complex DAW multi-track clutter) */}
      <div className="mt-8 grid grid-cols-1 gap-9 lg:grid-cols-12">
        {/* Left: Per-Beat Single-Line Voice Bars */}
        <div className="lg:col-span-7">
          <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
            {episode.beats.map((beat) => {
              const isFocused = beat.beat_id === activeBeat?.beat_id;
              const isPlaying = playingBeatId === beat.beat_id;
              const isSynthesizing = synthesizingBeatId === beat.beat_id;
              const hasAudio = Boolean(beat.audio_url && beat.voice_id === activeVoiceId);
              const mood = beat.voice_mood ?? '平实算账';
              const beatStart = getBeatStartSec(episode.beats, beat.beat_id);

              return (
                <div
                  key={beat.beat_id}
                  data-voice-beat-id={beat.beat_id}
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
                        disabled={saving || isSynthesizing}
                        data-testid={`mood-btn-${beat.beat_id}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          void cycleMood(beat);
                        }}
                        className="rounded-[2px] border border-[rgba(244,241,234,0.16)] bg-obsidian px-2.5 py-0.5 text-[11px] text-editorial transition-colors hover:border-[rgba(244,241,234,0.32)] hover:text-ivory"
                      >
                        语气：{mood}
                      </button>
                    </div>

                    <button
                      type="button"
                      disabled={isSynthesizing || synthesizingAll}
                      data-testid={`resynth-${beat.beat_id}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleResynthesizeSingle(beat);
                      }}
                      className="inline-flex items-center gap-1 text-xs text-telemetry hover:text-ivory disabled:opacity-50"
                    >
                      <RotateCw
                        className={`h-3 w-3 ${isSynthesizing ? 'animate-spin' : ''}`}
                        strokeWidth={1.5}
                      />
                      <span>{isSynthesizing ? '正在配音...' : '重配这句'}</span>
                    </button>
                  </div>

                  <p className="mt-2.5 text-[15px] leading-relaxed text-ivory">
                    {beat.spoken_text}
                  </p>

                  {/* Single-Line Minimalist Voice Playback Bar */}
                  <div
                    data-testid={`voice-bar-${beat.beat_id}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      void handleToggleBeatPlay(beat);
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
                          width: `${
                            isPlaying
                              ? Math.max(4, Math.round(localProgress * 100))
                              : hasAudio
                                ? 100
                                : isFocused
                                  ? 16
                                  : 0
                          }%`,
                          opacity: isPlaying ? 1 : hasAudio ? 0.35 : 0.7,
                        }}
                      />
                    </div>

                    <span className="timecode-mono shrink-0 text-xs text-editorial">
                      {isSynthesizing ? '生成中' : `${beat.duration_sec.toFixed(1)}s`}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-telemetry">
            <span>修改单句台词后只需点该句「重配这句」，其余未改镜头自动秒级复用已有声音。</span>
            <button
              type="button"
              disabled={synthesizingAll}
              onClick={() => void handlePlayFullEpisode()}
              className="text-ivory underline decoration-[rgba(244,241,234,0.4)] underline-offset-4 hover:decoration-ivory"
            >
              {continuousMode && playingBeatId ? '停止全片试听' : '从头连播全片'}
            </button>
          </div>
        </div>

        {/* Right: Synced 9:16 Canvas with Live Subtitle Highlight */}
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
                activeWord={activeWord}
                beatElapsedSec={beatElapsedSec}
                onTogglePlay={() => activeBeat && void handleToggleBeatPlay(activeBeat)}
                size="compact"
              />
              <p className="mt-3 text-center text-xs text-telemetry">
                当前时间码 {formatMmSs(currentSec)} · 呼吸停顿已自动计入总时长
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

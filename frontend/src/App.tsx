import { useCallback, useEffect, useState } from 'react';
import { Code2, SlidersHorizontal, X } from 'lucide-react';
import { api } from './api/client';
import { CreativeSettingsModal } from './components/CreativeSettingsModal';
import { DeveloperDrawer } from './components/DeveloperDrawer';
import { PilotBar, type Tier1UndoBanner } from './components/PilotBar';
import { ReelStage } from './components/ReelStage';
import { ScriptStage } from './components/ScriptStage';
import { TopicsStage } from './components/TopicsStage';
import { VisualStage } from './components/VisualStage';
import { VoiceStage } from './components/VoiceStage';
import type {
  Beat,
  BgmPresetId,
  CriticIssue,
  DomainPackManifest,
  EpisodeDetailResponse,
  EpisodeProposal,
  EpisodeTreeResponse,
  ExportArtifact,
  FlightPlan,
  FocusContext,
  IntentConfirmSpec,
  IntentForkOption,
  MemoryDocument,
  MemoryTier,
  PauseCue,
  PlatformChannelStatus,
  RuntimeStatusResponse,
  SkillDefinition,
  SpecialistArtifact,
  StageName,
  VaultResponse,
  VideoThemeId,
  VisualSourceKind,
  VoicePacePreset,
  VoiceProfile,
} from './types';
import {
  findBeatAtSec,
  getBeatStartSec,
  getPrimaryNextCta,
} from './utils/editorial';

const STAGES: Array<{ id: StageName; label: string }> = [
  { id: 'topics', label: '选题' },
  { id: 'script', label: '脚本' },
  { id: 'voice', label: '声音' },
  { id: 'visual', label: '画面' },
  { id: 'reel', label: '成片' },
];

export default function App() {
  const [stage, setStage] = useState<StageName>('topics');
  const [packs, setPacks] = useState<DomainPackManifest[]>([]);
  const [activePackId, setActivePackId] = useState<string>('fde_enterprise');
  const [trendChannels, setTrendChannels] = useState<PlatformChannelStatus[]>([]);
  const [topicRound, setTopicRound] = useState<number>(0);
  const [generatingTopics, setGeneratingTopics] = useState<boolean>(false);
  const [proposals, setProposals] = useState<EpisodeProposal[]>([]);
  const [activeEpisodeId, setActiveEpisodeId] = useState<string>('ep-sample-ledger-01');
  const [episodeDetail, setEpisodeDetail] = useState<EpisodeDetailResponse | null>(null);
  const [episodeTree, setEpisodeTree] = useState<EpisodeTreeResponse | null>(null);
  const [flightPlan, setFlightPlan] = useState<FlightPlan | null>(null);
  const [memoryDocs, setMemoryDocs] = useState<MemoryDocument[]>([]);
  const [skills, setSkills] = useState<SkillDefinition[]>([]);
  const [vault, setVault] = useState<VaultResponse | null>(null);
  const [voices, setVoices] = useState<VoiceProfile[]>([]);
  const [runtimeStatus, setRuntimeStatus] = useState<RuntimeStatusResponse | null>(null);
  const [criticArtifact, setCriticArtifact] = useState<SpecialistArtifact | null>(null);
  const [exportArtifact, setExportArtifact] = useState<ExportArtifact | null>(null);
  const [previousExportRevId, setPreviousExportRevId] = useState<string | null>(null);
  const [hotfixSummary, setHotfixSummary] = useState<string | null>(null);
  const [criticVerdict, setCriticVerdict] = useState<'pass' | 'block' | null>(null);
  const [criticIssues, setCriticIssues] = useState<CriticIssue[]>([]);

  const [focusedBeatId, setFocusedBeatId] = useState<string>('beat-01');
  const [playbackSec, setPlaybackSec] = useState<number>(0);
  const [selectedText, setSelectedText] = useState<string | null>(null);
  const [selectedRange, setSelectedRange] = useState<[number, number] | null>(null);
  const [hotfixLockedBeatId, setHotfixLockedBeatId] = useState<string | null>(null);
  const [focusInputSignal, setFocusInputSignal] = useState<number>(0);

  // 3-tier Pilot Bar micro-interaction overlays
  const [tier1Undo, setTier1Undo] = useState<Tier1UndoBanner | null>(null);
  const [tier2Forks, setTier2Forks] = useState<{
    beatId: string | null;
    summary: string;
    options: IntentForkOption[];
  } | null>(null);
  const [tier3Confirm, setTier3Confirm] = useState<IntentConfirmSpec | null>(null);
  const [tier3ProgressStep, setTier3ProgressStep] = useState<string | null>(null);

  // Panels (collapsed by default)
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const flashNotice = useCallback((msg: string) => {
    setNotice(msg);
    window.setTimeout(() => {
      setNotice((curr) => (curr === msg ? null : curr));
    }, 3200);
  }, []);

  // Keyboard shortcut Ctrl+. / Cmd+. toggles Developer Drawer (DESIGN.md 5.6)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === '.') {
        e.preventDefault();
        setDrawerOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const refreshDiagnostics = useCallback(
    async (epId?: string) => {
      const targetEp = epId ?? activeEpisodeId;
      try {
        const [mem, rt, tree] = await Promise.all([
          api.getMemory(),
          api.runtimeStatus(),
          api.getEpisodeTree(targetEp),
        ]);
        setMemoryDocs(mem);
        setRuntimeStatus(rt);
        setEpisodeTree(tree);
      } catch {
        // Non-blocking diagnostic refresh
      }
    },
    [activeEpisodeId],
  );

  const loadEpisodeBundle = useCallback(async (episodeId: string) => {
    const [detail, plan, tree] = await Promise.all([
      api.getEpisode(episodeId),
      api.getFlightPlan(episodeId),
      api.getEpisodeTree(episodeId),
    ]);
    setActiveEpisodeId(episodeId);
    setEpisodeDetail(detail);
    setEpisodeTree(tree);
    setFlightPlan(plan);
    setCriticArtifact(null);
    setExportArtifact(null);
    setPreviousExportRevId(null);
    setHotfixSummary(null);
    setCriticVerdict(null);
    setCriticIssues([]);
    const firstBeat = detail.episode.beats[0];
    setFocusedBeatId(firstBeat?.beat_id ?? 'beat-01');
    setPlaybackSec(0);
    setSelectedText(null);
    setSelectedRange(null);
    setHotfixLockedBeatId(null);
  }, []);

  useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      try {
        setLoading(true);
        const [props, packList, chList, mem, sk, v, voiceList, rt] = await Promise.all([
          api.getProposals(),
          api.getPacks(),
          api.getTrendChannels(),
          api.getMemory(),
          api.getSkills(),
          api.getVault(),
          api.getVoices().catch(() => [] as VoiceProfile[]),
          api.runtimeStatus(),
        ]);
        if (!mounted) return;
        setProposals(props);
        setPacks(packList);
        setTrendChannels(chList);
        setMemoryDocs(mem);
        setSkills(sk);
        setVault(v);
        setVoices(voiceList);
        setRuntimeStatus(rt);
        const initialId = props[0]?.episode_id ?? 'ep-sample-ledger-01';
        await loadEpisodeBundle(initialId);
      } catch (err) {
        if (!mounted) return;
        setError(err instanceof Error ? err.message : '无法连接本地创作台服务。');
      } finally {
        if (mounted) setLoading(false);
      }
    }
    bootstrap();
    return () => {
      mounted = false;
    };
  }, [loadEpisodeBundle]);

  // Live Server-Sent Events stream (`/api/v1/events`, DESIGN.md & ARCHITECTURE.md 4.1)
  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.EventSource === 'undefined') {
      return;
    }
    const source = new window.EventSource('/api/v1/events');
    const trackedEvents = [
      'intent_resolved',
      'intent_confirmed',
      'intent_undone',
      'episode_rolled_back',
      'episode_forked',
      'tail_skill_loaded',
      'memory_distilled',
      'memory_updated',
      'beat_revised',
      'pack_upserted',
      'pack_imported',
      'knowledge_feedback_recorded',
      'knowledge_ingested',
      'knowledge_batch_triaged',
      'topics_generated',
      'beat_added',
      'beat_deleted',
      'beats_reordered',
      'script_rewritten',
      'voice_enrolled',
      'beat_voice_synthesized',
      'episode_voice_synthesized',
      'beat_visual_rendered',
      'beat_user_footage_uploaded',
    ];
    const onStudioReady = (ev: MessageEvent) => {
      try {
        const parsed = JSON.parse(ev.data);
        if (parsed?.payload?.runtime) {
          setRuntimeStatus((prev) => ({
            ...(prev ?? {}),
            ...parsed.payload.runtime,
            recent_events: parsed.payload.recent_events ?? prev?.recent_events ?? [],
          }));
        }
      } catch {
        // Ignore malformed SSE frames
      }
    };
    const onMutationEvent = () => {
      void refreshDiagnostics();
    };

    source.addEventListener('studio_ready', onStudioReady as EventListener);
    for (const evtName of trackedEvents) {
      source.addEventListener(evtName, onMutationEvent);
    }
    return () => {
      source.close();
    };
  }, [refreshDiagnostics]);

  // Silently execute compliance/editorial review when entering 成片 (DESIGN.md 3 & 4.1)
  const navigateToStage = useCallback(
    async (target: StageName) => {
      setSelectedText(null);
      setSelectedRange(null);
      if (target !== 'reel') {
        setHotfixLockedBeatId(null);
      }
      setStage(target);
      if (target === 'reel' && activeEpisodeId) {
        try {
          const [audit, gate, exps] = await Promise.all([
            api.runSpecialist('RuthlessCritic', activeEpisodeId),
            api.runCriticGate(activeEpisodeId, activePackId),
            api.listExports(activeEpisodeId).catch(() => [] as ExportArtifact[]),
          ]);
          setCriticArtifact(audit);
          setCriticVerdict(gate.verdict);
          setCriticIssues(gate.report?.issues ?? []);
          if (exps.length > 0) {
            const latest = exps[exps.length - 1];
            setExportArtifact(latest);
            if (exps.length > 1) {
              setPreviousExportRevId(exps[exps.length - 2].revision_id);
            }
          }
        } catch {
          // Non-blocking audit
        }
      }
    },
    [activeEpisodeId, activePackId],
  );

  const refreshPacks = useCallback(async () => {
    try {
      const [packList, chList] = await Promise.all([
        api.getPacks(),
        api.getTrendChannels(),
      ]);
      setPacks(packList);
      setTrendChannels(chList);
    } catch {
      // Non-blocking refresh
    }
  }, []);

  const refreshVoices = useCallback(async () => {
    try {
      const [voiceList, v] = await Promise.all([api.getVoices(), api.getVault()]);
      setVoices(voiceList);
      setVault(v);
    } catch {
      // Non-blocking refresh
    }
  }, []);

  const handleSwitchPack = async (packId: string) => {
    if (packId === activePackId && proposals.length > 0) return;
    try {
      setGeneratingTopics(true);
      setActivePackId(packId);
      setTopicRound(0);
      const packProposals = await api.getProposals(packId);
      setProposals(packProposals);
      if (packProposals[0]) {
        await loadEpisodeBundle(packProposals[0].episode_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '切换行业素材包失败。');
    } finally {
      setGeneratingTopics(false);
    }
  };

  const handleRefreshTopics = async (seedTopic?: string) => {
    try {
      setGeneratingTopics(true);
      const nextRound = topicRound + 1;
      setTopicRound(nextRound);
      const res = await api.generateTopics({
        pack_id: activePackId,
        seed_topic: seedTopic ?? null,
        count: 3,
        generation_round: nextRound,
      });
      setProposals(res.proposals);
      if (res.proposals[0]) {
        await loadEpisodeBundle(res.proposals[0].episode_id);
      }
      flashNotice(
        seedTopic
          ? '已结合当前行业素材库生成 3 条新选题'
          : `已从「${res.pack_display_name}」换一批新选题`,
      );
      await refreshDiagnostics(res.proposals[0]?.episode_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成新选题失败。');
    } finally {
      setGeneratingTopics(false);
    }
  };

  const handleProposalFeedback = async (
    proposal: EpisodeProposal,
    action: 'adopt' | 'mark_viral' | 'mark_flop',
  ) => {
    try {
      const packId = proposal.pack_id ?? activePackId;
      let targetDocId = proposal.cited_doc_ids?.[0];
      if (!targetDocId) {
        const docs = await api.listParents(packId, 'viral_scripts');
        targetDocId = docs[0]?.doc_id;
      }
      if (!targetDocId) return;
      await api.recordPackFeedback(packId, { doc_id: targetDocId, action });
      flashNotice(
        action === 'mark_viral'
          ? '已记入爆款反馈，同类切口优先度已上调'
          : action === 'mark_flop'
            ? '已记入反馈，后续将减少同类切口权重'
            : '已记录采纳偏好',
      );
    } catch {
      // Non-blocking feedback
    }
  };

  const handleEnterScriptFromTopic = async (episodeId: string) => {
    const chosen = proposals.find((p) => p.episode_id === episodeId);
    if (chosen) {
      void handleProposalFeedback(chosen, 'adopt');
    }
    try {
      setSaving(true);
      if (episodeId !== activeEpisodeId) {
        await loadEpisodeBundle(episodeId);
      }
      if (!chosen) {
        // 参考片风格克隆生成的新单集不在当前选题列表里，进脚本前先同步一次选题栏。
        try {
          const refreshed = await api.getProposals(activePackId);
          setProposals(refreshed);
        } catch {
          // Non-blocking: 单集本体已加载成功。
        }
      }
      await navigateToStage('script');
    } catch (err) {
      setError(err instanceof Error ? err.message : '载入选题失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleFocusProposal = async (episodeId: string) => {
    if (episodeId === activeEpisodeId) return;
    try {
      setSaving(true);
      await loadEpisodeBundle(episodeId);
    } catch (err) {
      setError(err instanceof Error ? err.message : '切换选题失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleFocusBeat = useCallback(
    (beat: Beat, explicitSec?: number) => {
      setFocusedBeatId(beat.beat_id);
      if (explicitSec !== undefined) {
        setPlaybackSec(explicitSec);
      } else if (episodeDetail) {
        setPlaybackSec(getBeatStartSec(episodeDetail.episode.beats, beat.beat_id));
      }
    },
    [episodeDetail],
  );

  const handleSeekSec = useCallback(
    (sec: number) => {
      setPlaybackSec(sec);
      if (episodeDetail) {
        const matched = findBeatAtSec(episodeDetail.episode.beats, sec);
        if (matched) {
          setFocusedBeatId(matched.beat_id);
        }
      }
    },
    [episodeDetail],
  );

  const handleUpdateBeat = async (
    beatId: string,
    payload: {
      spoken_text?: string;
      pause_cues?: PauseCue[];
      visual_directive?: string;
      active_variant_id?: string;
      source_kind?: VisualSourceKind;
      voice_mood?: string;
      note?: string;
    },
  ) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const updated = await api.updateBeat(activeEpisodeId, beatId, payload);
      setEpisodeDetail(updated);
      setTier1Undo({
        summary: payload.note ?? '已保存当前镜头修改',
        undoRevNumber: prevRevNum,
        beatId,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
      if (stage === 'reel') {
        const audit = await api.runSpecialist('RuthlessCritic', activeEpisodeId);
        setCriticArtifact(audit);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存镜头修改失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleUpdateCreativeProfile = async (payload: {
    visual_theme?: VideoThemeId;
    bgm_preset?: BgmPresetId;
    pace_preset?: VoicePacePreset;
  }) => {
    try {
      setSaving(true);
      const updated = await api.updateEpisodeCreativeProfile(activeEpisodeId, payload);
      setEpisodeDetail(updated);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新成片风格设定失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleRenderBeatVisual = async (
    beatId: string,
    payload: {
      source_kind: VisualSourceKind;
      template_id?: string | null;
      visual_theme?: VideoThemeId | null;
      bgm_preset?: BgmPresetId | null;
      active_variant_id?: string | null;
      visual_directive?: string | null;
      noteLabel?: string;
    },
  ) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const res = await api.renderBeatVisual(activeEpisodeId, beatId, {
        source_kind: payload.source_kind,
        template_id: payload.template_id ?? null,
        visual_theme: payload.visual_theme ?? episodeDetail?.episode.visual_theme ?? 'editorial_bright_magazine',
        bgm_preset: payload.bgm_preset ?? episodeDetail?.episode.bgm_preset ?? 'upbeat_funk_pluck',
        active_variant_id: payload.active_variant_id ?? null,
        visual_directive: payload.visual_directive ?? null,
      });
      setEpisodeDetail(res.episode_detail);
      setTier1Undo({
        summary:
          payload.noteLabel ??
          `已更新第 ${String(res.scene_index).padStart(2, '0')} 镜${res.outcome.source_label_zh}`,
        undoRevNumber: prevRevNum,
        beatId,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成单镜画面失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleUploadUserFootage = async (beatId: string, file: File) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const dataUri = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result ?? ''));
        reader.onerror = () => reject(new Error('读取本地视频失败。'));
        reader.readAsDataURL(file);
      });
      const res = await api.uploadBeatUserFootage(activeEpisodeId, beatId, {
        filename: file.name,
        video_base64: dataUri,
      });
      setEpisodeDetail(res.episode_detail);
      setTier1Undo({
        summary: `已导入第 ${String(res.scene_index).padStart(2, '0')} 镜实拍上传画面`,
        undoRevNumber: prevRevNum,
        beatId,
        canUndo: true,
        alreadyUndone: false,
      });
      flashNotice('实拍素材已自动裁切并更新至当前镜头');
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '上传实拍素材失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleExportReel = async () => {
    try {
      setSaving(true);
      const res = await api.exportEpisode(activeEpisodeId, {
        mode: 'auto',
        pack_id: activePackId,
      });
      setEpisodeDetail(res.episode_detail);
      setExportArtifact(res.export_artifact);
      setCriticVerdict(res.critic_verdict);
      setCriticIssues(res.critic_report?.issues ?? []);
      setHotfixSummary(
        `成片已生成：复用未改镜头 ${res.export_artifact.reused_beats} 个，新渲染 ${res.export_artifact.rerendered_beats} 个。`,
      );
      flashNotice('成片已合成完成');
      await refreshDiagnostics();
    } catch (err) {
      const msg = err instanceof Error ? err.message : '生成成片失败。';
      // Parse 409 structured critic block report cleanly into human alert banner
      if (msg.includes('409')) {
        try {
          const jsonPart = msg.slice(msg.indexOf('{'));
          const parsed = JSON.parse(jsonPart);
          const det = parsed?.detail;
          if (det?.verdict === 'block' && Array.isArray(det.issues)) {
            setCriticVerdict('block');
            setCriticIssues(det.issues as CriticIssue[]);
            return;
          }
        } catch {
          // Fallback to re-running critic gate endpoint
        }
        try {
          const gate = await api.runCriticGate(activeEpisodeId, activePackId);
          setCriticVerdict(gate.verdict);
          setCriticIssues(gate.report?.issues ?? []);
          return;
        } catch {
          // ignore
        }
      }
      setError(msg);
    } finally {
      setSaving(false);
    }
  };

  const handleHotfixBeat = async (payload: {
    beat_id: string;
    mode: 'script' | 'voice' | 'visual';
    new_text?: string;
    instruction?: string;
    new_source_kind?: VisualSourceKind;
  }) => {
    try {
      setSaving(true);
      const prevRev = episodeDetail?.current_revision.rev_id ?? null;
      const res = await api.hotfixBeat(activeEpisodeId, {
        ...payload,
        render_mode: 'auto',
        pack_id: activePackId,
      });
      setEpisodeDetail(res.episode_detail);
      setExportArtifact(res.export_artifact);
      setPreviousExportRevId(res.previous_revision_id || prevRev);
      setHotfixSummary(
        `已完成单镜热修：复用未改镜头 ${res.reused_beat_ids.length} 个，仅更新 ${res.rerendered_beat_ids.length} 个镜头。`,
      );
      const gate = await api.runCriticGate(activeEpisodeId, activePackId);
      setCriticVerdict(gate.verdict);
      setCriticIssues(gate.report?.issues ?? []);
      flashNotice('已局部更新这一镜');
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '单镜热修失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleRollbackExport = async (targetRevisionId: string) => {
    try {
      setSaving(true);
      const res = await api.rollbackExport(activeEpisodeId, targetRevisionId);
      setEpisodeDetail(res.episode_detail);
      setExportArtifact(res.export_artifact);
      setPreviousExportRevId(null);
      setHotfixSummary('已回到修改前版本，成片与对话进度已同步还原。');
      setCriticVerdict('pass');
      setCriticIssues([]);
      flashNotice('已回到修改前');
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '回退热修前版本失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleOneClickFixIssue = async (issue: CriticIssue) => {
    const payload = issue.suggested_hotfix_payload ?? {};
    if (payload.action === 'reexport') {
      await handleExportReel();
      return;
    }
    const targetBeatId = (payload.beat_id as string | undefined) ?? issue.beat_id;
    if (!targetBeatId) return;
    await handleUpdateBeat(targetBeatId, {
      spoken_text: typeof payload.new_text === 'string' ? payload.new_text : undefined,
      note: `一键修复：${issue.one_click_fix_label_zh || '合规风险'}`,
    });
    try {
      const gate = await api.runCriticGate(activeEpisodeId, activePackId);
      setCriticVerdict(gate.verdict);
      setCriticIssues(gate.report?.issues ?? []);
      if (gate.verdict === 'pass') {
        flashNotice('风险已消除，现在可以导出成片');
      }
    } catch {
      // Non-blocking refresh
    }
  };

  const handleRollback = async (targetRev: number, beatId?: string | null) => {
    try {
      setSaving(true);
      const updated = await api.rollbackEpisode(activeEpisodeId, targetRev, beatId);
      setEpisodeDetail(updated);
      setTier1Undo(null);
      flashNotice(`已还原至版本 ${String(targetRev).padStart(2, '0')}`);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '版本还原失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleAddBeat = async (payload: {
    after_beat_id?: string | null;
    spoken_text: string;
    pause_cues?: PauseCue[];
    source_evidence?: string;
  }) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const updated = await api.addBeat(activeEpisodeId, payload);
      setEpisodeDetail(updated);
      if (updated.current_revision.changed_beat_id) {
        setFocusedBeatId(updated.current_revision.changed_beat_id);
      }
      setTier1Undo({
        summary: '已新增一镜并自动重算时间码',
        undoRevNumber: prevRevNum,
        beatId: null,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '新增分镜失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteBeat = async (beatId: string) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const updated = await api.deleteBeat(activeEpisodeId, beatId);
      setEpisodeDetail(updated);
      if (focusedBeatId === beatId && updated.episode.beats[0]) {
        setFocusedBeatId(updated.episode.beats[0].beat_id);
      }
      setTier1Undo({
        summary: '已删除分镜并自动重算时间码',
        undoRevNumber: prevRevNum,
        beatId: null,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除分镜失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleReorderBeats = async (beatIds: string[]) => {
    try {
      setSaving(true);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const updated = await api.reorderBeats(activeEpisodeId, beatIds);
      setEpisodeDetail(updated);
      setTier1Undo({
        summary: '已调整分镜顺序并自动重算时间码',
        undoRevNumber: prevRevNum,
        beatId: null,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '调整分镜顺序失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleForkBranch = async (branchId: string, fromRev?: number) => {
    try {
      setSaving(true);
      const updated = await api.forkEpisode(activeEpisodeId, {
        branch_id: branchId,
        from_rev: fromRev ?? null,
      });
      setEpisodeDetail(updated);
      flashNotice(`已创建同步分支 ${branchId}`);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '创建分支失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleLoadTailSkill = async (skillId: string) => {
    try {
      setSaving(true);
      await api.loadTailSkill(skillId);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '按需加载技能失败。');
    } finally {
      setSaving(false);
    }
  };

  const focusContext: FocusContext = {
    active_stage: stage,
    focused_shot_id: stage === 'topics' ? null : focusedBeatId,
    playback_sec: stage === 'topics' ? null : playbackSec,
    selected_text: selectedText,
    selected_range: selectedRange,
  };

  const handleSubmitUtterance = async (utterance: string) => {
    // On Topics stage, natural language business pain points directly generate 3 grounded slates!
    if (
      stage === 'topics' &&
      !/(回退|回滚|撤销|第\s*[1-9一二三四五]\s*镜)/.test(utterance)
    ) {
      await handleRefreshTopics(utterance);
      return;
    }

    try {
      setSaving(true);
      setTier2Forks(null);
      setTier3Confirm(null);
      const prevRevNum = episodeDetail?.current_revision.rev_number ?? 1;
      const res = await api.sendIntent({
        episode_id: activeEpisodeId,
        utterance,
        focus: focusContext,
      });

      if (res.execution_tier === 'tier1_silent') {
        if (res.episode_detail) {
          setEpisodeDetail(res.episode_detail);
        }
        setSelectedText(null);
        setSelectedRange(null);
        const mutated = (res.new_rev_number ?? prevRevNum) !== prevRevNum;
        setTier1Undo({
          summary: res.summary,
          undoRevNumber: res.undo_rev_number ?? prevRevNum,
          beatId: res.resolved_target.beat_id,
          canUndo: mutated,
          alreadyUndone: false,
        });
        await refreshDiagnostics();
        if (stage === 'reel' && mutated) {
          const audit = await api.runSpecialist('RuthlessCritic', activeEpisodeId);
          setCriticArtifact(audit);
        }
      } else if (res.execution_tier === 'tier2_fork') {
        setTier2Forks({
          beatId: res.resolved_target.beat_id,
          summary: res.summary,
          options: res.fork_options,
        });
        await refreshDiagnostics();
      } else if (res.execution_tier === 'tier3_confirm' && res.confirm_spec) {
        setTier3Confirm(res.confirm_spec);
        await refreshDiagnostics();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '指令解析失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleUndoTier1 = async (banner: Tier1UndoBanner) => {
    try {
      setSaving(true);
      const undone = await api.undoIntent({
        episode_id: activeEpisodeId,
        target_rev: banner.undoRevNumber,
        beat_id: banner.beatId,
      });
      setEpisodeDetail(undone.episode_detail);
      setTier1Undo({
        ...banner,
        summary: undone.summary,
        alreadyUndone: true,
      });
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '撤销修改失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleSubmitUndoCorrection = async (
    banner: Tier1UndoBanner,
    correctionNote: string,
  ) => {
    try {
      setSaving(true);
      const res = await api.undoIntent({
        episode_id: activeEpisodeId,
        target_rev: banner.undoRevNumber,
        beat_id: banner.beatId,
        correction_note: correctionNote,
        skip_rollback: Boolean(banner.alreadyUndone),
      });
      setEpisodeDetail(res.episode_detail);
      setTier1Undo(null);
      flashNotice('已记住这项创作偏好');
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存偏好反馈失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleApplyFork = async (beatId: string | null, option: IntentForkOption) => {
    const targetId = beatId ?? focusedBeatId;
    setTier2Forks(null);
    setSelectedText(null);
    setSelectedRange(null);
    if (stage === 'visual') {
      if (option.source_kind) {
        await handleRenderBeatVisual(targetId, {
          source_kind: option.source_kind,
          template_id: option.template_id ?? null,
          active_variant_id: option.variant_id ?? null,
          visual_directive: option.visual_directive ?? null,
          noteLabel: `已采用「${option.title}」`,
        });
      } else {
        await handleUpdateBeat(targetId, {
          visual_directive: option.visual_directive ?? option.preview_text,
          active_variant_id: option.variant_id ?? undefined,
          note: `已采用「${option.title}」`,
        });
      }
    } else if (stage === 'voice') {
      await handleUpdateBeat(targetId, {
        voice_mood: option.title.replace(/^方案\s*[A-Z]\s*·\s*/, ''),
        note: `已采用「${option.title}」`,
      });
    } else {
      await handleUpdateBeat(targetId, {
        spoken_text: option.preview_text,
        note: `已采用「${option.title}」`,
      });
    }
  };

  const handleConfirmTier3 = async (spec: IntentConfirmSpec) => {
    try {
      setSaving(true);
      setTier3ProgressStep(
        spec.operation === 'rollback_episode' ? '正在同步回退版本...' : '正在准备操作画面...',
      );
      await new Promise((r) => window.setTimeout(r, 240));
      setTier3ProgressStep('正在更新镜头预览...');
      const res = await api.confirmIntent({
        episode_id: activeEpisodeId,
        confirm_token: spec.confirm_token,
      });
      await new Promise((r) => window.setTimeout(r, 180));
      setTier3Confirm(null);
      setTier3ProgressStep(null);
      if (res.episode_detail) {
        setEpisodeDetail(res.episode_detail);
      }
      setTier1Undo({
        summary: res.summary,
        undoRevNumber: res.undo_rev_number ?? 1,
        beatId: res.resolved_target.beat_id,
        canUndo: true,
        alreadyUndone: false,
      });
      await refreshDiagnostics();
    } catch (err) {
      setTier3ProgressStep(null);
      setError(err instanceof Error ? err.message : '执行确认任务失败。');
    } finally {
      setSaving(false);
    }
  };

  const handlePrimaryNextCta = async () => {
    const cta = getPrimaryNextCta(stage, Boolean(hotfixLockedBeatId));
    if (stage === 'reel') {
      if (hotfixLockedBeatId) {
        setFocusInputSignal((n) => n + 1);
        flashNotice('请在底部指令条输入这一镜的修改要求');
      } else {
        flashNotice(`已生成竖屏成片导出任务：runtime_data/exports/${activeEpisodeId}.mp4`);
      }
      return;
    }
    await navigateToStage(cta.nextStage);
  };

  const handlePlanAction = async (payload: {
    action: 'confirm' | 'skip' | 'insert';
    segment_id?: string;
    custom_title?: string;
    custom_objective?: string;
  }) => {
    try {
      setSaving(true);
      const nextPlan = await api.mutateFlightPlan({
        episode_id: activeEpisodeId,
        ...payload,
      });
      setFlightPlan(nextPlan);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '检查点更新失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleSaveMemory = async (tier: MemoryTier, content: string) => {
    try {
      setSaving(true);
      const updated = await api.updateMemory(tier, content);
      setMemoryDocs((prev) => prev.map((d) => (d.tier === tier ? updated : d)));
      flashNotice('创作设定已保存');
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存设定失败。');
    } finally {
      setSaving(false);
    }
  };

  const handleRunCritic = async () => {
    try {
      setSaving(true);
      const result = await api.runSpecialist('RuthlessCritic', activeEpisodeId);
      setCriticArtifact(result);
      await refreshDiagnostics();
    } catch (err) {
      setError(err instanceof Error ? err.message : '审片检查失败。');
    } finally {
      setSaving(false);
    }
  };

  const activeProposal = proposals.find((p) => p.episode_id === activeEpisodeId) ?? proposals[0];
  const focusedBeat =
    episodeDetail?.episode.beats.find((b) => b.beat_id === focusedBeatId) ??
    episodeDetail?.episode.beats[0];
  const primaryCta = getPrimaryNextCta(stage, Boolean(hotfixLockedBeatId));

  return (
    <div className="min-h-screen bg-obsidian text-ivory">
      {/* 48px Minimalist Top Masthead (DESIGN.md Section 4) */}
      <header className="sticky top-0 z-30 hairline-b bg-obsidian/95">
        <div className="mx-auto flex max-w-[1320px] items-center justify-between gap-2 px-4 md:h-12 md:px-10">
          {/* Left: [●] MediaPilot */}
          <button
            type="button"
            onClick={() => navigateToStage('topics')}
            className="flex h-11 shrink-0 items-center gap-2 text-left md:h-12"
          >
            <span
              className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion"
              aria-hidden="true"
            />
            <span className="font-editorial text-xl tracking-tight text-ivory sm:text-2xl">
              MediaPilot
            </span>
          </button>

          {/* Center (Desktop >= md): 5-Step Navigation */}
          <nav
            aria-label="创作流程步骤"
            className="hidden items-center gap-1 md:flex"
          >
            {STAGES.map((step, idx) => {
              const active = stage === step.id;
              return (
                <div key={step.id} className="flex items-center">
                  {idx > 0 && (
                    <span className="mx-2 select-none text-xs text-telemetry" aria-hidden="true">
                      ·
                    </span>
                  )}
                  <button
                    type="button"
                    data-stage={step.id}
                    onClick={() => navigateToStage(step.id)}
                    className={`relative flex h-12 items-center px-1.5 text-[13px] transition-colors ${
                      active ? 'font-medium text-ivory' : 'text-editorial hover:text-ivory'
                    }`}
                  >
                    <span>{step.label}</span>
                    {active && (
                      <span className="absolute bottom-0 left-0 right-0 h-[1.5px] bg-vermilion" />
                    )}
                  </button>
                </div>
              );
            })}
          </nav>

          {/* Right: At Most 2 Lightweight Icon Buttons + 1 Unique Dynamic Next CTA */}
          <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              data-testid="open-creative-settings"
              aria-label="创作设定"
              title="创作设定"
              onClick={() => setSettingsOpen(true)}
              className="hairline-interactive inline-flex h-8 items-center gap-1.5 rounded-[2px] px-2.5 text-xs text-editorial hover:text-ivory"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" strokeWidth={1.5} />
              <span className="hidden sm:inline">创作设定</span>
            </button>

            <button
              type="button"
              data-testid="toggle-dev-drawer"
              aria-label="开发者抽屉"
              title="开发者抽屉 (Ctrl+.)"
              onClick={() => setDrawerOpen((v) => !v)}
              className={`hairline-interactive inline-flex h-8 w-8 items-center justify-center rounded-[2px] text-xs ${
                drawerOpen ? 'border-[rgba(244,241,234,0.38)] bg-slatehover text-ivory' : 'text-editorial hover:text-ivory'
              }`}
            >
              <Code2 className="h-3.5 w-3.5" strokeWidth={1.5} />
            </button>

            <button
              type="button"
              data-testid="primary-next-cta"
              onClick={handlePrimaryNextCta}
              className="inline-flex h-8 items-center rounded-[2px] bg-ivory px-3 text-xs font-medium text-obsidian transition-colors hover:bg-ivory/90 sm:px-3.5"
            >
              <span>{primaryCta.label}</span>
            </button>
          </div>
        </div>

        {/* Mobile (< md) Compact 5-Step Sub-Row (Zero Horizontal Overflow at 390px) */}
        <nav
          aria-label="移动端创作步骤"
          className="flex h-9 items-center justify-between border-t border-[rgba(244,241,234,0.08)] px-5 md:hidden"
        >
          {STAGES.map((step) => {
            const active = stage === step.id;
            return (
              <button
                key={step.id}
                type="button"
                data-stage-mobile={step.id}
                onClick={() => navigateToStage(step.id)}
                className={`relative flex h-9 items-center px-1 text-xs transition-colors ${
                  active ? 'font-medium text-ivory' : 'text-editorial'
                }`}
              >
                <span>{step.label}</span>
                {active && (
                  <span className="absolute bottom-0 left-0 right-0 h-[1.5px] bg-vermilion" />
                )}
              </button>
            );
          })}
        </nav>
      </header>

      {/* Main Work Stage (>= 80% Viewport) */}
      <main className="min-h-[calc(100vh-48px)]">
        {error && (
          <div className="mx-auto mt-4 max-w-[1320px] px-5 sm:px-10">
            <div className="flex items-center justify-between border-l-2 border-vermilion bg-slatefilm px-4 py-2.5 text-xs text-ivory">
              <span>{error}</span>
              <button
                type="button"
                aria-label="关闭错误提示"
                onClick={() => setError(null)}
                className="text-editorial hover:text-ivory"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.5} />
              </button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="mx-auto max-w-[1320px] px-5 py-24 sm:px-10">
            <p className="text-xs text-editorial">正在打开片场...</p>
          </div>
        ) : (
          <>
            {stage === 'topics' && (
              <TopicsStage
                packs={packs}
                activePackId={activePackId}
                proposals={proposals}
                activeEpisodeId={activeEpisodeId}
                generating={generatingTopics}
                onSwitchPack={handleSwitchPack}
                onRefreshTopics={() => handleRefreshTopics()}
                onProposalFeedback={handleProposalFeedback}
                onFocusProposal={handleFocusProposal}
                onEnterScript={handleEnterScriptFromTopic}
              />
            )}

            {stage === 'script' && episodeDetail && (
              <ScriptStage
                activePackId={activePackId}
                proposals={proposals}
                detail={episodeDetail}
                focusedBeatId={focusedBeatId}
                selectedText={selectedText}
                saving={saving}
                onSwitchEpisode={handleFocusProposal}
                onFocusBeat={(beat) => {
                  setSelectedText(null);
                  setSelectedRange(null);
                  handleFocusBeat(beat);
                }}
                onSelectText={(beat, text, range) => {
                  handleFocusBeat(beat);
                  setSelectedText(text);
                  setSelectedRange(range);
                }}
                onUpdateBeat={handleUpdateBeat}
                onAddBeat={handleAddBeat}
                onDeleteBeat={handleDeleteBeat}
                onReorderBeats={handleReorderBeats}
                onRollback={handleRollback}
                onNotice={flashNotice}
              />
            )}

            {stage === 'voice' && episodeDetail && (
              <VoiceStage
                episode={episodeDetail.episode}
                voices={voices}
                personas={vault?.voice_personas ?? []}
                focusedBeatId={focusedBeatId}
                saving={saving}
                onFocusBeat={handleFocusBeat}
                onUpdateVoiceMood={(beatId, voiceMood) =>
                  handleUpdateBeat(beatId, {
                    voice_mood: voiceMood,
                    note: `已把语气调整为「${voiceMood}」`,
                  })
                }
                onEpisodeUpdated={(nextDetail) => {
                  setEpisodeDetail(nextDetail);
                  void refreshDiagnostics();
                }}
                onVoicesChanged={refreshVoices}
                onNotice={flashNotice}
              />
            )}

            {stage === 'visual' && episodeDetail && (
              <VisualStage
                episode={episodeDetail.episode}
                focusedBeatId={focusedBeatId}
                playbackSec={playbackSec}
                saving={saving}
                onFocusBeat={handleFocusBeat}
                onSeekSec={handleSeekSec}
                onUpdateBeatVisual={(beatId, payload) => handleUpdateBeat(beatId, payload)}
                onRenderBeatVisual={(beatId, payload) => handleRenderBeatVisual(beatId, payload)}
                onUpdateCreativeProfile={handleUpdateCreativeProfile}
                onUploadUserFootage={handleUploadUserFootage}
              />
            )}

            {stage === 'reel' && episodeDetail && (
              <ReelStage
                episode={episodeDetail.episode}
                focusedBeatId={focusedBeatId}
                playbackSec={playbackSec}
                exportArtifact={exportArtifact}
                previousExportRevId={previousExportRevId}
                hotfixSummary={hotfixSummary}
                criticVerdict={criticVerdict}
                criticIssues={criticIssues}
                busy={saving}
                hotfixLockedBeatId={hotfixLockedBeatId}
                onFocusBeat={handleFocusBeat}
                onSeekSec={handleSeekSec}
                onToggleHotfixBeat={(beat) => {
                  if (beat) {
                    setHotfixLockedBeatId(beat.beat_id);
                    handleFocusBeat(beat);
                  } else {
                    setHotfixLockedBeatId(null);
                  }
                }}
                onExportReel={handleExportReel}
                onHotfixBeat={handleHotfixBeat}
                onRollbackExport={handleRollbackExport}
                onOneClickFixIssue={handleOneClickFixIssue}
              />
            )}
          </>
        )}
      </main>

      {/* Element ②: Bottom Floating Pilot Bar */}
      {!loading && (
        <PilotBar
          activeStage={stage}
          activeProposalIndex={activeProposal?.index_code ?? '01'}
          focusedSceneIndex={focusedBeat?.scene_index ?? 1}
          focus={focusContext}
          busy={saving}
          focusInputSignal={focusInputSignal}
          tier1Undo={tier1Undo}
          tier2Forks={tier2Forks}
          tier3Confirm={tier3Confirm}
          tier3ProgressStep={tier3ProgressStep}
          onClearSelectedText={() => {
            setSelectedText(null);
            setSelectedRange(null);
          }}
          onSubmitUtterance={handleSubmitUtterance}
          onUndoTier1={handleUndoTier1}
          onSubmitUndoCorrection={handleSubmitUndoCorrection}
          onDismissTier1={() => setTier1Undo(null)}
          onApplyFork={handleApplyFork}
          onDismissForks={() => setTier2Forks(null)}
          onConfirmTier3={handleConfirmTier3}
          onCancelTier3={() => setTier3Confirm(null)}
        />
      )}

      {/* Lightweight Creative Settings & 5-Category Ammo Vault Dialog */}
      <CreativeSettingsModal
        open={settingsOpen}
        packs={packs}
        activePackId={activePackId}
        channels={trendChannels}
        memoryDocs={memoryDocs}
        saving={saving}
        onClose={() => setSettingsOpen(false)}
        onSwitchPack={handleSwitchPack}
        onPacksChanged={refreshPacks}
        onSaveMemory={handleSaveMemory}
        onNotice={flashNotice}
      />

      {/* Collapsed-by-Default 420px Right Developer Drawer */}
      <DeveloperDrawer
        open={drawerOpen}
        detail={episodeDetail}
        episodeTree={episodeTree}
        focusedBeatId={focusedBeatId}
        plan={flightPlan}
        memoryDocs={memoryDocs}
        skills={skills}
        vault={vault}
        runtimeStatus={runtimeStatus}
        criticArtifact={criticArtifact}
        saving={saving}
        onClose={() => setDrawerOpen(false)}
        onRollback={handleRollback}
        onForkBranch={handleForkBranch}
        onLoadTailSkill={handleLoadTailSkill}
        onPlanAction={handlePlanAction}
        onSaveMemory={handleSaveMemory}
        onRunCritic={handleRunCritic}
      />

      {/* Quiet Status Toast */}
      {notice && (
        <div className="fixed right-5 top-14 z-40 rounded-[2px] border border-[rgba(244,241,234,0.20)] bg-slatefilm px-3.5 py-2 text-xs text-ivory">
          {notice}
        </div>
      )}
    </div>
  );
}

import { useRef, useState } from 'react';
import { ArrowRight, Check, RefreshCw, TrendingDown, TrendingUp, Upload } from 'lucide-react';
import { api } from '../api/client';
import type { DomainPackManifest, EpisodeProposal, StyleDnaProfile } from '../types';
import {
  EDITORIAL_STILLS,
  resolveEpisodeCover,
  sanitizeMainStageText,
} from '../utils/editorial';

interface TopicsStageProps {
  packs: DomainPackManifest[];
  activePackId: string;
  proposals: EpisodeProposal[];
  activeEpisodeId: string;
  generating: boolean;
  onSwitchPack: (packId: string) => Promise<void>;
  onRefreshTopics: () => Promise<void>;
  onProposalFeedback: (
    proposal: EpisodeProposal,
    action: 'adopt' | 'mark_viral' | 'mark_flop',
  ) => Promise<void>;
  onFocusProposal: (episodeId: string) => void;
  onEnterScript: (episodeId: string) => void | Promise<void>;
}

const COLOR_TEMP_LABELS: Record<StyleDnaProfile['dominant_color_temp'], string> = {
  warm: '暖调',
  neutral: '中性',
  cool: '冷调',
};

export function TopicsStage({
  packs,
  activePackId,
  proposals,
  activeEpisodeId,
  generating,
  onSwitchPack,
  onRefreshTopics,
  onProposalFeedback,
  onFocusProposal,
  onEnterScript,
}: TopicsStageProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dnaProfile, setDnaProfile] = useState<StyleDnaProfile | null>(null);
  const [dnaLoading, setDnaLoading] = useState<boolean>(false);
  const [dnaError, setDnaError] = useState<string | null>(null);
  const [dnaTopicTitle, setDnaTopicTitle] = useState<string>('');
  const [dnaApplying, setDnaApplying] = useState<boolean>(false);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, string>>({});

  const activePack = packs.find((p) => p.pack_id === activePackId);

  const handleReferenceFile = async (file: File) => {
    if (!file.name.toLowerCase().match(/\.(mp4|mov|m4v)$/)) {
      setDnaError('只支持 MP4 或 MOV 格式的参考视频。');
      return;
    }
    setDnaLoading(true);
    setDnaError(null);
    setDnaProfile(null);
    try {
      const profile = await api.extractStyleDna(file, { pack_id: activePackId });
      setDnaProfile(profile);
    } catch (err) {
      setDnaError(err instanceof Error ? err.message : '参考片拆解失败，请换一条再试。');
    } finally {
      setDnaLoading(false);
    }
  };

  const handleApplyStyleClone = async () => {
    if (!dnaProfile) return;
    const title = dnaTopicTitle.trim();
    if (title.length < 2) {
      setDnaError('先给新选题起个标题，至少 2 个字。');
      return;
    }
    setDnaApplying(true);
    setDnaError(null);
    try {
      const applied = await api.applyStyleDna(dnaProfile.dna_id, {
        topic_title: title,
        pack_id: activePackId,
      });
      await onEnterScript(applied.episode_detail.episode.episode_id);
    } catch (err) {
      setDnaError(err instanceof Error ? err.message : '按这套风格生成新选题失败，请重试。');
    } finally {
      setDnaApplying(false);
    }
  };

  const handleQuickFeedback = async (
    e: React.MouseEvent,
    item: EpisodeProposal,
    action: 'adopt' | 'mark_viral' | 'mark_flop',
    label: string,
  ) => {
    e.stopPropagation();
    setFeedbackMap((prev) => ({ ...prev, [item.episode_id]: label }));
    await onProposalFeedback(item, action);
  };

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-28 pt-5 sm:px-10 sm:pt-7">
      {/* Minimal Human Vertical Domain-Pack Switcher */}
      {packs.length > 0 && (
        <div
          data-testid="domain-pack-switcher"
          className="mb-4 flex flex-wrap items-center justify-between gap-2 hairline-b pb-3"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {packs.map((pack) => {
              const isSelected = pack.pack_id === activePackId;
              const label = pack.short_label || pack.display_name;
              return (
                <button
                  key={pack.pack_id}
                  type="button"
                  data-testid={`pack-tab-${pack.pack_id}`}
                  disabled={generating}
                  onClick={() => onSwitchPack(pack.pack_id)}
                  className={`rounded-[2px] border px-2.5 py-1 text-xs transition-colors ${
                    isSelected
                      ? 'border-[rgba(244,241,234,0.38)] bg-slatehover font-medium text-ivory'
                      : 'border-[rgba(244,241,234,0.10)] bg-transparent text-editorial hover:border-[rgba(244,241,234,0.24)] hover:text-ivory'
                  }`}
                >
                  <span>{label}</span>
                  {pack.status === 'template_ready' && (
                    <span className="ml-1 text-[11px] text-telemetry">· 预设</span>
                  )}
                </button>
              );
            })}
          </div>

          {activePack && (
            <span className="text-xs text-telemetry">
              面向：{activePack.target_audience.split('、').slice(0, 2).join(' · ')}
            </span>
          )}
        </div>
      )}

      {/* Minimal Editorial Heading */}
      <div className="flex flex-wrap items-end justify-between gap-4 hairline-b pb-4">
        <div>
          <h1 className="font-editorial text-3xl font-normal leading-[1.1] text-ivory sm:text-5xl">
            今晚拍哪一条
          </h1>
          <p className="mt-2 text-sm text-editorial">
            挑一条最贴近手头真实单据与客户痛点的切口，或在底部指令条直接说一句今天想拍的业务痛点。
          </p>
        </div>

        <button
          type="button"
          data-testid="refresh-topics-btn"
          disabled={generating}
          onClick={() => onRefreshTopics()}
          className="hairline-interactive inline-flex items-center gap-2 rounded-[2px] bg-slatefilm px-3.5 py-2 text-xs text-editorial hover:text-ivory disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${generating ? 'animate-spin' : ''}`}
            strokeWidth={1.5}
          />
          <span>{generating ? '正在翻找案例库...' : '换一批选题'}</span>
        </button>
      </div>

      {/* Asymmetric 01 / 02 / 03 Cinema Still Rows */}
      <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
        {proposals.map((item, idx) => {
          const isCurrent = item.episode_id === activeEpisodeId;
          const coverUrl = resolveEpisodeCover(item.episode_id, item.cover_image);
          const cleanSource = sanitizeMainStageText(item.source_material);
          const displayCode = String(idx + 1).padStart(2, '0');
          const recordedFeedback = feedbackMap[item.episode_id];

          return (
            <article
              key={item.episode_id}
              data-testid={`topic-proposal-row-${displayCode}`}
              onClick={() => onFocusProposal(item.episode_id)}
              className={`group cursor-pointer py-4 transition-colors duration-200 sm:px-3 sm:py-4 ${
                isCurrent ? 'bg-slatefilm/80' : 'hover:bg-slatefilm/50'
              }`}
            >
              <div className="grid grid-cols-1 gap-5 sm:grid-cols-12 sm:items-center">
                {/* Left: Oversized Serif Index + 9:16 Film Still Thumbnail */}
                <div className="flex items-center gap-4 sm:col-span-3">
                  <div className="flex w-10 shrink-0 items-center gap-2">
                    <span className="font-editorial text-4xl leading-none text-ivory">
                      {displayCode}
                    </span>
                    {isCurrent && (
                      <span
                        className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-vermilion"
                        aria-label="当前选中选题"
                      />
                    )}
                  </div>

                  <div className="relative aspect-[9/16] w-[66px] shrink-0 overflow-hidden border border-[rgba(244,241,234,0.16)] bg-obsidian sm:w-[72px]">
                    <img
                      src={coverUrl}
                      alt={item.title}
                      className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.02]"
                    />
                    <div
                      className="pointer-events-none absolute inset-0"
                      style={{
                        background:
                          'linear-gradient(180deg, rgba(10,10,9,0.22) 0%, rgba(10,10,9,0.55) 100%)',
                      }}
                    />
                  </div>
                </div>

                {/* Middle: Candid Boss Hook, Grounded Basis & Lightweight Feedback */}
                <div className="sm:col-span-7">
                  <div className="flex flex-wrap items-center gap-2.5 text-xs text-editorial">
                    <span>{sanitizeMainStageText(item.angle_tag)}</span>
                    <span className="text-telemetry">·</span>
                    <span>预计 {item.estimated_duration}</span>
                    <span className="text-telemetry">·</span>
                    <span>{item.beat_count} 个镜头</span>
                  </div>

                  <h2 className="font-editorial mt-2 text-2xl font-normal leading-snug text-ivory sm:text-[28px]">
                    {sanitizeMainStageText(item.title)}
                  </h2>

                  <p className="mt-2.5 max-w-2xl text-[14.5px] leading-relaxed text-ivory/80">
                    “{sanitizeMainStageText(item.owner_hook)}”
                  </p>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs text-telemetry" data-testid={`topic-basis-${displayCode}`}>
                      参考：{cleanSource}
                    </p>

                    <div className="flex items-center gap-1.5 text-[11px] text-telemetry">
                      {recordedFeedback ? (
                        <span className="inline-flex items-center gap-1 text-editorial">
                          <Check className="h-3 w-3" strokeWidth={1.5} />
                          <span>已记为{recordedFeedback}</span>
                        </span>
                      ) : (
                        <>
                          <button
                            type="button"
                            data-testid={`feedback-viral-${displayCode}`}
                            onClick={(e) => handleQuickFeedback(e, item, 'mark_viral', '爆了')}
                            className="inline-flex items-center gap-1 rounded-[2px] border border-[rgba(244,241,234,0.10)] px-2 py-0.5 text-telemetry transition-colors hover:border-[rgba(244,241,234,0.26)] hover:text-ivory"
                          >
                            <TrendingUp className="h-2.5 w-2.5" strokeWidth={1.5} />
                            <span>爆了</span>
                          </button>
                          <button
                            type="button"
                            data-testid={`feedback-flop-${displayCode}`}
                            onClick={(e) => handleQuickFeedback(e, item, 'mark_flop', '扑了')}
                            className="inline-flex items-center gap-1 rounded-[2px] border border-[rgba(244,241,234,0.10)] px-2 py-0.5 text-telemetry transition-colors hover:border-[rgba(244,241,234,0.26)] hover:text-ivory"
                          >
                            <TrendingDown className="h-2.5 w-2.5" strokeWidth={1.5} />
                            <span>扑了</span>
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                </div>

                {/* Right: Quiet Select CTA */}
                <div className="flex items-center justify-end sm:col-span-2">
                  <button
                    type="button"
                    data-testid={`select-topic-${displayCode}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      onEnterScript(item.episode_id);
                    }}
                    className={`hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] px-3.5 py-2 text-xs ${
                      isCurrent
                        ? 'border-[rgba(244,241,234,0.34)] bg-slatehover text-ivory'
                        : 'text-editorial group-hover:border-[rgba(244,241,234,0.28)] group-hover:text-ivory'
                    }`}
                  >
                    <span>选这条</span>
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {/* Bottom Reference Film Drop Bar (IMG-04 Darkroom Desk Backdrop) */}
      <div className="mt-5" data-testid="reference-style-clone-slot">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const file = e.dataTransfer.files?.[0];
            if (file) void handleReferenceFile(file);
          }}
          className="relative overflow-hidden border border-dashed border-[rgba(244,241,234,0.20)] bg-slatefilm px-6 py-5 transition-colors hover:border-[rgba(244,241,234,0.36)] sm:px-8 sm:py-5"
        >
          <img
            src={EDITORIAL_STILLS.emptyDesk}
            alt="暗房审片投片台"
            className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-55"
          />
          <div
            className="pointer-events-none absolute inset-0"
            style={{
              background:
                'linear-gradient(90deg, rgba(10,10,9,0.92) 0%, rgba(10,10,9,0.76) 62%, rgba(10,10,9,0.58) 100%)',
            }}
          />

          <div className="relative z-10 flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
            <div className="max-w-2xl">
              <p className="text-sm font-medium text-ivory">
                有想模仿的爆款视频？把 MP4 拖到这里，自动拆它的节奏和写法
              </p>
              <p className="mt-1 text-xs text-editorial">
                提取镜长分布、开场钩子停顿与字幕节奏，换成你自己的真实业务事实。
              </p>
              {dnaLoading && (
                <p
                  data-testid="style-dna-loading"
                  className="mt-3 border-l-2 border-vermilion pl-3 text-xs text-ivory"
                >
                  正在拆解这条参考片的镜头节奏与字幕占比，请稍候。
                </p>
              )}
              {dnaError && (
                <p
                  data-testid="style-dna-error"
                  className="mt-3 border-l-2 border-vermilion pl-3 text-xs text-ivory"
                >
                  {dnaError}
                </p>
              )}
            </div>

            <div className="shrink-0">
              <input
                ref={fileInputRef}
                type="file"
                accept="video/mp4,video/quicktime"
                className="hidden"
                data-testid="style-dna-file-input"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleReferenceFile(file);
                  e.target.value = '';
                }}
              />
              <button
                type="button"
                data-testid="style-dna-pick-btn"
                disabled={dnaLoading}
                onClick={() => fileInputRef.current?.click()}
                className="hairline-interactive inline-flex items-center gap-2 rounded-[2px] bg-obsidian/90 px-4 py-2 text-xs text-ivory disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>{dnaLoading ? '正在拆解参考片' : '选择参考 MP4'}</span>
              </button>
            </div>
          </div>

          {dnaProfile && (
            <div
              data-testid="style-dna-summary"
              className="relative z-10 mt-4 border-t border-[rgba(244,241,234,0.14)] pt-4"
            >
              <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-ivory">
                <span className="text-editorial">
                  节奏配方 · {sanitizeMainStageText(dnaProfile.source_filename)}（全片{' '}
                  {dnaProfile.duration_sec.toFixed(1)} 秒）
                </span>
                <span data-testid="style-dna-shot-count">{dnaProfile.shot_count} 镜</span>
                <span data-testid="style-dna-avg-shot">
                  均镜时长 {dnaProfile.avg_shot_sec.toFixed(1)} 秒
                </span>
                <span data-testid="style-dna-color-temp">
                  色温 {COLOR_TEMP_LABELS[dnaProfile.dominant_color_temp]}
                </span>
                <span data-testid="style-dna-subtitle-ratio">
                  字幕占比 {Math.round(dnaProfile.subtitle_area_ratio * 100)}%
                </span>
              </div>

              <div className="mt-3.5 flex flex-col gap-2.5 sm:flex-row sm:items-center">
                <input
                  type="text"
                  data-testid="style-dna-topic-input"
                  value={dnaTopicTitle}
                  maxLength={120}
                  onChange={(e) => setDnaTopicTitle(e.target.value)}
                  placeholder="给新选题起个标题，至少 2 个字"
                  className="hairline-interactive w-full rounded-[2px] bg-obsidian/90 px-3 py-2 text-xs text-ivory placeholder:text-telemetry focus:outline-none sm:max-w-md"
                />
                <button
                  type="button"
                  data-testid="style-dna-apply-btn"
                  disabled={dnaApplying || dnaTopicTitle.trim().length < 2}
                  onClick={() => void handleApplyStyleClone()}
                  className="hairline-interactive inline-flex shrink-0 items-center justify-center gap-2 rounded-[2px] border-[rgba(244,241,234,0.30)] bg-slatehover px-4 py-2 text-xs text-ivory disabled:opacity-50"
                >
                  <span>{dnaApplying ? '正在按这套节奏写脚本' : '按这套风格写新选题'}</span>
                  <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                </button>
              </div>

              <p className="mt-2 text-[11px] text-telemetry">
                只借镜头长短与停顿节奏，台词会全部换成当前弹药包里的真实业务事实。
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

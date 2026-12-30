import { useRef, useState } from 'react';
import { ArrowRight, Check, RefreshCw, TrendingDown, TrendingUp, Upload } from 'lucide-react';
import type { DomainPackManifest, EpisodeProposal } from '../types';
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
  onEnterScript: (episodeId: string) => void;
}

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
  const [dropNotice, setDropNotice] = useState<string | null>(null);
  const [feedbackMap, setFeedbackMap] = useState<Record<string, string>>({});

  const activePack = packs.find((p) => p.pack_id === activePackId);

  const handleReferenceSelect = (filename: string) => {
    setDropNotice(
      `已收入参考视频「${filename}」—— 镜头长短分布、钩子停顿与写法提取将在逆向克隆工坊自动套用。`,
    );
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
      <div className="mt-5">
        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const file = e.dataTransfer.files?.[0];
            if (file) handleReferenceSelect(file.name);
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
              {dropNotice && (
                <p className="mt-3 border-l-2 border-vermilion pl-3 text-xs text-ivory">
                  {dropNotice}
                </p>
              )}
            </div>

            <div className="shrink-0">
              <input
                ref={fileInputRef}
                type="file"
                accept="video/mp4,video/quicktime"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleReferenceSelect(file.name);
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="hairline-interactive inline-flex items-center gap-2 rounded-[2px] bg-obsidian/90 px-4 py-2 text-xs text-ivory"
              >
                <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>选择参考 MP4</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

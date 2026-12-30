import { useMemo, useRef, useState } from 'react';
import { ArrowRight, RefreshCw, Upload } from 'lucide-react';
import type { EpisodeProposal } from '../types';
import {
  EDITORIAL_STILLS,
  resolveEpisodeCover,
  sanitizeMainStageText,
} from '../utils/editorial';

interface TopicsStageProps {
  proposals: EpisodeProposal[];
  activeEpisodeId: string;
  onFocusProposal: (episodeId: string) => void;
  onEnterScript: (episodeId: string) => void;
  referenceDropTriggerCount?: number;
}

export function TopicsStage({
  proposals,
  activeEpisodeId,
  onFocusProposal,
  onEnterScript,
}: TopicsStageProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [rotationOffset, setRotationOffset] = useState<number>(0);
  const [dropNotice, setDropNotice] = useState<string | null>(null);

  const orderedProposals = useMemo(() => {
    if (proposals.length <= 1 || rotationOffset % proposals.length === 0) {
      return proposals;
    }
    const shift = rotationOffset % proposals.length;
    return [...proposals.slice(shift), ...proposals.slice(0, shift)];
  }, [proposals, rotationOffset]);

  const handleReferenceSelect = (filename: string) => {
    setDropNotice(
      `已收入参考视频「${filename}」—— 镜头长短分布、钩子停顿与写法提取将在逆向克隆工坊自动套用。`,
    );
  };

  return (
    <section className="mx-auto max-w-[1320px] px-5 pb-28 pt-5 sm:px-10 sm:pt-7">
      {/* Minimal Editorial Heading */}
      <div className="flex flex-wrap items-end justify-between gap-4 hairline-b pb-4">
        <div>
          <h1 className="font-editorial text-3xl font-normal leading-[1.1] text-ivory sm:text-5xl">
            今晚拍哪一条
          </h1>
          <p className="mt-2 text-sm text-editorial">
            挑一条最贴近手头真实单据与客户痛点的切口，直接进脚本改老板口播。
          </p>
        </div>

        <button
          type="button"
          onClick={() => setRotationOffset((n) => n + 1)}
          className="hairline-interactive inline-flex items-center gap-2 rounded-[2px] bg-slatefilm px-3.5 py-2 text-xs text-editorial hover:text-ivory"
        >
          <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.5} />
          <span>换一批选题</span>
        </button>
      </div>

      {/* Asymmetric 01 / 02 / 03 Cinema Still Rows */}
      <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
        {orderedProposals.map((item, idx) => {
          const isCurrent = item.episode_id === activeEpisodeId;
          const coverUrl = resolveEpisodeCover(item.episode_id, item.cover_image);
          const cleanSource = sanitizeMainStageText(item.source_material);
          const displayCode = String(idx + 1).padStart(2, '0');

          return (
            <article
              key={item.episode_id}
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

                {/* Middle: Candid Boss Hook & Case Basis */}
                <div className="sm:col-span-7">
                  <div className="flex flex-wrap items-center gap-2.5 text-xs text-editorial">
                    <span>{item.angle_tag}</span>
                    <span className="text-telemetry">·</span>
                    <span>预计 {item.estimated_duration}</span>
                    <span className="text-telemetry">·</span>
                    <span>{item.beat_count} 个镜头</span>
                  </div>

                  <h2 className="font-editorial mt-2 text-2xl font-normal leading-snug text-ivory sm:text-[28px]">
                    {item.title}
                  </h2>

                  <p className="mt-2.5 max-w-2xl text-[14.5px] leading-relaxed text-ivory/80">
                    “{item.owner_hook}”
                  </p>

                  <p className="mt-3 text-xs text-telemetry">参考依据：{cleanSource}</p>
                </div>

                {/* Right: Quiet Select CTA */}
                <div className="flex items-center justify-end sm:col-span-2">
                  <button
                    type="button"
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

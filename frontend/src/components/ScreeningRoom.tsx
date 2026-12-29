import { useRef, useState } from 'react';
import { ArrowUpRight, Film, Upload } from 'lucide-react';
import type { EpisodeProposal } from '../types';

interface ScreeningRoomProps {
  proposals: EpisodeProposal[];
  activeEpisodeId: string;
  onSelectEpisode: (episodeId: string) => void;
}

export function ScreeningRoom({
  proposals,
  activeEpisodeId,
  onSelectEpisode,
}: ScreeningRoomProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dropNotice, setDropNotice] = useState<string | null>(null);

  const handleReferenceSelect = (filename: string) => {
    setDropNotice(
      `已登记参考片「${filename}」—— 对标 MP4 镜头节奏与字号基因逆向提取将于 v0.3.0 开放，当前保留为投片槽占位。`,
    );
  };

  return (
    <section className="mx-auto max-w-[1360px] px-5 pb-20 pt-10 sm:px-10 sm:pt-14">
      {/* Editorial Masthead */}
      <div className="hairline-b pb-8 sm:pb-10">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="telemetry-label text-[11px] text-editorial">
            SCREENING ROOM · ACTIVE SLATES ({String(proposals.length).padStart(2, '0')})
          </p>
          <p className="telemetry-label text-[11px] text-telemetry">
            SAMPLE SLATES · ZERO PRIVATE DATA
          </p>
        </div>
        <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-8">
            <h1 className="font-editorial text-4xl font-normal leading-[1.06] text-ivory sm:text-6xl">
              今晚排片提案
              <span className="ml-3 block text-2xl italic text-editorial sm:inline sm:text-4xl">
                Tonight&apos;s Slates
              </span>
            </h1>
          </div>
          <div className="lg:col-span-4 lg:text-right">
            <p className="text-sm leading-relaxed text-editorial">
              每条提案均按 <span className="font-mono text-xs text-ivory">PILOT_SOUL.md</span>{' '}
              纯老板大白话底线起稿，点击任意片单进入 9:16 导演审片监视器。
            </p>
          </div>
        </div>
      </div>

      {/* Asymmetric Numbered Editorial List (01 / 02 / 03) */}
      <div className="divide-y divide-[rgba(244,241,234,0.10)] hairline-b">
        {proposals.map((item) => {
          const isCurrent = item.episode_id === activeEpisodeId;
          return (
            <article
              key={item.episode_id}
              onClick={() => onSelectEpisode(item.episode_id)}
              className="group cursor-pointer py-7 transition-colors duration-200 hover:bg-slatefilm sm:px-4 sm:py-9"
            >
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-12 lg:items-start">
                {/* Oversized Serif Index */}
                <div className="flex items-baseline justify-between lg:col-span-2 lg:block">
                  <div className="flex items-center gap-2.5">
                    <span className="font-editorial text-4xl leading-none text-ivory sm:text-5xl">
                      {item.index_code}
                    </span>
                    {isCurrent && (
                      <span
                        className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion"
                        title="Current Loaded Slate"
                      />
                    )}
                  </div>
                  <p className="telemetry-label mt-2 text-[10px] text-telemetry">
                    {item.is_sample_slate ? 'SAMPLE SLATE' : 'LIVE SLATE'}
                  </p>
                </div>

                {/* Title & Candid Boss Hook */}
                <div className="lg:col-span-7">
                  <p className="telemetry-label text-[10px] text-editorial">{item.angle_tag}</p>
                  <h2 className="font-editorial mt-2 text-2xl font-normal leading-snug text-ivory transition-colors group-hover:text-ivory sm:text-3xl">
                    {item.title}
                  </h2>
                  <p className="mt-3 max-w-2xl text-sm leading-relaxed text-editorial">
                    “{item.owner_hook}”
                  </p>
                  <p className="telemetry-label mt-4 text-[10px] text-telemetry">
                    SOURCE · {item.source_material}
                  </p>
                </div>

                {/* Telemetry & Quiet Action */}
                <div className="flex items-center justify-between gap-4 border-t border-[rgba(244,241,234,0.08)] pt-4 lg:col-span-3 lg:flex-col lg:items-end lg:justify-between lg:border-t-0 lg:pt-0">
                  <div className="flex flex-col gap-1 lg:items-end">
                    <span className="telemetry-label whitespace-nowrap text-xs text-ivory">
                      {item.estimated_duration} · 30FPS
                    </span>
                    <span className="telemetry-label whitespace-nowrap text-[10px] text-telemetry">
                      {String(item.beat_count).padStart(2, '0')} BEATS · 9:16
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectEpisode(item.episode_id);
                    }}
                    className="hairline-interactive inline-flex shrink-0 items-center gap-2 whitespace-nowrap px-3.5 py-2 text-[11px] font-mono uppercase tracking-[0.08em] text-editorial group-hover:border-[rgba(244,241,234,0.28)] group-hover:text-ivory"
                  >
                    <span>OPEN MONITOR</span>
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.5} />
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {/* Bottom Architectural Reference Film Drop Slot (v0.3 Standby) */}
      <div className="mt-12 sm:mt-16">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <span className="telemetry-label text-[10px] text-editorial">
            REFERENCE FILM BENCHMARK · STYLE DNA SLOT
          </span>
          <span className="telemetry-label text-[10px] text-telemetry">
            V0.3.0 PIPELINE · STANDBY
          </span>
        </div>

        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            const file = e.dataTransfer.files?.[0];
            if (file) handleReferenceSelect(file.name);
          }}
          className="relative border border-dashed border-[rgba(244,241,234,0.16)] bg-slatefilm/60 px-6 py-9 transition-colors hover:border-[rgba(244,241,234,0.32)] sm:px-10 sm:py-11"
        >
          {/* Corner crosshairs */}
          <span className="pointer-events-none absolute left-2.5 top-2 font-mono text-xs text-telemetry">+</span>
          <span className="pointer-events-none absolute right-2.5 top-2 font-mono text-xs text-telemetry">+</span>
          <span className="pointer-events-none absolute bottom-2 left-2.5 font-mono text-xs text-telemetry">+</span>
          <span className="pointer-events-none absolute bottom-2 right-2.5 font-mono text-xs text-telemetry">+</span>

          <div className="flex flex-col items-start justify-between gap-6 sm:flex-row sm:items-center">
            <div className="flex items-start gap-4">
              <div className="hairline-all flex h-10 w-10 shrink-0 items-center justify-center bg-obsidian text-editorial">
                <Film className="h-4 w-4" strokeWidth={1.5} />
              </div>
              <div>
                <h3 className="font-editorial text-2xl text-ivory">
                  Drop Reference Film to Extract Style DNA
                </h3>
                <p className="mt-1.5 text-xs leading-relaxed text-editorial">
                  拖入任意对标短视频 MP4，自动逆向提取钩子时长、停顿分布、字号占屏比与色温档案（v0.3.0 正式启用）。
                </p>
                {dropNotice && (
                  <p className="mt-3 border-l-2 border-vermilion pl-3 text-xs text-ivory">
                    {dropNotice}
                  </p>
                )}
              </div>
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
                className="hairline-interactive inline-flex items-center gap-2 bg-obsidian px-4 py-2.5 font-mono text-[11px] uppercase tracking-[0.08em] text-editorial hover:text-ivory"
              >
                <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
                <span>SELECT MP4</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

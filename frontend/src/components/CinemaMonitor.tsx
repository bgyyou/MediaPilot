import type { Beat, BeatVariant } from '../types';

interface CinemaMonitorProps {
  beat: Beat;
  totalBeats: number;
  fps: number;
  onSelectVariant: (variantId: string) => void;
  saving: boolean;
}

function CornerCrosshairs() {
  return (
    <>
      <svg
        className="pointer-events-none absolute left-2.5 top-2.5 h-2.5 w-2.5 text-ivory/35"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute right-2.5 top-2.5 h-2.5 w-2.5 text-ivory/35"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute bottom-10 left-2.5 h-2.5 w-2.5 text-ivory/35"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
      <svg
        className="pointer-events-none absolute bottom-10 right-2.5 h-2.5 w-2.5 text-ivory/35"
        viewBox="0 0 12 12"
        aria-hidden="true"
      >
        <path d="M6 0V12M0 6H12" stroke="currentColor" strokeWidth="1" />
      </svg>
    </>
  );
}

function MotifArtwork({ variant, beat }: { variant: BeatVariant; beat: Beat }) {
  switch (variant.visual_motif) {
    case 'ledger_diff':
      return (
        <div className="w-full space-y-5 px-6">
          <div className="border-y border-[rgba(244,241,234,0.14)] py-3 font-mono text-[10px] tracking-[0.1em] text-editorial">
            <div className="flex justify-between py-1">
              <span>PACKING LIST #402</span>
              <span className="text-ivory">620 CTN</span>
            </div>
            <div className="flex justify-between py-1">
              <span>GATE RECEIPT</span>
              <span className="text-ivory">572 CTN</span>
            </div>
            <div className="mt-1 flex justify-between border-t border-[rgba(244,241,234,0.10)] pt-1.5">
              <span className="text-vermilion">DISCREPANCY</span>
              <span className="text-vermilion">-48 CTN / 2 PALLETS</span>
            </div>
          </div>
          <div className="text-left">
            <p className="font-editorial text-4xl leading-[1.08] text-ivory">
              {variant.headline_overlay}
            </p>
            <p className="telemetry-label mt-3 text-[9px] text-editorial">{variant.sub_caption}</p>
          </div>
        </div>
      );

    case 'split_invoice':
      return (
        <div className="w-full px-5">
          <div className="grid grid-cols-3 divide-x divide-[rgba(244,241,234,0.12)] border border-[rgba(244,241,234,0.12)] bg-slatefilm/70">
            <div className="p-2.5">
              <p className="telemetry-label text-[8px] text-telemetry">FACTORY</p>
              <p className="mt-2 font-mono text-sm text-ivory">620</p>
              <p className="mt-1 font-mono text-[8px] text-editorial">HAND SLIP</p>
            </div>
            <div className="p-2.5">
              <p className="telemetry-label text-[8px] text-telemetry">PORT</p>
              <p className="mt-2 font-mono text-sm text-ivory">572</p>
              <p className="mt-1 font-mono text-[8px] text-editorial">BILL OF LADING</p>
            </div>
            <div className="p-2.5">
              <p className="telemetry-label text-[8px] text-vermilion">DELTA</p>
              <p className="mt-2 font-mono text-sm text-vermilion">+48</p>
              <p className="mt-1 font-mono text-[8px] text-editorial">UNSYNCED</p>
            </div>
          </div>
          <div className="mt-7 text-center">
            <p className="font-editorial text-4xl leading-[1.08] text-ivory">
              {variant.headline_overlay}
            </p>
            <p className="telemetry-label mt-3 text-[9px] text-editorial">{variant.sub_caption}</p>
          </div>
        </div>
      );

    case 'macro_stamp':
      return (
        <div className="w-full px-6 text-center">
          <div className="mx-auto inline-block border border-[rgba(244,241,234,0.22)] px-4 py-1.5">
            <span className="telemetry-label text-[9px] text-ivory">
              AUDIT LOCK · {beat.timecode}
            </span>
          </div>
          <p className="font-editorial mt-7 text-4xl leading-[1.08] text-ivory">
            {variant.headline_overlay}
          </p>
          <div className="mx-auto my-5 h-px w-14 bg-vermilion" />
          <p className="telemetry-label text-[9px] text-editorial">{variant.sub_caption}</p>
        </div>
      );

    case 'receipt_proof':
      return (
        <div className="w-full px-6">
          <div className="border-l border-[rgba(244,241,234,0.18)] pl-4 font-mono text-[10px] leading-6 text-editorial">
            <p>00:48 AM · INV-2041 · OK</p>
            <p>00:56 AM · INV-2042 · OK</p>
            <p className="text-ivory">
              01:14 AM · INV-2043 · <span className="text-vermilion">MISMATCH</span>
            </p>
            <p>01:22 AM · INV-2044 · PENDING</p>
          </div>
          <p className="font-editorial mt-7 text-4xl leading-[1.08] text-ivory">
            {variant.headline_overlay}
          </p>
          <p className="telemetry-label mt-3 text-[9px] text-editorial">{variant.sub_caption}</p>
        </div>
      );

    case 'quiet_slate':
    default:
      return (
        <div className="w-full px-7 text-left">
          <p className="telemetry-label text-[9px] text-telemetry">
            SCENE {String(beat.scene_index).padStart(2, '0')} · STILL FRAME
          </p>
          <p className="font-editorial mt-4 text-4xl leading-[1.1] text-ivory">
            {variant.headline_overlay}
          </p>
          <div className="mt-5 h-px w-12 bg-[rgba(244,241,234,0.22)]" />
          <p className="telemetry-label mt-3 text-[9px] text-editorial">{variant.sub_caption}</p>
        </div>
      );
  }
}

export function CinemaMonitor({
  beat,
  totalBeats,
  fps,
  onSelectVariant,
  saving,
}: CinemaMonitorProps) {
  const activeVariant =
    beat.variants.find((v) => v.variant_id === beat.active_variant_id) ?? beat.variants[0];

  return (
    <div className="lg:sticky lg:top-20">
      <div className="mb-2.5 flex items-center justify-between">
        <span className="telemetry-label text-[10px] text-editorial">
          9:16 CINEMA MONITOR
        </span>
        <span className="telemetry-label text-[10px] text-telemetry">
          {beat.framing_label}
        </span>
      </div>

      {/* True 9:16 Matte Slate Monitor Frame */}
      <div className="mx-auto w-full max-w-[340px] border border-[rgba(244,241,234,0.16)] bg-slatefilm p-2 sm:max-w-[360px]">
        <div className="relative flex aspect-[9/16] w-full flex-col justify-between overflow-hidden border border-[rgba(244,241,234,0.10)] bg-obsidian">
          <CornerCrosshairs />

          {/* Top Telemetry Strip */}
          <div className="z-10 flex items-center justify-between gap-2 px-7 pt-6">
            <span className="telemetry-label text-[9px] text-ivory/85">
              SCENE {String(beat.scene_index).padStart(2, '0')} / {String(totalBeats).padStart(2, '0')} · {beat.timecode}
            </span>
            <span className="telemetry-label text-[9px] text-telemetry">
              {fps}FPS · {beat.lufs_target.toFixed(1)} LUFS
            </span>
          </div>

          {/* Full-Bleed Visual Composition Stage */}
          <div className="z-10 my-auto flex flex-col items-center justify-center py-6">
            {activeVariant && <MotifArtwork variant={activeVariant} beat={beat} />}
          </div>

          {/* Lower Third Spoken Subtitle & Breath Cue */}
          <div className="z-10 px-5 pb-3">
            <p className="border-l border-[rgba(244,241,234,0.22)] pl-3 text-[12px] leading-relaxed text-ivory/90">
              {beat.spoken_text}
            </p>
            {beat.pause_cues.length > 0 && (
              <div className="mt-2.5 flex flex-wrap gap-2 pl-3">
                {beat.pause_cues.map((cue, idx) => (
                  <span
                    key={`${cue.kind}-${idx}`}
                    className="telemetry-label border border-[rgba(244,241,234,0.14)] px-1.5 py-0.5 text-[8px] text-editorial"
                  >
                    {cue.kind} {cue.seconds.toFixed(1)}S
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* Monitor Bottom Bezel Bar */}
          <div className="z-10 flex items-center justify-between border-t border-[rgba(244,241,234,0.10)] bg-slatefilm/95 px-4 py-2">
            <div className="flex items-center gap-2">
              <span className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion" />
              <span className="telemetry-label text-[9px] text-ivory">REC · 9:16 SAFE</span>
            </div>
            <span className="telemetry-label truncate pl-3 text-[9px] text-telemetry">
              {activeVariant?.camera_note ?? '50MM STATIC'}
            </span>
          </div>
        </div>
      </div>

      {/* Single-Beat Variant Fork Switcher */}
      <div className="mx-auto mt-4 w-full max-w-[340px] sm:max-w-[360px]">
        <div className="mb-2 flex items-center justify-between">
          <span className="telemetry-label text-[10px] text-telemetry">
            SHOT VARIANT FORKS ({String(beat.variants.length).padStart(2, '0')})
          </span>
          <span className="telemetry-label text-[10px] text-telemetry">
            {saving ? 'COMMITTING...' : 'SINGLE-BEAT BRANCH'}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2">
          {beat.variants.map((variant) => {
            const isActive = variant.variant_id === beat.active_variant_id;
            return (
              <button
                key={variant.variant_id}
                type="button"
                disabled={saving}
                onClick={() => {
                  if (!isActive) onSelectVariant(variant.variant_id);
                }}
                className={`flex items-start justify-between border px-3.5 py-2.5 text-left transition-colors ${
                  isActive
                    ? 'border-[rgba(244,241,234,0.32)] bg-slatefilm text-ivory'
                    : 'border-[rgba(244,241,234,0.10)] bg-obsidian text-editorial hover:border-[rgba(244,241,234,0.22)] hover:text-ivory'
                }`}
              >
                <div className="min-w-0 pr-3">
                  <div className="flex items-center gap-2">
                    {isActive && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-vermilion" />}
                    <span className="text-xs font-medium">{variant.label}</span>
                  </div>
                  <p className="mt-1 text-[11px] leading-snug text-editorial">
                    {variant.composition}
                  </p>
                </div>
                <span className="telemetry-label shrink-0 text-[9px] text-telemetry">
                  {isActive ? 'ACTIVE' : 'SWITCH'}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

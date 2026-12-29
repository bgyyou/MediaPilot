import { useEffect, useRef, useState } from 'react';
import { Send, X } from 'lucide-react';
import type {
  FocusContext,
  IntentConfirmSpec,
  IntentForkOption,
  StageName,
} from '../types';
import { formatMmSs } from '../utils/editorial';

export interface Tier1UndoBanner {
  summary: string;
  undoRevNumber: number;
  beatId: string | null;
}

interface PilotBarProps {
  activeStage: StageName;
  activeProposalIndex: string;
  focusedSceneIndex: number;
  focus: FocusContext;
  busy: boolean;
  focusInputSignal: number;
  tier1Undo: Tier1UndoBanner | null;
  tier2Forks: { beatId: string | null; summary: string; options: IntentForkOption[] } | null;
  tier3Confirm: IntentConfirmSpec | null;
  tier3ProgressStep: string | null;
  onClearSelectedText: () => void;
  onSubmitUtterance: (utterance: string) => Promise<void>;
  onUndoTier1: (banner: Tier1UndoBanner) => Promise<void>;
  onDismissTier1: () => void;
  onApplyFork: (beatId: string | null, option: IntentForkOption) => Promise<void>;
  onDismissForks: () => void;
  onConfirmTier3: (spec: IntentConfirmSpec) => Promise<void>;
  onCancelTier3: () => void;
}

const PLACEHOLDERS: Record<StageName, string> = {
  topics: '说一句想拍的业务痛点，或针对当前选题下指令...',
  script: '说一句想怎么改，比如“这句换老板大白话”或“给我三个开头方案”...',
  voice: '调整单句语气与停顿，比如“这句语气略带无奈”或“结尾加静默”...',
  visual: '说一句想换的画面，比如“这里换成真录屏”或“给我三个画面方案”...',
  reel: '停在任意一秒直接微调，比如“把这句改短一半”或“重录这一镜真机操作”...',
};

export function PilotBar({
  activeStage,
  activeProposalIndex,
  focusedSceneIndex,
  focus,
  busy,
  focusInputSignal,
  tier1Undo,
  tier2Forks,
  tier3Confirm,
  tier3ProgressStep,
  onClearSelectedText,
  onSubmitUtterance,
  onUndoTier1,
  onDismissTier1,
  onApplyFork,
  onDismissForks,
  onConfirmTier3,
  onCancelTier3,
}: PilotBarProps) {
  const [utterance, setUtterance] = useState<string>('');
  const [hoverUndo, setHoverUndo] = useState<boolean>(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (focusInputSignal > 0) {
      inputRef.current?.focus();
    }
  }, [focusInputSignal]);

  // Tier 1 undo bar auto-fades after 4 seconds unless hovered
  useEffect(() => {
    if (!tier1Undo || hoverUndo) return;
    const timer = window.setTimeout(() => {
      onDismissTier1();
    }, 4000);
    return () => window.clearTimeout(timer);
  }, [tier1Undo, hoverUndo, onDismissTier1]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = utterance.trim();
    if (!trimmed || busy) return;
    setUtterance('');
    await onSubmitUtterance(trimmed);
  };

  const selectedLen = focus.selected_text ? focus.selected_text.length : 0;
  const focusLabel =
    selectedLen > 0
      ? `已选中 ${selectedLen} 字`
      : activeStage === 'topics'
        ? `选题 ${activeProposalIndex}`
        : `第 ${String(focusedSceneIndex).padStart(2, '0')} 镜 · ${formatMmSs(focus.playback_sec ?? 0)}`;

  return (
    <div
      data-testid="pilot-bar-dock"
      className="pointer-events-none fixed inset-x-0 bottom-4 z-30 mx-auto max-w-[780px] px-4 sm:px-6"
    >
      <div className="pointer-events-auto space-y-2">
        {/* Tier 1: Minimal 1-Line Silent Edit Undo Strip */}
        {tier1Undo && !tier2Forks && !tier3Confirm && !tier3ProgressStep && (
          <div
            data-testid="tier1-undo-strip"
            onMouseEnter={() => setHoverUndo(true)}
            onMouseLeave={() => setHoverUndo(false)}
            className="flex items-center justify-between gap-3 rounded-[2px] border border-[rgba(244,241,234,0.18)] bg-slatehover px-3.5 py-2 text-xs text-ivory"
          >
            <span className="truncate">{tier1Undo.summary}</span>
            <div className="flex shrink-0 items-center gap-3">
              <button
                type="button"
                onClick={() => onUndoTier1(tier1Undo)}
                className="font-medium text-ivory underline underline-offset-4 hover:text-ivory/80"
              >
                撤销
              </button>
              <button
                type="button"
                aria-label="关闭提示"
                onClick={onDismissTier1}
                className="text-telemetry hover:text-ivory"
              >
                <X className="h-3.5 w-3.5" strokeWidth={1.5} />
              </button>
            </div>
          </div>
        )}

        {/* Tier 2: 2-3 Horizontal Minimalist Fork Cards */}
        {tier2Forks && (
          <div
            data-testid="tier2-fork-cards"
            className="rounded-[2px] border border-[rgba(244,241,234,0.20)] bg-slatefilm p-3"
          >
            <div className="mb-2.5 flex items-center justify-between gap-2 text-xs">
              <span className="text-editorial">{tier2Forks.summary}</span>
              <button
                type="button"
                onClick={onDismissForks}
                className="shrink-0 text-telemetry hover:text-ivory"
              >
                都不要
              </button>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              {tier2Forks.options.map((opt) => (
                <button
                  key={opt.option_id}
                  type="button"
                  disabled={busy}
                  onClick={() => onApplyFork(tier2Forks.beatId, opt)}
                  className="hairline-interactive flex flex-col justify-between rounded-[2px] bg-slatehover p-2.5 text-left"
                >
                  {opt.thumbnail_url && (
                    <div className="mb-2 aspect-[16/9] w-full overflow-hidden border border-[rgba(244,241,234,0.12)] bg-obsidian">
                      <img
                        src={opt.thumbnail_url}
                        alt={opt.title}
                        className="h-full w-full object-cover opacity-80"
                      />
                    </div>
                  )}
                  <div>
                    <p className="text-xs font-medium text-ivory">{opt.title}</p>
                    <p className="mt-1.5 line-clamp-3 text-[11.5px] leading-relaxed text-editorial">
                      {opt.preview_text}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Tier 3: 1-Sentence Vermilion-Bordered Confirmation Bar or 1px Progress Strip */}
        {(tier3Confirm || tier3ProgressStep) && (
          <div
            data-testid="tier3-confirm-strip"
            className="rounded-[2px] border border-[rgba(244,241,234,0.18)] border-l-2 border-l-vermilion bg-slatehover px-3.5 py-2.5 text-xs"
          >
            {tier3ProgressStep ? (
              <div className="space-y-2">
                <div className="flex items-center justify-between text-ivory">
                  <span>{tier3ProgressStep}</span>
                  <span className="timecode-mono text-[11px] text-editorial">执行中</span>
                </div>
                <div className="h-px w-full bg-[rgba(244,241,234,0.14)]">
                  <div className="h-px w-3/4 bg-ivory transition-all duration-200" />
                </div>
              </div>
            ) : (
              tier3Confirm && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-ivory">{tier3Confirm.message}</span>
                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onConfirmTier3(tier3Confirm)}
                      className="hairline-interactive rounded-[2px] bg-obsidian px-3 py-1 text-xs font-medium text-ivory"
                    >
                      继续
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={onCancelTier3}
                      className="px-2 py-1 text-xs text-editorial hover:text-ivory"
                    >
                      取消
                    </button>
                  </div>
                </div>
              )
            )}
          </div>
        )}

        {/* Floating Pilot Bar Input Row */}
        <form
          onSubmit={handleSubmit}
          className="flex items-center gap-2 rounded-[2px] border border-[rgba(244,241,234,0.22)] bg-slatefilm px-2.5 py-2"
        >
          {/* Implicit Visual Focus Badge */}
          <div
            data-testid="pilot-focus-badge"
            className="flex shrink-0 items-center gap-1.5 rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-slatehover px-2.5 py-1 text-xs text-ivory"
          >
            <span className="timecode-mono">{focusLabel}</span>
            {selectedLen > 0 && (
              <button
                type="button"
                aria-label="清除划词焦点"
                onClick={onClearSelectedText}
                className="text-telemetry hover:text-ivory"
              >
                <X className="h-3 w-3" strokeWidth={1.5} />
              </button>
            )}
          </div>

          <input
            ref={inputRef}
            data-testid="pilot-bar-input"
            type="text"
            value={utterance}
            onChange={(e) => setUtterance(e.target.value)}
            placeholder={PLACEHOLDERS[activeStage]}
            className="min-w-0 flex-1 bg-transparent px-1.5 py-1 text-xs text-ivory placeholder:text-telemetry focus:outline-none sm:text-[13px]"
          />

          <button
            type="submit"
            data-testid="pilot-bar-submit"
            disabled={busy || !utterance.trim()}
            className="hairline-interactive inline-flex shrink-0 items-center gap-1.5 rounded-[2px] bg-slatehover px-3 py-1.5 text-xs text-ivory disabled:opacity-40"
          >
            {busy && <span className="inline-block h-1.5 w-1.5 rounded-full bg-vermilion" />}
            <span>发送</span>
            <Send className="h-3 w-3" strokeWidth={1.5} />
          </button>
        </form>
      </div>
    </div>
  );
}

import { useEffect, useState } from 'react';
import { Save, X } from 'lucide-react';
import type { MemoryDocument, MemoryTier, VaultResponse } from '../types';
import { sanitizeMainStageText } from '../utils/editorial';

interface CreativeSettingsModalProps {
  open: boolean;
  memoryDocs: MemoryDocument[];
  vault: VaultResponse | null;
  saving: boolean;
  onClose: () => void;
  onSaveMemory: (tier: MemoryTier, content: string) => Promise<void>;
}

type SettingsTab = 'voice_style' | 'visual_taste' | 'case_library';

export function CreativeSettingsModal({
  open,
  memoryDocs,
  vault,
  saving,
  onClose,
  onSaveMemory,
}: CreativeSettingsModalProps) {
  const [tab, setTab] = useState<SettingsTab>('voice_style');
  const activeTier: MemoryTier = tab === 'visual_taste' ? 'taste' : 'soul';
  const activeDoc = memoryDocs.find((d) => d.tier === activeTier);
  const [draft, setDraft] = useState<string>(activeDoc?.content ?? '');

  useEffect(() => {
    if (activeDoc) {
      setDraft(activeDoc.content);
    }
  }, [activeDoc?.tier, activeDoc?.content, open]);

  if (!open) return null;

  const isDirty = activeDoc ? draft !== activeDoc.content : false;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="创作设定"
      className="fixed inset-0 z-40 flex items-center justify-center bg-obsidian/80 px-4 py-8"
    >
      <div className="flex max-h-[82vh] w-full max-w-[720px] flex-col border border-[rgba(244,241,234,0.20)] bg-slatefilm">
        {/* Header */}
        <div className="flex items-center justify-between hairline-b px-5 py-3.5">
          <div className="flex items-center gap-5">
            <h2 className="font-editorial text-2xl text-ivory">创作设定</h2>
            <div className="flex items-center gap-1.5 text-xs">
              {(
                [
                  ['voice_style', '说话风格'],
                  ['visual_taste', '画面偏好'],
                  ['case_library', '我的素材库'],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setTab(id)}
                  className={`rounded-[2px] border px-2.5 py-1 transition-colors ${
                    tab === id
                      ? 'border-[rgba(244,241,234,0.34)] bg-slatehover text-ivory'
                      : 'border-transparent text-editorial hover:text-ivory'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            aria-label="关闭创作设定"
            onClick={onClose}
            className="text-editorial hover:text-ivory"
          >
            <X className="h-4 w-4" strokeWidth={1.5} />
          </button>
        </div>

        {/* Body */}
        <div className="overflow-y-auto p-5">
          {tab !== 'case_library' ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-editorial">
                <span>
                  {tab === 'voice_style'
                    ? '约定创作者日常口吻、禁用套话与事实红线，后续改稿会自动遵守。'
                    : '约定画面影调、字幕留白与开场镜头节奏。'}
                </span>
                <button
                  type="button"
                  disabled={saving || !isDirty || !activeDoc}
                  onClick={() => activeDoc && onSaveMemory(activeDoc.tier, draft)}
                  className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-slatehover px-3 py-1.5 text-xs text-ivory disabled:opacity-40"
                >
                  <Save className="h-3.5 w-3.5" strokeWidth={1.5} />
                  <span>{saving ? '保存中...' : '保存设定'}</span>
                </button>
              </div>

              <textarea
                rows={14}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                className="w-full rounded-[2px] border border-[rgba(244,241,234,0.16)] bg-obsidian p-4 text-xs leading-relaxed text-ivory focus:border-[rgba(244,241,234,0.36)] focus:outline-none"
              />
            </div>
          ) : (
            <div className="space-y-6">
              <div>
                <h3 className="mb-3 text-xs font-medium text-ivory">真实案例与原话依据</h3>
                <div className="divide-y divide-[rgba(244,241,234,0.10)] border-y border-[rgba(244,241,234,0.12)]">
                  {(vault?.ammo_lattice ?? []).map((item) => (
                    <div key={item.trace_ref} className="py-3">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-ivory">
                          {sanitizeMainStageText(item.label)}
                        </span>
                        <span className="text-telemetry">
                          {sanitizeMainStageText(item.trace_ref)}
                        </span>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-editorial">
                        {sanitizeMainStageText(item.excerpt)}
                      </p>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="mb-3 text-xs font-medium text-ivory">画面与节奏配方</h3>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {(vault?.style_dna_packs ?? []).map((pack) => (
                    <div
                      key={pack.dna_id}
                      className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3.5 text-xs"
                    >
                      <p className="font-medium text-ivory">{pack.name}</p>
                      <p className="mt-1.5 text-editorial">
                        平均镜长 {pack.avg_shot_sec.toFixed(1)} 秒
                      </p>
                      <p className="mt-1 text-telemetry">
                        {sanitizeMainStageText(pack.typography_note)}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

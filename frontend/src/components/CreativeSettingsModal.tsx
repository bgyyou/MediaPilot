import { useEffect, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Download,
  Plus,
  Save,
  TrendingDown,
  TrendingUp,
  Upload,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  DomainPackBundle,
  DomainPackManifest,
  KnowledgeCategory,
  MemoryDocument,
  MemoryTier,
  ParentDocument,
  PlatformChannelStatus,
  TargetPlatform,
} from '../types';
import { sanitizeMainStageText } from '../utils/editorial';

interface CreativeSettingsModalProps {
  open: boolean;
  packs: DomainPackManifest[];
  activePackId: string;
  channels: PlatformChannelStatus[];
  memoryDocs: MemoryDocument[];
  saving: boolean;
  onClose: () => void;
  onSwitchPack: (packId: string) => Promise<void>;
  onPacksChanged: () => Promise<void>;
  onSaveMemory: (tier: MemoryTier, content: string) => Promise<void>;
  onNotice: (msg: string) => void;
}

type SettingsTab = 'case_library' | 'voice_style' | 'visual_taste';

const AMMO_TABS: Array<{
  id: KnowledgeCategory;
  label: string;
  hint: string;
  placeholderTitle: string;
  placeholderBody: string;
}> = [
  {
    id: 'viral_scripts',
    label: '爆款参考',
    hint: '整篇保留 350–500+ 字高转化逐字稿，绝不切碎，只借起承转合骨架不抄原词。',
    placeholderTitle: '标题，如：宁波模具厂海运杂费出货前核对实录',
    placeholderBody: '粘贴整篇完整短视频逐字稿（原样完整保存、自动查重、零切片截断）...',
  },
  {
    id: 'boss_quotes',
    label: '老板原话',
    hint: '收录客户现场访谈、车间吐槽与评论区真实口语，防止写稿退化成书面套话。',
    placeholderTitle: '标题，如：五金厂老板谈老核价员请假不敢接急单',
    placeholderBody: '粘贴老板或一线业务原话...',
  },
  {
    id: 'delivery_ledger',
    label: '交付账本',
    hint: '锁定自身产品真实交付耗时、验证数字与明确不能承诺的能力边界。',
    placeholderTitle: '标题，如：多源装箱单与货代水单预核对边界',
    placeholderBody: '写明产品交付范围、已验证真实提效范围，以及明确不承诺的硬边界...',
  },
  {
    id: 'risk_blacklist',
    label: '禁用红线',
    hint: '《广告法》极限词、平台站外硬导流词与行业违规承诺，审片与生稿时自动拦截。',
    placeholderTitle: '标题，如：严禁保底回本与站外导流话术',
    placeholderBody: '写明禁用词句与拦截原因（多个禁用词可在下方标签栏用逗号隔开）...',
  },
  {
    id: 'visual_rhythm_dna',
    label: '视觉配方',
    hint: '沉淀平均镜长、停顿气口分布与暗房分屏对照节奏，供新片直接复用。',
    placeholderTitle: '标题，如：暗房三单并排核账 22 秒 5 镜配方',
    placeholderBody: '描述全片镜数、平均镜长、关键停顿秒数与画面对比方式...',
  },
];

const HUMAN_PLATFORM_NOTES: Record<
  TargetPlatform,
  { modeLabel: Record<PlatformChannelStatus['active_mode'], string>; summary: string }
> = {
  douyin: {
    modeLabel: {
      live_ready: '在线热榜与文稿投喂就绪',
      local_inbox_ready: '单条粘贴与批量清洗就绪',
      degraded_offline: '本地文稿与批量清洗就绪',
    },
    summary: '支持整篇逐字稿粘贴与元数据集自动清洗分流，零违规绕过风控。',
  },
  xiaohongshu: {
    modeLabel: {
      live_ready: '本机扫码与文稿投喂就绪',
      local_inbox_ready: '本机扫码或全文粘贴就绪',
      degraded_offline: '高赞笔记全文粘贴就绪',
    },
    summary: '仅允许创作者本机扫码或直接粘贴笔记全文，原样保留不切碎。',
  },
  weixin_channels: {
    modeLabel: {
      live_ready: '视频拖入与在线通道就绪',
      local_inbox_ready: '本地视频与自有文稿就绪',
      degraded_offline: '本地视频与自有文稿就绪',
    },
    summary: '支持拖入本地参考视频或直接粘贴自有号口播文稿入库。',
  },
  x: {
    modeLabel: {
      live_ready: '官方按量通道与粘贴就绪',
      local_inbox_ready: '单帖链接与长帖粘贴就绪',
      degraded_offline: '海外长帖文稿粘贴就绪',
    },
    summary: '支持海外前沿实战长帖粘贴拆解，可选接入官方按量读取。',
  },
  reddit: {
    modeLabel: {
      live_ready: '官方合规通道已连接',
      local_inbox_ready: '单帖讨论全文粘贴就绪',
      degraded_offline: '社区讨论全文粘贴就绪',
    },
    summary: '采用官方授权通道或直接粘贴真实业务讨论帖，停用匿名抓取。',
  },
};

const OUTCOME_LABELS: Record<ParentDocument['outcome_status'], string | null> = {
  unknown: null,
  viral: '爆款验证',
  converted: '带来线索',
  flop: '表现偏弱',
};

export function CreativeSettingsModal({
  open,
  packs,
  activePackId,
  channels,
  memoryDocs,
  saving,
  onClose,
  onSwitchPack,
  onPacksChanged,
  onSaveMemory,
  onNotice,
}: CreativeSettingsModalProps) {
  const [tab, setTab] = useState<SettingsTab>('case_library');
  const [category, setCategory] = useState<KnowledgeCategory>('viral_scripts');
  const [docs, setDocs] = useState<ParentDocument[]>([]);
  const [loadingDocs, setLoadingDocs] = useState<boolean>(false);
  const [expandedDocId, setExpandedDocId] = useState<string | null>(null);
  const [showIngestForm, setShowIngestForm] = useState<boolean>(false);

  const [newTitle, setNewTitle] = useState<string>('');
  const [newText, setNewText] = useState<string>('');
  const [newTags, setNewTags] = useState<string>('');
  const [submittingIngest, setSubmittingIngest] = useState<boolean>(false);
  const importFileRef = useRef<HTMLInputElement | null>(null);

  const activeTier: MemoryTier = tab === 'visual_taste' ? 'taste' : 'soul';
  const activeDoc = memoryDocs.find((d) => d.tier === activeTier);
  const [draft, setDraft] = useState<string>(activeDoc?.content ?? '');

  useEffect(() => {
    if (activeDoc) {
      setDraft(activeDoc.content);
    }
  }, [activeDoc?.tier, activeDoc?.content, open]);

  const loadCategoryDocs = async (packId: string, cat: KnowledgeCategory) => {
    try {
      setLoadingDocs(true);
      const list = await api.listParents(packId, cat);
      setDocs(list);
    } catch {
      setDocs([]);
    } finally {
      setLoadingDocs(false);
    }
  };

  useEffect(() => {
    if (open && tab === 'case_library' && activePackId) {
      void loadCategoryDocs(activePackId, category);
    }
  }, [open, tab, activePackId, category]);

  if (!open) return null;

  const isDirty = activeDoc ? draft !== activeDoc.content : false;
  const activePack = packs.find((p) => p.pack_id === activePackId) ?? packs[0];
  const currentCatMeta = AMMO_TABS.find((c) => c.id === category) ?? AMMO_TABS[0];

  const handleIngestSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const titleTrim = newTitle.trim();
    const textTrim = newText.trim();
    if (!titleTrim || !textTrim || submittingIngest) return;

    const tags = newTags
      .split(/[,，、]/)
      .map((t) => t.trim())
      .filter(Boolean);

    try {
      setSubmittingIngest(true);
      const res = await api.ingestParent({
        pack_id: activePackId,
        category,
        title: titleTrim,
        full_text: textTrim,
        tags,
        structured_meta:
          category === 'risk_blacklist' && tags.length > 0
            ? { severity: 'block', banned_patterns: tags, rejection_reason: titleTrim }
            : {},
      });
      if (res.deduplicated) {
        onNotice('检测到相同正文已在库中，自动跳过重复入库');
      } else {
        onNotice(`已整篇完整收入素材库（${res.document.full_text.length} 字，零切分）`);
      }
      setNewTitle('');
      setNewText('');
      setNewTags('');
      setShowIngestForm(false);
      await onPacksChanged();
      await loadCategoryDocs(activePackId, category);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : '入库失败，请检查内容后重试');
    } finally {
      setSubmittingIngest(false);
    }
  };

  const handleExportPack = async () => {
    try {
      const bundle = await api.exportPack(activePackId);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], {
        type: 'application/json;charset=utf-8',
      });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `${activePackId}-pack.json`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      onNotice(`已导出「${activePack?.display_name ?? '当前行业'}」完整素材包`);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : '导出行业素材包失败');
    }
  };

  const handleImportPackFile = async (file: File) => {
    try {
      const rawText = await file.text();
      const parsed = JSON.parse(rawText) as DomainPackBundle;
      const res = await api.importPack(parsed, 'upsert');
      await onPacksChanged();
      await onSwitchPack(res.pack_id);
      await loadCategoryDocs(res.pack_id, category);
      onNotice(`已导入「${res.display_name}」（新增或更新 ${res.imported_count} 条）`);
    } catch (err) {
      onNotice(err instanceof Error ? err.message : '导入文件格式不正确');
    }
  };

  const handleDocFeedback = async (
    docId: string,
    action: 'mark_viral' | 'mark_flop',
  ) => {
    try {
      await api.recordPackFeedback(activePackId, { doc_id: docId, action });
      await loadCategoryDocs(activePackId, category);
      onNotice(action === 'mark_viral' ? '已提升该条参考素材的优先权重' : '已调低该条参考素材的优先权重');
    } catch {
      onNotice('更新素材反馈失败');
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="创作设定"
      data-testid="creative-settings-modal"
      className="fixed inset-0 z-40 flex items-center justify-center bg-obsidian/85 px-3 py-6 sm:px-4 sm:py-8"
    >
      <div className="flex max-h-[86vh] w-full max-w-[820px] flex-col border border-[rgba(244,241,234,0.20)] bg-slatefilm">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 hairline-b px-4 py-3.5 sm:px-5">
          <div className="flex flex-wrap items-center gap-3 sm:gap-5">
            <h2 className="font-editorial text-2xl text-ivory">创作设定</h2>
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {(
                [
                  ['case_library', '我的素材库'],
                  ['voice_style', '说话风格'],
                  ['visual_taste', '画面偏好'],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  data-testid={`settings-tab-${id}`}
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
        <div className="overflow-y-auto p-4 sm:p-5">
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
            <div className="space-y-5">
              {/* Row 1: Domain Pack Selector + One-Click Export / Import */}
              <div className="flex flex-col justify-between gap-3 border border-[rgba(244,241,234,0.14)] bg-obsidian p-3.5 sm:flex-row sm:items-center">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {packs.map((p) => {
                      const selected = p.pack_id === activePackId;
                      return (
                        <button
                          key={p.pack_id}
                          type="button"
                          data-testid={`modal-pack-${p.pack_id}`}
                          onClick={() => onSwitchPack(p.pack_id)}
                          className={`rounded-[2px] border px-2.5 py-1 text-xs transition-colors ${
                            selected
                              ? 'border-[rgba(244,241,234,0.38)] bg-slatehover font-medium text-ivory'
                              : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                          }`}
                        >
                          {p.short_label || p.display_name}
                        </button>
                      );
                    })}
                  </div>
                  {activePack && (
                    <p className="text-xs text-telemetry">{activePack.description}</p>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="export-pack-btn"
                    onClick={handleExportPack}
                    className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-slatefilm px-2.5 py-1.5 text-xs text-ivory"
                  >
                    <Download className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>导出行业包</span>
                  </button>

                  <input
                    ref={importFileRef}
                    type="file"
                    accept="application/json,.json"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleImportPackFile(f);
                      e.target.value = '';
                    }}
                  />
                  <button
                    type="button"
                    data-testid="import-pack-btn"
                    onClick={() => importFileRef.current?.click()}
                    className="hairline-interactive inline-flex items-center gap-1.5 rounded-[2px] bg-slatefilm px-2.5 py-1.5 text-xs text-editorial hover:text-ivory"
                  >
                    <Upload className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>导入行业包</span>
                  </button>
                </div>
              </div>

              {/* Row 2: 5 Human Ammo Category Tabs */}
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[rgba(244,241,234,0.12)] pb-2.5">
                  <div className="flex flex-wrap items-center gap-1.5" data-testid="ammo-category-tabs">
                    {AMMO_TABS.map((c) => {
                      const active = category === c.id;
                      const count = activePack?.category_counts?.[c.id] ?? 0;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          data-testid={`ammo-tab-${c.id}`}
                          onClick={() => {
                            setCategory(c.id);
                            setExpandedDocId(null);
                          }}
                          className={`rounded-[2px] border px-2.5 py-1 text-xs transition-colors ${
                            active
                              ? 'border-[rgba(244,241,234,0.36)] bg-slatehover font-medium text-ivory'
                              : 'border-transparent text-editorial hover:text-ivory'
                          }`}
                        >
                          <span>{c.label}</span>
                          <span className="ml-1.5 text-[11px] text-telemetry">{count}</span>
                        </button>
                      );
                    })}
                  </div>

                  <button
                    type="button"
                    data-testid="toggle-ingest-form-btn"
                    onClick={() => setShowIngestForm((v) => !v)}
                    className="hairline-interactive inline-flex items-center gap-1 rounded-[2px] bg-obsidian px-2.5 py-1 text-xs text-ivory"
                  >
                    <Plus className="h-3.5 w-3.5" strokeWidth={1.5} />
                    <span>{showIngestForm ? '收起录入' : `粘贴新增${currentCatMeta.label}`}</span>
                  </button>
                </div>

                <p className="mt-2 text-xs text-telemetry">{currentCatMeta.hint}</p>

                {/* One-Click Full-Text Paste Ingest Form */}
                {showIngestForm && (
                  <form
                    onSubmit={handleIngestSubmit}
                    data-testid="ingest-parent-form"
                    className="mt-3 space-y-2.5 border border-[rgba(244,241,234,0.18)] bg-obsidian p-3.5"
                  >
                    <input
                      data-testid="ingest-title-input"
                      type="text"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      placeholder={currentCatMeta.placeholderTitle}
                      className="w-full rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-slatefilm px-3 py-1.5 text-xs text-ivory placeholder:text-telemetry focus:border-[rgba(244,241,234,0.34)] focus:outline-none"
                    />
                    <textarea
                      data-testid="ingest-fulltext-input"
                      rows={5}
                      value={newText}
                      onChange={(e) => setNewText(e.target.value)}
                      placeholder={currentCatMeta.placeholderBody}
                      className="w-full rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-slatefilm p-3 text-xs leading-relaxed text-ivory placeholder:text-telemetry focus:border-[rgba(244,241,234,0.34)] focus:outline-none"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <input
                        data-testid="ingest-tags-input"
                        type="text"
                        value={newTags}
                        onChange={(e) => setNewTags(e.target.value)}
                        placeholder={
                          category === 'risk_blacklist'
                            ? '具体禁用词（逗号分隔，如：稳赚不赔, 包拿补贴）'
                            : '场景标签（可选，逗号分隔，如：外贸货代, 对账防漏）'
                        }
                        className="min-w-[210px] flex-1 rounded-[2px] border border-[rgba(244,241,234,0.14)] bg-slatefilm px-3 py-1.5 text-xs text-ivory placeholder:text-telemetry focus:outline-none"
                      />
                      <div className="flex items-center gap-3">
                        <span className="text-[11px] text-telemetry">
                          当前 {newText.trim().length} 字 · 整篇零切分保存
                        </span>
                        <button
                          type="submit"
                          data-testid="ingest-submit-btn"
                          disabled={submittingIngest || !newTitle.trim() || !newText.trim()}
                          className="inline-flex items-center rounded-[2px] bg-ivory px-3 py-1.5 text-xs font-medium text-obsidian hover:bg-ivory/90 disabled:opacity-40"
                        >
                          {submittingIngest ? '入库查重中...' : '整篇收入素材库'}
                        </button>
                      </div>
                    </div>
                  </form>
                )}

                {/* Untruncated Parent Documents List */}
                <div className="mt-3 divide-y divide-[rgba(244,241,234,0.10)] border-y border-[rgba(244,241,234,0.12)]">
                  {loadingDocs ? (
                    <p className="py-6 text-xs text-telemetry">正在读取当前行业素材...</p>
                  ) : docs.length === 0 ? (
                    <p className="py-6 text-xs text-telemetry">
                      当前分类暂无素材，可点击右上方按钮一键粘贴整篇原文入库。
                    </p>
                  ) : (
                    docs.map((doc) => {
                      const expanded = expandedDocId === doc.doc_id;
                      const outcomeBadge = OUTCOME_LABELS[doc.outcome_status];
                      return (
                        <div key={doc.doc_id} className="py-3">
                          <div className="flex flex-wrap items-start justify-between gap-2 text-xs">
                            <button
                              type="button"
                              onClick={() => setExpandedDocId(expanded ? null : doc.doc_id)}
                              className="flex items-center gap-1.5 text-left font-medium text-ivory hover:text-ivory/85"
                            >
                              <span>{sanitizeMainStageText(doc.title)}</span>
                              {expanded ? (
                                <ChevronUp className="h-3.5 w-3.5 shrink-0 text-telemetry" strokeWidth={1.5} />
                              ) : (
                                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-telemetry" strokeWidth={1.5} />
                              )}
                            </button>

                            <div className="flex flex-wrap items-center gap-2 text-[11px] text-telemetry">
                              <span>整篇 {doc.full_text.length} 字</span>
                              {outcomeBadge && (
                                <span className="border border-[rgba(244,241,234,0.16)] px-1.5 py-0.5 text-ivory">
                                  {outcomeBadge}
                                </span>
                              )}
                              <span>优先度 {doc.win_score.toFixed(1)}</span>
                              <button
                                type="button"
                                title="标记为高转化好素材"
                                onClick={() => handleDocFeedback(doc.doc_id, 'mark_viral')}
                                className="inline-flex items-center gap-0.5 rounded-[2px] border border-[rgba(244,241,234,0.10)] px-1.5 py-0.5 hover:border-[rgba(244,241,234,0.26)] hover:text-ivory"
                              >
                                <TrendingUp className="h-2.5 w-2.5" strokeWidth={1.5} />
                                <span>爆了</span>
                              </button>
                              <button
                                type="button"
                                title="调低该条参考优先度"
                                onClick={() => handleDocFeedback(doc.doc_id, 'mark_flop')}
                                className="inline-flex items-center gap-0.5 rounded-[2px] border border-[rgba(244,241,234,0.10)] px-1.5 py-0.5 hover:border-[rgba(244,241,234,0.26)] hover:text-ivory"
                              >
                                <TrendingDown className="h-2.5 w-2.5" strokeWidth={1.5} />
                                <span>扑了</span>
                              </button>
                            </div>
                          </div>

                          <p
                            className={`mt-1.5 whitespace-pre-line text-xs leading-relaxed text-editorial ${
                              expanded ? '' : 'line-clamp-2'
                            }`}
                          >
                            {sanitizeMainStageText(doc.full_text)}
                          </p>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              {/* Row 3: 5-Platform Dual-Channel Feed Status (Zero Bilibili, Zero Engineering Jargon) */}
              <div>
                <h3 className="mb-2.5 text-xs font-medium text-ivory">五平台对标投喂通道状态</h3>
                <div
                  data-testid="five-platform-channels"
                  className="grid grid-cols-1 gap-2 sm:grid-cols-2"
                >
                  {channels.map((ch) => {
                    const human = HUMAN_PLATFORM_NOTES[ch.platform];
                    const statusText =
                      human?.modeLabel[ch.active_mode] ?? '本地文稿投喂就绪';
                    return (
                      <div
                        key={ch.platform}
                        className="border border-[rgba(244,241,234,0.12)] bg-obsidian p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ivory">{ch.display_name}</span>
                          <span className="text-[11px] text-editorial">{statusText}</span>
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-telemetry">
                          {human?.summary ?? '支持单条文稿粘贴与本地参考视频投喂拆解。'}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

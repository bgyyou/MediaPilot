import { useEffect, useState } from 'react';
import { Save } from 'lucide-react';
import type { MemoryDocument, MemoryTier, SkillDefinition, VaultResponse } from '../types';

interface MemoryVaultProps {
  memoryDocs: MemoryDocument[];
  vault: VaultResponse;
  skills: SkillDefinition[];
  saving: boolean;
  onSaveMemory: (tier: MemoryTier, content: string) => Promise<void>;
}

export function MemoryVault({
  memoryDocs,
  vault,
  skills,
  saving,
  onSaveMemory,
}: MemoryVaultProps) {
  const [activeTier, setActiveTier] = useState<MemoryTier>('soul');
  const activeDoc = memoryDocs.find((d) => d.tier === activeTier) ?? memoryDocs[0];
  const [draft, setDraft] = useState<string>(activeDoc?.content ?? '');

  useEffect(() => {
    if (activeDoc) {
      setDraft(activeDoc.content);
    }
  }, [activeDoc?.tier, activeDoc?.content]);

  const isDirty = activeDoc ? draft !== activeDoc.content : false;

  return (
    <section className="mx-auto max-w-[1360px] px-5 pb-20 pt-10 sm:px-10 sm:pt-12">
      {/* Header */}
      <div className="hairline-b pb-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="telemetry-label text-[10px] text-editorial">
            WORKBUDDY THREE-TIER EXPLICIT MEMORY &amp; STUDIO VAULT
          </span>
          <span className="telemetry-label text-[10px] text-telemetry">
            PLAIN MARKDOWN ON DISK · ZERO BLACK-BOX VECTORS
          </span>
        </div>
        <h1 className="font-editorial mt-4 text-4xl font-normal text-ivory sm:text-5xl">
          显式记忆与基因金库
          <span className="ml-3 block text-2xl italic text-editorial sm:inline sm:text-3xl">
            Memory &amp; Vault
          </span>
        </h1>
      </div>

      {/* Asymmetric 12-Col Layout */}
      <div className="mt-8 grid grid-cols-1 gap-10 lg:grid-cols-12">
        {/* Left: Editable Three-Tier Markdown Memory */}
        <div className="lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[rgba(244,241,234,0.10)] pb-3">
            <div className="flex flex-wrap items-center gap-2">
              {memoryDocs.map((doc) => {
                const selected = doc.tier === activeTier;
                return (
                  <button
                    key={doc.tier}
                    type="button"
                    onClick={() => setActiveTier(doc.tier)}
                    className={`telemetry-label border px-3 py-1.5 text-[10px] transition-colors ${
                      selected
                        ? 'border-[rgba(244,241,234,0.34)] border-b-2 border-b-vermilion bg-slatefilm text-ivory'
                        : 'border-[rgba(244,241,234,0.10)] text-editorial hover:text-ivory'
                    }`}
                  >
                    {doc.filename}
                  </button>
                );
              })}
            </div>
            {activeDoc && (
              <span className="telemetry-label text-[10px] text-telemetry">
                UPDATED {activeDoc.updated_at.slice(0, 19).replace('T', ' ')}Z
              </span>
            )}
          </div>

          {activeDoc && (
            <div className="mt-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-editorial">{activeDoc.description}</p>
                <button
                  type="button"
                  disabled={saving || !isDirty}
                  onClick={() => onSaveMemory(activeDoc.tier, draft)}
                  className="hairline-interactive inline-flex items-center gap-2 bg-slatefilm px-3.5 py-1.5 font-mono text-[10px] uppercase tracking-[0.08em] text-ivory disabled:opacity-40"
                >
                  {isDirty && <span className="h-1.5 w-1.5 rounded-full bg-vermilion" />}
                  <Save className="h-3 w-3" strokeWidth={1.5} />
                  <span>{saving ? 'SAVING...' : 'SAVE TO DISK'}</span>
                </button>
              </div>

              <textarea
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                rows={18}
                spellCheck={false}
                aria-label={`Edit ${activeDoc.filename}`}
                className="w-full border border-[rgba(244,241,234,0.14)] bg-slatefilm p-5 font-mono text-[12.5px] leading-relaxed text-ivory focus:border-[rgba(244,241,234,0.34)] focus:outline-none"
              />
            </div>
          )}

          {/* Dynamic Skill / MCP Registry Ledger */}
          <div className="mt-10 hairline-t pt-6">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <span className="telemetry-label text-[10px] text-editorial">
                ON-DEMAND SKILL / MCP REGISTRY ({String(skills.length).padStart(2, '0')})
              </span>
              <span className="telemetry-label text-[10px] text-telemetry">
                INJECTED PER SEGMENT ONLY
              </span>
            </div>
            <div className="divide-y divide-[rgba(244,241,234,0.08)] border-y border-[rgba(244,241,234,0.10)]">
              {skills.map((skill) => (
                <div key={skill.skill_id} className="flex flex-col gap-1.5 py-3.5 sm:flex-row sm:items-baseline sm:justify-between">
                  <div className="min-w-0 pr-4">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-ivory">{skill.name}</span>
                      <span className="telemetry-label border border-[rgba(244,241,234,0.14)] px-1.5 py-0.5 text-[8px] text-editorial">
                        {skill.protocol}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-editorial">{skill.summary}</p>
                  </div>
                  <span className="telemetry-label shrink-0 text-[10px] text-telemetry">
                    ~{skill.token_budget} TOKENS
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Vault — Voice Personas, Style DNA & Traceable Ammo Lattice */}
        <div className="space-y-10 lg:col-span-5">
          {/* 01 Voice Personas */}
          <div>
            <div className="mb-3 flex items-center justify-between hairline-b pb-2.5">
              <span className="telemetry-label text-[10px] text-editorial">
                01 · VOICE PERSONAS
              </span>
              <span className="telemetry-label text-[10px] text-telemetry">
                {vault.voice_personas.length} PROFILES
              </span>
            </div>
            <div className="divide-y divide-[rgba(244,241,234,0.08)]">
              {vault.voice_personas.map((vp) => (
                <div key={vp.persona_id} className="py-4">
                  <div className="flex items-baseline justify-between gap-2">
                    <h3 className="text-sm font-medium text-ivory">{vp.name}</h3>
                    <span className="telemetry-label text-[9px] text-telemetry">
                      {vp.lufs_profile}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-editorial">{vp.cadence}</p>
                  <p className="mt-2.5 border-l border-[rgba(244,241,234,0.18)] pl-3 text-xs italic text-ivory/85">
                    “{vp.sample_quote}”
                  </p>
                  <p className="telemetry-label mt-2 text-[9px] text-telemetry">
                    PROVIDER · {vp.provider}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* 02 Style DNA Packs */}
          <div>
            <div className="mb-3 flex items-center justify-between hairline-b pb-2.5">
              <span className="telemetry-label text-[10px] text-editorial">
                02 · STYLE DNA PACKS
              </span>
              <span className="telemetry-label text-[10px] text-telemetry">
                VISUAL GRAMMAR
              </span>
            </div>
            <div className="space-y-3">
              {vault.style_dna_packs.map((pack) => (
                <div
                  key={pack.dna_id}
                  className="border border-[rgba(244,241,234,0.12)] bg-slatefilm p-4"
                >
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-medium text-ivory">{pack.name}</h3>
                    <span className="telemetry-label flex items-center gap-1.5 text-[9px] text-editorial">
                      {pack.status === 'active' && (
                        <span className="h-1.5 w-1.5 rounded-full bg-vermilion" />
                      )}
                      {pack.status === 'active' ? 'ACTIVE' : 'V0.3 STANDBY'}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-editorial">{pack.palette_summary}</p>
                  <p className="mt-1 text-xs text-editorial">{pack.typography_note}</p>
                  <p className="telemetry-label mt-2.5 text-[9px] text-telemetry">
                    AVG SHOT {pack.avg_shot_sec.toFixed(1)}S · {pack.origin}
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* 03 Traceable Ammo Lattice */}
          <div>
            <div className="mb-3 flex items-center justify-between hairline-b pb-2.5">
              <span className="telemetry-label text-[10px] text-editorial">
                03 · TRACEABLE AMMO LATTICE
              </span>
              <span className="telemetry-label text-[10px] text-telemetry">
                VERIFIED LEDGER
              </span>
            </div>
            <div className="divide-y divide-[rgba(244,241,234,0.08)] border-b border-[rgba(244,241,234,0.10)]">
              {vault.ammo_lattice.map((ammo) => (
                <div key={ammo.ammo_id} className="py-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="telemetry-label text-[10px] text-ivory">
                      {ammo.ammo_id} · {ammo.source_type}
                    </span>
                    <span className="telemetry-label text-[9px] text-telemetry">
                      {ammo.trace_ref}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs font-medium text-ivory/90">{ammo.label}</p>
                  <p className="mt-1 text-xs leading-relaxed text-editorial">{ammo.excerpt}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, GitBranch, Plus } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function PhoneticCataloguePage() {
  const [units, setUnits] = useState<Array<Record<string, unknown>>>([]);
  const [mulaVarnas, setMulaVarnas] = useState<Array<Record<string, unknown>>>([]);
  const [graphemes, setGraphemes] = useState<Array<Record<string, unknown>>>([]);
  const [mappings, setMappings] = useState<Array<Record<string, unknown>>>([]);
  const [sources, setSources] = useState<Array<Record<string, unknown>>>([]);
  const [scripts, setScripts] = useState<Array<Record<string, unknown>>>([]);

  const [puId, setPuId] = useState("");
  const [puIpa, setPuIpa] = useState("");
  const [mvId, setMvId] = useState("");
  const [mvLabel, setMvLabel] = useState("");
  const [grSymbol, setGrSymbol] = useState("");
  const [grScriptId, setGrScriptId] = useState("");

  // 9-Layer Numeric-Phonetic Mapping form
  const [mapNum, setMapNum] = useState("1");
  const [mapType, setMapType] = useState("ONE_TO_ONE");
  const [mapPuId, setMapPuId] = useState("");
  const [mapMvId, setMapMvId] = useState("");
  const [mapGrId, setMapGrId] = useState("");
  const [mapTranslit, setMapTranslit] = useState("");
  const [mapOrtho, setMapOrtho] = useState("");
  const [mapSourceId, setMapSourceId] = useState("");
  const [mapContext, setMapContext] = useState("");
  const [includeSuperseded, setIncludeSuperseded] = useState(false);

  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [u, m, g, nm, src, sc] = await Promise.all([
      knowledgeApi.listPhoneticUnits(),
      knowledgeApi.listMulaVarnas(),
      knowledgeApi.listGraphemes(),
      knowledgeApi.listNumericMappings({ includeSuperseded }),
      knowledgeApi.listSources(),
      knowledgeApi.listScripts(),
    ]);
    setUnits(u.items);
    setMulaVarnas(m.items);
    setGraphemes(g.items);
    setMappings(nm.items);
    setSources(src.items);
    setScripts(sc.items);
  }, [includeSuperseded]);

  useEffect(() => {
    load();
  }, [load]);

  const addUnit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!puId.trim() || !puIpa.trim()) return;
    await knowledgeApi.createPhoneticUnit({
      canonical_identifier: puId.trim(),
      ipa_or_description: puIpa.trim(),
    });
    setPuId("");
    setPuIpa("");
    setNotice("Created Phonetic Unit as DRAFT.");
    await load();
  };

  const addMulaVarna = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mvId.trim() || !mvLabel.trim()) return;
    await knowledgeApi.createMulaVarna({
      canonical_identifier: mvId.trim(),
      source_label: mvLabel.trim(),
    });
    setMvId("");
    setMvLabel("");
    setNotice("Created Mula-Varna record as DRAFT.");
    await load();
  };

  const addGrapheme = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!grSymbol.trim()) return;
    await knowledgeApi.createGrapheme({
      canonical_symbol: grSymbol.trim(),
      script_id: grScriptId || undefined,
    });
    setGrSymbol("");
    setNotice("Created Grapheme record (Concept D) as DRAFT.");
    await load();
  };

  const addMapping = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    try {
      await knowledgeApi.createNumericMapping({
        numeric_value: Number(mapNum),
        mapping_type: mapType,
        phonetic_unit_id: mapPuId || undefined,
        mula_varna_id: mapMvId || undefined,
        grapheme_id: mapGrId || undefined,
        transliteration: mapTranslit.trim() || undefined,
        orthographic_representation: mapOrtho.trim() || undefined,
        source_id: mapSourceId || undefined,
        applicable_context: mapContext.trim() || undefined,
      });
      setMapTranslit("");
      setMapOrtho("");
      setMapContext("");
      setNotice(
        "Created versioned Numeric-Phonetic mapping as UNRESOLVED (requires source evidence + specialist approval)."
      );
      await load();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to create mapping.");
    }
  };

  const handleApproveMapping = async (id: string) => {
    setNotice(null);
    try {
      await knowledgeApi.reviewNumericMapping(id, "APPROVED", "Specialist approved in Phonetic Explorer");
      setNotice("Approved mapping and projected to FalkorDB Knowledge Graph.");
      await load();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Approval blocked by governance rules.");
    }
  };

  const handleSupersedeMapping = async (m: Record<string, unknown>) => {
    const newTranslit = window.prompt(
      `New transliteration for superseded v${Number(m.version) + 1} of #${String(m.numeric_value)}:`,
      String(m.transliteration || "")
    );
    if (newTranslit === null) return;
    await knowledgeApi.supersedeNumericMapping(String(m.id), {
      transliteration: newTranslit.trim() || undefined,
      notes: "Superseded via Phonetic Explorer UI",
      reviewer_id: "researcher",
    });
    setNotice(`Created v${Number(m.version) + 1}; prior mapping marked SUPERSEDED.`);
    await load();
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Phonetic & 9-Layer Symbolic Explorer</h1>
        <p className="text-secondary-ui mt-1">
          Enforces strict conceptual separation across Numeric Values, Mula-Varna, Phonetic Units, Graphemes,
          Script Characters, Glyph Variants, Language Realizations, Transliterations, and Orthography. No speculative
          mappings are auto-approved.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {/* 3 Core Catalogue Columns: Phonetic Units, Mula-Varna, Graphemes */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-subheading">Phonetic Units ({units.length})</h2>
          <form onSubmit={addUnit} className="flex flex-col gap-2">
            <input className="input-standard text-[12px]" placeholder="Identifier (e.g. PU_VOWEL_A)" value={puId} onChange={(e) => setPuId(e.target.value)} required />
            <div className="flex gap-2">
              <input className="input-standard text-[12px]" placeholder="IPA / articulation" value={puIpa} onChange={(e) => setPuIpa(e.target.value)} required />
              <button type="submit" className="btn-primary btn-compact shrink-0">
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>
          </form>
          <div className="divide-y divide-[var(--border-neutral)] max-h-[240px] overflow-auto">
            {units.map((u) => (
              <div key={String(u.id)} className="py-2 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-mono-tech font-medium text-[12px] truncate">{String(u.canonical_identifier)}</div>
                  <div className="text-metadata truncate">{String(u.ipa_or_description)}</div>
                </div>
                <StatusBadge status={String(u.review_status)} compact />
              </div>
            ))}
          </div>
        </section>

        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-subheading">Mula-Varna ({mulaVarnas.length})</h2>
          <form onSubmit={addMulaVarna} className="flex flex-col gap-2">
            <input className="input-standard text-[12px]" placeholder="Identifier (e.g. MV_01)" value={mvId} onChange={(e) => setMvId(e.target.value)} required />
            <div className="flex gap-2">
              <input className="input-standard text-[12px]" placeholder="Source label" value={mvLabel} onChange={(e) => setMvLabel(e.target.value)} required />
              <button type="submit" className="btn-accent btn-compact shrink-0">
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>
          </form>
          <div className="divide-y divide-[var(--border-neutral)] max-h-[240px] overflow-auto">
            {mulaVarnas.map((m) => (
              <div key={String(m.id)} className="py-2 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-mono-tech font-medium text-[12px] truncate">{String(m.canonical_identifier)}</div>
                  <div className="text-metadata truncate">{String(m.source_label)}</div>
                </div>
                <StatusBadge status={String(m.review_status)} compact />
              </div>
            ))}
          </div>
        </section>

        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-subheading">Graphemes ({graphemes.length})</h2>
          <form onSubmit={addGrapheme} className="flex flex-col gap-2">
            <input className="input-standard text-[12px]" placeholder="Canonical symbol (e.g. ಅ, ಕ್)" value={grSymbol} onChange={(e) => setGrSymbol(e.target.value)} required />
            <div className="flex gap-2">
              <select className="input-standard text-[12px]" value={grScriptId} onChange={(e) => setGrScriptId(e.target.value)}>
                <option value="">Script (optional)</option>
                {scripts.map((s) => (
                  <option key={String(s.id)} value={String(s.id)}>
                    {String(s.canonical_name)}
                  </option>
                ))}
              </select>
              <button type="submit" className="btn-secondary btn-compact shrink-0">
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>
          </form>
          <div className="divide-y divide-[var(--border-neutral)] max-h-[240px] overflow-auto">
            {graphemes.map((g) => (
              <div key={String(g.id)} className="py-2 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-medium text-[14px]">{String(g.canonical_symbol)}</div>
                  <div className="text-metadata font-mono-tech">{String(g.grapheme_category)}</div>
                </div>
                <StatusBadge status={String(g.reviewer_status)} compact />
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* 9-Layer Versioned Numeric -> Phonetic Mapping Workbench */}
      <section className="panel-surface flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-section-heading">
              Versioned Numeric → Phonetic & Mula-Varna Mappings ({mappings.length})
            </h2>
            <p className="text-metadata">
              Supports 1:1, 1:many alternatives, context-dependent, historical variants, and conflicting scholarly
              interpretations with immutable supersession history.
            </p>
          </div>
          <label className="text-[12px] flex items-center gap-1.5 text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={includeSuperseded}
              onChange={(e) => setIncludeSuperseded(e.target.checked)}
            />
            Show superseded versions
          </label>
        </div>

        <form onSubmit={addMapping} className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
          <input className="input-standard text-[12px]" type="number" min={1} max={128} placeholder="Numeric #" value={mapNum} onChange={(e) => setMapNum(e.target.value)} required />
          <select className="input-standard text-[12px]" value={mapType} onChange={(e) => setMapType(e.target.value)}>
            <option value="ONE_TO_ONE">ONE_TO_ONE</option>
            <option value="ONE_TO_MANY_ALTERNATIVE">ONE_TO_MANY_ALTERNATIVE</option>
            <option value="CONTEXT_DEPENDENT">CONTEXT_DEPENDENT</option>
            <option value="HISTORICAL_VARIANT">HISTORICAL_VARIANT</option>
            <option value="CONFLICTING_INTERPRETATION">CONFLICTING_INTERPRETATION</option>
            <option value="UNRESOLVED">UNRESOLVED</option>
          </select>
          <select className="input-standard text-[12px]" value={mapPuId} onChange={(e) => setMapPuId(e.target.value)}>
            <option value="">Phonetic Unit…</option>
            {units.map((u) => (
              <option key={String(u.id)} value={String(u.id)}>
                {String(u.canonical_identifier)}
              </option>
            ))}
          </select>
          <select className="input-standard text-[12px]" value={mapMvId} onChange={(e) => setMapMvId(e.target.value)}>
            <option value="">Mula-Varna…</option>
            {mulaVarnas.map((m) => (
              <option key={String(m.id)} value={String(m.id)}>
                {String(m.canonical_identifier)}
              </option>
            ))}
          </select>
          <select className="input-standard text-[12px]" value={mapGrId} onChange={(e) => setMapGrId(e.target.value)}>
            <option value="">Grapheme…</option>
            {graphemes.map((g) => (
              <option key={String(g.id)} value={String(g.id)}>
                {String(g.canonical_symbol)}
              </option>
            ))}
          </select>
          <input className="input-standard text-[12px]" placeholder="Transliteration (e.g. a, ka)" value={mapTranslit} onChange={(e) => setMapTranslit(e.target.value)} />
          <input className="input-standard text-[12px]" placeholder="Orthographic form" value={mapOrtho} onChange={(e) => setMapOrtho(e.target.value)} />
          <select className="input-standard text-[12px]" value={mapSourceId} onChange={(e) => setMapSourceId(e.target.value)}>
            <option value="">Source citation (required for approval)…</option>
            {sources.map((s) => (
              <option key={String(s.id)} value={String(s.id)}>
                {String(s.title).slice(0, 48)}
              </option>
            ))}
          </select>
          <input className="input-standard text-[12px]" placeholder="Applicable context / condition" value={mapContext} onChange={(e) => setMapContext(e.target.value)} />
          <button type="submit" className="btn-primary btn-compact">
            <Plus className="w-3.5 h-3.5" /> Add Mapping
          </button>
        </form>

        <div className="divide-y divide-[var(--border-neutral)]">
          {mappings.length === 0 ? (
            <p className="text-secondary-ui py-3">
              No numeric-phonetic mappings recorded yet. Add source-backed mappings above or review 1–64 entries first.
            </p>
          ) : (
            mappings.map((m) => (
              <div key={String(m.id)} className="py-3 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="font-mono-tech text-[13px] font-semibold">
                    #{String(m.numeric_value)} · v{String(m.version)} · {String(m.mapping_type)}
                    {m.transliteration ? ` → ${String(m.transliteration)}` : ""}
                    {m.orthographic_representation ? ` (${String(m.orthographic_representation)})` : ""}
                  </div>
                  <div className="text-metadata">
                    {m.applicable_context ? `Context: ${String(m.applicable_context)} · ` : ""}
                    Source: {m.source_id ? String(m.source_id).slice(0, 12) : "UNLINKED (approval blocked)"}
                    {m.supersedes_mapping_id ? ` · Supersedes ${String(m.supersedes_mapping_id).slice(0, 8)}` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={String(m.review_status)} compact />
                  {m.review_status !== "SUPERSEDED" && (
                    <button
                      type="button"
                      onClick={() => handleSupersedeMapping(m)}
                      className="btn-secondary btn-compact"
                    >
                      <GitBranch className="w-3.5 h-3.5" />
                      Supersede
                    </button>
                  )}
                  {m.review_status !== "APPROVED" && m.review_status !== "SUPERSEDED" && (
                    <button
                      type="button"
                      onClick={() => handleApproveMapping(String(m.id))}
                      className="btn-accent btn-compact"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approve
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}

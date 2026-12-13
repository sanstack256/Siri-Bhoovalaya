"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, CheckCircle2, Sparkles, Upload } from "lucide-react";
import { knowledgeApi, type GlyphComparisonResult } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function ScriptsAndGlyphsPage() {
  const [scripts, setScripts] = useState<Array<Record<string, unknown>>>([]);
  const [families, setFamilies] = useState<Array<Record<string, unknown>>>([]);
  const [selectedScript, setSelectedScript] = useState<Record<string, unknown> | null>(null);
  const [characters, setCharacters] = useState<Array<Record<string, unknown>>>([]);
  const [glyphs, setGlyphs] = useState<Array<Record<string, unknown>>>([]);
  const [ref64Entries, setRef64Entries] = useState<Array<Record<string, unknown>>>([]);

  // Script & Character forms
  const [scriptName, setScriptName] = useState("");
  const [region, setRegion] = useState("");
  const [periodMin, setPeriodMin] = useState("");
  const [periodMax, setPeriodMax] = useState("");
  const [charLabel, setCharLabel] = useState("");
  const [translit, setTranslit] = useState("");

  // Glyph variant form
  const [gvCharId, setGvCharId] = useState("");
  const [gvDesc, setGvDesc] = useState("");
  const [gvType, setGvType] = useState("HISTORICAL");
  const [gvFile, setGvFile] = useState<File | null>(null);

  // CV Visual Glyph Comparison state
  const [cmpA, setCmpA] = useState("");
  const [cmpB, setCmpB] = useState("");
  const [cmpResult, setCmpResult] = useState<{
    glyph_a: Record<string, unknown>;
    glyph_b: Record<string, unknown>;
    comparison: GlyphComparisonResult;
  } | null>(null);

  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [sc, sf, gv, r64] = await Promise.all([
      knowledgeApi.listScripts(),
      knowledgeApi.listScriptFamilies(),
      knowledgeApi.listGlyphVariants(),
      knowledgeApi.listReference64Entries(),
    ]);
    setScripts(sc.items);
    setFamilies(sf.items);
    setGlyphs(gv.items);
    setRef64Entries(r64.items);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const selectScript = async (sc: Record<string, unknown>) => {
    setSelectedScript(sc);
    const res = await knowledgeApi.getScript(String(sc.id));
    setCharacters(res.characters);
    if (res.characters.length > 0) {
      setGvCharId(String(res.characters[0].id));
    }
  };

  const handleAddScript = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scriptName.trim()) return;
    await knowledgeApi.createScript({
      canonical_name: scriptName.trim(),
      geographic_region: region.trim() || undefined,
      period_start_min: periodMin ? Number(periodMin) : undefined,
      period_end_max: periodMax ? Number(periodMax) : undefined,
    });
    setScriptName("");
    setRegion("");
    setPeriodMin("");
    setPeriodMax("");
    setNotice("Created script record as DRAFT.");
    await load();
  };

  const handleAddChar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedScript) return;
    await knowledgeApi.createScriptCharacter({
      script_id: String(selectedScript.id),
      canonical_character: charLabel.trim() || undefined,
      transliteration: translit.trim() || undefined,
      character_category: "CONSONANT_OR_SIGN",
    });
    setCharLabel("");
    setTranslit("");
    await selectScript(selectedScript);
  };

  const handleAddGlyphVariant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!gvCharId) return;
    const res = await knowledgeApi.createGlyphVariant({
      script_character_id: gvCharId,
      shape_description: gvDesc.trim() || undefined,
      variant_type: gvType,
    });
    const newId = String(res.item.id);
    if (gvFile) {
      await knowledgeApi.uploadGlyphVariantImage(newId, gvFile);
    }
    setGvDesc("");
    setGvFile(null);
    setNotice("Created glyph variant exemplar and computed CV shape/topology descriptor.");
    await load();
  };

  const handleApproveScript = async (id: string) => {
    await knowledgeApi.reviewEntity("Script", id, "APPROVED", "Approved in Script Catalogue UI");
    setNotice("Approved script and projected to FalkorDB.");
    await load();
  };

  const handleCompareGlyphs = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cmpA || !cmpB) return;
    const [typeA, idA] = cmpA.split(":");
    const [typeB, idB] = cmpB.split(":");
    try {
      const res = await knowledgeApi.compareGlyphs({
        entity_a_type: typeA as "reference_entry" | "glyph_variant",
        entity_a_id: idA,
        entity_b_type: typeB as "reference_entry" | "glyph_variant",
        entity_b_id: idB,
      });
      setCmpResult(res);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Comparison failed.");
    }
  };

  const comparableOptions = [
    ...ref64Entries
      .filter((e) => e.glyph_crop_uri)
      .map((e) => ({
        value: `reference_entry:${String(e.id)}`,
        label: `1–64 #${String(e.numeric_value)} (${String(e.human_transcription || e.raw_ocr || "unreviewed")})`,
      })),
    ...glyphs
      .filter((g) => g.glyph_image_uri)
      .map((g) => ({
        value: `glyph_variant:${String(g.id)}`,
        label: `GlyphVariant ${String(g.variant_type)} (${String(g.shape_description || String(g.id).slice(0, 8))})`,
      })),
  ];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Script Explorer & Visual Glyph Intelligence</h1>
        <p className="text-secondary-ui mt-1">
          Independent historical Brahmic script traditions, character inventories (supporting unencoded
          image-backed glyphs), glyph variant exemplars, and computer-vision shape/topology comparison.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {families.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] font-semibold text-[var(--text-secondary)]">Script Families:</span>
          {families.map((f) => (
            <span
              key={String(f.id)}
              className="px-2.5 py-1 rounded-full text-[11px] font-mono-tech bg-[var(--bg-surface)] border border-[var(--border-neutral)]"
            >
              {String(f.canonical_name)}
            </span>
          ))}
        </div>
      )}

      <form onSubmit={handleAddScript} className="panel-compact grid grid-cols-1 md:grid-cols-5 gap-3">
        <input className="input-standard" placeholder="Script name (e.g. Early Kannada)" value={scriptName} onChange={(e) => setScriptName(e.target.value)} required />
        <input className="input-standard" placeholder="Geographic region" value={region} onChange={(e) => setRegion(e.target.value)} />
        <input className="input-standard" type="number" placeholder="Period start year" value={periodMin} onChange={(e) => setPeriodMin(e.target.value)} />
        <input className="input-standard" type="number" placeholder="Period end year" value={periodMax} onChange={(e) => setPeriodMax(e.target.value)} />
        <button type="submit" className="btn-primary">
          <Plus className="w-4 h-4" />
          Add Script
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="px-4 py-3 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] text-[12px] font-semibold">
            Scripts ({scripts.length})
          </div>
          <div className="divide-y divide-[var(--border-neutral)]">
            {scripts.map((sc) => (
              <div
                key={String(sc.id)}
                onClick={() => selectScript(sc)}
                className={`p-3.5 flex items-center justify-between gap-2 cursor-pointer hover:bg-[var(--bg-page)] ${
                  selectedScript?.id === sc.id ? "bg-[var(--brand-surface-light)]/50" : ""
                }`}
              >
                <div>
                  <div className="font-medium text-[14px]">{String(sc.canonical_name)}</div>
                  <div className="text-metadata font-mono-tech">
                    {String(sc.unicode_status)} · {String(sc.geographic_region || "Region unspecified")}
                    {sc.period_start_min != null || sc.period_end_max != null
                      ? ` · ${String(sc.period_start_min ?? "?")}..${String(sc.period_end_max ?? "?")} CE`
                      : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={String(sc.reviewer_status)} compact />
                  {sc.reviewer_status !== "APPROVED" && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleApproveScript(String(sc.id));
                      }}
                      className="btn-secondary btn-compact"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approve
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="panel-compact flex flex-col gap-3">
          <h2 className="text-subheading">
            {selectedScript ? `Characters — ${String(selectedScript.canonical_name)}` : "Script Character Inventory"}
          </h2>
          {selectedScript ? (
            <>
              <form onSubmit={handleAddChar} className="grid grid-cols-3 gap-2">
                <input className="input-standard" placeholder="Glyph / Char" value={charLabel} onChange={(e) => setCharLabel(e.target.value)} />
                <input className="input-standard" placeholder="Transliteration" value={translit} onChange={(e) => setTranslit(e.target.value)} />
                <button type="submit" className="btn-secondary">Add Char</button>
              </form>
              {characters.length === 0 ? (
                <p className="text-secondary-ui">No characters added to this script yet.</p>
              ) : (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                    {characters.map((ch) => (
                      <div key={String(ch.id)} className="p-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-page)]">
                        <div className="text-[18px] font-semibold">
                          {String(ch.canonical_character || "Unencoded")}
                        </div>
                        <div className="text-metadata font-mono-tech">
                          {String(ch.transliteration || "—")} · {String(ch.unicode_codepoint || "Image-backed")}
                        </div>
                      </div>
                    ))}
                  </div>
                  {/* Add Glyph Variant + Exemplar Upload */}
                  <form
                    onSubmit={handleAddGlyphVariant}
                    className="pt-3 border-t border-[var(--border-neutral)] flex flex-col gap-2"
                  >
                    <div className="text-[12px] font-semibold">Add Visual Glyph Variant Exemplar</div>
                    <div className="grid grid-cols-2 gap-2">
                      <select className="input-standard text-[12px]" value={gvCharId} onChange={(e) => setGvCharId(e.target.value)}>
                        {characters.map((ch) => (
                          <option key={String(ch.id)} value={String(ch.id)}>
                            {String(ch.canonical_character || ch.transliteration || ch.id)}
                          </option>
                        ))}
                      </select>
                      <select className="input-standard text-[12px]" value={gvType} onChange={(e) => setGvType(e.target.value)}>
                        <option value="HISTORICAL">HISTORICAL</option>
                        <option value="REGIONAL">REGIONAL</option>
                        <option value="SCRIBAL">SCRIBAL</option>
                        <option value="PRINTED">PRINTED</option>
                        <option value="LIGATURE">LIGATURE</option>
                      </select>
                    </div>
                    <input
                      className="input-standard text-[12px]"
                      placeholder="Palaeographic shape description"
                      value={gvDesc}
                      onChange={(e) => setGvDesc(e.target.value)}
                    />
                    <div className="flex items-center gap-2">
                      <input
                        type="file"
                        accept="image/*"
                        onChange={(e) => setGvFile(e.target.files?.[0] || null)}
                        className="text-[11px] flex-1"
                      />
                      <button type="submit" className="btn-secondary btn-compact">
                        <Upload className="w-3.5 h-3.5" />
                        Save Variant
                      </button>
                    </div>
                  </form>
                </>
              )}
            </>
          ) : (
            <p className="text-secondary-ui">Select a script on the left to inspect or add characters and glyph variants.</p>
          )}
        </div>
      </div>

      {/* Live CV Visual Glyph Comparison */}
      <section className="panel-surface flex flex-col gap-4">
        <div>
          <h2 className="text-section-heading flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-[var(--brand-primary)]" />
            CV Visual Glyph Comparison (Hu Shape · SSIM · Stroke Topology)
          </h2>
          <p className="text-metadata mt-0.5">
            Compares actual glyph crop pixels directly without relying on Unicode ranges. Visual similarity
            is a palaeographic cue only and never proves historical descent.
          </p>
        </div>

        <form onSubmit={handleCompareGlyphs} className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <select className="input-standard text-[12px]" value={cmpA} onChange={(e) => setCmpA(e.target.value)} required>
            <option value="">Select Glyph A…</option>
            {comparableOptions.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <select className="input-standard text-[12px]" value={cmpB} onChange={(e) => setCmpB(e.target.value)} required>
            <option value="">Select Glyph B…</option>
            {comparableOptions.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <button type="submit" className="btn-primary btn-compact" disabled={comparableOptions.length < 2}>
            Compare Visually
          </button>
        </form>

        {cmpResult && (
          <div className="p-4 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] grid grid-cols-1 md:grid-cols-4 gap-3">
            <div>
              <div className="text-metadata">Overall Visual Similarity</div>
              <div className="text-[22px] font-semibold font-mono-tech text-[var(--brand-primary)]">
                {Math.round(cmpResult.comparison.overall_visual_similarity * 100)}%
              </div>
            </div>
            <div>
              <div className="text-metadata">Shape (Hu/Solidity)</div>
              <div className="text-[18px] font-semibold font-mono-tech">
                {Math.round(cmpResult.comparison.shape_similarity * 100)}%
              </div>
            </div>
            <div>
              <div className="text-metadata">Structural (SSIM/IoU)</div>
              <div className="text-[18px] font-semibold font-mono-tech">
                {Math.round(cmpResult.comparison.structural_similarity * 100)}%
              </div>
            </div>
            <div>
              <div className="text-metadata">Stroke Topology</div>
              <div className="text-[18px] font-semibold font-mono-tech">
                {Math.round(cmpResult.comparison.topology_similarity * 100)}%
              </div>
            </div>
            <div className="md:col-span-4 text-[11px] text-[var(--accent-hover)] border-t border-[var(--border-neutral)] pt-2">
              {cmpResult.comparison.palaeographic_caution}
            </div>
          </div>
        )}
      </section>

      {/* Glyph Variants Gallery */}
      <section className="panel-surface flex flex-col gap-3">
        <h2 className="text-section-heading">Glyph Variant Exemplars ({glyphs.length})</h2>
        {glyphs.length === 0 ? (
          <p className="text-secondary-ui">
            No glyph variant exemplars uploaded yet. Select a script character above to attach an exemplar image.
          </p>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3">
            {glyphs.map((g) => (
              <div key={String(g.id)} className="panel-compact flex flex-col gap-2 bg-[var(--bg-page)]">
                {g.glyph_image_uri ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={knowledgeApi.glyphImageUrl(String(g.id))}
                    alt={String(g.shape_description || "Glyph exemplar")}
                    className="h-[88px] w-full object-contain bg-white rounded-[6px] border border-[var(--border-neutral)]"
                  />
                ) : (
                  <div className="h-[88px] flex items-center justify-center bg-white rounded-[6px] border border-[var(--border-neutral)] text-metadata">
                    No image
                  </div>
                )}
                <div className="text-[12px] font-medium">{String(g.variant_type)}</div>
                <div className="text-metadata">{String(g.dating_basis)}</div>
                <StatusBadge status={String(g.review_status)} compact />
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

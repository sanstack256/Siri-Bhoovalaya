"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, CheckCircle2 } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function ScriptsAndGlyphsPage() {
  const [scripts, setScripts] = useState<Array<Record<string, unknown>>>([]);
  const [selectedScript, setSelectedScript] = useState<Record<string, unknown> | null>(null);
  const [characters, setCharacters] = useState<Array<Record<string, unknown>>>([]);
  const [glyphs, setGlyphs] = useState<Array<Record<string, unknown>>>([]);
  const [scriptName, setScriptName] = useState("");
  const [region, setRegion] = useState("");
  const [charLabel, setCharLabel] = useState("");
  const [translit, setTranslit] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [sc, gv] = await Promise.all([
      knowledgeApi.listScripts(),
      knowledgeApi.listGlyphVariants(),
    ]);
    setScripts(sc.items);
    setGlyphs(gv.items);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const selectScript = async (sc: Record<string, unknown>) => {
    setSelectedScript(sc);
    const res = await knowledgeApi.getScript(String(sc.id));
    setCharacters(res.characters);
  };

  const handleAddScript = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!scriptName.trim()) return;
    await knowledgeApi.createScript({
      canonical_name: scriptName.trim(),
      geographic_region: region.trim() || undefined,
    });
    setScriptName("");
    setRegion("");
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

  const handleApproveScript = async (id: string) => {
    await knowledgeApi.reviewEntity("Script", id, "APPROVED", "Approved in Script Catalogue UI");
    setNotice("Approved script and projected to FalkorDB.");
    await load();
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Script Catalogue & Glyph Explorer</h1>
        <p className="text-secondary-ui mt-1">
          Independent script traditions, character inventories (supporting unencoded historical glyphs), and side-by-side glyph exemplar comparison.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      <form onSubmit={handleAddScript} className="panel-compact grid grid-cols-1 md:grid-cols-3 gap-3">
        <input className="input-standard" placeholder="Script name (e.g. Early Kannada Script)" value={scriptName} onChange={(e) => setScriptName(e.target.value)} required />
        <input className="input-standard" placeholder="Geographic region" value={region} onChange={(e) => setRegion(e.target.value)} />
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
                  <div className="text-metadata">
                    {String(sc.unicode_status)} · {String(sc.geographic_region || "Region unspecified")}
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
              )}
            </>
          ) : (
            <p className="text-secondary-ui">Select a script on the left to inspect or add characters.</p>
          )}
        </div>
      </div>

      {/* Side-by-Side Glyph Variant Comparison */}
      <section className="panel-surface flex flex-col gap-3">
        <h2 className="text-section-heading">Visual Glyph Variant Comparison ({glyphs.length})</h2>
        {glyphs.length === 0 ? (
          <p className="text-secondary-ui">
            No glyph variant exemplars uploaded yet. Upload exemplar images via the Glyph Variant API to compare palaeographic forms side-by-side.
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

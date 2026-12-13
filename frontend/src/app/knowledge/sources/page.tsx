"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, CheckCircle2, Search } from "lucide-react";
import { knowledgeApi, type HybridSearchResponse } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

const SOURCE_CATEGORIES = [
  { value: "PRIMARY_EVIDENCE", label: "1. Primary Evidence" },
  { value: "SCHOLARLY_SECONDARY_EVIDENCE", label: "2. Scholarly Secondary Evidence" },
  { value: "COMPARATIVE_LINGUISTIC_EVIDENCE", label: "3. Comparative Linguistic Evidence" },
  { value: "UNVERIFIED_COMMENTARY", label: "4. Unverified Commentary" },
  { value: "AI_GENERATED_HYPOTHESIS", label: "5. AI-Generated Hypothesis" },
];

export default function SourcesAndEvidencePage() {
  const [sources, setSources] = useState<Array<Record<string, unknown>>>([]);
  const [claims, setClaims] = useState<Array<Record<string, unknown>>>([]);
  const [provenance, setProvenance] = useState<{
    claim: Record<string, unknown>;
    supporting: Array<Record<string, unknown>>;
    contradicting: Array<Record<string, unknown>>;
  } | null>(null);

  // Add Source form
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [quality, setQuality] = useState("TIER_A");
  const [category, setCategory] = useState("SCHOLARLY_SECONDARY_EVIDENCE");
  const [licence, setLicence] = useState("CC-BY-4.0");

  // Add Claim form
  const [claimText, setClaimText] = useState("");
  const [claimSubject, setClaimSubject] = useState("Language");
  const [claimSourceId, setClaimSourceId] = useState("");

  // Attach Evidence form
  const [evSourceId, setEvSourceId] = useState("");
  const [evRelType, setEvRelType] = useState<"SUPPORTS" | "CONTRADICTS" | "QUALIFIES">("SUPPORTS");
  const [evNotes, setEvNotes] = useState("");

  // Hybrid Historical Search
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState("all");
  const [searchCat, setSearchCat] = useState("");
  const [searchRes, setSearchRes] = useState<HybridSearchResponse | null>(null);
  const [searching, setSearching] = useState(false);

  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [s, c] = await Promise.all([
      knowledgeApi.listSources(),
      knowledgeApi.listClaims(),
    ]);
    setSources(s.items);
    setClaims(c.items);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAddSource = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    await knowledgeApi.createSource({
      source_type: "SCHOLARLY_PUBLICATION",
      title: title.trim(),
      author: author.trim() || undefined,
      source_quality: quality,
      source_category: category,
      licence: licence.trim() || "UNSPECIFIED",
    });
    setTitle("");
    setAuthor("");
    setNotice("Registered bibliographic source with explicit 5-tier epistemic category.");
    await load();
  };

  const handleAddClaim = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!claimText.trim()) return;
    await knowledgeApi.createClaim({
      subject_type: claimSubject,
      subject_id: "research_topic",
      predicate: "ATTESTED_AS",
      claim_text: claimText.trim(),
      source_id: claimSourceId || undefined,
      epistemic_category: "SCHOLARLY_INTERPRETATION",
    });
    setClaimText("");
    setNotice("Created historical claim as DRAFT.");
    await load();
  };

  const inspectClaim = async (claimId: string) => {
    setProvenance(await knowledgeApi.getClaimProvenance(claimId));
  };

  const handleAttachEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!provenance || !evSourceId) return;
    await knowledgeApi.attachEvidence(String(provenance.claim.id), {
      source_id: evSourceId,
      relationship_type: evRelType,
      notes: evNotes.trim() || undefined,
    });
    setEvNotes("");
    setNotice(`Attached ${evRelType} evidence record.`);
    await inspectClaim(String(provenance.claim.id));
  };

  const handleHybridSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    setSearching(true);
    try {
      const res = await knowledgeApi.hybridSearch({
        q: searchQuery.trim(),
        matchMode: searchMode,
        sourceCategory: searchCat || undefined,
      });
      setSearchRes(res);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Source Explorer, Evidence & Hybrid Search</h1>
        <p className="text-secondary-ui mt-1">
          5-tier epistemic source registry, supporting vs contradicting evidence claims, and hybrid
          retrieval separating exact original-text matches from approximate phonetic/linguistic comparisons.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {/* Hybrid Historical Search Panel */}
      <section className="panel-surface flex flex-col gap-3">
        <h2 className="text-section-heading">Hybrid Historical Research Search</h2>
        <form onSubmit={handleHybridSearch} className="grid grid-cols-1 md:grid-cols-5 gap-2">
          <input
            className="input-standard md:col-span-2"
            placeholder="Search passages, transliterations, phonetics, 1–64 symbols, claims…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            required
          />
          <select className="input-standard text-[12px]" value={searchMode} onChange={(e) => setSearchMode(e.target.value)}>
            <option value="all">All Modes</option>
            <option value="exact">Exact Original Text</option>
            <option value="normalized">Normalized Text</option>
            <option value="transliteration">Transliteration</option>
            <option value="phonetic">Phonetic / Mula-Varna</option>
            <option value="script_character">Script Character / Grapheme</option>
            <option value="vocabulary">Historical Vocabulary</option>
          </select>
          <select className="input-standard text-[12px]" value={searchCat} onChange={(e) => setSearchCat(e.target.value)}>
            <option value="">All Source Categories</option>
            {SOURCE_CATEGORIES.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
          <button type="submit" disabled={searching} className="btn-primary btn-compact">
            <Search className="w-3.5 h-3.5" />
            {searching ? "Searching…" : "Search Corpus"}
          </button>
        </form>

        {searchRes && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2 border-t border-[var(--border-neutral)]">
            <div className="flex flex-col gap-2">
              <div className="text-[12px] font-semibold text-[var(--brand-text-deep)]">
                Exact Textual Matches ({searchRes.exact_matches.length})
              </div>
              {searchRes.exact_matches.length === 0 ? (
                <p className="text-metadata">No exact original-text matches.</p>
              ) : (
                searchRes.exact_matches.map((m, idx) => (
                  <div key={idx} className="p-2.5 rounded bg-[var(--bg-page)] border border-[var(--brand-border)] text-[12px]">
                    <div className="font-mono-tech text-[11px] font-semibold">
                      {String(m.entity_type)} · {String(m.match_type)}
                    </div>
                    <div className="mt-0.5">{String(m.original_text || m.matched_value || m.claim_text || "")}</div>
                  </div>
                ))
              )}
            </div>
            <div className="flex flex-col gap-2">
              <div className="text-[12px] font-semibold text-[var(--accent-hover)]">
                Approximate Linguistic / Phonetic Comparisons ({searchRes.approximate_comparisons.length})
              </div>
              {searchRes.approximate_comparisons.length === 0 ? (
                <p className="text-metadata">No approximate comparisons returned.</p>
              ) : (
                searchRes.approximate_comparisons.map((m, idx) => (
                  <div key={idx} className="p-2.5 rounded bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[12px]">
                    <div className="font-mono-tech text-[11px] font-semibold">
                      {String(m.entity_type)} · {String(m.match_type)}
                    </div>
                    <div className="mt-0.5">{String(m.matched_value || m.claim_text || m.canonical_name || "")}</div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </section>

      {/* Register Bibliographic Source */}
      <form onSubmit={handleAddSource} className="panel-compact grid grid-cols-1 md:grid-cols-6 gap-2.5">
        <input className="input-standard md:col-span-2" placeholder="Source title (edition, catalogue, inscription, monograph)" value={title} onChange={(e) => setTitle(e.target.value)} required />
        <input className="input-standard" placeholder="Author / Editor" value={author} onChange={(e) => setAuthor(e.target.value)} />
        <select className="input-standard text-[12px]" value={category} onChange={(e) => setCategory(e.target.value)}>
          {SOURCE_CATEGORIES.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
        <select className="input-standard text-[12px]" value={quality} onChange={(e) => setQuality(e.target.value)}>
          <option value="TIER_A">Tier A — Primary / Critical</option>
          <option value="TIER_B">Tier B — Scholarly Reference</option>
          <option value="TIER_C">Tier C — Secondary</option>
          <option value="TIER_D">Tier D — Informal / Unverified</option>
        </select>
        <div className="flex gap-2">
          <input className="input-standard text-[12px]" placeholder="Licence" value={licence} onChange={(e) => setLicence(e.target.value)} />
          <button type="submit" className="btn-primary shrink-0">
            <Plus className="w-4 h-4" />
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <section className="panel-surface p-0 overflow-hidden">
          <div className="px-4 py-3 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] text-[12px] font-semibold">
            Registered Sources ({sources.length})
          </div>
          <div className="divide-y divide-[var(--border-neutral)]">
            {sources.length === 0 ? (
              <div className="p-6 text-secondary-ui">No sources registered yet.</div>
            ) : (
              sources.map((s) => (
                <div key={String(s.id)} className="p-3.5 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="font-medium text-[14px]">{String(s.title)}</div>
                    <div className="text-metadata font-mono-tech">
                      {String(s.source_category || "SCHOLARLY_SECONDARY_EVIDENCE")} · {String(s.source_quality)} ·{" "}
                      {String(s.author || "Author unspecified")}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusBadge status={String(s.verification_status)} compact />
                    {s.verification_status !== "APPROVED" && (
                      <button
                        type="button"
                        onClick={async () => {
                          await knowledgeApi.reviewEntity("Source", String(s.id), "APPROVED", "Verified source");
                          await load();
                        }}
                        className="btn-secondary btn-compact"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        <section className="panel-surface flex flex-col gap-4">
          <h2 className="text-section-heading">Historical Claims & Evidence ({claims.length})</h2>
          <form onSubmit={handleAddClaim} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              className="input-standard sm:col-span-2 text-[12px]"
              placeholder="Record a research claim (labeled unverified until reviewed)"
              value={claimText}
              onChange={(e) => setClaimText(e.target.value)}
              required
            />
            <select className="input-standard text-[12px]" value={claimSubject} onChange={(e) => setClaimSubject(e.target.value)}>
              <option value="Language">Language</option>
              <option value="Script">Script</option>
              <option value="MulaVarna">MulaVarna</option>
              <option value="HistoricalWitness">Witness</option>
            </select>
            <select className="input-standard sm:col-span-2 text-[12px]" value={claimSourceId} onChange={(e) => setClaimSourceId(e.target.value)}>
              <option value="">Attach primary source (optional)…</option>
              {sources.map((s) => (
                <option key={String(s.id)} value={String(s.id)}>
                  {String(s.title).slice(0, 52)}
                </option>
              ))}
            </select>
            <button type="submit" className="btn-secondary btn-compact">
              <Plus className="w-3.5 h-3.5" /> Add Claim
            </button>
          </form>

          {claims.length === 0 ? (
            <p className="text-secondary-ui">No historical claims recorded yet.</p>
          ) : (
            <div className="divide-y divide-[var(--border-neutral)]">
              {claims.map((c) => (
                <div
                  key={String(c.id)}
                  onClick={() => inspectClaim(String(c.id))}
                  className="py-3 cursor-pointer hover:bg-[var(--bg-page)] px-2 rounded-[6px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-[13px]">{String(c.claim_text)}</span>
                    <StatusBadge status={String(c.reviewer_status)} compact />
                  </div>
                  <div className="text-metadata font-mono-tech mt-0.5">
                    {String(c.subject_type)} · {String(c.predicate)} · {String(c.epistemic_category)}
                  </div>
                </div>
              ))}
            </div>
          )}

          {provenance && (
            <div className="p-3.5 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] flex flex-col gap-2.5">
              <div className="text-[12px] font-semibold">Selected Claim Provenance</div>
              <div className="text-[12px]">
                Supporting: <strong>{provenance.supporting.length}</strong> · Contradicting:{" "}
                <strong>{provenance.contradicting.length}</strong>
              </div>
              {provenance.supporting.map((e) => (
                <div key={String(e.id)} className="text-[11px] text-[var(--brand-text-deep)]">
                  SUPPORTS: {String((e.source as Record<string, unknown>)?.title || e.source_id)} ({String(e.notes || "no note")})
                </div>
              ))}
              {provenance.contradicting.map((e) => (
                <div key={String(e.id)} className="text-[11px] text-[var(--accent-hover)]">
                  CONTRADICTS: {String((e.source as Record<string, unknown>)?.title || e.source_id)} ({String(e.notes || "no note")})
                </div>
              ))}
              <form onSubmit={handleAttachEvidence} className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-[var(--border-neutral)]">
                <select className="input-standard text-[11px]" value={evSourceId} onChange={(e) => setEvSourceId(e.target.value)} required>
                  <option value="">Source…</option>
                  {sources.map((s) => (
                    <option key={String(s.id)} value={String(s.id)}>
                      {String(s.title).slice(0, 42)}
                    </option>
                  ))}
                </select>
                <select
                  className="input-standard text-[11px]"
                  value={evRelType}
                  onChange={(e) => setEvRelType(e.target.value as "SUPPORTS" | "CONTRADICTS" | "QUALIFIES")}
                >
                  <option value="SUPPORTS">SUPPORTS</option>
                  <option value="CONTRADICTS">CONTRADICTS</option>
                  <option value="QUALIFIES">QUALIFIES</option>
                </select>
                <div className="flex gap-1.5">
                  <input
                    className="input-standard text-[11px]"
                    placeholder="Folio / note"
                    value={evNotes}
                    onChange={(e) => setEvNotes(e.target.value)}
                  />
                  <button type="submit" className="btn-secondary btn-compact shrink-0">
                    Link
                  </button>
                </div>
              </form>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

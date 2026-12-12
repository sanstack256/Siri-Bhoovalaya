"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, CheckCircle2 } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function SourcesAndEvidencePage() {
  const [sources, setSources] = useState<Array<Record<string, unknown>>>([]);
  const [claims, setClaims] = useState<Array<Record<string, unknown>>>([]);
  const [provenance, setProvenance] = useState<{
    claim: Record<string, unknown>;
    supporting: Array<Record<string, unknown>>;
    contradicting: Array<Record<string, unknown>>;
  } | null>(null);
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [quality, setQuality] = useState("TIER_A");
  const [licence, setLicence] = useState("CC-BY-4.0");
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
      licence: licence.trim() || "UNSPECIFIED",
    });
    setTitle("");
    setAuthor("");
    setNotice("Registered bibliographic source for verification.");
    await load();
  };

  const inspectClaim = async (claimId: string) => {
    setProvenance(await knowledgeApi.getClaimProvenance(claimId));
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Source Library & Evidence Explorer</h1>
        <p className="text-secondary-ui mt-1">
          Central bibliographic registry (Tiers A–D), licensing provenance, and historical claims with supporting and contradictory evidence.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      <form onSubmit={handleAddSource} className="panel-compact grid grid-cols-1 md:grid-cols-5 gap-3">
        <input className="input-standard md:col-span-2" placeholder="Source title (edition, catalogue, monograph)" value={title} onChange={(e) => setTitle(e.target.value)} required />
        <input className="input-standard" placeholder="Author / Editor" value={author} onChange={(e) => setAuthor(e.target.value)} />
        <select className="input-standard" value={quality} onChange={(e) => setQuality(e.target.value)}>
          <option value="TIER_A">Tier A — Primary / Critical</option>
          <option value="TIER_B">Tier B — Scholarly Reference</option>
          <option value="TIER_C">Tier C — Secondary / Needs Eval</option>
          <option value="TIER_D">Tier D — Informal / Unverified</option>
        </select>
        <div className="flex gap-2">
          <input className="input-standard" placeholder="Licence" value={licence} onChange={(e) => setLicence(e.target.value)} />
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
                  <div>
                    <div className="font-medium text-[14px]">{String(s.title)}</div>
                    <div className="text-metadata font-mono-tech">
                      {String(s.source_quality)} · {String(s.author || "Author unspecified")} · Licence: {String(s.licence)}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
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
            <div className="p-3.5 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] flex flex-col gap-2">
              <div className="text-[12px] font-semibold">Selected Claim Provenance</div>
              <div className="text-[12px]">
                Supporting sources: <strong>{provenance.supporting.length}</strong> · Contradictory sources:{" "}
                <strong>{provenance.contradicting.length}</strong>
              </div>
              {provenance.contradicting.map((e) => (
                <div key={String(e.id)} className="text-[11px] text-[var(--accent-hover)]">
                  CONTRADICTS: {String((e.source as Record<string, unknown>)?.title || e.source_id)} ({String(e.notes || "no note")})
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

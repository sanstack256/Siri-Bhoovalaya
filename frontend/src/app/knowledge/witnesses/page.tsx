"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, CheckCircle2 } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function WitnessCataloguePage() {
  const [witnesses, setWitnesses] = useState<Array<Record<string, unknown>>>([]);
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null);
  const [passages, setPassages] = useState<Array<Record<string, unknown>>>([]);
  const [title, setTitle] = useState("");
  const [witnessType, setWitnessType] = useState("MANUSCRIPT");
  const [datingBasis, setDatingBasis] = useState("UNCERTAIN_ATTRIBUTION");
  const [compMin, setCompMin] = useState("");
  const [msMin, setMsMin] = useState("");
  const [edMin, setEdMin] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await knowledgeApi.listWitnesses();
    setWitnesses(res.items);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openWitness = async (w: Record<string, unknown>) => {
    setSelected(w);
    const res = await knowledgeApi.getWitness(String(w.id));
    setPassages(res.passages);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setNotice(null);
    const res = await knowledgeApi.createWitness({
      title: title.trim(),
      witness_type: witnessType,
      dating_basis: datingBasis,
      composition_date_min: compMin ? Number(compMin) : undefined,
      manuscript_date_min: msMin ? Number(msMin) : undefined,
      edition_date_min: edMin ? Number(edMin) : undefined,
    });
    setTitle("");
    setCompMin("");
    setMsMin("");
    setEdMin("");
    if (res.chronology_warnings.length > 0) {
      setNotice(`Created as DRAFT with chronology warnings: ${res.chronology_warnings.join(" ")}`);
    } else {
      setNotice("Created historical witness as DRAFT.");
    }
    await load();
  };

  const handleApprove = async (id: string) => {
    await knowledgeApi.reviewEntity("HistoricalWitness", id, "APPROVED", "Approved in Witness Catalogue");
    setNotice("Witness approved and projected into FalkorDB.");
    await load();
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Historical Witness Catalogue</h1>
        <p className="text-secondary-ui mt-1">
          Primary and secondary witnesses maintaining strictly separated Composition, Surviving Manuscript, and Modern Edition dates.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      <form onSubmit={handleCreate} className="panel-compact grid grid-cols-1 md:grid-cols-6 gap-2.5">
        <input className="input-standard md:col-span-2" placeholder="Witness title" value={title} onChange={(e) => setTitle(e.target.value)} required />
        <select className="input-standard" value={witnessType} onChange={(e) => setWitnessType(e.target.value)}>
          <option value="MANUSCRIPT">Manuscript</option>
          <option value="INSCRIPTION">Inscription</option>
          <option value="PUBLISHED_EDITION">Published Edition</option>
          <option value="GRAMMAR">Grammar</option>
          <option value="DICTIONARY">Historical Dictionary</option>
        </select>
        <input className="input-standard font-mono-tech" type="number" placeholder="Comp. yr" value={compMin} onChange={(e) => setCompMin(e.target.value)} />
        <input className="input-standard font-mono-tech" type="number" placeholder="MS yr" value={msMin} onChange={(e) => setMsMin(e.target.value)} />
        <div className="flex gap-2">
          <input className="input-standard font-mono-tech" type="number" placeholder="Ed. yr" value={edMin} onChange={(e) => setEdMin(e.target.value)} />
          <button type="submit" className="btn-primary shrink-0">
            <Plus className="w-4 h-4" />
          </button>
        </div>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_380px] gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="divide-y divide-[var(--border-neutral)]">
            {witnesses.length === 0 ? (
              <div className="p-6 text-secondary-ui">No historical witnesses registered yet.</div>
            ) : (
              witnesses.map((w) => (
                <div
                  key={String(w.id)}
                  onClick={() => openWitness(w)}
                  className={`p-4 flex flex-wrap items-center justify-between gap-3 cursor-pointer hover:bg-[var(--bg-page)] ${
                    selected?.id === w.id ? "bg-[var(--brand-surface-light)]/50" : ""
                  }`}
                >
                  <div>
                    <div className="font-semibold text-[14px]">{String(w.title)}</div>
                    <div className="text-metadata font-mono-tech">
                      {String(w.witness_type)} · Basis: {String(w.dating_basis)}
                    </div>
                    <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] mt-1">
                      Composition: {String(w.composition_date_min ?? "—")}–{String(w.composition_date_max ?? "—")} | Manuscript:{" "}
                      {String(w.manuscript_date_min ?? "—")}–{String(w.manuscript_date_max ?? "—")} | Edition:{" "}
                      {String(w.edition_date_min ?? "—")}–{String(w.edition_date_max ?? "—")}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={String(w.reviewer_status)} compact />
                    {w.reviewer_status !== "APPROVED" && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleApprove(String(w.id));
                        }}
                        className="btn-secondary btn-compact"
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
        </div>

        <div className="panel-compact flex flex-col gap-3">
          <h2 className="text-subheading">Witness Passages ({passages.length})</h2>
          {!selected ? (
            <p className="text-secondary-ui">Select a witness to inspect its three date dimensions and linked passages.</p>
          ) : passages.length === 0 ? (
            <p className="text-secondary-ui">No passages attached to this witness yet.</p>
          ) : (
            passages.map((p) => (
              <div key={String(p.id)} className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-page)] text-[12px]">
                <div className="font-mono-tech text-[11px] text-[var(--text-secondary)]">
                  {String(p.segment_type)} · Folio {String(p.page_or_folio_start || "—")}
                </div>
                <div className="mt-1 font-medium">{String(p.original_text)}</div>
                {p.normalized_text ? (
                  <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
                    Normalized ({String(p.normalization_version)}): {String(p.normalized_text)}
                  </div>
                ) : null}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

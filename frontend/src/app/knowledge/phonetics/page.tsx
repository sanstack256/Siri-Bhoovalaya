"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function PhoneticCataloguePage() {
  const [units, setUnits] = useState<Array<Record<string, unknown>>>([]);
  const [mulaVarnas, setMulaVarnas] = useState<Array<Record<string, unknown>>>([]);
  const [puId, setPuId] = useState("");
  const [puIpa, setPuIpa] = useState("");
  const [mvId, setMvId] = useState("");
  const [mvLabel, setMvLabel] = useState("");

  const load = useCallback(async () => {
    const [u, m] = await Promise.all([
      knowledgeApi.listPhoneticUnits(),
      knowledgeApi.listMulaVarnas(),
    ]);
    setUnits(u.items);
    setMulaVarnas(m.items);
  }, []);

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
    await load();
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Phonetic & Mula-Varna Catalogue</h1>
        <p className="text-secondary-ui mt-1">
          Maintains strict conceptual separation between Phonetic Units, Mula-Varna records, and Script Characters. No speculative numerical mappings are seeded.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="panel-surface flex flex-col gap-4">
          <h2 className="text-section-heading">Phonetic Units ({units.length})</h2>
          <form onSubmit={addUnit} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input className="input-standard" placeholder="Identifier" value={puId} onChange={(e) => setPuId(e.target.value)} required />
            <input className="input-standard" placeholder="IPA / Description" value={puIpa} onChange={(e) => setPuIpa(e.target.value)} required />
            <button type="submit" className="btn-primary">
              <Plus className="w-4 h-4" /> Add Unit
            </button>
          </form>
          <div className="divide-y divide-[var(--border-neutral)]">
            {units.length === 0 ? (
              <p className="text-secondary-ui py-3">No phonetic units recorded yet.</p>
            ) : (
              units.map((u) => (
                <div key={String(u.id)} className="py-2.5 flex items-center justify-between">
                  <div>
                    <div className="font-mono-tech font-medium text-[13px]">{String(u.canonical_identifier)}</div>
                    <div className="text-metadata">{String(u.ipa_or_description)}</div>
                  </div>
                  <StatusBadge status={String(u.review_status)} compact />
                </div>
              ))
            )}
          </div>
        </section>

        <section className="panel-surface flex flex-col gap-4">
          <h2 className="text-section-heading">Mula-Varna Records ({mulaVarnas.length})</h2>
          <form onSubmit={addMulaVarna} className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input className="input-standard" placeholder="Identifier" value={mvId} onChange={(e) => setMvId(e.target.value)} required />
            <input className="input-standard" placeholder="Source label" value={mvLabel} onChange={(e) => setMvLabel(e.target.value)} required />
            <button type="submit" className="btn-accent">
              <Plus className="w-4 h-4" /> Add Mula-Varna
            </button>
          </form>
          <div className="divide-y divide-[var(--border-neutral)]">
            {mulaVarnas.length === 0 ? (
              <p className="text-secondary-ui py-3">No Mula-Varna records entered yet. Add source-backed records for specialist review.</p>
            ) : (
              mulaVarnas.map((m) => (
                <div key={String(m.id)} className="py-2.5 flex items-center justify-between">
                  <div>
                    <div className="font-mono-tech font-medium text-[13px]">{String(m.canonical_identifier)}</div>
                    <div className="text-metadata">{String(m.source_label)}</div>
                  </div>
                  <StatusBadge status={String(m.review_status)} compact />
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

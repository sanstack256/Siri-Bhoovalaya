"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Search, CheckCircle2 } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function LanguageCataloguePage() {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([]);
  const [families, setFamilies] = useState<Array<Record<string, unknown>>>([]);
  const [scriptsById, setScriptsById] = useState<Record<string, string>>({});
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null);
  const [detail, setDetail] = useState<{
    varieties: Array<Record<string, unknown>>;
    witnesses: Array<Record<string, unknown>>;
    claims: Array<Record<string, unknown>>;
  } | null>(null);

  // Create language state
  const [canonicalName, setCanonicalName] = useState("");
  const [nativeName, setNativeName] = useState("");
  const [stage, setStage] = useState("");
  const [scope, setScope] = useState("");
  const [tradition, setTradition] = useState("");

  // Create variety state
  const [varName, setVarName] = useState("");
  const [varType, setVarType] = useState("HISTORICAL_STAGE");
  const [varRegion, setVarRegion] = useState("");

  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [res, fams, scs] = await Promise.all([
      knowledgeApi.listLanguages(search.trim() || undefined),
      knowledgeApi.listLanguageFamilies(),
      knowledgeApi.listScripts(),
    ]);
    setItems(res.items);
    setFamilies(fams.items);
    const map: Record<string, string> = {};
    for (const s of scs.items) {
      map[String(s.id)] = String(s.canonical_name);
    }
    setScriptsById(map);
  }, [search]);

  useEffect(() => {
    load();
  }, [load]);

  const openDetail = async (item: Record<string, unknown>) => {
    setSelected(item);
    const res = await knowledgeApi.getLanguage(String(item.id));
    setDetail({ varieties: res.varieties, witnesses: res.witnesses, claims: res.claims });
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canonicalName.trim()) return;
    setNotice(null);
    const res = await knowledgeApi.createLanguage({
      canonical_name: canonicalName.trim(),
      native_name: nativeName.trim() || undefined,
      historical_stage: stage.trim() || undefined,
      geographic_scope: scope.trim() || undefined,
      literary_tradition: tradition.trim() || undefined,
    });
    setCanonicalName("");
    setNativeName("");
    setStage("");
    setScope("");
    setTradition("");
    if (res.duplicate_candidates.length > 0) {
      setNotice(
        `Created as DRAFT. Potential duplicates detected (${res.duplicate_candidates.length}); review before approving.`
      );
    } else {
      setNotice("Created language record as DRAFT.");
    }
    await load();
  };

  const handleCreateVariety = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !varName.trim()) return;
    await knowledgeApi.createLanguageVariety({
      parent_language_id: String(selected.id),
      canonical_name: varName.trim(),
      variety_type: varType,
      geographic_region: varRegion.trim() || undefined,
    });
    setVarName("");
    setVarRegion("");
    setNotice("Added language variety as DRAFT.");
    await openDetail(selected);
  };

  const handleApprove = async (id: string) => {
    await knowledgeApi.reviewEntity("Language", id, "APPROVED", "Approved in Language Catalogue UI");
    setNotice("Approved and projected into FalkorDB Knowledge Graph.");
    await load();
  };

  const witnessScripts = Array.from(
    new Set(
      (detail?.witnesses || [])
        .map((w) => (w.script_id ? String(w.script_id) : ""))
        .filter(Boolean)
    )
  );

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Language Explorer</h1>
        <p className="text-secondary-ui mt-1">
          Independent historical languages, language families, varieties, literary traditions, grammatical/phonological
          characteristics, and source-backed witness script links (never conflating script with language).
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {families.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] font-semibold text-[var(--text-secondary)]">Language Families:</span>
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

      <form onSubmit={handleCreate} className="panel-compact grid grid-cols-1 md:grid-cols-6 gap-3">
        <input className="input-standard" placeholder="Canonical name (e.g. Old Kannada)" value={canonicalName} onChange={(e) => setCanonicalName(e.target.value)} required />
        <input className="input-standard" placeholder="Native name" value={nativeName} onChange={(e) => setNativeName(e.target.value)} />
        <input className="input-standard" placeholder="Historical stage" value={stage} onChange={(e) => setStage(e.target.value)} />
        <input className="input-standard" placeholder="Geographic scope" value={scope} onChange={(e) => setScope(e.target.value)} />
        <input className="input-standard" placeholder="Literary tradition" value={tradition} onChange={(e) => setTradition(e.target.value)} />
        <button type="submit" className="btn-primary">
          <Plus className="w-4 h-4" />
          Add Language
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_410px] gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="p-3 border-b border-[var(--border-neutral)] relative">
            <Search className="w-4 h-4 text-[var(--text-secondary)] absolute left-6 top-1/2 -translate-y-1/2" />
            <input
              className="input-standard !pl-9"
              placeholder="Filter languages by name or region…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div className="divide-y divide-[var(--border-neutral)]">
            {items.length === 0 ? (
              <div className="p-6 text-secondary-ui">
                No languages recorded yet. Import initial categories from Historical Knowledge dashboard or add one above.
              </div>
            ) : (
              items.map((item) => (
                <div
                  key={String(item.id)}
                  onClick={() => openDetail(item)}
                  className={`p-4 flex items-center justify-between gap-3 cursor-pointer hover:bg-[var(--bg-page)] ${
                    selected?.id === item.id ? "bg-[var(--brand-surface-light)]/50" : ""
                  }`}
                >
                  <div>
                    <div className="font-semibold text-[14px]">
                      {String(item.canonical_name)}{" "}
                      {item.native_name ? (
                        <span className="text-[var(--text-secondary)] font-normal">
                          ({String(item.native_name)})
                        </span>
                      ) : null}
                    </div>
                    <div className="text-metadata">
                      {String(item.historical_stage || "Stage unspecified")} ·{" "}
                      {String(item.geographic_scope || "Region unspecified")}
                      {item.literary_tradition ? ` · ${String(item.literary_tradition)}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={String(item.reviewer_status)} compact />
                    {item.reviewer_status !== "APPROVED" && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleApprove(String(item.id));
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
          <h2 className="text-subheading">Language Profile</h2>
          {!selected ? (
            <p className="text-secondary-ui">
              Select a language to inspect its varieties, phonetic/grammatical profile, witness-attested scripts, and claims.
            </p>
          ) : (
            <>
              <div className="font-semibold text-[15px]">{String(selected.canonical_name)}</div>
              <div className="text-metadata font-mono-tech">ID: {String(selected.id)}</div>
              {selected.literary_tradition ? (
                <div className="text-[12px]">
                  <strong>Literary Tradition:</strong> {String(selected.literary_tradition)}
                </div>
              ) : null}
              {selected.description ? <p className="text-[13px]">{String(selected.description)}</p> : null}

              {/* Witness-Backed Related Scripts */}
              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Attested Scripts via Witnesses ({witnessScripts.length})
              </div>
              {witnessScripts.length === 0 ? (
                <div className="text-[12px] text-[var(--text-secondary)]">
                  No witness-backed script attestations linked yet.
                </div>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {witnessScripts.map((sid) => (
                    <span
                      key={sid}
                      className="px-2 py-0.5 rounded text-[11px] font-mono-tech bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)]"
                    >
                      {scriptsById[sid] || sid}
                    </span>
                  ))}
                </div>
              )}

              {/* Varieties & Inline Create */}
              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Language Varieties ({detail?.varieties.length ?? 0})
              </div>
              {detail?.varieties.map((v) => (
                <div key={String(v.id)} className="text-[12px] text-[var(--text-secondary)]">
                  • {String(v.canonical_name)} ({String(v.variety_type)})
                </div>
              ))}
              <form onSubmit={handleCreateVariety} className="grid grid-cols-1 gap-1.5 pt-1">
                <input
                  className="input-standard text-[12px]"
                  placeholder="Add dialect / historical variety"
                  value={varName}
                  onChange={(e) => setVarName(e.target.value)}
                  required
                />
                <div className="grid grid-cols-2 gap-1.5">
                  <select className="input-standard text-[12px]" value={varType} onChange={(e) => setVarType(e.target.value)}>
                    <option value="HISTORICAL_STAGE">HISTORICAL_STAGE</option>
                    <option value="DIALECT">DIALECT</option>
                    <option value="REGIONAL_VARIETY">REGIONAL_VARIETY</option>
                    <option value="LITERARY_VARIETY">LITERARY_VARIETY</option>
                    <option value="REGISTER">REGISTER</option>
                  </select>
                  <input
                    className="input-standard text-[12px]"
                    placeholder="Region"
                    value={varRegion}
                    onChange={(e) => setVarRegion(e.target.value)}
                  />
                </div>
                <button type="submit" className="btn-secondary btn-compact">
                  <Plus className="w-3.5 h-3.5" /> Add Variety
                </button>
              </form>

              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Linked Witnesses ({detail?.witnesses.length ?? 0})
              </div>
              {detail?.witnesses.map((w) => (
                <div key={String(w.id)} className="text-[12px] text-[var(--text-secondary)]">
                  • {String(w.title)}
                </div>
              ))}

              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Historical Claims ({detail?.claims.length ?? 0})
              </div>
              {detail?.claims.map((c) => (
                <div key={String(c.id)} className="text-[12px] text-[var(--text-secondary)]">
                  • {String(c.claim_text)}
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

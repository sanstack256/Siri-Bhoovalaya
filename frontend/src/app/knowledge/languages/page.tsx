"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, Search, CheckCircle2 } from "lucide-react";
import { knowledgeApi } from "@/lib/knowledgeApi";
import { StatusBadge } from "@/components/StatusBadge";

export default function LanguageCataloguePage() {
  const [items, setItems] = useState<Array<Record<string, unknown>>>([]);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null);
  const [detail, setDetail] = useState<{
    varieties: Array<Record<string, unknown>>;
    witnesses: Array<Record<string, unknown>>;
    claims: Array<Record<string, unknown>>;
  } | null>(null);
  const [canonicalName, setCanonicalName] = useState("");
  const [nativeName, setNativeName] = useState("");
  const [stage, setStage] = useState("");
  const [scope, setScope] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await knowledgeApi.listLanguages(search.trim() || undefined);
    setItems(res.items);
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
    });
    setCanonicalName("");
    setNativeName("");
    setStage("");
    setScope("");
    if (res.duplicate_candidates.length > 0) {
      setNotice(`Created as DRAFT. Potential duplicates detected (${res.duplicate_candidates.length}); review before approving.`);
    } else {
      setNotice("Created language record as DRAFT.");
    }
    await load();
  };

  const handleApprove = async (id: string) => {
    await knowledgeApi.reviewEntity("Language", id, "APPROVED", "Approved in Language Catalogue UI");
    setNotice("Approved and projected into FalkorDB Knowledge Graph.");
    await load();
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-main-heading">Language Catalogue</h1>
        <p className="text-secondary-ui mt-1">
          Independent historical language and variety records with nullable attestation ranges and provenance review.
        </p>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      <form onSubmit={handleCreate} className="panel-compact grid grid-cols-1 md:grid-cols-5 gap-3">
        <input className="input-standard" placeholder="Canonical name (e.g. Old Kannada)" value={canonicalName} onChange={(e) => setCanonicalName(e.target.value)} required />
        <input className="input-standard" placeholder="Native name (optional)" value={nativeName} onChange={(e) => setNativeName(e.target.value)} />
        <input className="input-standard" placeholder="Historical stage" value={stage} onChange={(e) => setStage(e.target.value)} />
        <input className="input-standard" placeholder="Geographic scope" value={scope} onChange={(e) => setScope(e.target.value)} />
        <button type="submit" className="btn-primary">
          <Plus className="w-4 h-4" />
          Add Language
        </button>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_380px] gap-4 items-start">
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
              <div className="p-6 text-secondary-ui">No languages recorded yet. Import initial categories from Historical Knowledge dashboard or add one above.</div>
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
            <p className="text-secondary-ui">Select a language to inspect its varieties, witnesses, and historical claims.</p>
          ) : (
            <>
              <div className="font-semibold text-[15px]">{String(selected.canonical_name)}</div>
              <div className="text-metadata font-mono-tech">ID: {String(selected.id)}</div>
              {selected.description ? <p className="text-[13px]">{String(selected.description)}</p> : null}
              <div className="text-[12px] font-semibold pt-2 border-t border-[var(--border-neutral)]">
                Varieties ({detail?.varieties.length ?? 0})
              </div>
              {detail?.varieties.map((v) => (
                <div key={String(v.id)} className="text-[12px] text-[var(--text-secondary)]">
                  • {String(v.canonical_name)} ({String(v.variety_type)})
                </div>
              ))}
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

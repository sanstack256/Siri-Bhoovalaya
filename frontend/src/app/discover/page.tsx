"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  XCircle,
  GitBranch,
  RefreshCw,
  Compass,
  Sparkles,
  AlertTriangle,
  ExternalLink,
} from "lucide-react";
import {
  intelligenceApi,
  type IntelDiscoveryItem,
  type IntelWorkspaceOverview,
} from "@/lib/intelligenceApi";

type TabId = "shlokas" | "bandhas" | "patterns" | "vocab_concepts" | "candidates_cross";

export default function DiscoveryWorkspacePage() {
  const [workspace, setWorkspace] = useState<IntelWorkspaceOverview | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [syncing, setSyncing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>("shlokas");

  // Multi-facet filters (Puta, Bandha, Language, Similarity Type, Min Confidence, Verification Status)
  const [filterPuta, setFilterPuta] = useState<string>("");
  const [filterBandha, setFilterBandha] = useState<string>("");
  const [filterLanguage, setFilterLanguage] = useState<string>("");
  const [filterSimType, setFilterSimType] = useState<string>("");
  const [minConfidence, setMinConfidence] = useState<number>(0.0);
  const [filterStatus, setFilterStatus] = useState<string>("ACTIVE");
  const [verifyingId, setVerifyingId] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await intelligenceApi.getWorkspace();
      setWorkspace(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Discovery Workspace.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  const handleResync = async () => {
    setSyncing(true);
    try {
      await intelligenceApi.sync(true);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-sync failed.");
    } finally {
      setSyncing(false);
    }
  };

  const handleVerify = async (discoveryId: string, decision: "ACCEPTED" | "REJECTED" | "CANDIDATE") => {
    setVerifyingId(discoveryId);
    try {
      await intelligenceApi.verifyDiscovery(discoveryId, {
        decision,
        reviewer_id: "researcher",
      });
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification update failed.");
    } finally {
      setVerifyingId(null);
    }
  };

  const applyDiscoveryFilters = useCallback(
    (items: IntelDiscoveryItem[]) => {
      return items
        .filter((it) => {
          if (filterPuta && !it.puta_ids.includes(filterPuta)) return false;
          if (filterBandha && !it.bandha_ids.includes(filterBandha)) return false;
          if (
            filterLanguage &&
            !it.languages.some((lg) => lg.toLowerCase().includes(filterLanguage.toLowerCase()))
          ) {
            return false;
          }
          if (filterStatus === "ACTIVE" && it.verification_status === "REJECTED") return false;
          if (filterStatus !== "ACTIVE" && filterStatus !== "ALL" && it.verification_status !== filterStatus) {
            return false;
          }
          const score = filterSimType
            ? Number(it.similarity?.[filterSimType] ?? 0)
            : Number(it.composite_rank_score ?? 0);
          if (score < minConfidence) return false;
          return true;
        })
        .sort((a, b) => {
          const sa = filterSimType ? Number(a.similarity?.[filterSimType] ?? 0) : a.composite_rank_score;
          const sb = filterSimType ? Number(b.similarity?.[filterSimType] ?? 0) : b.composite_rank_score;
          return sb - sa;
        });
    },
    [filterPuta, filterBandha, filterLanguage, filterSimType, minConfidence, filterStatus]
  );

  const filteredShlokas = useMemo(
    () => applyDiscoveryFilters(workspace?.similar_shlokas || []),
    [workspace, applyDiscoveryFilters]
  );
  const filteredBandhas = useMemo(
    () => applyDiscoveryFilters(workspace?.similar_bandhas || []),
    [workspace, applyDiscoveryFilters]
  );
  const filteredCandidates = useMemo(
    () => applyDiscoveryFilters(workspace?.candidate_relationships || []),
    [workspace, applyDiscoveryFilters]
  );

  if (loading && !workspace) {
    return (
      <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
        Computing cross-Bandha, cross-Śloka, phonetic &amp; semantic discoveries from FalkorDB...
      </div>
    );
  }

  return (
    <div className="w-full min-w-0 space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-[18px] font-semibold tracking-tight flex items-center gap-2">
            <Compass className="w-5 h-5 text-[var(--brand-primary)]" />
            Intelligence &amp; Discovery Workspace
          </h1>
          <p className="text-[12.5px] text-[var(--text-secondary)]">
            Deterministic Cross-Bandha geometry, Cross-Śloka multi-dimensional similarity, repeated 1–64 numerical/phonetic motifs, and FalkorDB GraphRAG concept clusters.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/graph"
            className="h-8 px-3 rounded-[6px] bg-[var(--brand-primary)] text-white text-[12px] font-medium inline-flex items-center gap-1.5"
          >
            <GitBranch className="w-3.5 h-3.5" /> Open Obsidian Graph
          </Link>
          <button
            type="button"
            disabled={syncing}
            onClick={handleResync}
            className="h-8 px-3 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "Recomputing..." : "Recompute Sync"}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-[8px] bg-red-50 border border-red-200 text-red-900 text-[12px]">
          {error}
        </div>
      )}

      {/* Corpus & Intelligence Memory Summary Strip */}
      {workspace && (
        <section className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
          {[
            { label: "Verified Putas / Chakras", value: `${workspace.corpus_summary.verified_putas} / ${workspace.corpus_summary.verified_chakras}` },
            { label: "Verified Bandhas", value: workspace.corpus_summary.verified_bandhas },
            { label: "Verified Ślokas", value: workspace.corpus_summary.verified_shlokas },
            { label: "Bandha Comparisons", value: workspace.corpus_summary.total_bandha_comparisons },
            { label: "Śloka Pairs Analyzed", value: workspace.corpus_summary.total_shloka_comparisons },
            {
              label: "Memory (Acc / Cand / Rej)",
              value: `${workspace.corpus_summary.accepted_discoveries} / ${workspace.corpus_summary.candidate_discoveries} / ${workspace.corpus_summary.rejected_discoveries}`,
            },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] px-3 py-2.5"
            >
              <div className="text-[10px] uppercase tracking-wider text-[var(--text-secondary)]">
                {stat.label}
              </div>
              <div className="text-[16px] font-semibold font-mono-tech mt-0.5">{stat.value}</div>
            </div>
          ))}
        </section>
      )}

      {/* Honest Data Limitations Notice */}
      {workspace && workspace.data_limitations.length > 0 && (
        <div className="rounded-[8px] bg-amber-50/70 border border-amber-200 px-3.5 py-2.5 text-[11.5px] text-amber-950 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-700" />
          <div className="space-y-0.5">
            <strong>Corpus Coverage Scope:</strong>{" "}
            {workspace.data_limitations.join(" ")}
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3.5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 text-[12px]">
        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">Puta</label>
          <select
            value={filterPuta}
            onChange={(e) => setFilterPuta(e.target.value)}
            className="w-full h-8 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
          >
            <option value="">All Verified Putas</option>
            <option value="puta:adhyaya1_puta1">Adhyaya 1 · Puta 1</option>
          </select>
        </div>

        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">Bandha</label>
          <select
            value={filterBandha}
            onChange={(e) => setFilterBandha(e.target.value)}
            className="w-full h-8 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
          >
            <option value="">All Bandhas</option>
            <option value="CHAKRA_BANDHA">Chakra Bandha</option>
            <option value="SHRENI_BANDHA">Shreni Bandha</option>
            <option value="NAVAMANKA_BANDHA">Navamanka Bandha</option>
          </select>
        </div>

        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">Language</label>
          <select
            value={filterLanguage}
            onChange={(e) => setFilterLanguage(e.target.value)}
            className="w-full h-8 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
          >
            <option value="">All Languages</option>
            <option value="Old Kannada">Old Kannada</option>
            <option value="Sanskrit">Sanskrit</option>
            <option value="Prakrit">Jain Prakrit</option>
          </select>
        </div>

        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">Similarity Dimension</label>
          <select
            value={filterSimType}
            onChange={(e) => setFilterSimType(e.target.value)}
            className="w-full h-8 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
          >
            <option value="">Weighted Composite</option>
            <option value="numerical">Numerical (1–64)</option>
            <option value="phonetic">Phonetic (64 Mūla Varṇa)</option>
            <option value="lexical">Lexical (Words/Lemmas)</option>
            <option value="grammatical">Grammatical</option>
            <option value="semantic">Semantic (Concepts/Vector)</option>
            <option value="historical">Historical Evidence</option>
            <option value="path">Bandha Path</option>
            <option value="direction">Bandha Direction</option>
            <option value="geometric">Bandha Geometric</option>
          </select>
        </div>

        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">
            Min Score ({Math.round(minConfidence * 100)}%)
          </label>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={minConfidence}
            onChange={(e) => setMinConfidence(Number(e.target.value))}
            className="w-full accent-[var(--brand-primary)] mt-1.5"
          />
        </div>

        <div>
          <label className="block text-[10px] uppercase text-[var(--text-secondary)] mb-1">Verification Status</label>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="w-full h-8 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
          >
            <option value="ACTIVE">Active (Candidate + Accepted)</option>
            <option value="CANDIDATE">Unverified Candidates Only</option>
            <option value="ACCEPTED">Human Accepted Only</option>
            <option value="REJECTED">Rejected Only</option>
            <option value="ALL">All Statuses</option>
          </select>
        </div>
      </section>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[var(--border-neutral)] pb-2 text-[12px]">
        {(
          [
            { id: "shlokas", label: `Similar Śloka Pairs (${filteredShlokas.length})` },
            { id: "bandhas", label: `Cross-Bandha Analysis (${filteredBandhas.length})` },
            {
              id: "patterns",
              label: `Repeated Numerical & Phonetic Patterns (${(workspace?.repeated_numerical_patterns.length || 0) + (workspace?.repeated_phonetic_patterns.length || 0)})`,
            },
            {
              id: "vocab_concepts",
              label: `Shared Vocabulary (${workspace?.shared_vocabulary.length || 0}) & Concepts (${workspace?.shared_concepts.length || 0})`,
            },
            {
              id: "candidates_cross",
              label: `Candidate Review & Recommendations (${filteredCandidates.length})`,
            },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-1.5 rounded-[6px] font-medium transition-colors cursor-pointer ${
              activeTab === tab.id
                ? "bg-[var(--brand-primary)] text-white"
                : "bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* TAB 1: SIMILAR SHLOKA PAIRS */}
      {activeTab === "shlokas" && (
        <div className="space-y-3">
          {filteredShlokas.map((item) => {
            const me = item.matched_elements || {};
            const sharedWords = (me.shared_words as string[]) || [];
            const sharedLemmas = (me.shared_lemmas as string[]) || [];
            const sharedConcepts = (me.shared_concepts as Array<{ name: string }>) || [];
            return (
              <div
                key={item.discovery_id}
                className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        href={`/graph?node=${encodeURIComponent(item.source_node_id)}&mode=local&depth=1`}
                        className="font-semibold text-[14px] hover:underline text-[var(--brand-primary)]"
                      >
                        {String(me.shloka_a_title || item.source_node_id)}
                      </Link>
                      <span className="text-[var(--text-secondary)]">↔</span>
                      <Link
                        href={`/graph?node=${encodeURIComponent(item.target_node_id)}&mode=local&depth=1`}
                        className="font-semibold text-[14px] hover:underline text-[var(--brand-primary)]"
                      >
                        {String(me.shloka_b_title || item.target_node_id)}
                      </Link>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono-tech bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                        {item.relationship_type}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono-tech font-semibold ${
                          item.verification_status === "ACCEPTED"
                            ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                            : item.verification_status === "REJECTED"
                              ? "bg-red-50 text-red-800 border border-red-200"
                              : "bg-amber-50 text-amber-800 border border-amber-200"
                        }`}
                      >
                        {item.verification_status}
                      </span>
                    </div>
                    <div className="text-[12px] text-[var(--text-secondary)] mt-1">{item.explanation}</div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Link
                      href={`/graph?node=${encodeURIComponent(item.source_node_id)}&mode=local&depth=2`}
                      className="h-7 px-2.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] text-[11px] inline-flex items-center gap-1"
                    >
                      <GitBranch className="w-3 h-3" /> Graph
                    </Link>
                    <button
                      type="button"
                      disabled={verifyingId === item.discovery_id}
                      onClick={() => handleVerify(item.discovery_id, "ACCEPTED")}
                      className="h-7 px-2.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3 h-3" /> Accept
                    </button>
                    <button
                      type="button"
                      disabled={verifyingId === item.discovery_id}
                      onClick={() => handleVerify(item.discovery_id, "REJECTED")}
                      className="h-7 px-2.5 rounded bg-red-600 hover:bg-red-700 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                    >
                      <XCircle className="w-3 h-3" /> Reject
                    </button>
                  </div>
                </div>

                {/* All 6 Independent Similarity Dimensions */}
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-[11px] font-mono-tech">
                  {(["numerical", "phonetic", "lexical", "grammatical", "semantic", "historical"] as const).map(
                    (dim) => {
                      const val = Number(item.similarity?.[dim] ?? 0);
                      return (
                        <div key={dim} className="p-2 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                          <div className="flex justify-between">
                            <span className="capitalize">{dim}</span>
                            <strong>{(val * 100).toFixed(0)}%</strong>
                          </div>
                          <div className="h-1.5 rounded bg-white mt-1 overflow-hidden">
                            <div
                              className="h-full bg-[var(--brand-primary)]"
                              style={{ width: `${Math.min(100, Math.round(val * 100))}%` }}
                            />
                          </div>
                        </div>
                      );
                    }
                  )}
                </div>

                {/* Matched Words, Lemmas & Concepts */}
                <div className="flex flex-wrap gap-3 text-[11.5px]">
                  {sharedWords.length > 0 && (
                    <div>
                      <strong className="text-[var(--text-secondary)]">Shared Words:</strong>{" "}
                      <span className="font-kannada" lang="kn">{sharedWords.join(" · ")}</span>
                    </div>
                  )}
                  {sharedLemmas.length > 0 && (
                    <div>
                      <strong className="text-[var(--text-secondary)]">Shared Lemmas:</strong>{" "}
                      <span className="font-kannada" lang="kn">{sharedLemmas.join(" · ")}</span>
                    </div>
                  )}
                  {sharedConcepts.length > 0 && (
                    <div>
                      <strong className="text-[var(--text-secondary)]">Shared Concepts:</strong>{" "}
                      <span>{sharedConcepts.map((c) => c.name).join(" · ")}</span>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
          {filteredShlokas.length === 0 && (
            <div className="p-8 text-center text-[13px] text-[var(--text-secondary)] rounded-[10px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]">
              No śloka comparisons match the current filters.
            </div>
          )}
        </div>
      )}

      {/* TAB 2: CROSS-BANDHA ANALYSIS */}
      {activeTab === "bandhas" && (
        <div className="space-y-3">
          {filteredBandhas.map((item) => {
            const me = item.matched_elements || {};
            const ba = (me.bandha_a as Record<string, unknown>) || {};
            const bb = (me.bandha_b as Record<string, unknown>) || {};
            return (
              <div
                key={item.discovery_id}
                className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-[14px]">
                        {String(ba.bandha_name || item.source_node_id)} ({String(ba.direction || "")})
                      </span>
                      <span>↔</span>
                      <span className="font-semibold text-[14px]">
                        {String(bb.bandha_name || item.target_node_id)} ({String(bb.direction || "")})
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono-tech bg-purple-50 text-purple-900 border border-purple-200">
                        {String(me.algorithmic_relationship || item.relationship_type)}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono-tech bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                        {item.verification_status}
                      </span>
                    </div>
                    <div className="text-[12px] text-[var(--text-secondary)] mt-1">{item.explanation}</div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Link
                      href={`/graph?node=${encodeURIComponent(item.source_node_id)}&mode=local&depth=1`}
                      className="h-7 px-2.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] text-[11px] inline-flex items-center gap-1"
                    >
                      <GitBranch className="w-3 h-3" /> Graph
                    </Link>
                    <button
                      type="button"
                      disabled={verifyingId === item.discovery_id}
                      onClick={() => handleVerify(item.discovery_id, "ACCEPTED")}
                      className="h-7 px-2.5 rounded bg-emerald-600 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3 h-3" /> Accept
                    </button>
                    <button
                      type="button"
                      disabled={verifyingId === item.discovery_id}
                      onClick={() => handleVerify(item.discovery_id, "REJECTED")}
                      className="h-7 px-2.5 rounded bg-red-600 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <XCircle className="w-3 h-3" /> Reject
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2 text-[11px] font-mono-tech">
                  {(["path", "direction", "geometric", "numerical", "subsequence", "subpath_containment"] as const).map(
                    (dim) => {
                      const val = Number(item.similarity?.[dim] ?? 0);
                      return (
                        <div key={dim} className="p-2 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                          <div className="flex justify-between">
                            <span>{dim}</span>
                            <strong>{(val * 100).toFixed(0)}%</strong>
                          </div>
                          <div className="h-1.5 rounded bg-white mt-1 overflow-hidden">
                            <div className="h-full bg-purple-600" style={{ width: `${Math.min(100, Math.round(val * 100))}%` }} />
                          </div>
                        </div>
                      );
                    }
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* TAB 3: REPEATED NUMERICAL & PHONETIC PATTERNS */}
      {activeTab === "patterns" && workspace && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Repeated 1–64 Numerical Patterns ({workspace.repeated_numerical_patterns.length})
            </h2>
            <div className="space-y-2">
              {workspace.repeated_numerical_patterns.map((p) => (
                <div
                  key={p.pattern_id}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2 font-mono-tech">
                    <strong>[{p.numeric_subsequence.join(", ")}]</strong>
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      {p.shloka_count} ślokas · {p.total_occurrences} hits
                    </span>
                  </div>
                  <div className="font-kannada text-[14px]" lang="kn">
                    {p.mula_varna_sequence.join("")}{" "}
                    <span className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                      /{p.phonetic_sequence.join("-")}/
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {p.shloka_ids.map((sid, idx) => (
                      <Link
                        key={sid}
                        href={`/graph?node=${encodeURIComponent(sid)}&mode=local&depth=1`}
                        className="px-2 py-0.5 rounded bg-white border border-[var(--border-neutral)] text-[10.5px] hover:border-[var(--brand-primary)]"
                      >
                        {p.shloka_labels[idx] || sid}
                      </Link>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Repeated 64-Symbol Phonetic Patterns ({workspace.repeated_phonetic_patterns.length})
            </h2>
            <div className="space-y-2">
              {workspace.repeated_phonetic_patterns.map((p) => (
                <div
                  key={p.pattern_id}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2 font-mono-tech">
                    <strong>/{p.phonetic_string}/</strong>
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      {p.shloka_count} ślokas · {p.total_occurrences} hits
                    </span>
                  </div>
                  <div className="text-[11.5px] text-[var(--text-secondary)]">{p.explanation}</div>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {p.shloka_ids.map((sid, idx) => (
                      <Link
                        key={sid}
                        href={`/graph?node=${encodeURIComponent(sid)}&mode=local&depth=1`}
                        className="px-2 py-0.5 rounded bg-white border border-[var(--border-neutral)] text-[10.5px] hover:border-[var(--brand-primary)]"
                      >
                        {p.shloka_labels[idx] || sid}
                      </Link>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: SHARED VOCABULARY & SEMANTIC CONCEPTS */}
      {activeTab === "vocab_concepts" && workspace && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Shared Historical Vocabulary ({workspace.shared_vocabulary.length} lemmas)
            </h2>
            <div className="space-y-2 max-h-[560px] overflow-y-auto">
              {workspace.shared_vocabulary.map((v) => (
                <div
                  key={v.lemma}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      href={`/graph?node=${encodeURIComponent(`lemma:${v.lemma}`)}&mode=local&depth=2`}
                      className="font-kannada text-[15px] font-semibold hover:underline text-[var(--brand-primary)]"
                      lang="kn"
                    >
                      {v.lemma}{" "}
                      {v.transliteration ? (
                        <span className="font-mono-tech text-[11px] font-normal text-[var(--text-secondary)]">
                          ({v.transliteration})
                        </span>
                      ) : null}
                    </Link>
                    <span className="px-2 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-900 font-mono-tech text-[10px]">
                      {v.language} · {v.shloka_count} ślokas
                    </span>
                  </div>
                  <div className="text-[var(--text-primary)]">{v.historical_meaning}</div>
                  <div className="text-[10.5px] font-mono-tech text-[var(--text-secondary)]">
                    Appears in: {v.shloka_labels.join(", ")} · {v.supporting_source}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Shared Philosophical &amp; Literary Concepts ({workspace.shared_concepts.length})
            </h2>
            <div className="space-y-2 max-h-[560px] overflow-y-auto">
              {workspace.shared_concepts.map((c) => (
                <div
                  key={c.concept_id}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      href={`/graph?node=${encodeURIComponent(c.concept_id)}&mode=local&depth=1`}
                      className="font-semibold text-[13.5px] hover:underline text-teal-700"
                    >
                      {c.name}
                    </Link>
                    <span className="px-2 py-0.5 rounded bg-teal-50 border border-teal-200 text-teal-900 font-mono-tech text-[10px]">
                      {c.shloka_count} ślokas
                    </span>
                  </div>
                  <div className="text-[var(--text-primary)]">{c.description}</div>
                  <div className="text-[10.5px] font-mono-tech text-[var(--text-secondary)]">
                    Ślokas: {c.shloka_labels.join(", ")} · Sources: {c.source_reference}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 5: RESEARCH RECOMMENDATIONS, CROSS-PUTA & CANDIDATE REVIEW */}
      {activeTab === "candidates_cross" && workspace && (
        <div className="space-y-4">
          {/* Recommendations */}
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
              <Sparkles className="w-4 h-4 text-[var(--brand-primary)]" />
              Prioritized Research Leads ({workspace.recommendations.length})
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {workspace.recommendations.map((rec, idx) => (
                <div
                  key={`${rec.target_discovery_id}-${idx}`}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1 text-[12px]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-mono-tech uppercase text-[var(--brand-primary)] font-semibold">
                      {rec.recommendation_type}
                    </span>
                    <span className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                      score {(rec.priority_score * 100).toFixed(0)}%
                    </span>
                  </div>
                  <div className="font-semibold">{rec.title}</div>
                  <div className="text-[11.5px] text-[var(--text-secondary)]">{rec.summary}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Cross-Puta Relationships */}
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Cross-Puta Relationships ({workspace.cross_puta_relationships.length})
            </h2>
            {workspace.cross_puta_relationships.length === 0 ? (
              <div className="text-[12px] text-[var(--text-secondary)]">
                Zero cross-Puta relationships yet because only Adhyaya 1 Puta 1 (printed p.39, 729 cells) is verified in PostgreSQL. As Putas 2–9 are digitized and verified, cross-Puta comparisons populate automatically.
              </div>
            ) : (
              workspace.cross_puta_relationships.map((cp) => (
                <div key={cp.discovery_id} className="p-2.5 rounded border border-[var(--border-neutral)] text-[12px]">
                  {cp.explanation}
                </div>
              ))
            )}
          </div>

          {/* Unverified Candidate Review Queue */}
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2">
            <h2 className="text-[13px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              Unverified Candidate Relationships ({filteredCandidates.length})
            </h2>
            <div className="space-y-2 max-h-[420px] overflow-y-auto">
              {filteredCandidates.slice(0, 20).map((cand) => (
                <div
                  key={cand.discovery_id}
                  className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2 text-[12px]"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-1.5 font-mono-tech text-[10.5px]">
                      <span className="font-semibold text-[var(--brand-primary)]">{cand.discovery_type}</span>
                      <span>· {cand.relationship_type}</span>
                      <span>· rank {(cand.composite_rank_score * 100).toFixed(0)}%</span>
                    </div>
                    <div className="break-words">{cand.explanation}</div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Link
                      href={`/graph?node=${encodeURIComponent(cand.source_node_id)}&mode=local&depth=1`}
                      className="h-7 px-2 rounded border border-[var(--border-neutral)] bg-white text-[11px] inline-flex items-center gap-1"
                    >
                      <ExternalLink className="w-3 h-3" /> Graph
                    </Link>
                    <button
                      type="button"
                      disabled={verifyingId === cand.discovery_id}
                      onClick={() => handleVerify(cand.discovery_id, "ACCEPTED")}
                      className="h-7 px-2.5 rounded bg-emerald-600 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3 h-3" /> Accept
                    </button>
                    <button
                      type="button"
                      disabled={verifyingId === cand.discovery_id}
                      onClick={() => handleVerify(cand.discovery_id, "REJECTED")}
                      className="h-7 px-2.5 rounded bg-red-600 text-white text-[11px] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <XCircle className="w-3 h-3" /> Reject
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

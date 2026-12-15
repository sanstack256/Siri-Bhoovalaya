"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Columns,
  FileText,
  GitCompare,
  Layers,
  Play,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import {
  collectionApi,
  type CollectionDashboardResponse,
  type CrossMatrixLinkItem,
} from "@/lib/collectionApi";

export default function CollectionDashboardPage() {
  const [data, setData] = useState<CollectionDashboardResponse | null>(null);
  const [links, setLinks] = useState<CrossMatrixLinkItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyMsg, setBusyMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [search, setSearch] = useState("");
  const [dimFilter, setDimFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [reviewFilter, setReviewFilter] = useState("");
  const [bandhaFilter, setBandhaFilter] = useState("");
  const [duplicateOnly, setDuplicateOnly] = useState(false);

  // Selection for batch analysis & side-by-side compare
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [activeTab, setActiveTab] = useState<"matrices" | "relationships" | "compare">("matrices");
  const [compareResult, setCompareResult] = useState<{
    matrices: Array<Record<string, any>>;
    pairwise_comparisons: Array<Record<string, any>>;
  } | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dash, rels] = await Promise.all([
        collectionApi.getDashboard({
          search: search || undefined,
          dimensions: dimFilter || undefined,
          analysis_status: statusFilter || undefined,
          page_category: categoryFilter || undefined,
          review_status: reviewFilter || undefined,
          bandha_available: bandhaFilter === "" ? undefined : bandhaFilter === "true",
          duplicate_only: duplicateOnly,
        }),
        collectionApi.getRelationships({ min_score: 0.5 }),
      ]);
      setData(dash);
      setLinks(rels.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load collection dashboard.");
    } finally {
      setLoading(false);
    }
  }, [search, dimFilter, statusFilter, categoryFilter, reviewFilter, bandhaFilter, duplicateOnly]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const runBatchAction = async (scope: string, ids?: string[], force = false) => {
    setBusyMsg(`Running batch Chakra analysis (${scope})...`);
    setError(null);
    try {
      await collectionApi.runBatch({
        scope,
        matrix_ids: ids,
        concurrency: 3,
        force_reanalyze: force,
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Batch analysis failed.");
    } finally {
      setBusyMsg(null);
    }
  };

  const runDigitizeAll = async () => {
    setBusyMsg("Digitizing all matrix occurrences from sorted_by_page_number.pdf...");
    setError(null);
    try {
      await collectionApi.digitizeAll({ dpi: 160, ocr_workers: 6 });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Collection digitization failed.");
    } finally {
      setBusyMsg(null);
    }
  };

  const runCompareSelected = async (idsToCompare: string[]) => {
    if (idsToCompare.length < 2) {
      setError("Select at least 2 matrices to compare side-by-side.");
      return;
    }
    setBusyMsg("Computing side-by-side matrix comparison...");
    setError(null);
    try {
      const res = await collectionApi.compareMatrices(idsToCompare.slice(0, 4));
      setCompareResult(res);
      setActiveTab("compare");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Side-by-side comparison failed.");
    } finally {
      setBusyMsg(null);
    }
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const kpis = data?.kpis;

  return (
    <div className="w-full min-w-0 space-y-5">
      {/* Header & Batch Orchestration Controls */}
      <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[18px] font-semibold flex items-center gap-2">
            <Layers className="w-5 h-5 text-[var(--brand-primary)]" />
            Complete Chakra Collection Intelligence Dashboard
          </h1>
          <p className="text-[12.5px] text-[var(--text-secondary)] mt-0.5">
            Individual structural, positional, pattern, Bandha traversal, 64-symbol mapping, GraphRAG research, and 22-section reports across every matrix in <code>sorted_by_page_number.pdf</code>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!!busyMsg}
            onClick={() => void runDigitizeAll()}
            className="h-8 px-3 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Digitize Missing Pages
          </button>
          <button
            type="button"
            disabled={!!busyMsg}
            onClick={() => void runBatchAction("ALL_COLLECTION", undefined, false)}
            className="h-8 px-3 rounded-[6px] bg-[var(--brand-primary)] text-white text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
          >
            <Play className="w-3.5 h-3.5" /> Analyze All Collection
          </button>
          <button
            type="button"
            disabled={!!busyMsg}
            onClick={() => void runBatchAction("ALL_APPROVED", undefined, true)}
            className="h-8 px-3 rounded-[6px] border border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
          >
            <CheckCircle2 className="w-3.5 h-3.5" /> Analyze Approved
          </button>
          <button
            type="button"
            disabled={!!busyMsg || selectedIds.length === 0}
            onClick={() => void runBatchAction("SELECTED", selectedIds, true)}
            className="h-8 px-3 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
          >
            <Sparkles className="w-3.5 h-3.5" /> Analyze Selected ({selectedIds.length})
          </button>
          <button
            type="button"
            disabled={!!busyMsg || selectedIds.length < 2}
            onClick={() => void runCompareSelected(selectedIds)}
            className="h-8 px-3 rounded-[6px] border border-indigo-300 bg-indigo-50 text-indigo-900 hover:bg-indigo-100 text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
          >
            <Columns className="w-3.5 h-3.5" /> Compare Side-by-Side ({selectedIds.length})
          </button>
          {kpis && kpis.matrices_with_failed_jobs > 0 && (
            <button
              type="button"
              disabled={!!busyMsg}
              onClick={() => void runBatchAction("RETRY_FAILED", undefined, true)}
              className="h-8 px-3 rounded-[6px] border border-red-300 bg-red-50 text-red-900 text-[12px] font-medium cursor-pointer"
            >
              Retry Failed ({kpis.matrices_with_failed_jobs})
            </button>
          )}
        </div>
      </section>

      {busyMsg && (
        <div className="p-3 rounded-[8px] bg-blue-50 border border-blue-200 text-blue-900 text-[12.5px] font-medium flex items-center gap-2">
          <RefreshCw className="w-4 h-4 animate-spin shrink-0" />
          <span>{busyMsg}</span>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-[8px] bg-red-50 border border-red-200 text-red-900 text-[12.5px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* All 14 Persisted Collection KPIs */}
      {kpis && (
        <section className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
          {[
            { label: "Total Occurrences", val: kpis.total_matrix_occurrences, tone: "text-[var(--text-primary)]" },
            { label: "Confirmed Unique", val: kpis.confirmed_unique_matrices, tone: "text-[var(--text-primary)]" },
            { label: "Digitised", val: kpis.matrices_digitised, tone: "text-blue-800" },
            { label: "Approved (Verified)", val: kpis.matrices_approved, tone: "text-emerald-800" },
            { label: "Fully Analysed", val: kpis.matrices_analysed, tone: "text-emerald-700" },
            { label: "Partially Analysed", val: kpis.matrices_partially_analysed, tone: "text-amber-700" },
            { label: "Awaiting Analysis", val: kpis.matrices_awaiting_analysis, tone: "text-slate-600" },
            { label: "Failed Jobs", val: kpis.matrices_with_failed_jobs, tone: kpis.matrices_with_failed_jobs > 0 ? "text-red-700" : "text-slate-500" },
            { label: "With Unresolved Cells", val: kpis.matrices_with_unresolved_cells, tone: "text-amber-800" },
            { label: "Verified Traversals", val: kpis.matrices_with_verified_traversal, tone: "text-emerald-800" },
            { label: "Candidate Mappings", val: kpis.matrices_with_candidate_mappings, tone: "text-indigo-800" },
            { label: "Historical Evidence", val: kpis.matrices_with_historical_evidence, tone: "text-purple-800" },
            { label: "Generated Reports", val: kpis.matrices_with_generated_reports, tone: "text-blue-900" },
            { label: "Awaiting Review", val: kpis.matrices_awaiting_expert_review, tone: "text-orange-800" },
          ].map((k) => (
            <div
              key={k.label}
              className="rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] px-3 py-2.5"
            >
              <div className="text-[10.5px] uppercase tracking-wider text-[var(--text-secondary)] truncate">
                {k.label}
              </div>
              <div className={`text-[20px] font-bold font-mono-tech mt-0.5 ${k.tone}`}>
                {k.val}
              </div>
            </div>
          ))}
        </section>
      )}

      {/* Workspace Sub-tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-neutral)] pb-2">
        <div className="flex items-center gap-1.5">
          {[
            { id: "matrices" as const, label: `Matrix Collection (${data?.total_filtered ?? 0})` },
            { id: "relationships" as const, label: `Cross-Matrix Relationships (${links.length})` },
            { id: "compare" as const, label: "Side-by-Side Comparison" },
          ].map((tb) => (
            <button
              key={tb.id}
              type="button"
              onClick={() => setActiveTab(tb.id)}
              className={`h-8 px-3 rounded-[6px] text-[12.5px] font-medium cursor-pointer ${
                activeTab === tb.id
                  ? "bg-[var(--brand-primary)] text-white"
                  : "bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {tb.label}
            </button>
          ))}
        </div>
        {data?.recent_batch_jobs && data.recent_batch_jobs.length > 0 && (
          <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
            Latest Batch: <strong>{data.recent_batch_jobs[0].scope}</strong> ·{" "}
            {data.recent_batch_jobs[0].status} ({data.recent_batch_jobs[0].completed_count} completed,{" "}
            {data.recent_batch_jobs[0].partial_count} partial, {data.recent_batch_jobs[0].failed_count} failed)
          </div>
        )}
      </div>

      {/* TAB 1: FILTERABLE MATRIX COLLECTION TABLE */}
      {activeTab === "matrices" && (
        <div className="space-y-3">
          {/* Filter Bar */}
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2.5 items-center text-[12px]">
            <div className="relative lg:col-span-2">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by PDF page (e.g. p9), type, dim..."
                className="w-full h-8 pl-8 pr-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
              />
            </div>
            <select
              value={dimFilter}
              onChange={(e) => setDimFilter(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
            >
              <option value="">All Dimensions</option>
              {(data?.facets.dimensions || []).map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
            >
              <option value="">All Analysis Statuses</option>
              {(data?.facets.analysis_statuses || []).map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
            >
              <option value="">All Page Types</option>
              {(data?.facets.page_categories || []).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <select
              value={reviewFilter}
              onChange={(e) => setReviewFilter(e.target.value)}
              className="h-8 px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)]"
            >
              <option value="">All Review States</option>
              {(data?.facets.review_statuses || []).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <label className="inline-flex items-center gap-1.5 cursor-pointer select-none justify-end">
              <input
                type="checkbox"
                checked={duplicateOnly}
                onChange={(e) => setDuplicateOnly(e.target.checked)}
                className="accent-[var(--brand-primary)]"
              />
              <span>Duplicates / Transforms only</span>
            </label>
          </div>

          {/* Matrix Rows */}
          <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] overflow-x-auto">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead>
                <tr className="border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] text-[10.5px] uppercase tracking-wider text-[var(--text-secondary)]">
                  <th className="p-2.5 w-8">Sel</th>
                  <th className="p-2.5">Page</th>
                  <th className="p-2.5">Chakra / Matrix</th>
                  <th className="p-2.5">Dim</th>
                  <th className="p-2.5">Cells (Pop / Ver)</th>
                  <th className="p-2.5">Analysis</th>
                  <th className="p-2.5">Patterns</th>
                  <th className="p-2.5">Links</th>
                  <th className="p-2.5">Confidence</th>
                  <th className="p-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-neutral)]">
                {loading ? (
                  <tr>
                    <td colSpan={10} className="p-8 text-center text-[var(--text-secondary)]">
                      Loading Chakra collection from PostgreSQL...
                    </td>
                  </tr>
                ) : (data?.items || []).length === 0 ? (
                  <tr>
                    <td colSpan={10} className="p-8 text-center text-[var(--text-secondary)]">
                      No matrices match the active filters.
                    </td>
                  </tr>
                ) : (
                  (data?.items || []).map((item) => {
                    const checked = selectedIds.includes(item.matrix_id);
                    return (
                      <tr key={item.matrix_id} className="hover:bg-[var(--bg-surface-secondary)]/50">
                        <td className="p-2.5">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleSelect(item.matrix_id)}
                            className="accent-[var(--brand-primary)] cursor-pointer"
                          />
                        </td>
                        <td className="p-2.5 font-mono-tech whitespace-nowrap">
                          p.{item.pdf_page_index ?? "—"}
                          {item.printed_page_number && (
                            <span className="text-[10px] text-[var(--text-secondary)] ml-1">
                              (bk.{item.printed_page_number})
                            </span>
                          )}
                        </td>
                        <td className="p-2.5">
                          <div className="font-medium text-[var(--text-primary)] flex items-center gap-1.5 flex-wrap">
                            <Link
                              href={`/collection/${item.matrix_id}`}
                              className="hover:underline text-[var(--brand-primary)] font-semibold"
                            >
                              {item.label}
                            </Link>
                            {item.is_reference_chakra && (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-900 border border-emerald-300 text-[10px] font-semibold">
                                REFERENCE
                              </span>
                            )}
                            {item.is_duplicate_candidate && (
                              <span className="px-1.5 py-0.5 rounded bg-purple-100 text-purple-900 border border-purple-300 text-[10px] font-semibold">
                                MATCH/TRANSFORM
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)] font-mono-tech">
                            {item.page_category} · v{item.active_version} · {item.review_status}
                          </div>
                        </td>
                        <td className="p-2.5 font-mono-tech whitespace-nowrap">{item.dimensions}</td>
                        <td className="p-2.5 font-mono-tech whitespace-nowrap">
                          {item.populated_cells}/{item.expected_cells}{" "}
                          <span className="text-[10.5px] text-[var(--text-secondary)]">
                            ({item.verified_cells} ver)
                          </span>
                        </td>
                        <td className="p-2.5 whitespace-nowrap">
                          <span
                            className={`px-2 py-0.5 rounded text-[10.5px] font-semibold border ${
                              item.analysis_status === "COMPLETED"
                                ? "bg-emerald-50 text-emerald-800 border-emerald-300"
                                : item.analysis_status === "PARTIAL"
                                ? "bg-amber-50 text-amber-800 border-amber-300"
                                : item.analysis_status === "FAILED"
                                ? "bg-red-50 text-red-800 border-red-300"
                                : "bg-slate-50 text-slate-700 border-slate-300"
                            }`}
                          >
                            {item.analysis_status}
                          </span>
                        </td>
                        <td className="p-2.5 font-mono-tech">{item.pattern_count}</td>
                        <td className="p-2.5 font-mono-tech">{item.cross_matrix_link_count}</td>
                        <td className="p-2.5 font-mono-tech">
                          {item.confidence_score !== null ? `${Math.round(item.confidence_score * 100)}%` : "—"}
                        </td>
                        <td className="p-2.5 text-right whitespace-nowrap space-x-1.5">
                          <Link
                            href={`/collection/${item.matrix_id}`}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[var(--brand-primary)] text-white text-[11px] font-medium hover:opacity-95"
                          >
                            <FileText className="w-3 h-3" /> Analysis &amp; Report
                          </Link>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: COLLECTION-LEVEL CROSS-MATRIX RELATIONSHIPS */}
      {activeTab === "relationships" && (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold flex items-center gap-1.5">
                <GitCompare className="w-4 h-4 text-[var(--brand-primary)]" />
                Collection-Level Cross-Matrix Relationships (FalkorDB-Synced)
              </h2>
              <p className="text-[12px] text-[var(--text-secondary)]">
                Separated structural, distribution, sequence, boundary, symmetry, and geometric transform scores. Visual similarity never implies identical historical meaning.
              </p>
            </div>
          </div>
          {links.length === 0 ? (
            <div className="text-[12.5px] text-[var(--text-secondary)] py-6 text-center">
              No cross-matrix links computed yet. Click <strong>Analyze All Collection</strong> to build collection-level comparisons.
            </div>
          ) : (
            <div className="space-y-2">
              {links.map((lk) => (
                <div
                  key={lk.id}
                  className="p-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/30 flex flex-wrap items-start justify-between gap-3"
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 text-[12.5px] font-semibold">
                      <Link href={`/collection/${lk.source?.matrix_id}`} className="text-[var(--brand-primary)] hover:underline">
                        PDF p.{lk.source?.pdf_page_index ?? "?"} ({lk.source?.rows}×{lk.source?.columns})
                      </Link>
                      <ArrowRight className="w-3.5 h-3.5 text-[var(--text-secondary)]" />
                      <Link href={`/collection/${lk.target?.matrix_id}`} className="text-[var(--brand-primary)] hover:underline">
                        PDF p.{lk.target?.pdf_page_index ?? "?"} ({lk.target?.rows}×{lk.target?.columns})
                      </Link>
                      <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-900 border border-indigo-200 text-[10.5px] font-mono-tech">
                        {lk.relationship_type}
                      </span>
                      {lk.transform_label && (
                        <span className="px-2 py-0.5 rounded bg-purple-50 text-purple-900 border border-purple-200 text-[10.5px] font-mono-tech">
                          Transform: {lk.transform_label}
                        </span>
                      )}
                    </div>
                    <p className="text-[12px] text-[var(--text-secondary)]">{lk.explanation}</p>
                    <div className="flex flex-wrap gap-2 text-[11px] font-mono-tech text-[var(--text-secondary)]">
                      {Object.entries(lk.dimensions || {}).map(([k, v]) => (
                        <span key={k} className="px-1.5 py-0.5 rounded bg-white border border-[var(--border-neutral)]">
                          {k}: {Number(v).toFixed(2)}
                        </span>
                      ))}
                    </div>
                  </div>
                  {lk.source?.matrix_id && lk.target?.matrix_id && (
                    <button
                      type="button"
                      onClick={() => void runCompareSelected([lk.source!.matrix_id, lk.target!.matrix_id])}
                      className="px-2.5 py-1 rounded border border-indigo-300 bg-indigo-50 text-indigo-900 text-[11px] font-medium hover:bg-indigo-100 cursor-pointer shrink-0"
                    >
                      Compare Side-by-Side
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 3: SIDE-BY-SIDE COMPARISON */}
      {activeTab === "compare" && (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-4">
          <h2 className="text-[14px] font-semibold flex items-center gap-1.5">
            <Columns className="w-4 h-4 text-[var(--brand-primary)]" />
            Side-by-Side Chakra Comparison
          </h2>
          {!compareResult ? (
            <div className="text-[12.5px] text-[var(--text-secondary)] py-6 text-center">
              Select 2–4 matrices in the <strong>Matrix Collection</strong> tab and click <strong>Compare Side-by-Side</strong>.
            </div>
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {compareResult.matrices.map((m) => (
                  <div
                    key={m.matrix_id}
                    className="rounded-[8px] border border-[var(--border-neutral)] p-3.5 space-y-2 bg-[var(--bg-surface-secondary)]/30"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Link
                        href={`/collection/${m.matrix_id}`}
                        className="font-semibold text-[13.5px] text-[var(--brand-primary)] hover:underline"
                      >
                        PDF p.{m.pdf_page_index ?? "?"} · {m.matrix_type} ({m.rows}×{m.columns})
                      </Link>
                      <span className="font-mono-tech text-[11px] px-2 py-0.5 rounded bg-white border border-[var(--border-neutral)]">
                        {m.status}
                      </span>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-[11.5px] font-mono-tech">
                      <div>Populated: {m.populated_cells}/{m.expected_cells}</div>
                      <div>Mapping cov: {Math.round((m.mapping_coverage || 0) * 100)}%</div>
                      <div>Analysis: {m.analysis_status}</div>
                      <div>Bandhas: {(m.applicable_bandhas || []).join(", ") || "None"}</div>
                    </div>
                  </div>
                ))}
              </div>
              {compareResult.pairwise_comparisons.map((pw, idx) => (
                <div key={idx} className="rounded-[8px] border border-[var(--border-neutral)] p-3.5 space-y-2">
                  <div className="text-[12.5px] font-semibold font-mono-tech">
                    Pairwise Delta · Same Dim: {pw.same_dimensions ? "YES" : "NO"} · Dist Cosine: {pw.distribution_cosine} · Boundary Cosine: {pw.boundary_cosine} · Shared 3-grams: {pw.shared_trigrams_count} · Best Transform: {pw.best_grid_transform || "NONE"} ({pw.transform_match_ratio})
                  </div>
                  {pw.same_dimensions && (
                    <div className="text-[12px] text-[var(--text-secondary)]">
                      Direct coordinate matches: <strong>{pw.direct_cell_matches}</strong> · Differences: <strong>{pw.direct_cell_differences}</strong>
                    </div>
                  )}
                  {pw.sample_shared_trigrams && pw.sample_shared_trigrams.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 text-[11px] font-mono-tech">
                      <span className="text-[var(--text-secondary)]">Shared sequences:</span>
                      {pw.sample_shared_trigrams.map((t: string[], ti: number) => (
                        <span key={ti} className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-900">
                          [{t.join(" → ")}]
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

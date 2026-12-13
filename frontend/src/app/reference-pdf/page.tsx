"use client";

import React, { useEffect, useState } from "react";
import {
  FileSearch,
  Grid3X3,
  Eye,
  Layers,
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import { stage4Api } from "@/lib/stage4Api";

export default function ReferencePdfExplorerPage() {
  const [docs, setDocs] = useState<Array<Record<string, unknown>>>([]);
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [docDetail, setDocDetail] = useState<Record<string, unknown> | null>(null);
  const [pages, setPages] = useState<Array<Record<string, unknown>>>([]);
  const [exemplars, setExemplars] = useState<Array<Record<string, unknown>>>([]);
  const [activeTab, setActiveTab] = useState<"pages" | "exemplars">("pages");

  const [classFilter, setClassFilter] = useState<string>("");
  const [layoutFilter, setLayoutFilter] = useState<string>("");

  const [selectedPage, setSelectedPage] = useState<Record<string, unknown> | null>(null);
  const [selectedExemplar, setSelectedExemplar] = useState<Record<string, unknown> | null>(null);
  const [exemplarFeatures, setExemplarFeatures] = useState<Record<string, unknown> | null>(null);
  const [imageVariant, setImageVariant] = useState<"original" | "processed" | "overlay">("overlay");

  const [reviewRows, setReviewRows] = useState<string>("");
  const [reviewCols, setReviewCols] = useState<string>("");
  const [reviewPrintedNo, setReviewPrintedNo] = useState<string>("");
  const [reviewStatus, setReviewStatus] = useState<string>("REVIEWED");
  const [reviewNotes, setReviewNotes] = useState<string>("");
  const [reviewMsg, setReviewMsg] = useState<string | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [ingesting, setIngesting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  async function loadAll(docIdOverride?: string) {
    setLoading(true);
    setError(null);
    try {
      const res = await stage4Api.listReferenceDocuments();
      setDocs(res.items);
      const targetId = docIdOverride || selectedDocId || String(res.items[0]?.id || "");
      if (targetId) {
        setSelectedDocId(targetId);
        const [det, pgRes, exRes] = await Promise.all([
          stage4Api.getReferenceDocument(targetId),
          stage4Api.listReferencePages(targetId, classFilter || undefined),
          stage4Api.listMatrixExemplars(targetId, layoutFilter || undefined),
        ]);
        setDocDetail(det);
        setPages(pgRes.items);
        setExemplars(exRes.items);
        if (pgRes.items.length > 0 && !selectedPage) {
          setSelectedPage(pgRes.items[0]);
        }
        if (exRes.items.length > 0 && !selectedExemplar) {
          selectExemplar(exRes.items[0]);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reference PDF data.");
    } finally {
      setLoading(false);
    }
  }

  async function selectExemplar(ex: Record<string, unknown>) {
    setSelectedExemplar(ex);
    setReviewRows(ex.verified_rows ? String(ex.verified_rows) : "");
    setReviewCols(ex.verified_cols ? String(ex.verified_cols) : "");
    setReviewPrintedNo(ex.printed_page_number ? String(ex.printed_page_number) : "");
    setReviewStatus(String(ex.review_status || "REVIEWED"));
    setReviewNotes(String(ex.reviewer_notes || ""));
    setReviewMsg(null);
    try {
      const feat = await stage4Api.getMatrixExemplarFeatures(String(ex.id));
      setExemplarFeatures(feat);
    } catch {
      setExemplarFeatures(null);
    }
  }

  async function handleIngestDefault() {
    setIngesting(true);
    setError(null);
    try {
      const out = await stage4Api.ingestReferencePdf({
        also_digitise_poem: true,
        reconcile_graph: true,
      });
      const newDoc = out.reference_document as Record<string, unknown>;
      await loadAll(String(newDoc?.id || ""));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed.");
    } finally {
      setIngesting(false);
    }
  }

  async function handleSubmitExemplarReview(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedExemplar) return;
    setReviewMsg(null);
    try {
      const payload: Record<string, unknown> = {
        reviewer_id: "researcher",
        review_status: reviewStatus,
        reviewer_notes: reviewNotes || undefined,
        printed_page_number: reviewPrintedNo || undefined,
      };
      if (reviewRows) payload.verified_rows = Number(reviewRows);
      if (reviewCols) payload.verified_cols = Number(reviewCols);
      const res = await stage4Api.reviewMatrixExemplar(String(selectedExemplar.id), payload);
      setSelectedExemplar(res.item);
      setReviewMsg(`Saved version v${String(res.item.version)} (${String(res.item.review_status)}).`);
      await loadAll(selectedDocId);
    } catch (err) {
      setReviewMsg(err instanceof Error ? err.message : "Review failed.");
    }
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [classFilter, layoutFilter]);

  const docItem = (docDetail?.item || null) as Record<string, unknown> | null;
  const classCounts = (docDetail?.page_classification_counts || {}) as Record<string, number>;
  const annotations = ((exemplarFeatures?.annotations || []) as Array<Record<string, unknown>>);
  const visualCmp = (exemplarFeatures?.visual_comparison || null) as Record<string, unknown> | null;
  const cmpCandidates = ((visualCmp?.candidates || []) as Array<Record<string, unknown>>);

  return (
    <div className="space-y-[28px]">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[26px] font-semibold text-[var(--text-primary)] tracking-tight">
            Reference PDF Explorer & Matrix Exemplar Library
          </h1>
          <p className="text-[14px] text-[var(--text-secondary)] mt-1">
            Inspect original photographed pages alongside orientation-corrected visual feature overlays.
            All colour, highlight, boundary, and diagonal markings remain explicitly unresolved until human review.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {docs.length === 0 && (
            <button
              type="button"
              onClick={handleIngestDefault}
              disabled={ingesting}
              className="h-[40px] px-4 rounded-[8px] bg-[var(--accent-primary)] hover:bg-[var(--accent-hover)] text-white text-[14px] font-medium flex items-center gap-2 disabled:opacity-50"
            >
              <FileSearch className="w-4 h-4" />
              {ingesting ? "Ingesting 69-Page PDF..." : "Ingest Supplied 69-Page PDF"}
            </button>
          )}
          <button
            type="button"
            onClick={() => loadAll()}
            className="h-[40px] px-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[14px] font-medium flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] text-[var(--text-primary)] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {docItem && (
        <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                {String(docItem.filename)}
              </div>
              <div className="text-[12px] text-[var(--text-secondary)] font-mono-tech mt-0.5">
                SHA-256: {String(docItem.sha256)} · Pages: {String(docDetail?.pages_inventoried)} /{" "}
                {String(docItem.page_count)} · Exemplars: {String(docDetail?.matrix_exemplars_count)}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveTab("pages")}
                className={`h-[32px] px-3 rounded-[8px] text-[13px] font-medium border ${
                  activeTab === "pages"
                    ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                    : "bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-neutral)]"
                }`}
              >
                Page Inventory ({pages.length})
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("exemplars")}
                className={`h-[32px] px-3 rounded-[8px] text-[13px] font-medium border ${
                  activeTab === "exemplars"
                    ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                    : "bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-neutral)]"
                }`}
              >
                Matrix Exemplar Library ({exemplars.length})
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-2 pt-2 border-t border-[var(--border-neutral)]">
            {Object.entries(classCounts).map(([cls, count]) => (
              <span
                key={cls}
                className="px-2.5 py-1 rounded-[6px] text-[11px] font-mono-tech bg-[var(--bg-surface-secondary)] text-[var(--text-primary)] border border-[var(--border-neutral)]"
              >
                {cls}: {count}
              </span>
            ))}
          </div>
        </section>
      )}

      {loading ? (
        <div className="p-8 text-center text-[14px] text-[var(--text-secondary)]">
          Loading reference document inventory...
        </div>
      ) : docs.length === 0 ? (
        <div className="p-10 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-center space-y-3">
          <FileSearch className="w-8 h-8 mx-auto text-[var(--brand-primary)]" />
          <div className="text-[16px] font-semibold">No Reference PDF Ingested Yet</div>
          <p className="text-[13px] text-[var(--text-secondary)] max-w-lg mx-auto">
            Click &ldquo;Ingest Supplied 69-Page PDF&rdquo; above to preserve the exact source PDF in MinIO,
            build the 69-page visual inventory, catalogue matrix exemplars, and run Kannada OCR on the poem pages.
          </p>
        </div>
      ) : activeTab === "pages" ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          {/* Left Page List */}
          <div className="lg:col-span-4 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] flex flex-col max-h-[760px]">
            <div className="p-[14px] border-b border-[var(--border-neutral)] flex items-center gap-2">
              <SlidersHorizontal className="w-4 h-4 text-[var(--text-secondary)]" />
              <select
                value={classFilter}
                onChange={(e) => setClassFilter(e.target.value)}
                className="flex-1 h-[32px] px-2 rounded-[6px] border border-[var(--border-neutral)] text-[12px] bg-[var(--bg-surface)]"
              >
                <option value="">All Page Classifications ({pages.length})</option>
                {Object.keys(classCounts).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
            <div className="overflow-y-auto divide-y divide-[var(--border-neutral)]">
              {pages.map((p) => {
                const isSel = selectedPage?.id === p.id;
                const vf = (p.visible_features_json || {}) as Record<string, unknown>;
                return (
                  <button
                    key={String(p.id)}
                    type="button"
                    onClick={() => setSelectedPage(p)}
                    className={`w-full text-left p-3 flex items-center justify-between gap-2 transition-colors ${
                      isSel ? "bg-[var(--brand-surface-light)]" : "hover:bg-[var(--bg-surface-secondary)]"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="text-[13px] font-semibold font-mono-tech text-[var(--text-primary)]">
                        PDF p.{String(p.pdf_page_index)}
                        {p.printed_page_number ? ` · Printed -${String(p.printed_page_number)}-` : ""}
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)] truncate mt-0.5">
                        {String(p.page_classification)} · rot {String(p.orientation_degrees)}°
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      {Boolean(vf.has_colour_markings) && (
                        <span className="px-1.5 py-0.5 text-[10px] rounded bg-[var(--accent-surface-light)] text-[var(--accent-primary)] border border-[var(--accent-border)]">
                          Colour
                        </span>
                      )}
                      {Boolean(vf.has_diagonal_lines) && (
                        <span className="px-1.5 py-0.5 text-[10px] rounded bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)]">
                          Diag
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Right Page Inspector */}
          <div className="lg:col-span-8 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-[20px] space-y-4">
            {selectedPage ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-neutral)] pb-3">
                  <div>
                    <h2 className="text-[19px] font-semibold text-[var(--text-primary)]">
                      PDF Page {String(selectedPage.pdf_page_index)}
                      {selectedPage.printed_page_number
                        ? ` (Printed Page ${String(selectedPage.printed_page_number)})`
                        : " (Printed Page Unidentified)"}
                    </h2>
                    <div className="text-[12px] text-[var(--text-secondary)] font-mono-tech mt-0.5">
                      Class: {String(selectedPage.page_classification)} · Orientation Correction:{" "}
                      {String(selectedPage.orientation_degrees)}° CW · Review:{" "}
                      {String(selectedPage.review_status)}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {(["original", "processed", "overlay"] as const).map((v) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => setImageVariant(v)}
                        className={`h-[32px] px-3 rounded-[6px] text-[12px] font-medium border capitalize ${
                          imageVariant === v
                            ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                            : "bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-neutral)]"
                        }`}
                      >
                        {v}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Side-by-side Original vs Selected Processed/Overlay view */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-1.5">
                    <div className="text-[12px] font-medium text-[var(--text-secondary)] flex items-center gap-1.5">
                      <Eye className="w-3.5 h-3.5" /> Original Unmodified Page
                    </div>
                    <div className="rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] overflow-hidden">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={stage4Api.referencePageImageUrl(selectedDocId, String(selectedPage.id), "original")}
                        alt={`Original PDF page ${String(selectedPage.pdf_page_index)}`}
                        className="w-full h-[380px] object-contain"
                      />
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <div className="text-[12px] font-medium text-[var(--text-secondary)] flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5" /> Derived View ({imageVariant})
                    </div>
                    <div className="rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] overflow-hidden">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={stage4Api.referencePageImageUrl(selectedDocId, String(selectedPage.id), imageVariant)}
                        alt={`Derived ${imageVariant} PDF page ${String(selectedPage.pdf_page_index)}`}
                        className="w-full h-[380px] object-contain"
                      />
                    </div>
                  </div>
                </div>

                {/* Measurable Quality & Visible Features */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
                  <div className="p-[14px] rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                    <div className="text-[12px] font-semibold uppercase tracking-wide text-[var(--text-secondary)] mb-2">
                      Measurable Image Quality
                    </div>
                    <pre className="text-[11px] font-mono-tech overflow-x-auto whitespace-pre-wrap text-[var(--text-primary)]">
                      {JSON.stringify(selectedPage.quality_json || {}, null, 2)}
                    </pre>
                  </div>
                  <div className="p-[14px] rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                    <div className="text-[12px] font-semibold uppercase tracking-wide text-[var(--text-secondary)] mb-2">
                      Observed Visual Features (Uninterpreted)
                    </div>
                    <pre className="text-[11px] font-mono-tech overflow-x-auto whitespace-pre-wrap text-[var(--text-primary)]">
                      {JSON.stringify(selectedPage.visible_features_json || {}, null, 2)}
                    </pre>
                  </div>
                </div>
              </>
            ) : (
              <div className="text-[14px] text-[var(--text-secondary)]">Select a page on the left.</div>
            )}
          </div>
        </div>
      ) : (
        /* Matrix Exemplar Library Tab */
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-4 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] flex flex-col max-h-[820px]">
            <div className="p-[14px] border-b border-[var(--border-neutral)]">
              <select
                value={layoutFilter}
                onChange={(e) => setLayoutFilter(e.target.value)}
                className="w-full h-[32px] px-2 rounded-[6px] border border-[var(--border-neutral)] text-[12px] bg-[var(--bg-surface)]"
              >
                <option value="">All Matrix Layouts ({exemplars.length})</option>
                <option value="STANDARD_NUMERICAL_GRID">STANDARD_NUMERICAL_GRID</option>
                <option value="STANDARD_CHARACTER_GRID">STANDARD_CHARACTER_GRID</option>
                <option value="COORDINATE_LETTER_GRID">COORDINATE_LETTER_GRID</option>
                <option value="COLOURED_BANDHA_GRID">COLOURED_BANDHA_GRID</option>
                <option value="REORDERED_MAPPING_GRID">REORDERED_MAPPING_GRID</option>
                <option value="COLUMNAR_ARRANGEMENT">COLUMNAR_ARRANGEMENT</option>
                <option value="MIXED_OR_AMBIGUOUS">MIXED_OR_AMBIGUOUS</option>
              </select>
            </div>
            <div className="overflow-y-auto divide-y divide-[var(--border-neutral)]">
              {exemplars.map((ex) => {
                const active = selectedExemplar?.id === ex.id;
                return (
                  <button
                    key={String(ex.id)}
                    type="button"
                    onClick={() => selectExemplar(ex)}
                    className={`w-full text-left p-3 space-y-1 ${
                      active ? "bg-[var(--brand-surface-light)]" : "hover:bg-[var(--bg-surface-secondary)]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[13px] font-semibold font-mono-tech">
                        PDF p.{String(ex.pdf_page_index)}
                        {ex.printed_page_number ? ` (-${String(ex.printed_page_number)}-)` : ""}
                      </span>
                      <span className="text-[10px] font-mono-tech px-1.5 py-0.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)]">
                        v{String(ex.version)} · {String(ex.review_status)}
                      </span>
                    </div>
                    <div className="text-[11px] text-[var(--brand-text-deep)] font-medium">
                      {String(ex.layout_classification)}
                    </div>
                    <div className="text-[11px] text-[var(--text-secondary)] font-mono-tech">
                      Detected: {String(ex.detected_rows ?? "?")}×{String(ex.detected_cols ?? "?")} · Verified:{" "}
                      {String(ex.verified_rows ?? "pending")}×{String(ex.verified_cols ?? "pending")}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-8 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-[20px] space-y-5">
            {selectedExemplar ? (
              <>
                <div className="flex items-center justify-between border-b border-[var(--border-neutral)] pb-3">
                  <div>
                    <h2 className="text-[19px] font-semibold flex items-center gap-2">
                      <Grid3X3 className="w-5 h-5 text-[var(--brand-primary)]" />
                      Exemplar · PDF p.{String(selectedExemplar.pdf_page_index)} ({String(selectedExemplar.layout_classification)})
                    </h2>
                    <div className="text-[12px] text-[var(--text-secondary)] font-mono-tech mt-0.5">
                      ID: {String(selectedExemplar.id)} · Version: v{String(selectedExemplar.version)} · Review:{" "}
                      {String(selectedExemplar.review_status)}
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] overflow-hidden">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={stage4Api.matrixExemplarImageUrl(String(selectedExemplar.id), "crop")}
                      alt="Matrix crop"
                      className="w-full h-[300px] object-contain"
                    />
                  </div>
                  <div className="rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] overflow-hidden">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={stage4Api.matrixExemplarImageUrl(String(selectedExemplar.id), "overlay")}
                      alt="Matrix overlay"
                      className="w-full h-[300px] object-contain"
                    />
                  </div>
                </div>

                {/* Unresolved Colour & Visual Annotations */}
                <div className="space-y-2">
                  <div className="text-[14px] font-semibold">
                    Observed Visual Markings & Colour Annotations ({annotations.length})
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-[180px] overflow-y-auto">
                    {annotations.map((a) => (
                      <div
                        key={String(a.id)}
                        className="p-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] flex items-center gap-2.5 text-[12px]"
                      >
                        {Boolean(a.approximate_colour_hex) && (
                          <span
                            className="w-4 h-4 rounded-sm border border-black/20 shrink-0"
                            style={{ backgroundColor: String(a.approximate_colour_hex) }}
                          />
                        )}
                        <div className="min-w-0 flex-1">
                          <div className="font-mono-tech text-[11px] font-semibold truncate">
                            {String(a.annotation_type)} {a.associated_boundary ? `(${String(a.associated_boundary)})` : ""}
                          </div>
                          <div className="text-[11px] text-[var(--accent-primary)]">
                            Status: {String(a.interpretation_status)}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Visual Exemplar Comparison */}
                {cmpCandidates.length > 0 && (
                  <div className="p-[14px] rounded-[8px] border border-[var(--brand-border)] bg-[var(--brand-surface-light)] space-y-2">
                    <div className="text-[13px] font-semibold text-[var(--brand-text-deep)]">
                      Closest Visual Exemplars (Confirmation Required — Never Auto-Assigned)
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      {cmpCandidates.slice(0, 3).map((c) => (
                        <div key={String(c.exemplar_id)} className="p-2 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[11px]">
                          <div className="font-mono-tech font-semibold">PDF p.{String(c.pdf_page_index)}</div>
                          <div className="text-[var(--text-secondary)] truncate">{String(c.layout_classification)}</div>
                          <div className="font-mono-tech mt-1 text-[var(--brand-primary)]">
                            Visual similarity: {String(c.overall_visual_similarity)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Human Review Form */}
                <form
                  onSubmit={handleSubmitExemplarReview}
                  className="p-[16px] rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] space-y-3"
                >
                  <div className="text-[14px] font-semibold flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-[var(--brand-primary)]" />
                    Specialist Exemplar Review (Creates Immutable Version)
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Verified Rows</label>
                      <input
                        type="number"
                        value={reviewRows}
                        onChange={(e) => setReviewRows(e.target.value)}
                        placeholder="e.g. 27"
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-mono-tech"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Verified Cols</label>
                      <input
                        type="number"
                        value={reviewCols}
                        onChange={(e) => setReviewCols(e.target.value)}
                        placeholder="e.g. 27"
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-mono-tech"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Printed Page No.</label>
                      <input
                        type="text"
                        value={reviewPrintedNo}
                        onChange={(e) => setReviewPrintedNo(e.target.value)}
                        placeholder="e.g. 39"
                        className="w-full h-[36px] px-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-mono-tech"
                      />
                    </div>
                    <div>
                      <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Review Status</label>
                      <select
                        value={reviewStatus}
                        onChange={(e) => setReviewStatus(e.target.value)}
                        className="w-full h-[36px] px-2 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
                      >
                        <option value="AWAITING_REVIEW">AWAITING_REVIEW</option>
                        <option value="REVIEWED">REVIEWED</option>
                        <option value="APPROVED">APPROVED</option>
                        <option value="DISPUTED">DISPUTED</option>
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="block text-[11px] text-[var(--text-secondary)] mb-1">Reviewer Notes</label>
                    <textarea
                      value={reviewNotes}
                      onChange={(e) => setReviewNotes(e.target.value)}
                      rows={2}
                      placeholder="Document observed grid dimensions, boundary numbering convention, or open questions..."
                      className="w-full p-2.5 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <button
                      type="submit"
                      className="h-[36px] px-4 rounded-[8px] bg-[var(--brand-primary)] text-white text-[13px] font-medium hover:opacity-95"
                    >
                      Save Reviewed Exemplar Version
                    </button>
                    {reviewMsg && <span className="text-[12px] text-[var(--brand-text-deep)]">{reviewMsg}</span>}
                  </div>
                </form>
              </>
            ) : (
              <div className="text-[14px] text-[var(--text-secondary)]">Select an exemplar from the library.</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

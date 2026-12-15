"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileText,
  GitCompare,
  Layers,
  RefreshCw,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";
import {
  collectionApi,
  type CellPositionIntelligence,
  type DetectedPatternItem,
  type MatrixAnalysisDetailResponse,
} from "@/lib/collectionApi";
import { traversalApi, type DigitalCell, type DigitalMatrixSummary } from "@/lib/traversalApi";
import { DigitalMatrixGrid } from "@/components/DigitalMatrixGrid";

type WorkspaceTab =
  | "grid"
  | "structural"
  | "traversal"
  | "research"
  | "report"
  | "compare";

export default function MatrixAnalysisWorkspacePage() {
  const params = useParams<{ matrixId: string }>();
  const matrixId = params?.matrixId || "";

  const [analysis, setAnalysis] = useState<MatrixAnalysisDetailResponse | null>(null);
  const [matrixDetail, setMatrixDetail] = useState<DigitalMatrixSummary | null>(null);
  const [cells, setCells] = useState<DigitalCell[]>([]);
  const [loading, setLoading] = useState(true);
  const [reanalyzing, setReanalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("grid");

  // Interactive cell, pattern highlighting & image inspection
  const [selectedCoord, setSelectedCoord] = useState<{ row: number; col: number } | null>(null);
  const [cellIntel, setCellIntel] = useState<CellPositionIntelligence | null>(null);
  const [loadingCell, setLoadingCell] = useState(false);
  const [highlightedCoords, setHighlightedCoords] = useState<Array<{ row: number; col: number }>>([]);
  const [highlightBanner, setHighlightBanner] = useState<string | null>(null);
  const [imageKind, setImageKind] = useState<"none" | "rectified" | "original">("rectified");

  // Side-by-side comparison state
  const [comparePeerId, setComparePeerId] = useState<string>("");
  const [compareData, setCompareData] = useState<{
    matrices: Array<Record<string, any>>;
    pairwise_comparisons: Array<Record<string, any>>;
  } | null>(null);

  // Researcher review rationale
  const [reviewNote, setReviewNote] = useState("");
  const [savingDecision, setSavingDecision] = useState(false);

  const loadWorkspace = useCallback(async () => {
    if (!matrixId) return;
    setLoading(true);
    setError(null);
    try {
      const [matRes, anaRes] = await Promise.all([
        traversalApi.getMatrix(matrixId),
        collectionApi.getMatrixAnalysis(matrixId, true),
      ]);
      setMatrixDetail(matRes.matrix);
      setCells(matRes.cells);
      setAnalysis(anaRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load matrix analysis workspace.");
    } finally {
      setLoading(false);
    }
  }, [matrixId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const inspectCell = useCallback(
    async (cell: DigitalCell) => {
      setSelectedCoord({ row: cell.row, col: cell.col });
      setLoadingCell(true);
      try {
        const intel = await collectionApi.getCellPosition(matrixId, cell.row, cell.col, 1);
        setCellIntel(intel);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to inspect position intelligence.");
      } finally {
        setLoadingCell(false);
      }
    },
    [matrixId]
  );

  const highlightOnGrid = (coords: Array<{ row: number; col: number }>, label: string) => {
    setHighlightedCoords(coords);
    setHighlightBanner(label);
    setActiveTab("grid");
    if (coords.length > 0) {
      const first = cells.find((c) => c.row === coords[0].row && c.col === coords[0].col);
      if (first) void inspectCell(first);
    }
  };

  const handleReanalyze = async () => {
    setReanalyzing(true);
    setError(null);
    try {
      await collectionApi.analyzeSingle(matrixId, true);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-analysis failed.");
    } finally {
      setReanalyzing(false);
    }
  };

  const handleDecision = async (
    targetType: "REPORT" | "PATTERN" | "HYPOTHESIS" | "CROSS_MATRIX_LINK",
    targetId: string,
    decision: "APPROVED" | "REJECTED" | "DEFERRED"
  ) => {
    setSavingDecision(true);
    try {
      await collectionApi.recordDecision({
        matrix_id: matrixId,
        target_type: targetType,
        target_id: targetId,
        decision,
        rationale: reviewNote || undefined,
        analysis_run_id: analysis?.run?.analysis_run_id,
      });
      setReviewNote("");
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save researcher decision.");
    } finally {
      setSavingDecision(false);
    }
  };

  const handleComparePeer = async (peerId: string) => {
    setComparePeerId(peerId);
    try {
      const res = await collectionApi.compareMatrices([matrixId, peerId]);
      setCompareData(res);
      setActiveTab("compare");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    }
  };

  const downloadReportJson = () => {
    if (!analysis?.run) return;
    const blob = new Blob([JSON.stringify(analysis.run.report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `chakra_report_${analysis.matrix_type}_p${analysis.run.pdf_page_index ?? "x"}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const run = analysis?.run;

  return (
    <div className="w-full min-w-0 space-y-4">
      {/* Top Breadcrumb & Action Bar */}
      <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-[12px]">
            <Link
              href="/collection"
              className="inline-flex items-center gap-1 text-[var(--brand-primary)] hover:underline font-medium"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> Back to Collection
            </Link>
            <span className="text-[var(--text-secondary)]">·</span>
            <span className="font-mono-tech text-[var(--text-secondary)]">
              PDF p.{run?.pdf_page_index ?? "?"}
              {run?.printed_page_number ? ` · Book p.${run.printed_page_number}` : ""}
            </span>
          </div>
          <h1 className="text-[18px] font-semibold flex flex-wrap items-center gap-2">
            <span>{matrixDetail?.label || analysis?.matrix_type || "Chakra Matrix Analysis"}</span>
            {run && (
              <span
                className={`px-2 py-0.5 rounded text-[11px] font-mono-tech border ${
                  run.status === "COMPLETED"
                    ? "bg-emerald-50 text-emerald-800 border-emerald-300"
                    : "bg-amber-50 text-amber-800 border-amber-300"
                }`}
              >
                {run.status}
              </span>
            )}
          </h1>
          {run && (
            <div className="text-[11.5px] font-mono-tech text-[var(--text-secondary)]">
              {analysis?.dimensions.rows}×{analysis?.dimensions.columns} · Engine {run.analysis_engine_version} ·
              Confidence {Math.round((run.confidence?.overall_score || 0) * 100)}% ({run.confidence?.tier}) ·
              Review: {run.review_status}
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={reanalyzing}
            onClick={() => void handleReanalyze()}
            className="h-8 px-3 rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${reanalyzing ? "animate-spin" : ""}`} /> Re-Analyze
          </button>
          <Link
            href={`/?matrixId=${encodeURIComponent(matrixId)}`}
            className="h-8 px-3 rounded-[6px] border border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100 text-[12px] font-medium inline-flex items-center gap-1.5"
          >
            <ExternalLink className="w-3.5 h-3.5" /> Open in Chakra Decoder
          </Link>
          <button
            type="button"
            disabled={!run}
            onClick={downloadReportJson}
            className="h-8 px-3 rounded-[6px] bg-[var(--brand-primary)] text-white text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-40"
          >
            <Download className="w-3.5 h-3.5" /> Export 22-Section Report
          </button>
        </div>
      </section>

      {error && (
        <div className="p-3 rounded-[8px] bg-red-50 border border-red-200 text-red-900 text-[12.5px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Stage Completion Bar (10 stages) */}
      {run?.stage_statuses && (
        <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3 flex flex-wrap gap-1.5 text-[11px]">
          {Object.entries(run.stage_statuses).map(([stageKey, info]) => (
            <span
              key={stageKey}
              title={info.reason || `${stageKey}: ${info.status}`}
              className={`px-2 py-0.5 rounded border font-mono-tech ${
                info.status === "COMPLETED"
                  ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                  : info.status === "PARTIAL"
                  ? "bg-amber-50 border-amber-200 text-amber-900"
                  : "bg-slate-100 border-slate-300 text-slate-700"
              }`}
            >
              {stageKey.replace(/_/g, " ")}: <strong>{info.status}</strong>
            </span>
          ))}
        </section>
      )}

      {/* Main Workspace Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[var(--border-neutral)] pb-2">
        {[
          { id: "grid" as const, label: "Image, Grid & Positions" },
          { id: "structural" as const, label: `Structural & Patterns (${analysis?.patterns?.length ?? 0})` },
          { id: "traversal" as const, label: "Traversal & 64-Mappings" },
          { id: "research" as const, label: "Historical Research & Verification" },
          { id: "report" as const, label: "22-Section Report & History" },
          { id: "compare" as const, label: `Cross-Matrix (${analysis?.cross_matrix_links?.length ?? 0})` },
        ].map((tb) => (
          <button
            key={tb.id}
            type="button"
            onClick={() => setActiveTab(tb.id)}
            className={`h-8 px-3 rounded-[6px] text-[12px] font-medium cursor-pointer ${
              activeTab === tb.id
                ? "bg-[var(--brand-primary)] text-white"
                : "bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {tb.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
          Loading Chakra intelligence profile &amp; interactive grid...
        </div>
      ) : (
        <>
          {/* TAB 1: MATRIX IMAGE + INTERACTIVE DIGITAL CELL GRID + LIVE POSITION INSPECTOR */}
          {activeTab === "grid" && matrixDetail && (
            <div className="space-y-4">
              {highlightBanner && (
                <div className="p-2.5 rounded-[8px] bg-amber-50 border border-amber-300 text-amber-950 text-[12px] flex items-center justify-between gap-2">
                  <span>
                    Highlighting <strong>{highlightedCoords.length}</strong> supporting cells: {highlightBanner}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setHighlightedCoords([]);
                      setHighlightBanner(null);
                    }}
                    className="px-2 py-0.5 rounded bg-white border border-amber-300 text-[11px] cursor-pointer"
                  >
                    Clear highlight
                  </button>
                </div>
              )}

              {/* Source Image Toggle Strip (Rectified Matrix / Original Page) */}
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                  <span className="font-semibold flex items-center gap-1.5">
                    <Eye className="w-4 h-4 text-[var(--brand-primary)]" />
                    Source &amp; Rectified Matrix Image Inspection
                  </span>
                  <div className="inline-flex gap-1">
                    {(["rectified", "original", "none"] as const).map((k) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => setImageKind(k)}
                        className={`px-2.5 py-1 rounded text-[11px] border cursor-pointer ${
                          imageKind === k
                            ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                            : "bg-[var(--bg-surface)] border-[var(--border-neutral)]"
                        }`}
                      >
                        {k === "rectified" ? "Rectified Matrix" : k === "original" ? "Original Page" : "Hide Image"}
                      </button>
                    ))}
                  </div>
                </div>
                {imageKind !== "none" && (
                  <div className="max-h-[380px] overflow-auto bg-slate-950/5 rounded p-2 flex justify-center">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={collectionApi.imageUrl(matrixId, imageKind)}
                      alt={`${imageKind} matrix for PDF page ${run?.pdf_page_index ?? ""}`}
                      className="max-h-[360px] w-auto object-contain rounded border border-[var(--border-neutral)]"
                    />
                  </div>
                )}
              </div>

              {/* Interactive Cell Grid + Live Cell/Position Side Panel */}
              <div className="grid grid-cols-1 xl:grid-cols-4 gap-4 items-start">
                <div className="xl:col-span-3 min-w-0">
                  <DigitalMatrixGrid
                    rows={matrixDetail.rows}
                    columns={matrixDetail.columns}
                    cells={cells}
                    methodId="CHAKRA_BANDHA"
                    selectedCoord={selectedCoord}
                    highlightedCoords={highlightedCoords}
                    path={[]}
                    activeStepIndex={0}
                    onSelectCell={(c) => void inspectCell(c)}
                  />
                </div>
                <aside className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-3.5 space-y-3 text-[12px]">
                  <h2 className="font-semibold text-[13.5px] border-b border-[var(--border-neutral)] pb-2">
                    Cell &amp; Position Intelligence
                  </h2>
                  {!selectedCoord ? (
                    <p className="text-[var(--text-secondary)]">
                      Click any cell in the interactive grid to inspect its transcription, OCR alternatives, 1–64 mapping, geometric zone, symmetry partners, and local neighborhood.
                    </p>
                  ) : loadingCell ? (
                    <p className="text-[var(--text-secondary)]">Computing position intelligence...</p>
                  ) : cellIntel ? (
                    <div className="space-y-2.5">
                      <div className="font-mono-tech text-[13px] font-semibold">
                        (R{cellIntel.coordinate.row}, C{cellIntel.coordinate.col}) · Value:{" "}
                        <span className="text-[var(--brand-primary)]">{cellIntel.effective_value ?? "EMPTY"}</span>
                      </div>
                      <div className="grid grid-cols-2 gap-1.5 text-[11px] font-mono-tech">
                        <div>Status: {cellIntel.review_status}</div>
                        <div>OCR Conf: {cellIntel.ocr_confidence ?? "—"}</div>
                        <div>Zone: {cellIntel.geometry.zone}</div>
                        <div>Center Dist: {cellIntel.geometry.distance_from_center_euclidean}</div>
                        <div>Kind: {cellIntel.token_and_mapping.kind}</div>
                        <div>Same Val: {cellIntel.same_value_occurrences_count}×</div>
                      </div>
                      {cellIntel.token_and_mapping.candidate_akshara && (
                        <div className="p-2 rounded bg-emerald-50 border border-emerald-200 text-[12px]">
                          1–64 Mapping:{" "}
                          <strong className="font-kannada text-[15px]" lang="kn">
                            {cellIntel.token_and_mapping.candidate_akshara}
                          </strong>{" "}
                          <span className="font-mono-tech text-[11px]">
                            /{cellIntel.token_and_mapping.candidate_phonetic}/
                          </span>
                        </div>
                      )}
                      {cellIntel.geometry.navamanka_submatrix && (
                        <div className="text-[11px] font-mono-tech text-indigo-900 bg-indigo-50 border border-indigo-200 rounded px-2 py-1">
                          Navamanka Block {cellIntel.geometry.navamanka_submatrix.block_id} (local R
                          {cellIntel.geometry.navamanka_submatrix.local_row}, C
                          {cellIntel.geometry.navamanka_submatrix.local_col})
                        </div>
                      )}
                      <div>
                        <div className="text-[11px] font-semibold text-[var(--text-secondary)] mb-1">
                          Symmetry Partners
                        </div>
                        <div className="space-y-0.5 text-[11px] font-mono-tech">
                          {Object.entries(cellIntel.symmetry_partners).map(([k, p]) => (
                            <div key={k}>
                              {k}: (R{p.row},C{p.col}) = {p.value ?? "·"}
                            </div>
                          ))}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] font-semibold text-[var(--text-secondary)] mb-1">
                          8-Neighbors ({cellIntel.neighbors.length})
                        </div>
                        <div className="flex flex-wrap gap-1 font-mono-tech text-[10.5px]">
                          {cellIntel.neighbors.map((nb) => (
                            <span
                              key={`${nb.row}-${nb.col}`}
                              className={`px-1.5 py-0.5 rounded border ${
                                nb.matches_center_value
                                  ? "bg-amber-50 border-amber-300 font-semibold"
                                  : "bg-[var(--bg-surface-secondary)] border-[var(--border-neutral)]"
                              }`}
                            >
                              R{nb.row},C{nb.col}:{nb.value ?? "·"}
                            </span>
                          ))}
                        </div>
                      </div>
                      {cellIntel.sample_same_value_coords.length > 0 && (
                        <button
                          type="button"
                          onClick={() =>
                            highlightOnGrid(
                              cellIntel.sample_same_value_coords,
                              `Same value '${cellIntel.effective_value}' (${cellIntel.same_value_occurrences_count} cells)`
                            )
                          }
                          className="w-full py-1.5 rounded border border-[var(--brand-primary)] text-[var(--brand-primary)] text-[11px] font-medium hover:bg-[var(--bg-surface-secondary)] cursor-pointer"
                        >
                          Highlight All Occurrences on Grid
                        </button>
                      )}
                    </div>
                  ) : null}
                </aside>
              </div>
            </div>
          )}

          {/* TAB 2: STRUCTURAL INTELLIGENCE & DETECTED PATTERNS */}
          {activeTab === "structural" && run && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3 text-[12.5px]">
                <h2 className="font-semibold text-[14px]">Structural &amp; Geometric Intelligence</h2>
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase text-emerald-800">Direct Visual Observations</div>
                  <ul className="list-disc pl-5 space-y-1">
                    {(run.structural.direct_observations || []).map((o: string, i: number) => (
                      <li key={i}>{o}</li>
                    ))}
                  </ul>
                </div>
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase text-amber-800">Inferred Structural Notes</div>
                  <ul className="list-disc pl-5 space-y-1 text-[var(--text-secondary)]">
                    {(run.structural.inferred_notes || []).map((o: string, i: number) => (
                      <li key={i}>{o}</li>
                    ))}
                  </ul>
                </div>
                <div className="grid grid-cols-2 gap-2 pt-2 border-t border-[var(--border-neutral)] font-mono-tech text-[11.5px]">
                  <div>Regularity: {run.structural.grid_regularity?.score ?? "—"}</div>
                  <div>Yellow Frame: {run.structural.boundary_and_annotations?.yellow_frame_detected ? "YES" : "NO"}</div>
                  <div>H-Symmetry: {run.structural.symmetry_analysis?.horizontal_mirror?.symmetry_ratio ?? 0}</div>
                  <div>V-Symmetry: {run.structural.symmetry_analysis?.vertical_mirror?.symmetry_ratio ?? 0}</div>
                  <div>Rot180 Sym: {run.structural.symmetry_analysis?.rotational_180?.symmetry_ratio ?? 0}</div>
                  <div>9×9 Divisible: {run.structural.internal_divisions?.navamanka_9x9_divisible ? "YES" : "NO"}</div>
                </div>
              </div>

              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3 text-[12.5px]">
                <h2 className="font-semibold text-[14px]">
                  Detected Patterns ({analysis?.patterns?.length ?? 0}) — Click to Highlight Cells
                </h2>
                <div className="space-y-2 max-h-[540px] overflow-auto pr-1">
                  {(analysis?.patterns || []).map((p: DetectedPatternItem) => (
                    <div
                      key={p.id}
                      className="p-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/30 space-y-1.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="font-semibold text-[12.5px]">{p.title}</div>
                          <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                            {p.pattern_type} · {p.detection_method} · conf {Math.round(p.confidence * 100)}% · {p.review_status}
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {p.coordinates.length > 0 && (
                            <button
                              type="button"
                              onClick={() => highlightOnGrid(p.coordinates, p.title)}
                              className="px-2 py-0.5 rounded bg-amber-50 border border-amber-300 text-amber-900 text-[11px] cursor-pointer"
                            >
                              Show {p.coordinates.length} Cells
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={savingDecision}
                            onClick={() => void handleDecision("PATTERN", p.id, "APPROVED")}
                            title="Approve pattern"
                            className="p-1 rounded border border-emerald-300 text-emerald-700 hover:bg-emerald-50 cursor-pointer"
                          >
                            <ThumbsUp className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            disabled={savingDecision}
                            onClick={() => void handleDecision("PATTERN", p.id, "REJECTED")}
                            title="Reject pattern"
                            className="p-1 rounded border border-red-300 text-red-700 hover:bg-red-50 cursor-pointer"
                          >
                            <ThumbsDown className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                      {p.alternative_explanations.length > 0 && (
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          Alternatives: {p.alternative_explanations.join(" | ")}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: TRAVERSAL & NUMERICAL/SYMBOLIC MAPPINGS */}
          {activeTab === "traversal" && run && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3 text-[12.5px]">
                <h2 className="font-semibold text-[14px]">Documented Bandha Applicability &amp; Execution</h2>
                {(run.traversal.applicable_bandhas || []).map((b: Record<string, any>) => (
                  <div key={b.method_id} className="p-2.5 rounded border border-[var(--border-neutral)] space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <strong className="text-[12.5px]">{b.name}</strong>
                      <span className="px-2 py-0.5 rounded text-[10.5px] font-mono-tech bg-slate-100 border border-slate-300">
                        {b.applicability}
                      </span>
                    </div>
                    <p className="text-[11.5px] text-[var(--text-secondary)]">{b.reason}</p>
                  </div>
                ))}
                {(run.traversal.executed_traversals || []).map((t: Record<string, any>) => (
                  <div key={t.method_id} className="p-3 rounded bg-emerald-50/40 border border-emerald-200 space-y-1.5">
                    <div className="font-mono-tech text-[11.5px] font-semibold">
                      {t.method_id}: {t.total_steps} steps · Coverage {Math.round((t.coverage_ratio || 0) * 100)}% ·
                      Empty {t.skipped_or_empty_positions_count} · Out-of-domain {t.out_of_domain_values_count} ·
                      Valid: {t.validation_valid ? "YES" : "NO"}
                    </div>
                    {t.composed_text_preview && (
                      <div className="font-kannada text-[14px] bg-white p-2 rounded border border-[var(--border-neutral)] break-all" lang="kn">
                        {t.composed_text_preview}
                      </div>
                    )}
                  </div>
                ))}
              </div>

              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3 text-[12.5px]">
                <h2 className="font-semibold text-[14px]">1–64 Numerical, Mūla Varṇa &amp; Phonetic Mapping Trace</h2>
                <div className="grid grid-cols-2 gap-2 font-mono-tech text-[11.5px]">
                  <div>Table: {run.mapping.mapping_table_version}</div>
                  <div>Coverage: {Math.round((run.mapping.mapping_coverage_ratio || 0) * 100)}%</div>
                  <div>Verified Mapped: {run.mapping.mapped_from_verified_cells}</div>
                  <div>Unreviewed OCR Mapped: {run.mapping.mapped_from_unreviewed_ocr_cells}</div>
                  <div>Direct Kannada: {run.mapping.direct_kannada_glyph_cells}</div>
                  <div>Out-of-Domain: {run.mapping.out_of_domain_numeric_count}</div>
                </div>
                <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)] pt-1">
                  Sample Cell → Mapping → Phonetic → Script Traces (Click to Locate Cell)
                </div>
                <div className="max-h-[340px] overflow-auto space-y-1">
                  {(run.mapping.sample_provenance_traces || []).map((tr: Record<string, any>, idx: number) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() =>
                        highlightOnGrid(
                          [tr.coord],
                          `Mapping trace (R${tr.coord.row},C${tr.coord.col}): ${tr.source_value} → ${tr.mula_varna}`
                        )
                      }
                      className="w-full text-left px-2.5 py-1.5 rounded border border-[var(--border-neutral)] hover:bg-amber-50/50 flex items-center justify-between gap-2 text-[11.5px] cursor-pointer"
                    >
                      <span className="font-mono-tech">
                        (R{tr.coord.row},C{tr.coord.col}) <strong>{tr.source_value}</strong> →{" "}
                        <span className="font-kannada font-semibold" lang="kn">{tr.mula_varna}</span>{" "}
                        {tr.phonetic_candidate ? `/${tr.phonetic_candidate}/` : ""}
                      </span>
                      <span className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                        {tr.mapping_status}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* TAB 4: HISTORICAL RESEARCH, HYPOTHESES & ADVERSARIAL VERIFICATION */}
          {activeTab === "research" && run && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-[12.5px]">
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3">
                <h2 className="font-semibold text-[14px]">Language, Script &amp; FalkorDB GraphRAG Evidence</h2>
                <div className="text-[11.5px] font-mono-tech text-[var(--text-secondary)]">
                  GraphRAG Corpus: {run.research.graphrag_retrieval?.corpus_version} · Lexical hits:{" "}
                  {run.research.graphrag_retrieval?.matched_words_count ?? 0} · Status:{" "}
                  {run.research.graphrag_retrieval?.interpretation_status}
                </div>
                {(run.research.graphrag_retrieval?.sample_word_meanings || []).length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)]">
                      Retrieved Historical Lexical Matches
                    </div>
                    {run.research.graphrag_retrieval.sample_word_meanings.map((w: Record<string, any>, i: number) => (
                      <div key={i} className="p-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/30">
                        <span className="font-kannada font-semibold" lang="kn">{w.word}</span> ({w.language}) — {w.meaning}{" "}
                        <span className="text-[10.5px] text-[var(--text-secondary)]">[{w.source}]</span>
                      </div>
                    ))}
                  </div>
                )}
                <div>
                  <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)] mb-1">
                    Candidate Historical Languages ({(run.research.candidate_languages || []).length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {(run.research.candidate_languages || []).map((lg: Record<string, any>) => (
                      <span
                        key={lg.id}
                        className={`px-2 py-0.5 rounded border text-[11px] ${
                          lg.status === "ATTESTED_IN_GRAPHRAG"
                            ? "bg-emerald-50 border-emerald-300 text-emerald-900 font-semibold"
                            : "bg-slate-50 border-slate-200 text-slate-700"
                        }`}
                      >
                        {lg.name}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="p-2.5 rounded bg-slate-50 border border-slate-200 text-[11.5px] space-y-1">
                  <strong>Dating Separation Policy:</strong>
                  <div>Composition: {run.research.dating_separation_policy?.composition_date}</div>
                  <div>Edition: {run.research.dating_separation_policy?.edition_date}</div>
                </div>
              </div>

              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3">
                <h2 className="font-semibold text-[14px] flex items-center gap-1.5">
                  <ShieldCheck className="w-4 h-4 text-[var(--brand-primary)]" />
                  Hypotheses, Constraints &amp; Adversarial Verification
                </h2>
                {(run.hypotheses || []).map((h: Record<string, any>) => (
                  <div key={h.hypothesis_id} className="p-3 rounded border border-[var(--border-neutral)] space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <strong>{h.title}</strong>
                      <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-900 border border-indigo-200 text-[10.5px] font-mono-tech">
                        {h.category} · {Math.round((h.confidence || 0) * 100)}%
                      </span>
                    </div>
                    <p className="text-[12px] text-[var(--text-secondary)]">{h.statement}</p>
                  </div>
                ))}
                <div className="space-y-1.5 pt-2 border-t border-[var(--border-neutral)]">
                  <div className="text-[11px] font-semibold uppercase text-[var(--text-secondary)]">
                    Verification Status: {run.verification.overall_status}
                  </div>
                  {(run.verification.constraint_checks || []).map((c: Record<string, any>) => (
                    <div key={c.check_id} className="flex items-center gap-2 text-[11.5px]">
                      <CheckCircle2 className={`w-3.5 h-3.5 shrink-0 ${c.passed ? "text-emerald-600" : "text-amber-600"}`} />
                      <span>
                        <code className="text-[10.5px]">{c.check_id}</code>: {c.detail}
                      </span>
                    </div>
                  ))}
                  {(run.verification.adversarial_findings || []).map((f: Record<string, any>) => (
                    <div key={f.finding_id} className="p-2 rounded bg-amber-50 border border-amber-200 text-[11.5px]">
                      <strong>[{f.severity}]</strong> {f.challenge} — {f.required_remediation}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* TAB 5: COMPLETE 22-SECTION CHAKRA INTELLIGENCE REPORT & ANALYSIS HISTORY */}
          {activeTab === "report" && run && (
            <div className="space-y-4 text-[12.5px]">
              {/* Researcher Decision Form */}
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 flex flex-wrap items-center gap-2">
                <span className="font-semibold text-[13px] mr-2">Researcher Report Review:</span>
                <input
                  type="text"
                  value={reviewNote}
                  onChange={(e) => setReviewNote(e.target.value)}
                  placeholder="Optional review rationale or archival note..."
                  className="flex-1 min-w-[220px] h-8 px-2.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[12px]"
                />
                <button
                  type="button"
                  disabled={savingDecision}
                  onClick={() => void handleDecision("REPORT", run.analysis_run_id, "APPROVED")}
                  className="h-8 px-3 rounded bg-emerald-600 text-white text-[12px] font-medium cursor-pointer"
                >
                  Approve Report
                </button>
                <button
                  type="button"
                  disabled={savingDecision}
                  onClick={() => void handleDecision("REPORT", run.analysis_run_id, "DEFERRED")}
                  className="h-8 px-3 rounded border border-amber-400 bg-amber-50 text-amber-900 text-[12px] font-medium cursor-pointer"
                >
                  Defer / Needs Review
                </button>
              </div>

              {/* Explicit Epistemic Separation */}
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-3">
                <h2 className="font-semibold text-[14px] flex items-center gap-1.5">
                  <FileText className="w-4 h-4 text-[var(--brand-primary)]" />
                  Complete 22-Section Chakra Intelligence Report (Epistemic Separation)
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {Object.entries(run.report?.epistemic_separation || {}).map(([bucket, items]) => (
                    <div key={bucket} className="p-3 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/30 space-y-1">
                      <div className="text-[11px] font-semibold uppercase text-[var(--brand-primary)]">
                        {bucket.replace(/_/g, " ")}
                      </div>
                      {(items as string[]).length === 0 ? (
                        <div className="text-[11.5px] text-[var(--text-secondary)]">None recorded.</div>
                      ) : (
                        <ul className="list-disc pl-4 space-y-0.5 text-[11.5px]">
                          {(items as string[]).map((line, i) => (
                            <li key={i}>{line}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>

                {/* All 22 Sections Index */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 pt-2">
                  {Object.entries(run.report?.sections || {}).map(([secKey, secVal]) => (
                    <details key={secKey} className="rounded border border-[var(--border-neutral)] p-2.5 bg-white">
                      <summary className="font-mono-tech text-[12px] font-semibold cursor-pointer">
                        {secKey.replace(/_/g, " ").toUpperCase()}
                      </summary>
                      <pre className="mt-2 text-[11px] font-mono-tech bg-slate-50 p-2 rounded overflow-auto max-h-[240px] whitespace-pre-wrap">
                        {JSON.stringify(secVal, null, 2)}
                      </pre>
                    </details>
                  ))}
                </div>
              </div>

              {/* Versioned Analysis History */}
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2">
                <h3 className="font-semibold text-[13.5px]">Reproducible Analysis History</h3>
                <div className="space-y-1 font-mono-tech text-[11.5px]">
                  {(analysis?.analysis_history || []).map((h) => (
                    <div key={h.analysis_run_id} className="flex flex-wrap items-center justify-between gap-2 p-2 rounded border border-[var(--border-neutral)]">
                      <span>
                        {h.is_latest ? "[LATEST] " : ""}Run {h.analysis_run_id.slice(0, 8)} · {h.status} · Engine {h.analysis_engine_version} · SHA {h.matrix_content_sha256.slice(0, 12)}
                      </span>
                      <span className="text-[var(--text-secondary)]">
                        {h.elapsed_ms ?? 0}ms · {new Date(h.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* TAB 6: CROSS-MATRIX RELATIONSHIPS & SIDE-BY-SIDE COMPARE */}
          {activeTab === "compare" && (
            <div className="space-y-4 text-[12.5px]">
              <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 space-y-2.5">
                <h2 className="font-semibold text-[14px] flex items-center gap-1.5">
                  <GitCompare className="w-4 h-4 text-[var(--brand-primary)]" />
                  Related Matrices in Collection ({analysis?.cross_matrix_links?.length ?? 0})
                </h2>
                {(analysis?.cross_matrix_links || []).length === 0 ? (
                  <p className="text-[var(--text-secondary)]">No cross-matrix links computed yet for this Chakra.</p>
                ) : (
                  <div className="space-y-2">
                    {(analysis?.cross_matrix_links || []).map((lk) => (
                      <div key={lk.id} className="p-3 rounded border border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2">
                        <div className="space-y-0.5 min-w-0 flex-1">
                          <div className="font-semibold flex items-center gap-2 flex-wrap">
                            <Link href={`/collection/${lk.peer?.matrix_id}`} className="text-[var(--brand-primary)] hover:underline">
                              PDF p.{lk.peer?.pdf_page_index ?? "?"} · {lk.peer?.matrix_type} ({lk.peer?.rows}×{lk.peer?.columns})
                            </Link>
                            <span className="px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-900 font-mono-tech text-[10.5px]">
                              {lk.relationship_type} ({lk.composite_score.toFixed(2)})
                            </span>
                          </div>
                          <p className="text-[11.5px] text-[var(--text-secondary)]">{lk.explanation}</p>
                        </div>
                        {lk.peer?.matrix_id && (
                          <button
                            type="button"
                            onClick={() => void handleComparePeer(lk.peer!.matrix_id)}
                            className="px-2.5 py-1 rounded bg-indigo-600 text-white text-[11px] font-medium cursor-pointer shrink-0"
                          >
                            Compare Side-by-Side
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {compareData && (
                <div className="rounded-[10px] bg-[var(--bg-surface)] border border-indigo-300 p-4 space-y-3">
                  <h3 className="font-semibold text-[14px] flex items-center gap-1.5">
                    <Layers className="w-4 h-4 text-indigo-700" />
                    Side-by-Side Diff (vs. {comparePeerId.slice(0, 8)})
                  </h3>
                  {compareData.pairwise_comparisons.map((pw, idx) => (
                    <div key={idx} className="space-y-2 font-mono-tech text-[11.5px]">
                      <div>
                        Same Dim: {pw.same_dimensions ? "YES" : "NO"} · Dist Cosine: {pw.distribution_cosine} ·
                        Boundary Cosine: {pw.boundary_cosine} · Shared 3-grams: {pw.shared_trigrams_count} ·
                        Transform: {pw.best_grid_transform || "NONE"} ({pw.transform_match_ratio})
                      </div>
                      {pw.sample_cell_diffs && pw.sample_cell_diffs.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {pw.sample_cell_diffs.slice(0, 16).map((d: Record<string, any>, di: number) => (
                            <span key={di} className="px-2 py-0.5 rounded bg-slate-50 border border-slate-200">
                              (R{d.row},C{d.col}): {d.value_a ?? "·"} ≠ {d.value_b ?? "·"}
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
        </>
      )}
    </div>
  );
}

"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, GitCompare, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { Matrix, MatrixCell, MatrixValidation, MatrixVersion, Page } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { MatrixCanvas } from "@/components/MatrixCanvas";
import { CellInspector } from "@/components/CellInspector";
import { ImageViewport } from "@/components/ImageViewport";

function MatrixExplorerInner() {
  const searchParams = useSearchParams();
  const initialMatrixId = searchParams.get("matrixId") || "";

  const [matrices, setMatrices] = useState<Matrix[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState(initialMatrixId);
  const [matrix, setMatrix] = useState<Matrix | null>(null);
  const [page, setPage] = useState<Page | null>(null);
  const [versions, setVersions] = useState<MatrixVersion[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number | undefined>(undefined);
  const [cells, setCells] = useState<MatrixCell[]>([]);
  const [selectedCell, setSelectedCell] = useState<MatrixCell | null>(null);
  const [validation, setValidation] = useState<MatrixValidation | null>(null);
  const [loading, setLoading] = useState(true);
  const [approving, setApproving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [editRows, setEditRows] = useState("");
  const [editCols, setEditCols] = useState("");
  const [versionDiff, setVersionDiff] = useState<{
    v1: number;
    v2: number;
    changed_count: number;
    diffs: Array<Record<string, unknown>>;
  } | null>(null);

  const loadMatrices = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listMatrices();
      setMatrices(res.items);
      if (!selectedMatrixId && res.items.length > 0) {
        setSelectedMatrixId(res.items[0].id);
      }
    } finally {
      setLoading(false);
    }
  }, [selectedMatrixId]);

  useEffect(() => {
    loadMatrices();
  }, [loadMatrices]);

  const loadSelectedMatrix = useCallback(async () => {
    if (!selectedMatrixId) return;
    const [m, vers, val] = await Promise.all([
      api.getMatrix(selectedMatrixId),
      api.listMatrixVersions(selectedMatrixId),
      api.getMatrixValidation(selectedMatrixId),
    ]);
    setMatrix(m);
    setEditRows(String(m.rows));
    setEditCols(String(m.columns));
    setVersions(vers);
    setValidation(val);

    const targetVer = selectedVersion ?? m.active_version;
    const [cellRes, pg] = await Promise.all([
      api.getMatrixCells(selectedMatrixId, targetVer),
      api.getPage(m.page_id),
    ]);
    setCells(cellRes.cells);
    setPage(pg);
    setSelectedCell((prev) =>
      prev ? cellRes.cells.find((c) => c.id === prev.id) || cellRes.cells[0] || null : cellRes.cells[0] || null
    );
  }, [selectedMatrixId, selectedVersion]);

  useEffect(() => {
    loadSelectedMatrix();
  }, [loadSelectedMatrix]);

  const handleApprove = async () => {
    if (!matrix) return;
    setApproving(true);
    setNotice(null);
    try {
      const newVer = await api.approveMatrix(
        matrix.id,
        "researcher",
        "Approved via Matrix Explorer review workflow"
      );
      setSelectedVersion(newVer.version_number);
      setNotice(`Created immutable approved Version v${newVer.version_number}.`);
      await loadSelectedMatrix();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to approve matrix.");
    } finally {
      setApproving(false);
    }
  };

  const handleReject = async () => {
    if (!matrix) return;
    const reason = window.prompt("Reason for rejecting this matrix reconstruction:");
    if (!reason || !reason.trim()) return;
    setApproving(true);
    setNotice(null);
    try {
      const newVer = await api.rejectMatrix(matrix.id, "researcher", reason.trim());
      setSelectedVersion(newVer.version_number);
      setNotice(`Recorded rejection in immutable Version v${newVer.version_number}.`);
      await loadSelectedMatrix();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to reject matrix.");
    } finally {
      setApproving(false);
    }
  };

  const handleUpdateDimensions = async () => {
    if (!matrix) return;
    const r = Number(editRows);
    const c = Number(editCols);
    if (!r || !c || r < 1 || c < 1) return;
    setApproving(true);
    setNotice(null);
    try {
      const newVer = await api.updateMatrixDimensions(matrix.id, {
        rows: r,
        columns: c,
        reviewer_id: "researcher",
        reason: `Dimensions adjusted to ${r}x${c} via Matrix Explorer (preserving existing 1-based cell coordinates)`,
      });
      setSelectedVersion(newVer.version_number);
      setNotice(`Adjusted dimensions to ${r}×${c} in immutable Version v${newVer.version_number}.`);
      await loadSelectedMatrix();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Failed to adjust dimensions.");
    } finally {
      setApproving(false);
    }
  };

  const handleCompareVersions = async () => {
    if (!matrix || versions.length < 2) return;
    const v2 = selectedVersion ?? matrix.active_version;
    const v1 = Math.max(1, v2 - 1);
    const res = await api.compareMatrixVersions(matrix.id, v1, v2);
    setVersionDiff(res);
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Matrix Explorer</h1>
          <p className="text-secondary-ui mt-1">
            Interactive Cakra and table grid verification with keyboard navigation, source highlighting, and immutable versioning.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {matrices.length > 0 && (
            <select
              className="input-standard !w-auto min-w-[240px] font-mono-tech text-[12px]"
              value={selectedMatrixId}
              onChange={(e) => {
                setSelectedMatrixId(e.target.value);
                setSelectedVersion(undefined);
              }}
            >
              {matrices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.matrix_type} ({m.rows}×{m.columns}) · v{m.active_version}
                </option>
              ))}
            </select>
          )}
          {versions.length > 0 && (
            <select
              className="input-standard !w-auto font-mono-tech text-[12px]"
              value={selectedVersion ?? matrix?.active_version ?? 1}
              onChange={(e) => setSelectedVersion(Number(e.target.value))}
            >
              {versions.map((v) => (
                <option key={v.id} value={v.version_number}>
                  v{v.version_number} {v.approved_at ? "(Approved)" : "(Draft)"}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={loadSelectedMatrix}
            className="btn-secondary btn-compact"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          {matrix && (
            <>
              <div className="flex items-center gap-1">
                <input
                  className="input-standard !w-[54px] text-[12px] font-mono-tech text-center"
                  type="number"
                  min={1}
                  max={64}
                  value={editRows}
                  onChange={(e) => setEditRows(e.target.value)}
                  title="Matrix rows"
                />
                <span className="text-[12px] text-[var(--text-secondary)]">×</span>
                <input
                  className="input-standard !w-[54px] text-[12px] font-mono-tech text-center"
                  type="number"
                  min={1}
                  max={64}
                  value={editCols}
                  onChange={(e) => setEditCols(e.target.value)}
                  title="Matrix columns"
                />
                <button
                  type="button"
                  disabled={approving}
                  onClick={handleUpdateDimensions}
                  className="btn-secondary btn-compact"
                >
                  Apply Dims
                </button>
              </div>
              {versions.length >= 2 && (
                <button
                  type="button"
                  onClick={handleCompareVersions}
                  className="btn-secondary btn-compact"
                >
                  <GitCompare className="w-3.5 h-3.5" />
                  Diff Prev
                </button>
              )}
              <button
                type="button"
                disabled={approving}
                onClick={handleReject}
                className="btn-secondary btn-compact"
              >
                <XCircle className="w-3.5 h-3.5" />
                Reject
              </button>
              <button
                type="button"
                disabled={approving}
                onClick={handleApprove}
                className="btn-accent btn-compact"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                {approving ? "Approving…" : "Approve New Version"}
              </button>
            </>
          )}
        </div>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {versionDiff && (
        <div className="panel-compact flex flex-col gap-2">
          <div className="flex items-center justify-between text-[12px] font-semibold">
            <span>
              Version Comparison: v{versionDiff.v1} → v{versionDiff.v2} ({versionDiff.changed_count} cell differences)
            </span>
            <button type="button" onClick={() => setVersionDiff(null)} className="text-[var(--text-secondary)]">
              Close
            </button>
          </div>
          {versionDiff.diffs.slice(0, 12).map((d, idx) => (
            <div key={idx} className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
              R{String(d.row_number)} C{String(d.column_number)}: {String(d.v1_value ?? "—")} ({String(d.v1_status)}) →{" "}
              {String(d.v2_value ?? "—")} ({String(d.v2_status)})
            </div>
          ))}
        </div>
      )}

      {loading ? (
        <div className="panel-surface text-[var(--text-secondary)]">Loading matrices…</div>
      ) : !matrix ? (
        <div className="panel-surface text-[var(--text-secondary)]">
          No reconstructed matrices found yet. Upload a Cakra or table document to inspect it here.
        </div>
      ) : (
        <>
          {/* Summary Stats Strip */}
          {matrix.stats && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
              <div className="panel-compact">
                <div className="text-metadata">Expected Cells</div>
                <div className="text-[18px] font-semibold font-mono-tech">
                  {matrix.stats.expected_cells}
                </div>
              </div>
              <div className="panel-compact">
                <div className="text-metadata">Detected Cells</div>
                <div className="text-[18px] font-semibold font-mono-tech">
                  {matrix.stats.detected_cells}
                </div>
              </div>
              <div className="panel-compact">
                <div className="text-metadata">Reviewed</div>
                <div className="text-[18px] font-semibold font-mono-tech">
                  {matrix.stats.reviewed_cells}
                </div>
              </div>
              <div className="panel-compact">
                <div className="text-metadata">Unresolved</div>
                <div className="text-[18px] font-semibold font-mono-tech">
                  {matrix.stats.unresolved_cells}
                </div>
              </div>
              <div className="panel-compact">
                <div className="text-metadata">Illegible</div>
                <div className="text-[18px] font-semibold font-mono-tech">
                  {matrix.stats.illegible_cells}
                </div>
              </div>
              <div className="panel-compact flex flex-col justify-between">
                <div className="text-metadata">Validation</div>
                <div className="mt-1">
                  <StatusBadge status={matrix.validation_status} compact />
                </div>
              </div>
            </div>
          )}

          {/* Main Grid + Inspector */}
          <div className="grid grid-cols-1 xl:grid-cols-[1fr_340px] gap-4 items-start">
            <div className="flex flex-col gap-4 min-w-0">
              <MatrixCanvas
                rows={matrix.rows}
                columns={matrix.columns}
                cells={cells}
                selectedCellId={selectedCell?.id || null}
                onSelectCell={setSelectedCell}
                onClearSelection={() => setSelectedCell(null)}
              />

              {/* Original Page Coordinate Highlighting */}
              {page && (
                <ImageViewport
                  originalUrl={api.pageImageUrl(page.id, "original")}
                  processedUrl={
                    page.processed_uri
                      ? api.pageImageUrl(page.id, "processed")
                      : null
                  }
                  colorAnalysisUrl={api.pageImageUrl(page.id, "color_analysis")}
                  overlayUrl={api.pageImageUrl(page.id, "overlay")}
                  width={page.width}
                  height={page.height}
                  regions={page.regions}
                  highlightOriginalBbox={selectedCell?.original_coords_json?.bbox || null}
                  title={
                    selectedCell
                      ? `Source Page Highlight · Selected Cell R${selectedCell.row_number} C${selectedCell.column_number}`
                      : "Source Page Reference"
                  }
                />
              )}
            </div>

            <div className="flex flex-col gap-4">
              <CellInspector
                matrixId={matrix.id}
                cell={selectedCell}
                onUpdated={loadSelectedMatrix}
              />

              {validation && (
                <div className="panel-compact flex flex-col gap-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[13px] font-semibold flex items-center gap-1.5">
                      <ShieldCheck className="w-4 h-4 text-[var(--brand-primary)]" />
                      Integrity Validation
                    </span>
                    <StatusBadge status={validation.status} compact />
                  </div>
                  <div className="text-[12px] font-mono-tech text-[var(--text-secondary)]">
                    Missing: {validation.missing_coordinates.length} · Duplicates:{" "}
                    {validation.duplicate_coordinates.length} · Reversibility:{" "}
                    {validation.reversibility_ok ? "OK" : "FAIL"}
                  </div>
                  {validation.warnings.length > 0 && (
                    <ul className="text-[11px] text-[var(--accent-hover)] list-disc pl-4 space-y-1">
                      {validation.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  )}
                  {validation.errors.length > 0 && (
                    <ul className="text-[11px] text-[var(--accent-hover)] font-medium list-disc pl-4 space-y-1">
                      {validation.errors.map((e, i) => (
                        <li key={i}>{e}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default function MatrixExplorerPage() {
  return (
    <Suspense
      fallback={<div className="panel-surface text-[var(--text-secondary)]">Loading Matrix Explorer…</div>}
    >
      <MatrixExplorerInner />
    </Suspense>
  );
}

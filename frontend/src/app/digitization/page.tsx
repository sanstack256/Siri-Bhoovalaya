"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { Artifact, Matrix, MatrixCell, Page } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ImageViewport } from "@/components/ImageViewport";
import { CellInspector } from "@/components/CellInspector";

export default function DigitizationWorkspacePage() {
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [selectedArtifactId, setSelectedArtifactId] = useState<string>("");
  const [pages, setPages] = useState<Page[]>([]);
  const [selectedPageId, setSelectedPageId] = useState<string>("");
  const [matrices, setMatrices] = useState<Matrix[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState<string>("");
  const [cells, setCells] = useState<MatrixCell[]>([]);
  const [selectedCell, setSelectedCell] = useState<MatrixCell | null>(null);
  const [loading, setLoading] = useState(true);

  const loadArtifacts = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listArtifacts();
      setArtifacts(res.items);
      if (res.items.length > 0 && !selectedArtifactId) {
        setSelectedArtifactId(res.items[0].id);
      }
    } finally {
      setLoading(false);
    }
  }, [selectedArtifactId]);

  useEffect(() => {
    loadArtifacts();
  }, [loadArtifacts]);

  useEffect(() => {
    if (!selectedArtifactId) return;
    api.listArtifactPages(selectedArtifactId).then((res) => {
      setPages(res.items);
      setSelectedPageId(res.items[0]?.id || "");
    });
  }, [selectedArtifactId]);

  useEffect(() => {
    if (!selectedPageId) {
      setMatrices([]);
      setSelectedMatrixId("");
      return;
    }
    api.listMatrices({ page_id: selectedPageId }).then((res) => {
      setMatrices(res.items);
      setSelectedMatrixId(res.items[0]?.id || "");
    });
  }, [selectedPageId]);

  const reloadCells = useCallback(async () => {
    if (!selectedMatrixId) {
      setCells([]);
      setSelectedCell(null);
      return;
    }
    const res = await api.getMatrixCells(selectedMatrixId);
    setCells(res.cells);
    setSelectedCell((prev) =>
      prev ? res.cells.find((c) => c.id === prev.id) || res.cells[0] || null : res.cells[0] || null
    );
  }, [selectedMatrixId]);

  useEffect(() => {
    reloadCells();
  }, [reloadCells]);

  const activePage = pages.find((p) => p.id === selectedPageId) || null;
  const activeMatrix = matrices.find((m) => m.id === selectedMatrixId) || null;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Digitization Workspace</h1>
          <p className="text-secondary-ui mt-1">
            Three-panel archival inspection: source selector, page/grid overlay, and cell verification.
          </p>
        </div>
        <button type="button" onClick={loadArtifacts} className="btn-secondary btn-compact">
          <RefreshCw className="w-3.5 h-3.5" />
          Sync Data
        </button>
      </div>

      {loading ? (
        <div className="panel-surface text-[var(--text-secondary)]">Loading workspace…</div>
      ) : artifacts.length === 0 ? (
        <div className="panel-surface text-[var(--text-secondary)]">
          No documents available yet. Upload a source document from the Documents page to begin digitization.
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-[260px_1fr_320px] gap-4 items-start">
          {/* LEFT PANEL: Document, Page, Detected Artifacts, Status */}
          <div className="panel-compact flex flex-col gap-4">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-1">
                Document
              </label>
              <select
                className="input-standard text-[13px]"
                value={selectedArtifactId}
                onChange={(e) => setSelectedArtifactId(e.target.value)}
              >
                {artifacts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.filename}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-1">
                Page ({pages.length})
              </label>
              <select
                className="input-standard text-[13px]"
                value={selectedPageId}
                onChange={(e) => setSelectedPageId(e.target.value)}
              >
                {pages.map((p) => (
                  <option key={p.id} value={p.id}>
                    Page {p.page_number} — {p.page_category}
                  </option>
                ))}
              </select>
            </div>

            {activePage && (
              <div className="flex flex-col gap-2 pt-2 border-t border-[var(--border-neutral)]">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="text-[var(--text-secondary)]">Page Status</span>
                  <StatusBadge status={activePage.status} compact />
                </div>
                <div className="flex items-center justify-between text-[12px]">
                  <span className="text-[var(--text-secondary)]">Category</span>
                  <span className="font-mono-tech text-[11px]">{activePage.page_category}</span>
                </div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] mt-2">
                  Detected Artifacts ({activePage.regions.length})
                </div>
                <div className="flex flex-col gap-1.5 max-h-[200px] overflow-auto">
                  {activePage.regions.map((r) => (
                    <div
                      key={r.id}
                      className="p-2 rounded-[6px] bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[12px] flex justify-between"
                    >
                      <span className="truncate">{r.region_type}</span>
                      <span className="font-mono-tech text-[11px] text-[var(--text-secondary)]">
                        {Math.round(r.confidence * 100)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {matrices.length > 0 && (
              <div className="pt-2 border-t border-[var(--border-neutral)]">
                <label className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)] mb-1">
                  Detected Matrices ({matrices.length})
                </label>
                <select
                  className="input-standard text-[12px] font-mono-tech"
                  value={selectedMatrixId}
                  onChange={(e) => setSelectedMatrixId(e.target.value)}
                >
                  {matrices.map((m, idx) => (
                    <option key={m.id} value={m.id}>
                      Matrix #{idx + 1} ({m.rows}×{m.columns}) v{m.active_version}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* CENTRE PANEL: Page + Overlay + Cell Selector Strip */}
          <div className="flex flex-col gap-4 min-w-0">
            {activePage ? (
              <ImageViewport
                originalUrl={api.pageImageUrl(activePage.id, "original")}
                processedUrl={
                  activePage.processed_uri
                    ? api.pageImageUrl(activePage.id, "processed")
                    : null
                }
                width={activePage.width}
                height={activePage.height}
                regions={activePage.regions}
                highlightOriginalBbox={selectedCell?.original_coords_json?.bbox || null}
                title={`Page ${activePage.page_number} · Source & Region Overlay`}
              />
            ) : (
              <div className="panel-surface text-[var(--text-secondary)]">Select a page to inspect.</div>
            )}

            {activeMatrix && cells.length > 0 && (
              <div className="panel-compact">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-[12px] font-semibold">
                    Quick Cell Jump ({activeMatrix.rows}×{activeMatrix.columns} · {cells.length} cells)
                  </span>
                  <StatusBadge status={activeMatrix.validation_status} compact />
                </div>
                <div className="flex flex-wrap gap-1 max-h-[120px] overflow-auto">
                  {cells.slice(0, 120).map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setSelectedCell(c)}
                      className={`px-2 py-1 rounded-[4px] border text-[11px] font-mono-tech ${
                        selectedCell?.id === c.id
                          ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                          : "bg-[var(--bg-page)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
                      }`}
                    >
                      R{c.row_number}C{c.column_number}: {c.accepted_value ?? c.raw_ocr ?? "—"}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* RIGHT PANEL: Selected Cell Inspector */}
          <div>
            {activeMatrix ? (
              <CellInspector
                matrixId={activeMatrix.id}
                cell={selectedCell}
                onUpdated={reloadCells}
              />
            ) : (
              <div className="panel-compact text-secondary-ui">
                No reconstructed matrix on this page.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

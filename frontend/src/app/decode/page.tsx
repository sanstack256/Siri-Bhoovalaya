"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Play, ShieldCheck, RefreshCw, Compass, GitCompare } from "lucide-react";
import { api } from "@/lib/api";
import { decodeApi } from "@/lib/decodeApi";
import type { Matrix, MatrixCell, MatrixVersion } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

const CELL_SZ = 36;
const HDR_SZ = 26;

export default function DecodeWorkspacePage() {
  const [matrices, setMatrices] = useState<Matrix[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState("");
  const [versions, setVersions] = useState<MatrixVersion[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [cells, setCells] = useState<MatrixCell[]>([]);
  const [startCoord, setStartCoord] = useState<[number, number]>([1, 1]);
  const [selectionKind, setSelectionKind] = useState<"SINGLE_CELL" | "ROW" | "COLUMN" | "REGION">("SINGLE_CELL");
  const [insights, setInsights] = useState<Record<string, unknown> | null>(null);

  const [bandhas, setBandhas] = useState<Array<Record<string, unknown>>>([]);
  const [selectedBandhaVersionId, setSelectedBandhaVersionId] = useState("");
  const [mappings, setMappings] = useState<Array<Record<string, unknown>>>([]);
  const [selectedMappingVersionId, setSelectedMappingVersionId] = useState("");
  const [allowDraft, setAllowDraft] = useState(true);

  const [previewPath, setPreviewPath] = useState<number[][]>([]);
  const [playbackIdx, setPlaybackIdx] = useState<number | null>(null);
  const [activeRun, setActiveRun] = useState<Record<string, unknown> | null>(null);
  const [recentRuns, setRecentRuns] = useState<Array<Record<string, unknown>>>([]);
  const [selectedTraceStep, setSelectedTraceStep] = useState<Record<string, unknown> | null>(null);
  const [reproResult, setReproResult] = useState<Record<string, unknown> | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBase = useCallback(async () => {
    const [mRes, bRes, mapRes, runRes] = await Promise.all([
      api.listMatrices(),
      decodeApi.listBandhas(),
      decodeApi.listMappings(),
      decodeApi.listDecodeRuns(),
    ]);
    setMatrices(mRes.items);
    if (!selectedMatrixId && mRes.items.length > 0) {
      setSelectedMatrixId(mRes.items[0].id);
    }
    setBandhas(bRes.items);
    const firstBv = (bRes.items[0]?.versions as Array<Record<string, unknown>> | undefined)?.[0];
    if (!selectedBandhaVersionId && firstBv) {
      setSelectedBandhaVersionId(String(firstBv.id));
    }
    setMappings(mapRes.items);
    setRecentRuns(runRes.items);
  }, [selectedMatrixId, selectedBandhaVersionId]);

  useEffect(() => {
    loadBase();
  }, [loadBase]);

  useEffect(() => {
    if (!selectedMatrixId) return;
    Promise.all([
      api.listMatrixVersions(selectedMatrixId),
      api.getMatrixCells(selectedMatrixId),
    ]).then(([vers, cRes]) => {
      setVersions(vers);
      if (vers.length > 0) setSelectedVersionId(vers[0].id);
      setCells(cRes.cells);
    });
  }, [selectedMatrixId]);

  const activeMatrix = matrices.find((m) => m.id === selectedMatrixId) || null;

  const handleSelectCell = async (r: number, c: number) => {
    setStartCoord([r, c]);
    if (!activeMatrix || !selectedVersionId) return;
    try {
      const posRes = await decodeApi.createPosition({
        matrix_id: activeMatrix.id,
        matrix_version_id: selectedVersionId,
        row_no: r,
        col_no: c,
        selection_kind: selectionKind,
      });
      const ins = await decodeApi.getPositionInsights(String(posRes.item.id), 1);
      setInsights(ins);
    } catch {
      // ignore transient selection errors
    }
  };

  const handlePreview = async () => {
    if (!selectedVersionId || !selectedBandhaVersionId) {
      setNotice("Select a Matrix Version and Bandha Version first.");
      return;
    }
    setNotice(null);
    try {
      const res = await decodeApi.previewPath({
        matrix_version_id: selectedVersionId,
        start_row: startCoord[0],
        start_col: startCoord[1],
        bandha_version_id: selectedBandhaVersionId,
        params: {},
      });
      setPreviewPath((res.coordinates as number[][]) || []);
      setPlaybackIdx(null);
      setNotice(
        `Preview path generated (${(res.coordinates as number[][]).length} steps, valid=${String((res.validation as Record<string, unknown>)?.valid)}). Preview only — not an approved decode run.`
      );
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Preview failed.");
    }
  };

  const handleExecuteDecode = async () => {
    if (!activeMatrix || !selectedVersionId || !selectedBandhaVersionId) {
      setNotice("Select a Matrix Version and Bandha Version to execute decode.");
      return;
    }
    setNotice(null);
    setReproResult(null);
    try {
      const posRes = await decodeApi.createPosition({
        matrix_id: activeMatrix.id,
        matrix_version_id: selectedVersionId,
        row_no: startCoord[0],
        col_no: startCoord[1],
        selection_kind: selectionKind,
      });
      const runRes = await decodeApi.createDecodeRun({
        position_id: String(posRes.item.id),
        bandha_version_id: selectedBandhaVersionId,
        params: {},
        mapping_version_id: selectedMappingVersionId || undefined,
        allow_synthetic_or_draft: allowDraft,
      });
      setActiveRun(runRes.item);
      setPreviewPath(((runRes.item.traversal_json as Record<string, unknown>)?.coordinates as number[][]) || []);
      setNotice(`DecodeRun ${String(runRes.item.id).slice(0, 8)} completed (${String(runRes.item.output_status)}).`);
      await loadBase();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Decode execution failed.");
    }
  };

  const handleReproduce = async () => {
    if (!activeRun) return;
    const res = await decodeApi.reproduceRun(String(activeRun.id));
    setReproResult(res);
  };

  const cellMap = new Map<string, MatrixCell>();
  cells.forEach((c) => cellMap.set(`${c.row_number}:${c.column_number}`, c));

  const visiblePath = playbackIdx !== null ? previewPath.slice(0, playbackIdx + 1) : previewPath;
  const subTrace = ((activeRun?.substitution_json as Record<string, unknown>)?.trace as Array<Record<string, unknown>>) || [];
  const extSteps = ((activeRun?.extraction_json as Record<string, unknown>)?.steps as Array<Record<string, unknown>>) || [];

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Position Explorer & Deterministic Decode Workspace</h1>
          <p className="text-secondary-ui mt-1">
            Select a 1-based matrix position, inspect geometry and neighbourhood, preview a versioned Bandha traversal, execute deterministic extraction/mapping, and verify reproducibility.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={loadBase} className="btn-secondary btn-compact">
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button type="button" onClick={handlePreview} className="btn-secondary btn-compact">
            <Compass className="w-3.5 h-3.5" />
            Preview Path
          </button>
          <button type="button" onClick={handleExecuteDecode} className="btn-accent btn-compact">
            <Play className="w-3.5 h-3.5" />
            Execute Decode Run
          </button>
        </div>
      </div>

      {notice && (
        <div className="panel-compact bg-[var(--brand-surface-light)] border-[var(--brand-border)] text-[var(--brand-text-deep)] text-[13px]">
          {notice}
        </div>
      )}

      {/* Versioned Configuration Bar */}
      <div className="panel-compact grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
        <div>
          <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Matrix</label>
          <select className="input-standard text-[12px] font-mono-tech" value={selectedMatrixId} onChange={(e) => setSelectedMatrixId(e.target.value)}>
            {matrices.length === 0 && <option value="">No matrices available</option>}
            {matrices.map((m) => (
              <option key={m.id} value={m.id}>
                {m.matrix_type} ({m.rows}×{m.columns})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Matrix Version</label>
          <select className="input-standard text-[12px] font-mono-tech" value={selectedVersionId} onChange={(e) => setSelectedVersionId(e.target.value)}>
            {versions.map((v) => (
              <option key={v.id} value={v.id}>
                v{v.version_number} {v.approved_at ? "(Approved)" : "(Draft)"}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Selection Kind</label>
          <select className="input-standard text-[12px]" value={selectionKind} onChange={(e) => setSelectionKind(e.target.value as "SINGLE_CELL" | "ROW" | "COLUMN" | "REGION")}>
            <option value="SINGLE_CELL">Single Cell</option>
            <option value="ROW">Row</option>
            <option value="COLUMN">Column</option>
            <option value="REGION">Region</option>
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Bandha Version</label>
          <select className="input-standard text-[12px] font-mono-tech" value={selectedBandhaVersionId} onChange={(e) => setSelectedBandhaVersionId(e.target.value)}>
            <option value="">Select Bandha version…</option>
            {bandhas.flatMap((b) =>
              ((b.versions as Array<Record<string, unknown>>) || []).map((v) => (
                <option key={String(v.id)} value={String(v.id)}>
                  {String(b.canonical_name)} v{String(v.version)} [{String(v.review_status)}]
                </option>
              ))
            )}
          </select>
        </div>
        <div>
          <label className="block text-[11px] font-semibold text-[var(--text-secondary)] mb-1">Mapping Version (optional)</label>
          <select className="input-standard text-[12px] font-mono-tech" value={selectedMappingVersionId} onChange={(e) => setSelectedMappingVersionId(e.target.value)}>
            <option value="">Extraction only (no mapping)</option>
            {mappings.flatMap((m) =>
              ((m.versions as Array<Record<string, unknown>>) || []).map((v) => (
                <option key={String(v.id)} value={String(v.id)}>
                  {String(m.name)} v{String(v.version)} [{String(v.review_status)}]
                </option>
              ))
            )}
          </select>
        </div>
      </div>

      {/* Main Interactive Matrix + Traversal Overlay & Position Intelligence */}
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-4 items-start">
        <div className="panel-surface p-0 overflow-hidden">
          <div className="px-4 py-2.5 bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2 text-[12px] font-mono-tech">
            <span>
              1-Based Start: R{startCoord[0]}, C{startCoord[1]} · Path Steps: {previewPath.length}
            </span>
            {previewPath.length > 0 && (
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPlaybackIdx((i) => (i === null ? 0 : Math.min(previewPath.length - 1, i + 1)))}
                  className="btn-secondary btn-compact"
                >
                  Step +1 ({playbackIdx === null ? "All" : playbackIdx + 1})
                </button>
                <button type="button" onClick={() => setPlaybackIdx(null)} className="btn-secondary btn-compact">
                  Show All
                </button>
              </div>
            )}
          </div>

          {!activeMatrix ? (
            <div className="p-8 text-secondary-ui">Upload and digitize a matrix in Stage 1 to explore positions and execute deterministic traversals here.</div>
          ) : (
            <div className="overflow-auto p-4 bg-[var(--bg-page)] max-h-[520px]">
              <svg
                width={HDR_SZ + activeMatrix.columns * CELL_SZ + 8}
                height={HDR_SZ + activeMatrix.rows * CELL_SZ + 8}
                className="block"
              >
                {Array.from({ length: activeMatrix.columns }, (_, c) => (
                  <text key={`c-${c}`} x={HDR_SZ + c * CELL_SZ + CELL_SZ / 2} y={16} textAnchor="middle" fontSize={10} fill="#747581" fontFamily="monospace">
                    {c + 1}
                  </text>
                ))}
                {Array.from({ length: activeMatrix.rows }, (_, r) => (
                  <text key={`r-${r}`} x={12} y={HDR_SZ + r * CELL_SZ + CELL_SZ / 2 + 4} textAnchor="middle" fontSize={10} fill="#747581" fontFamily="monospace">
                    {r + 1}
                  </text>
                ))}
                {Array.from({ length: activeMatrix.rows }, (_, rIdx) =>
                  Array.from({ length: activeMatrix.columns }, (_, cIdx) => {
                    const r = rIdx + 1;
                    const c = cIdx + 1;
                    const cell = cellMap.get(`${r}:${c}`);
                    const isStart = startCoord[0] === r && startCoord[1] === c;
                    const isTraceSel =
                      selectedTraceStep &&
                      Number(selectedTraceStep.row) === r &&
                      Number(selectedTraceStep.col) === c;
                    const x = HDR_SZ + cIdx * CELL_SZ;
                    const y = HDR_SZ + rIdx * CELL_SZ;
                    const val = cell?.accepted_value ?? cell?.raw_ocr ?? "";
                    return (
                      <g key={`${r}-${c}`} onClick={() => handleSelectCell(r, c)} style={{ cursor: "pointer" }}>
                        <rect
                          x={x}
                          y={y}
                          width={CELL_SZ}
                          height={CELL_SZ}
                          fill={isTraceSel ? "#F6E9DF" : isStart ? "#E9EAF3" : "#FFFFFF"}
                          stroke={isTraceSel ? "#B96835" : isStart ? "#454A80" : "#E5E3DC"}
                          strokeWidth={isStart || isTraceSel ? 2 : 1}
                        />
                        <text x={x + CELL_SZ / 2} y={y + CELL_SZ / 2 + 4} textAnchor="middle" fontSize={11} fontFamily="monospace" fill="#252735">
                          {val.slice(0, 3)}
                        </text>
                      </g>
                    );
                  })
                )}
                {/* Traversal Path Overlay */}
                {visiblePath.length > 1 && (
                  <polyline
                    fill="none"
                    stroke="#B96835"
                    strokeWidth={2}
                    strokeOpacity={0.75}
                    points={visiblePath
                      .map(([r, c]) => `${HDR_SZ + (c - 1) * CELL_SZ + CELL_SZ / 2},${HDR_SZ + (r - 1) * CELL_SZ + CELL_SZ / 2}`)
                      .join(" ")}
                  />
                )}
                {visiblePath.map(([r, c], idx) => (
                  <text
                    key={`step-${idx}`}
                    x={HDR_SZ + (c - 1) * CELL_SZ + 4}
                    y={HDR_SZ + (r - 1) * CELL_SZ + 10}
                    fontSize={8}
                    fontWeight={700}
                    fill="#9D542B"
                    fontFamily="monospace"
                  >
                    {idx + 1}
                  </text>
                ))}
              </svg>
            </div>
          )}
        </div>

        {/* Position Intelligence & Run Controls Panel */}
        <div className="flex flex-col gap-4">
          <div className="panel-compact flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <h2 className="text-subheading">Position Intelligence</h2>
              <span className="text-metadata font-mono-tech">R{startCoord[0]} C{startCoord[1]}</span>
            </div>
            {insights ? (
              <div className="text-[12px] font-mono-tech space-y-1 text-[var(--text-secondary)]">
                <div>Accepted: <strong className="text-[var(--text-primary)]">{String((insights.identity as Record<string, unknown>)?.accepted_value ?? "none")}</strong></div>
                <div>Raw OCR: {String((insights.identity as Record<string, unknown>)?.raw_ocr ?? "none")}</div>
                <div>Dist. from center: {String((insights.geometry as Record<string, unknown>)?.distance_from_center)}</div>
                <div>Edge / Corner: {String((insights.geometry as Record<string, unknown>)?.is_edge)} / {String((insights.geometry as Record<string, unknown>)?.is_corner)}</div>
                <div>Main / Anti diag: {String((insights.geometry as Record<string, unknown>)?.on_main_diagonal)} / {String((insights.geometry as Record<string, unknown>)?.on_secondary_diagonal)}</div>
                <div>Unreviewed neighbours: {String((insights.neighborhood as Record<string, unknown>)?.unreviewed_cells)}</div>
              </div>
            ) : (
              <p className="text-secondary-ui">Click any cell in the matrix to compute deterministic geometry and neighbourhood features.</p>
            )}
            <label className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)] pt-2 border-t border-[var(--border-neutral)]">
              <input type="checkbox" checked={allowDraft} onChange={(e) => setAllowDraft(e.target.checked)} />
              Allow synthetic/draft test plugins in workspace
            </label>
          </div>

          {activeRun && (
            <div className="panel-compact flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h2 className="text-subheading">Active Decode Run</h2>
                <StatusBadge status={String(activeRun.output_status)} compact />
              </div>
              <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                Decision: {String(activeRun.decision)}
                <br />
                Hash: {String(activeRun.integrity_hash).slice(0, 16)}…
              </div>
              <button type="button" onClick={handleReproduce} className="btn-secondary btn-compact w-full">
                <ShieldCheck className="w-3.5 h-3.5" />
                Verify Deterministic Reproducibility
              </button>
              {reproResult && (
                <div className="p-2 rounded-[6px] bg-[var(--brand-surface-light)] text-[11px] font-mono-tech text-[var(--brand-text-deep)]">
                  Reproducible: <strong>{String(reproResult.reproducible)}</strong>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Traceable Layered Output & Click-to-Origin Inspection */}
      {activeRun && (
        <section className="panel-surface flex flex-col gap-4">
          <h2 className="text-section-heading">Traceable Output Sequence (Click any symbol to inspect origin)</h2>
          <div className="flex flex-wrap gap-1.5">
            {(subTrace.length > 0 ? subTrace : extSteps).map((step, idx) => {
              const label = String(step.output_symbol ?? step.extracted_value ?? "∅");
              const isSel = selectedTraceStep?.step_index === step.step_index;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => setSelectedTraceStep(step)}
                  className={`px-2.5 py-1.5 rounded-[6px] border font-mono-tech text-[12px] ${
                    isSel
                      ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)]"
                      : "bg-[var(--bg-page)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
                  }`}
                >
                  <span className="text-[10px] opacity-70 mr-1">#{String(step.step_index)}</span>
                  {label}
                </button>
              );
            })}
          </div>
          {selectedTraceStep && (
            <pre className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] text-[11px] font-mono-tech overflow-auto">
              {JSON.stringify(selectedTraceStep, null, 2)}
            </pre>
          )}
        </section>
      )}

      {/* Recent Runs History */}
      {recentRuns.length > 0 && (
        <section className="panel-surface flex flex-col gap-3">
          <h2 className="text-section-heading flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-[var(--brand-primary)]" />
            Persisted Decode Runs ({recentRuns.length})
          </h2>
          <div className="divide-y divide-[var(--border-neutral)] text-[12px] font-mono-tech">
            {recentRuns.slice(0, 10).map((r) => (
              <div
                key={String(r.id)}
                onClick={() => setActiveRun(r)}
                className="py-2.5 flex flex-wrap items-center justify-between gap-2 cursor-pointer hover:bg-[var(--bg-page)] px-2 rounded-[6px]"
              >
                <span>Run {String(r.id).slice(0, 8)} · Hash {String(r.integrity_hash).slice(0, 12)}…</span>
                <StatusBadge status={String(r.output_status)} compact />
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

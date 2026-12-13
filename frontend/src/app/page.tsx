"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Play,
  Pause,
  RotateCcw,
  SkipBack,
  SkipForward,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Edit3,
} from "lucide-react";
import {
  traversalApi,
  type DigitalCell,
  type DigitalMatrixSummary,
  type DocumentedMethod,
  type TraversalExecuteResult,
} from "@/lib/traversalApi";
import { DigitalMatrixGrid } from "@/components/DigitalMatrixGrid";

export default function DigitalTraversalHomePage() {
  const [matrices, setMatrices] = useState<DigitalMatrixSummary[]>([]);
  const [methods, setMethods] = useState<DocumentedMethod[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState<string>("");
  const [selectedMethodId, setSelectedMethodId] = useState<string>("CAKRA_BANDHA");

  const [matrixDetail, setMatrixDetail] = useState<DigitalMatrixSummary | null>(null);
  const [cells, setCells] = useState<DigitalCell[]>([]);
  const [loadingMatrix, setLoadingMatrix] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Starting cell & traversal execution state
  const [selectedCell, setSelectedCell] = useState<DigitalCell | null>(null);
  const [traversing, setTraversing] = useState<boolean>(false);
  const [result, setResult] = useState<TraversalExecuteResult | null>(null);

  // Playback controls
  const [activeStepIdx, setActiveStepIdx] = useState<number>(0);
  const [playing, setPlaying] = useState<boolean>(false);

  // Expandable traceability & inline cell verification
  const [traceOpen, setTraceOpen] = useState<boolean>(false);
  const [editingCell, setEditingCell] = useState<boolean>(false);
  const [editValue, setEditValue] = useState<string>("");
  const [savingCell, setSavingCell] = useState<boolean>(false);

  const loadMatrix = useCallback(async (matrixId: string) => {
    setLoadingMatrix(true);
    setError(null);
    setSelectedCell(null);
    setResult(null);
    setPlaying(false);
    setActiveStepIdx(0);
    try {
      const data = await traversalApi.getMatrix(matrixId);
      setMatrixDetail(data.matrix);
      setCells(data.cells);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load digital matrix.");
    } finally {
      setLoadingMatrix(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [mRes, methRes] = await Promise.all([
          traversalApi.listMatrices(),
          traversalApi.listMethods(),
        ]);
        if (!active) return;
        setMatrices(mRes.items);
        setMethods(methRes.methods);
        if (methRes.methods[0]) {
          setSelectedMethodId(methRes.methods[0].method_id);
        }
        if (mRes.items[0]) {
          setSelectedMatrixId(mRes.items[0].id);
          await loadMatrix(mRes.items[0].id);
        } else {
          setLoadingMatrix(false);
        }
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to initialize Siri Bhoovalaya.");
        setLoadingMatrix(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [loadMatrix]);

  const executeFromCell = useCallback(
    async (cell: DigitalCell, methodId: string) => {
      if (!selectedMatrixId) return;
      setSelectedCell(cell);
      setEditingCell(false);
      setEditValue(cell.value || "");
      setTraversing(true);
      setPlaying(false);
      setError(null);
      try {
        const res = await traversalApi.executeTraversal({
          matrix_id: selectedMatrixId,
          start_row: cell.row,
          start_col: cell.col,
          method_id: methodId,
        });
        setResult(res);
        setActiveStepIdx(res.path.length > 1 ? 0 : 0);
        if (res.path.length > 1) {
          setPlaying(true);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Traversal execution failed.");
      } finally {
        setTraversing(false);
      }
    },
    [selectedMatrixId]
  );

  // Playback timer for multi-step traversals
  useEffect(() => {
    if (!playing || !result || result.path.length <= 1) return;
    const timer = setInterval(() => {
      setActiveStepIdx((prev) => {
        if (prev >= result.path.length - 1) {
          setPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 320);
    return () => clearInterval(timer);
  }, [playing, result]);

  async function handleSaveCellVerification(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedMatrixId || !selectedCell) return;
    setSavingCell(true);
    setError(null);
    try {
      await traversalApi.verifyCell(selectedMatrixId, {
        reviewer_id: "researcher",
        corrections: [
          {
            cell_id: selectedCell.cell_id,
            accepted_value: editValue.trim() || null,
            review_status: editValue.trim() ? "CORRECTED" : "ILLEGIBLE",
            reason: "Verified directly on digital matrix grid",
          },
        ],
      });
      const updated = await traversalApi.getMatrix(selectedMatrixId);
      setMatrixDetail(updated.matrix);
      setCells(updated.cells);
      const refreshedCell = updated.cells.find(
        (c) => c.row === selectedCell.row && c.col === selectedCell.col
      );
      setEditingCell(false);
      if (refreshedCell) {
        await executeFromCell(refreshedCell, selectedMethodId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save cell verification.");
    } finally {
      setSavingCell(false);
    }
  }

  const currentStep =
    result && result.path.length > 0
      ? result.path[Math.min(activeStepIdx, result.path.length - 1)]
      : null;

  return (
    <div className="space-y-5">
      {/* Top Selector Bar */}
      <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-4">
          <div>
            <label
              htmlFor="cakra-select"
              className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
            >
              Select Cakra / Matrix
            </label>
            <select
              id="cakra-select"
              value={selectedMatrixId}
              onChange={(e) => {
                setSelectedMatrixId(e.target.value);
                loadMatrix(e.target.value);
              }}
              className="h-[38px] min-w-[260px] px-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-medium"
            >
              {matrices.length === 0 ? (
                <option value="">No digitized matrices available</option>
              ) : (
                matrices.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label} · v{m.active_version} ({m.stats.populated_cells}/{m.stats.expected_cells} cells)
                  </option>
                ))
              )}
            </select>
          </div>

          <div>
            <label
              htmlFor="method-select"
              className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
            >
              Documented Traversal Rule
            </label>
            <select
              id="method-select"
              value={selectedMethodId}
              onChange={(e) => {
                const nextMethod = e.target.value;
                setSelectedMethodId(nextMethod);
                if (selectedCell) {
                  executeFromCell(selectedCell, nextMethod);
                }
              }}
              className="h-[38px] min-w-[260px] px-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px]"
            >
              {methods.map((mt) => (
                <option key={mt.method_id} value={mt.method_id}>
                  {mt.name} ({mt.rule_status})
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Selected Starting Cell Readout */}
        <div className="flex items-center gap-3 text-[12px]">
          {selectedCell ? (
            <div className="flex items-center gap-3 px-3 py-1.5 rounded-[8px] border border-emerald-300 bg-emerald-50 text-emerald-950">
              <div className="font-mono-tech">
                Start: <strong>R{selectedCell.row}, C{selectedCell.col}</strong> · Value:{" "}
                <strong>{selectedCell.value ?? "—"}</strong>{" "}
                <span className="text-[11px] opacity-80">({selectedCell.review_status})</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditValue(selectedCell.value || "");
                  setEditingCell((v) => !v);
                }}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-emerald-300 text-[11px] hover:bg-emerald-100"
              >
                <Edit3 className="w-3 h-3" /> Verify Cell
              </button>
            </div>
          ) : (
            <div className="text-[12px] text-[var(--text-secondary)]">
              Click any cell in the digital matrix below to set the starting node and begin traversal.
            </div>
          )}
        </div>
      </section>

      {/* Inline Cell Verification Form (optional when user clicks Verify Cell) */}
      {editingCell && selectedCell && (
        <form
          onSubmit={handleSaveCellVerification}
          className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--brand-border)] p-3.5 flex flex-wrap items-center gap-3 text-[13px]"
        >
          <span className="font-mono-tech font-semibold">
            Verify Cell (R{selectedCell.row}, C{selectedCell.col}):
          </span>
          <input
            type="text"
            value={editValue}
            onChange={(e) => setEditValue(e.target.value)}
            placeholder="Verified number or symbol"
            className="h-[34px] px-2.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] font-mono-tech text-[13px] w-44"
          />
          <button
            type="submit"
            disabled={savingCell}
            className="h-[34px] px-3 rounded bg-[var(--brand-primary)] text-white text-[12px] font-medium disabled:opacity-50"
          >
            {savingCell ? "Saving..." : "Save & Recalculate"}
          </button>
          <button
            type="button"
            onClick={() => setEditingCell(false)}
            className="h-[34px] px-3 rounded border border-[var(--border-neutral)] text-[12px]"
          >
            Cancel
          </button>
        </form>
      )}

      {error && (
        <div className="p-3.5 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* DIGITAL MATRIX */}
      {loadingMatrix ? (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
          Loading native digital Cakra matrix from PostgreSQL...
        </div>
      ) : matrixDetail ? (
        <DigitalMatrixGrid
          rows={matrixDetail.rows}
          columns={matrixDetail.columns}
          cells={cells}
          selectedCoord={selectedCell ? { row: selectedCell.row, col: selectedCell.col } : null}
          path={result?.path || []}
          activeStepIndex={activeStepIdx}
          onSelectCell={(cell) => executeFromCell(cell, selectedMethodId)}
        />
      ) : (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
          No digitized matrices found in database.
        </div>
      )}

      {/* TRAVERSAL PLAYBACK BAR */}
      {result && (
        <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={result.path.length <= 1}
              onClick={() => setPlaying((p) => !p)}
              className="h-8 px-3 rounded-[6px] bg-[var(--brand-primary)] text-white text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-40"
            >
              {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              {playing ? "Pause" : "Play"}
            </button>
            <button
              type="button"
              disabled={result.path.length <= 1}
              onClick={() => {
                setPlaying(false);
                setActiveStepIdx(0);
              }}
              className="h-8 px-2.5 rounded-[6px] border border-[var(--border-neutral)] text-[12px] inline-flex items-center gap-1 disabled:opacity-40"
            >
              <RotateCcw className="w-3.5 h-3.5" /> Restart
            </button>
            <button
              type="button"
              disabled={activeStepIdx <= 0}
              onClick={() => {
                setPlaying(false);
                setActiveStepIdx((i) => Math.max(0, i - 1));
              }}
              className="h-8 px-2.5 rounded-[6px] border border-[var(--border-neutral)] text-[12px] inline-flex items-center gap-1 disabled:opacity-40"
            >
              <SkipBack className="w-3.5 h-3.5" /> Prev
            </button>
            <button
              type="button"
              disabled={activeStepIdx >= result.path.length - 1}
              onClick={() => {
                setPlaying(false);
                setActiveStepIdx((i) => Math.min(result.path.length - 1, i + 1));
              }}
              className="h-8 px-2.5 rounded-[6px] border border-[var(--border-neutral)] text-[12px] inline-flex items-center gap-1 disabled:opacity-40"
            >
              Next <SkipForward className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="text-[12px] font-mono-tech text-[var(--text-secondary)]">
            {traversing ? (
              "Computing deterministic traversal..."
            ) : currentStep ? (
              <>
                Step <strong>{currentStep.step}/{result.path.length}</strong> · Cell{" "}
                <strong>(R{currentStep.row}, C{currentStep.col})</strong> · Value:{" "}
                <strong>{currentStep.value ?? "—"}</strong> · {result.elapsed_ms}ms
                {result.cache_hit ? " (cached)" : ""}
              </>
            ) : null}
          </div>
        </section>
      )}

      {/* DECODED RESULT PANEL IMMEDIATELY BELOW MATRIX */}
      {result && (
        <section className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-5 space-y-5">
          {/* SECTION D — DECODING STATUS BANNER */}
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-neutral)] pb-4">
            <div className="space-y-1">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Decoding Status
              </div>
              <div className="flex items-center gap-2">
                {result.decoding_status === "COMPLETE" ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-600" />
                )}
                <span className="text-[16px] font-semibold">{result.status_label}</span>
                <span className="px-2 py-0.5 rounded text-[11px] font-mono-tech bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                  {result.decoding_status}
                </span>
              </div>
            </div>
            <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
              Method: {result.method.name} ({result.method.rule_status}) · SHA-256:{" "}
              {result.integrity_hash.slice(0, 12)}
            </div>
          </div>

          {/* Honest Blockers (when traversal rule, cells, or mappings are unresolved) */}
          {result.blockers.length > 0 && (
            <div className="p-3.5 rounded-[8px] bg-amber-50 border border-amber-200 text-amber-950 space-y-1.5 text-[12px]">
              <div className="font-semibold">Exact Blockers Preventing Complete Verified Decoding:</div>
              <ul className="list-disc ml-5 space-y-1">
                {result.blockers.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            </div>
          )}

          {/* SECTION A — EXTRACTED SEQUENCE */}
          <div className="space-y-1.5">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
              Section A — Extracted Sequence (Traversal Order)
            </div>
            <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] font-mono-tech text-[13px] break-words">
              {result.extracted_sequence.length > 0
                ? result.extracted_sequence.map((v) => (v === null ? "[EMPTY]" : v)).join(" → ")
                : "No values extracted."}
            </div>
          </div>

          {/* SECTION B & C — DECODED ORIGINAL TEXT & ENGLISH TRANSLATION SIDE-BY-SIDE */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1.5">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section B — Decoded Original Text
              </div>
              {result.composed_original_text ? (
                <div className="text-[18px] font-medium leading-relaxed">
                  {result.composed_original_text}
                </div>
              ) : (
                <div className="text-[13px] text-[var(--text-secondary)]">
                  Original-language text not composed yet (requires an established traversal rule and approved 1–64 phonetic mappings).
                </div>
              )}
            </div>

            <div className="p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1.5">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section C — English Translation
              </div>
              {result.english_translation ? (
                <div className="text-[16px] leading-relaxed">{result.english_translation}</div>
              ) : (
                <div className="text-[13px] text-[var(--text-secondary)]">
                  {result.translation_notes || "Translation unavailable until original text is decoded."}
                </div>
              )}
              <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] pt-1">
                Status: {result.translation_status}
              </div>
            </div>
          </div>

          {/* SECTION E — EXPANDABLE TRACEABILITY */}
          <div className="border-t border-[var(--border-neutral)] pt-3">
            <button
              type="button"
              onClick={() => setTraceOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[var(--brand-primary)] hover:underline"
            >
              {traceOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              Section E — Technical Traceability ({result.trace.length} step
              {result.trace.length === 1 ? "" : "s"})
            </button>

            {traceOpen && (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left border-collapse text-[12px] font-mono-tech">
                  <thead>
                    <tr className="border-b border-[var(--border-neutral)] text-[11px] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3">Step</th>
                      <th className="py-2 pr-3">Matrix Cell</th>
                      <th className="py-2 pr-3">Extracted Value</th>
                      <th className="py-2 pr-3">Cell Status</th>
                      <th className="py-2 pr-3">Phonetic Unit</th>
                      <th className="py-2 pr-3">Decoded Char</th>
                      <th className="py-2">Mapping Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-neutral)]">
                    {result.trace.map((st) => (
                      <tr key={st.step}>
                        <td className="py-2 pr-3">#{st.step}</td>
                        <td className="py-2 pr-3">R{st.row}, C{st.col}</td>
                        <td className="py-2 pr-3 font-semibold">{st.value ?? "—"}</td>
                        <td className="py-2 pr-3">{st.review_status || "—"}</td>
                        <td className="py-2 pr-3">{st.phonetic_unit || "—"}</td>
                        <td className="py-2 pr-3">{st.decoded_character || "—"}</td>
                        <td className="py-2">{st.mapping_status || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}

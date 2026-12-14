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
  FastForward,
} from "lucide-react";
import {
  traversalApi,
  type DigitalCell,
  type DigitalMatrixSummary,
  type DocumentedMethod,
  type TraversalExecuteResult,
} from "@/lib/traversalApi";
import { DigitalMatrixGrid } from "@/components/DigitalMatrixGrid";

const DIRECTION_OPTIONS = [
  { id: "NORTH_EAST", label: "North-East (SW → NE · Source Default)" },
  { id: "SOUTH_WEST", label: "South-West (NE → SW · Reverse)" },
  { id: "SOUTH_EAST", label: "South-East (NW → SE)" },
  { id: "NORTH_WEST", label: "North-West (SE → NW)" },
];

export default function DigitalTraversalHomePage() {
  const [matrices, setMatrices] = useState<DigitalMatrixSummary[]>([]);
  const [methods, setMethods] = useState<DocumentedMethod[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState<string>("");
  const [selectedMethodId, setSelectedMethodId] = useState<string>("SHRENI_BANDHA");
  const [selectedDirection, setSelectedDirection] = useState<string>("NORTH_EAST");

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

  // Expandable traceability, word meanings & inline cell verification
  const [traceOpen, setTraceOpen] = useState<boolean>(false);
  const [expandedWordIdx, setExpandedWordIdx] = useState<number | null>(null);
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
        if (methRes.methods.some((m) => m.method_id === "SHRENI_BANDHA")) {
          setSelectedMethodId("SHRENI_BANDHA");
        } else if (methRes.methods[0]) {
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
    async (cell: DigitalCell, methodId: string, direction: string) => {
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
          params: { direction },
        });
        setResult(res);
        setActiveStepIdx(0);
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

  // Smooth playback timer for multi-step traversals (faster for 729-cell full Cakra)
  useEffect(() => {
    if (!playing || !result || result.path.length <= 1) return;
    const intervalMs = result.path.length > 100 ? 45 : 220;
    const timer = setInterval(() => {
      setActiveStepIdx((prev) => {
        if (prev >= result.path.length - 1) {
          setPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, intervalMs);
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
        await executeFromCell(refreshedCell, selectedMethodId, selectedDirection);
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
    <div className="w-full min-w-0 space-y-5">
      {/* Top Selector Bar — responsive grid so nothing overflows */}
      <section className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
        <div className="min-w-0">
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
            className="w-full h-[38px] px-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-medium truncate"
          >
            {matrices.length === 0 ? (
              <option value="">No digitized matrices available</option>
            ) : (
              matrices.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} · v{m.active_version} ({m.stats.populated_cells}/{m.stats.expected_cells})
                </option>
              ))
            )}
          </select>
        </div>

        <div className="min-w-0">
          <label
            htmlFor="method-select"
            className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
          >
            Traversal Algorithm
          </label>
          <select
            id="method-select"
            value={selectedMethodId}
            onChange={(e) => {
              const nextMethod = e.target.value;
              setSelectedMethodId(nextMethod);
              if (selectedCell) {
                executeFromCell(selectedCell, nextMethod, selectedDirection);
              }
            }}
            className="w-full h-[38px] px-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] truncate"
          >
            {methods.map((mt) => (
              <option key={mt.method_id} value={mt.method_id}>
                {mt.name} ({mt.rule_status})
              </option>
            ))}
          </select>
        </div>

        <div className="min-w-0">
          <label
            htmlFor="direction-select"
            className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
          >
            Direction
          </label>
          <select
            id="direction-select"
            value={selectedDirection}
            onChange={(e) => {
              const nextDir = e.target.value;
              setSelectedDirection(nextDir);
              if (selectedCell) {
                executeFromCell(selectedCell, selectedMethodId, nextDir);
              }
            }}
            className="w-full h-[38px] px-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] truncate"
          >
            {DIRECTION_OPTIONS.map((d) => (
              <option key={d.id} value={d.id}>
                {d.label}
              </option>
            ))}
          </select>
        </div>

        {/* Selected Starting Cell Readout */}
        <div className="min-w-0 flex items-center justify-start lg:justify-end">
          {selectedCell ? (
            <div className="w-full lg:w-auto flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 rounded-[8px] border border-emerald-300 bg-emerald-50 text-emerald-950 text-[12px]">
              <div className="font-mono-tech truncate">
                Start: <strong>R{selectedCell.row}, C{selectedCell.col}</strong> ·{" "}
                <strong>{selectedCell.value ?? "—"}</strong>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditValue(selectedCell.value || "");
                  setEditingCell((v) => !v);
                }}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-white border border-emerald-300 text-[11px] hover:bg-emerald-100 shrink-0"
              >
                <Edit3 className="w-3 h-3" /> Verify
              </button>
            </div>
          ) : (
            <div className="text-[12px] text-[var(--text-secondary)] leading-snug">
              Click any cell in the matrix below to start traversal.
            </div>
          )}
        </div>
      </section>

      {/* Inline Cell Verification Form */}
      {editingCell && selectedCell && (
        <form
          onSubmit={handleSaveCellVerification}
          className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--brand-border)] p-3.5 flex flex-wrap items-center gap-3 text-[13px]"
        >
          <span className="font-mono-tech font-semibold">
            Verify Cell (R{selectedCell.row}, C{selectedCell.col}):
          </span>
          <input
            type="text"
            value={editValue}
            onChange={(e) => setEditValue(e.target.value)}
            placeholder="Verified number or symbol"
            className="h-[34px] px-2.5 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] font-mono-tech text-[13px] w-44 max-w-full"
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
        <div className="w-full min-w-0 p-3.5 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2 break-words">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
          <span className="min-w-0 break-words">{error}</span>
        </div>
      )}

      {/* CENTERED DIGITAL MATRIX */}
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
          pathGroups={result?.path_groups || []}
          boundaryMarkers={result?.boundary_color_markers || []}
          activeStepIndex={activeStepIdx}
          onSelectCell={(cell) => executeFromCell(cell, selectedMethodId, selectedDirection)}
        />
      ) : (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
          No digitized matrices found in database.
        </div>
      )}

      {/* TRAVERSAL PLAYBACK BAR */}
      {result && (
        <section className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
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
            <button
              type="button"
              disabled={result.path.length <= 1 || activeStepIdx >= result.path.length - 1}
              onClick={() => {
                setPlaying(false);
                setActiveStepIdx(result.path.length - 1);
              }}
              className="h-8 px-2.5 rounded-[6px] border border-[var(--border-neutral)] text-[12px] inline-flex items-center gap-1 disabled:opacity-40"
            >
              <FastForward className="w-3.5 h-3.5" /> Show Full Path
            </button>
          </div>

          <div className="text-[12px] font-mono-tech text-[var(--text-secondary)] min-w-0 break-words">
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
        <section className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-5 space-y-5 overflow-hidden">
          {/* SECTION D — DECODING STATUS BANNER */}
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-neutral)] pb-4 min-w-0">
            <div className="space-y-1 min-w-0">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section D — Decoding Status
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {result.decoding_status === "COMPLETE" ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                ) : (
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
                )}
                <span className="text-[16px] font-semibold">{result.status_label}</span>
                <span className="px-2 py-0.5 rounded text-[11px] font-mono-tech bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                  {result.decoding_status}
                </span>
              </div>
            </div>
            <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] min-w-0 break-words">
              {result.method.name} ({result.method.rule_status}) · SHA-256:{" "}
              {result.integrity_hash.slice(0, 12)}
            </div>
          </div>

          {/* Honest Blockers */}
          {result.blockers.length > 0 && (
            <div className="p-3.5 rounded-[8px] bg-amber-50 border border-amber-200 text-amber-950 space-y-1.5 text-[12px] min-w-0 overflow-hidden">
              <div className="font-semibold">Notes / Remaining Verification Items:</div>
              <ul className="list-disc ml-5 space-y-1 break-words">
                {result.blockers.map((b, i) => (
                  <li key={i} className="break-words">{b}</li>
                ))}
              </ul>
            </div>
          )}

          {/* SECTION A — EXTRACTED SEQUENCE (bounded height + scroll so 729 cells never overflow) */}
          <div className="space-y-1.5 min-w-0">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
              Section A — Extracted Sequence ({result.extracted_sequence.length} cells in traversal order)
            </div>
            <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] font-mono-tech text-[12px] max-h-[140px] overflow-y-auto break-words leading-relaxed">
              {result.extracted_sequence.length > 0
                ? result.extracted_sequence.map((v) => (v === null ? "[EMPTY]" : v)).join(" → ")
                : "No values extracted."}
            </div>
          </div>

          {/* SECTION B & C — DECODED ORIGINAL TEXT & ENGLISH TRANSLATION SIDE-BY-SIDE */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 min-w-0">
            <div className="min-w-0 p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-2 overflow-hidden">
              <div className="flex items-center justify-between gap-2">
                <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                  Section B — Decoded Original Text (Kannada Unicode NFC)
                </div>
                {result.unicode_validation && (
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-mono-tech ${result.unicode_validation.is_valid
                        ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                        : "bg-red-50 text-red-800 border border-red-200"
                      }`}
                  >
                    {result.unicode_validation.is_valid ? "Unicode NFC OK" : "Unicode Warning"}
                  </span>
                )}
              </div>
              {result.composed_original_text ? (
                <div
                  lang="kn"
                  className="font-kannada text-[18px] font-normal leading-[1.8] max-h-[200px] overflow-y-auto"
                >
                  {result.composed_original_text}
                </div>
              ) : (
                <div className="text-[13px] text-[var(--text-secondary)] break-words">
                  Original-language text not composed yet (approve 1–64 numeric-to-phonetic mappings or select the Kannada Character Cakra).
                </div>
              )}
              {result.phonetic_sequence && result.phonetic_sequence.some(Boolean) && (
                <div className="pt-1.5 border-t border-[var(--border-neutral)] text-[11px] font-mono-tech text-[var(--text-secondary)] max-h-[72px] overflow-y-auto break-words">
                  Phonetic: {result.phonetic_sequence.filter(Boolean).join(" · ")}
                </div>
              )}
            </div>

            <div className="min-w-0 p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-1.5 overflow-hidden">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section D — English Translation (Historical GraphRAG Grounded)
              </div>
              {result.english_translation ? (
                <div className="text-[15px] leading-relaxed max-h-[180px] overflow-y-auto break-words">
                  {result.english_translation}
                </div>
              ) : (
                <div className="text-[13px] text-[var(--text-secondary)] break-words">
                  {result.translation_notes || "Contextual English synthesis requires configuring GRAPHRAG_LLM_MODEL; retrieved historical word meanings and citations are shown below."}
                </div>
              )}
              <div className="text-[11px] font-mono-tech text-[var(--text-secondary)] pt-1 break-words">
                Status: {result.translation_status}
                {result.language_candidates && result.language_candidates.length > 0
                  ? ` · Candidate languages: ${result.language_candidates.map((l) => `${l.language} (${l.attested_token_count})`).join(", ")}`
                  : ""}
              </div>
            </div>
          </div>

          {/* SECTION C — HISTORICAL WORD MEANINGS */}
          {result.word_meanings && result.word_meanings.length > 0 && (
            <div className="space-y-2 min-w-0">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section C — Historical Word Meanings ({result.word_meanings.length} analyzed · click a row to inspect alternatives)
              </div>
              <div className="max-h-[260px] overflow-auto rounded-[8px] border border-[var(--border-neutral)]">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="sticky top-0 bg-[var(--bg-surface-secondary)] z-10">
                    <tr className="border-b border-[var(--border-neutral)] text-[11px] text-[var(--text-secondary)]">
                      <th className="py-2 px-3 whitespace-nowrap">Original Word</th>
                      <th className="py-2 px-3 whitespace-nowrap">Lemma</th>
                      <th className="py-2 px-3 whitespace-nowrap">Language</th>
                      <th className="py-2 px-3">Historical Meaning</th>
                      <th className="py-2 px-3 whitespace-nowrap">Evidence Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-neutral)] bg-[var(--bg-surface)]">
                    {result.word_meanings.map((wm, idx) => {
                      const isExp = expandedWordIdx === idx;
                      return (
                        <tr
                          key={`${wm.original_word}-${idx}`}
                          onClick={() => setExpandedWordIdx(isExp ? null : idx)}
                          className="cursor-pointer hover:bg-[var(--brand-surface-light)]/50 align-top"
                        >
                          <td className="py-2 px-3 font-kannada text-[14px] whitespace-nowrap" lang="kn">
                            {wm.original_word}
                            {wm.transliteration ? (
                              <div className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                                {wm.transliteration}
                              </div>
                            ) : null}
                          </td>
                          <td className="py-2 px-3 font-kannada whitespace-nowrap" lang="kn">
                            {wm.lemma || "—"}
                            {wm.root_word ? (
                              <div className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                                root: {wm.root_word}
                              </div>
                            ) : null}
                          </td>
                          <td className="py-2 px-3 whitespace-nowrap">
                            <div>{wm.language}</div>
                            {wm.part_of_speech ? (
                              <div className="text-[10px] text-[var(--text-secondary)]">{wm.part_of_speech}</div>
                            ) : null}
                          </td>
                          <td className="py-2 px-3 break-words">
                            <div>{wm.historical_meaning || "Unresolved — no historical attestation found"}</div>
                            {isExp && (
                              <div className="mt-2 p-2 rounded bg-[var(--bg-surface-secondary)] text-[11px] space-y-1">
                                {wm.attested_usage && (
                                  <div>
                                    <strong>Attested usage:</strong> {wm.attested_usage}
                                  </div>
                                )}
                                {wm.source_title && (
                                  <div>
                                    <strong>Source:</strong> {wm.source_title}
                                    {wm.page_or_folio ? ` (${wm.page_or_folio})` : ""}
                                  </div>
                                )}
                                {wm.alternative_meanings.length > 1 && (
                                  <div>
                                    <strong>Alternative meanings:</strong>{" "}
                                    {wm.alternative_meanings.map((a) => `[${a.language}] ${a.meaning}`).join(" | ")}
                                  </div>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="py-2 px-3 font-mono-tech text-[10px] whitespace-nowrap">
                            {wm.evidence_status}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* SECTION E — SOURCES AND EVIDENCE */}
          {result.sources_and_evidence && result.sources_and_evidence.length > 0 && (
            <div className="space-y-2 min-w-0">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section E — Sources and Historical Evidence ({result.sources_and_evidence.length} retrieved)
              </div>
              <div className="max-h-[220px] overflow-y-auto space-y-2">
                {result.sources_and_evidence.map((ev) => (
                  <div
                    key={ev.citation_id}
                    className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] text-[12px] space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold">
                        {ev.source_title || ev.source_id || "Historical Source"}
                        {ev.author_or_editor ? ` — ${ev.author_or_editor}` : ""}
                      </span>
                      <span className="text-[10px] font-mono-tech px-1.5 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-neutral)]">
                        {ev.evidence_category || ev.retrieval_channel}
                        {ev.page_or_folio ? ` · ${ev.page_or_folio}` : ""}
                      </span>
                    </div>
                    <div className="font-kannada text-[12px] text-[var(--text-primary)] break-words" lang="kn">
                      {ev.retrieved_passage}
                    </div>
                    {ev.historical_period && (
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        Historical period: {ev.historical_period}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* SEPARATE DECODING DIAGNOSTICS (never injected into Kannada original text) */}
          {result.decoding_diagnostics && result.decoding_diagnostics.length > 0 && (
            <div className="p-3.5 rounded-[8px] bg-red-50/70 border border-red-200 text-red-950 space-y-2 text-[12px] min-w-0 overflow-hidden">
              <div className="font-semibold">
                Unresolved / Out-of-Domain Token Diagnostics ({result.decoding_diagnostics.length} cell
                {result.decoding_diagnostics.length === 1 ? "" : "s"} — excluded from Kannada text)
              </div>
              <div className="max-h-[140px] overflow-y-auto space-y-1 font-mono-tech text-[11px]">
                {result.decoding_diagnostics.map((d, i) => (
                  <div
                    key={`${d.step}-${i}`}
                    onClick={() => {
                      setPlaying(false);
                      setActiveStepIdx(Math.max(0, d.step - 1));
                    }}
                    className="flex flex-wrap items-center gap-2 px-2 py-1 rounded bg-white/80 border border-red-100 cursor-pointer hover:bg-red-100/50"
                  >
                    <span className="font-semibold">Step #{d.step}</span>
                    <span>(R{d.row}, C{d.col})</span>
                    <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-900">{d.error_code}</span>
                    <span>raw: {d.raw_value ?? "EMPTY"}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* SECTION E — EXPANDABLE TRACEABILITY (scroll-contained, click row to highlight cell) */}
          <div className="border-t border-[var(--border-neutral)] pt-3 min-w-0">
            <button
              type="button"
              onClick={() => setTraceOpen((o) => !o)}
              className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[var(--brand-primary)] hover:underline"
            >
              {traceOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              Section E — Technical Traceability ({result.trace.length} step
              {result.trace.length === 1 ? "" : "s"} · Click any row to jump on matrix)
            </button>

            {traceOpen && (
              <div className="mt-3 max-h-[340px] overflow-auto rounded-[8px] border border-[var(--border-neutral)]">
                <table className="w-full text-left border-collapse text-[12px] font-mono-tech">
                  <thead className="sticky top-0 bg-[var(--bg-surface-secondary)] z-10">
                    <tr className="border-b border-[var(--border-neutral)] text-[11px] text-[var(--text-secondary)]">
                      <th className="py-2 px-3 whitespace-nowrap">Step</th>
                      <th className="py-2 px-3 whitespace-nowrap">Cell</th>
                      <th className="py-2 px-3 whitespace-nowrap">Move</th>
                      <th className="py-2 px-3 whitespace-nowrap">Value</th>
                      <th className="py-2 px-3 whitespace-nowrap">Cell Status</th>
                      <th className="py-2 px-3 whitespace-nowrap">Phonetic</th>
                      <th className="py-2 px-3 whitespace-nowrap">Decoded</th>
                      <th className="py-2 px-3 whitespace-nowrap">Mapping</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-neutral)] bg-[var(--bg-surface)]">
                    {result.trace.map((st, idx) => (
                      <tr
                        key={st.step}
                        onClick={() => {
                          setPlaying(false);
                          setActiveStepIdx(idx);
                        }}
                        className={`cursor-pointer hover:bg-[var(--brand-surface-light)] ${idx === activeStepIdx ? "bg-[var(--brand-surface-light)] font-semibold" : ""
                          }`}
                      >
                        <td className="py-1.5 px-3 whitespace-nowrap">#{st.step}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">R{st.row}, C{st.col}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.direction_from_prev || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap font-semibold">{st.value ?? "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.review_status || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.phonetic_unit || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.decoded_character || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.mapping_status || "—"}</td>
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

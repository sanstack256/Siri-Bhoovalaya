"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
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
  GitBranch,
} from "lucide-react";
import {
  traversalApi,
  type CharacterTraceSpan,
  type ColourPathDescriptor,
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

const CHAKRA_SCOPE_OPTIONS = [
  { id: "COLOUR_PATH_ONLY", label: "Selected Colour Path Only (Recommended)" },
  { id: "SINGLE_LINE", label: "Single Diagonal Line (27 cells)" },
  { id: "CUSTOM_STEPS", label: "Custom Step Count (N cells)" },
  { id: "FULL_CHAKRA", label: "Full Chakra (All 729 cells)" },
];

const SHRENI_SCOPE_OPTIONS = [
  { id: "SINGLE_LINE", label: "Single Shreni Anti-Diagonal (27 cells)" },
  { id: "CUSTOM_STEPS", label: "Custom Step Count (N cells)" },
];

const NAVAMANKA_SCOPE_OPTIONS = [
  { id: "FULL_BLOCK", label: "Full 9×9 Navamanka Submatrix (81 cells)" },
  { id: "SINGLE_LINE", label: "Single 9-Cell Block Diagonal (9 cells)" },
  { id: "CUSTOM_STEPS", label: "Custom Step Count (N cells)" },
];

function getScopeOptionsForMethod(methodId: string) {
  const mid = (methodId || "CHAKRA_BANDHA").toUpperCase();
  if (mid === "NAVAMANKA_BANDHA") return NAVAMANKA_SCOPE_OPTIONS;
  if (mid === "SHRENI_BANDHA") return SHRENI_SCOPE_OPTIONS;
  return CHAKRA_SCOPE_OPTIONS;
}

function getDefaultScopeForMethod(methodId: string) {
  const mid = (methodId || "CHAKRA_BANDHA").toUpperCase();
  if (mid === "NAVAMANKA_BANDHA") return "FULL_BLOCK";
  if (mid === "SHRENI_BANDHA") return "SINGLE_LINE";
  return "COLOUR_PATH_ONLY";
}

export default function DigitalTraversalHomePage() {
  const [matrices, setMatrices] = useState<DigitalMatrixSummary[]>([]);
  const [methods, setMethods] = useState<DocumentedMethod[]>([]);
  const [selectedMatrixId, setSelectedMatrixId] = useState<string>("");
  const [selectedMethodId, setSelectedMethodId] = useState<string>("CHAKRA_BANDHA");
  const [selectedDirection, setSelectedDirection] = useState<string>("NORTH_EAST");
  const [traversalScope, setTraversalScope] = useState<string>("COLOUR_PATH_ONLY");
  const [customMaxSteps, setCustomMaxSteps] = useState<number>(50);

  const [matrixDetail, setMatrixDetail] = useState<DigitalMatrixSummary | null>(null);
  const [colourPaths, setColourPaths] = useState<ColourPathDescriptor[]>([]);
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

  // Expandable traceability, character provenance, word meanings & inline cell verification
  const [traceOpen, setTraceOpen] = useState<boolean>(false);
  const [diagnosticsOpen, setDiagnosticsOpen] = useState<boolean>(false);
  const [expandedWordIdx, setExpandedWordIdx] = useState<number | null>(null);
  const [selectedCharSpan, setSelectedCharSpan] = useState<CharacterTraceSpan | null>(null);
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
      setColourPaths(data.colour_paths || []);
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
        if (methRes.methods.some((m) => m.method_id === "CHAKRA_BANDHA")) {
          setSelectedMethodId("CHAKRA_BANDHA");
        } else if (methRes.methods[0]) {
          setSelectedMethodId(methRes.methods[0].method_id);
        }
        const urlMatrixId =
          typeof window !== "undefined"
            ? new URLSearchParams(window.location.search).get("matrixId")
            : null;
        const initialMatrix =
          (urlMatrixId && mRes.items.find((m) => m.id === urlMatrixId)) || mRes.items[0];
        if (initialMatrix) {
          setSelectedMatrixId(initialMatrix.id);
          await loadMatrix(initialMatrix.id);
        } else if (urlMatrixId) {
          setSelectedMatrixId(urlMatrixId);
          await loadMatrix(urlMatrixId);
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
    async (
      cell: DigitalCell,
      methodId: string,
      direction: string,
      opts?: {
        scope?: string;
        colourPathId?: string | null;
        fromClickedCellOnly?: boolean;
        maxSteps?: number;
      }
    ) => {
      if (!selectedMatrixId) return;
      const effScope = opts?.scope ?? traversalScope;
      const effMaxSteps = opts?.maxSteps ?? customMaxSteps;
      setSelectedCell(cell);
      setSelectedCharSpan(null);
      setExpandedWordIdx(null);
      setEditingCell(false);
      setEditValue(cell.value || "");
      setTraversing(true);
      setPlaying(false);
      setError(null);
      try {
        const params: Record<string, unknown> = {
          direction,
          traversal_scope: effScope,
        };
        if (effScope === "COLOUR_PATH_ONLY") {
          if (opts?.colourPathId) {
            params.colour_path_id = opts.colourPathId;
          } else {
            params.from_clicked_cell_only = opts?.fromClickedCellOnly ?? true;
          }
        } else if (effScope === "CUSTOM_STEPS") {
          params.max_steps = effMaxSteps;
        }
        const res = await traversalApi.executeTraversal({
          matrix_id: selectedMatrixId,
          start_row: cell.row,
          start_col: cell.col,
          method_id: methodId,
          params,
        });
        setResult(res);
        setActiveStepIdx(Math.max(0, res.path.length - 1));
        setPlaying(false);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Traversal execution failed.");
      } finally {
        setTraversing(false);
      }
    },
    [selectedMatrixId, traversalScope, customMaxSteps]
  );

  const executeNavamankaBlock = useCallback(
    async (blockRow: number, blockCol: number) => {
      const startR = (blockRow - 1) * 9 + 1;
      const startC = (blockCol - 1) * 9 + 1;
      const targetCell =
        cells.find((c) => c.row === startR && c.col === startC) || cells[0];
      if (!targetCell) return;
      setSelectedMethodId("NAVAMANKA_BANDHA");
      const effScope =
        traversalScope === "SINGLE_LINE" || traversalScope === "CUSTOM_STEPS"
          ? traversalScope
          : "FULL_BLOCK";
      setTraversalScope(effScope);
      await executeFromCell(targetCell, "NAVAMANKA_BANDHA", selectedDirection, {
        scope: effScope,
      });
    },
    [cells, executeFromCell, selectedDirection, traversalScope]
  );

  const executeShreniLine = useCallback(
    async (startRow: number, startCol: number) => {
      const targetCell =
        cells.find((c) => c.row === startRow && c.col === startCol) || cells[0];
      if (!targetCell) return;
      setSelectedMethodId("SHRENI_BANDHA");
      const effScope = traversalScope === "CUSTOM_STEPS" ? "CUSTOM_STEPS" : "SINGLE_LINE";
      setTraversalScope(effScope);
      await executeFromCell(targetCell, "SHRENI_BANDHA", selectedDirection, {
        scope: effScope,
      });
    },
    [cells, executeFromCell, selectedDirection, traversalScope]
  );

  const handleMethodChange = useCallback(
    async (nextMethod: string) => {
      const nextScope = getDefaultScopeForMethod(nextMethod);
      setSelectedMethodId(nextMethod);
      setTraversalScope(nextScope);
      // Always execute immediately so changing Bandha visually transforms the matrix even before a cell click
      const fallbackRow = nextMethod.toUpperCase() === "NAVAMANKA_BANDHA" ? 1 : 1;
      const fallbackCol = nextMethod.toUpperCase() === "NAVAMANKA_BANDHA" ? 1 : 14;
      const targetCell =
        selectedCell ||
        cells.find((c) => c.row === fallbackRow && c.col === fallbackCol) ||
        cells[0];
      if (targetCell) {
        await executeFromCell(targetCell, nextMethod, selectedDirection, {
          scope: nextScope,
          colourPathId: null,
          fromClickedCellOnly: false,
        });
      }
    },
    [cells, executeFromCell, selectedCell, selectedDirection]
  );

  const executeColourPath = useCallback(
    async (cp: ColourPathDescriptor) => {
      setSelectedMethodId("CHAKRA_BANDHA");
      setTraversalScope("COLOUR_PATH_ONLY");
      const startCellObj =
        cells.find((c) => c.row === cp.start_coord.row && c.col === cp.start_coord.col) || cells[0];
      if (!startCellObj) return;
      await executeFromCell(startCellObj, "CHAKRA_BANDHA", selectedDirection, {
        scope: "COLOUR_PATH_ONLY",
        colourPathId: cp.path_id,
        fromClickedCellOnly: false,
      });
    },
    [cells, executeFromCell, selectedDirection]
  );

  // Support deep-linking from Obsidian Knowledge Graph (e.g. /?colourPath=shloka_2s)
  const [deepLinkHandled, setDeepLinkHandled] = useState<boolean>(false);
  useEffect(() => {
    if (deepLinkHandled || colourPaths.length === 0 || cells.length === 0) return;
    if (typeof window === "undefined") return;
    const sp = new URLSearchParams(window.location.search);
    const cpParam = sp.get("colourPath");
    if (cpParam) {
      const target = colourPaths.find(
        (cp) => cp.path_id.toLowerCase() === cpParam.toLowerCase() || cp.shloka_label.toLowerCase() === cpParam.toLowerCase()
      );
      if (target) {
        setDeepLinkHandled(true);
        executeColourPath(target);
      }
    }
  }, [colourPaths, cells, deepLinkHandled, executeColourPath]);

  // Smooth playback timer for multi-step traversals (faster for 729-cell full Chakra)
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
      {/* Top Selector Bar — responsive grid with user-controlled traversal scope */}
      <section className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
        <div className="min-w-0">
          <label
            htmlFor="chakra-select"
            className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
          >
            Select Chakra / Matrix
          </label>
          <select
            id="chakra-select"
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
              void handleMethodChange(e.target.value);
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
            htmlFor="scope-select"
            className="block text-[11px] font-medium text-[var(--text-secondary)] uppercase tracking-wider mb-1"
          >
            Traversal Scope
          </label>
          <div className="flex items-center gap-1.5">
            <select
              id="scope-select"
              value={traversalScope}
              onChange={(e) => {
                const nextScope = e.target.value;
                setTraversalScope(nextScope);
                const targetCell =
                  selectedCell ||
                  cells.find((c) => c.row === 1 && c.col === 14) ||
                  cells[0];
                if (targetCell) {
                  executeFromCell(targetCell, selectedMethodId, selectedDirection, {
                    scope: nextScope,
                  });
                }
              }}
              className="w-full h-[38px] px-2.5 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] truncate"
            >
              {getScopeOptionsForMethod(selectedMethodId).map((sc) => (
                <option key={sc.id} value={sc.id}>
                  {sc.label}
                </option>
              ))}
            </select>
            {traversalScope === "CUSTOM_STEPS" && (
              <input
                type="number"
                min={1}
                max={729}
                value={customMaxSteps}
                onChange={(e) => {
                  const n = Math.max(1, Math.min(729, Number(e.target.value) || 1));
                  setCustomMaxSteps(n);
                  if (selectedCell) {
                    executeFromCell(selectedCell, selectedMethodId, selectedDirection, {
                      scope: "CUSTOM_STEPS",
                      maxSteps: n,
                    });
                  }
                }}
                title="Custom number of steps to traverse (1–729)"
                className="w-[68px] shrink-0 h-[38px] px-2 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] font-mono-tech text-[13px]"
              />
            )}
          </div>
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
              const fallbackCol = selectedMethodId.toUpperCase() === "NAVAMANKA_BANDHA" ? 1 : 14;
              const targetCell =
                selectedCell ||
                cells.find((c) => c.row === 1 && c.col === fallbackCol) ||
                cells[0];
              if (targetCell) {
                executeFromCell(targetCell, selectedMethodId, nextDir, {
                  colourPathId:
                    selectedMethodId.toUpperCase() === "CHAKRA_BANDHA" &&
                    !result?.active_colour_path?.started_mid_path
                      ? result?.active_colour_path?.path_id ?? null
                      : null,
                });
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
                Start: <strong>R{selectedCell.row},C{selectedCell.col}</strong> ·{" "}
                <strong>{selectedCell.value ?? "—"}</strong>
                {selectedCell.akshara ? (
                  <span className="font-kannada ml-1 font-semibold" lang="kn">
                    ({selectedCell.akshara})
                  </span>
                ) : null}
              </div>
              {matrixDetail?.is_immutable_verified ? (
                <span
                  title="All 729 numerical values (1–64) verified from printed p. 39 and locked immutable."
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-100 border border-emerald-400 text-[10px] font-mono-tech font-semibold text-emerald-900 shrink-0"
                >
                  <CheckCircle2 className="w-3 h-3" /> Verified v{matrixDetail.active_version}
                </span>
              ) : (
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
              )}
            </div>
          ) : (
            <div className="text-[12px] text-[var(--text-secondary)] leading-snug">
              Click a colour-coded path pill or any matrix cell to traverse.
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
          Loading native digital Chakra matrix from PostgreSQL...
        </div>
      ) : matrixDetail ? (
        <DigitalMatrixGrid
          rows={matrixDetail.rows}
          columns={matrixDetail.columns}
          cells={cells}
          methodId={selectedMethodId}
          direction={selectedDirection}
          colourPaths={colourPaths}
          activeColourPathId={result?.active_colour_path?.path_id ?? null}
          selectedCoord={selectedCell ? { row: selectedCell.row, col: selectedCell.col } : null}
          highlightedCoords={selectedCharSpan?.source_coords || []}
          path={result?.path || []}
          pathGroups={result?.path_groups || []}
          boundaryMarkers={result?.boundary_color_markers || []}
          activeStepIndex={activeStepIdx}
          onSelectCell={(cell) => executeFromCell(cell, selectedMethodId, selectedDirection)}
          onSelectColourPath={(cp) => executeColourPath(cp)}
          onSelectNavamankaBlock={(br, bc) => void executeNavamankaBlock(br, bc)}
          onSelectShreniLine={(r, c) => void executeShreniLine(r, c)}
        />
      ) : (
        <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] p-10 text-center text-[13px] text-[var(--text-secondary)]">
          No digitized matrices found in database.
        </div>
      )}

      {/* Mid-path Colour Scope Helper Banner */}
      {result?.active_colour_path?.started_mid_path && (
        <div className="w-full min-w-0 rounded-[8px] px-4 py-2.5 bg-amber-50 border border-amber-300 text-amber-950 text-[12px] flex flex-wrap items-center justify-between gap-2">
          <span>
            Traversed <strong>{result.active_colour_path.label} ({result.active_colour_path.color_name})</strong> from your clicked cell{" "}
            <strong className="font-mono-tech">(R{result.starting_cell.row}, C{result.starting_cell.col})</strong> to the end of this colour-coded path ({result.path.length} of {result.active_colour_path.cell_count} cells).
          </span>
          <button
            type="button"
            onClick={() => result.active_colour_path && executeColourPath(result.active_colour_path)}
            className="px-2.5 py-1 rounded bg-white border border-amber-400 text-[11px] font-semibold hover:bg-amber-100 cursor-pointer shrink-0"
          >
            Traverse full {result.active_colour_path.label} from (R{result.active_colour_path.start_coord.row},C{result.active_colour_path.start_coord.col})
          </button>
        </div>
      )}

      {/* TRAVERSAL PLAYBACK BAR */}
      {result && (
        <section className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={result.path.length <= 1}
              onClick={() => {
                if (!playing && activeStepIdx >= result.path.length - 1) {
                  setActiveStepIdx(0);
                  setPlaying(true);
                } else {
                  setPlaying((p) => !p);
                }
              }}
              className="h-8 px-3 rounded-[6px] bg-[var(--brand-primary)] text-white text-[12px] font-medium inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer"
            >
              {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              {playing ? "Pause" : activeStepIdx >= result.path.length - 1 ? "Animate" : "Play"}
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
          {/* DECODING STATUS HEADER */}
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-neutral)] pb-4 min-w-0">
            <div className="space-y-1 min-w-0">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Chakra Decoding Run Status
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
            <div className="flex flex-wrap items-center gap-2.5 text-[11px] font-mono-tech text-[var(--text-secondary)] min-w-0 break-words">
              <span>
                {result.method.name} ({result.method.rule_status}
                {result.method.spec_version ? ` · ${result.method.spec_version}` : ""}) · SHA-256:{" "}
                {result.integrity_hash.slice(0, 12)}
              </span>
              <Link
                href={
                  result.active_colour_path
                    ? `/graph?node=${encodeURIComponent(`shloka:adhyaya1_puta1_${result.active_colour_path.shloka_label}`)}&mode=local&depth=1`
                    : `/graph?node=${encodeURIComponent(`chakra:${result.matrix_id}`)}&mode=local&depth=1`
                }
                className="px-2.5 py-1 rounded-[6px] bg-[var(--brand-primary)] text-white text-[11px] font-sans font-medium inline-flex items-center gap-1 hover:opacity-95 shrink-0"
              >
                <GitBranch className="w-3 h-3" /> Local Knowledge Graph
              </Link>
            </div>
          </div>

          {/* SECTION A — NUMERICAL SEQUENCE */}
          <div className="space-y-1.5 min-w-0">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
              Section A — Numerical Sequence ({result.extracted_sequence.length} cells in verified traversal order · click any token to highlight cell)
            </div>
            <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] font-mono-tech text-[12px] max-h-[130px] overflow-y-auto flex flex-wrap gap-1 leading-relaxed">
              {result.path.length > 0 ? (
                result.path.map((st, idx) => (
                  <button
                    key={st.step}
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      setActiveStepIdx(idx);
                      setSelectedCharSpan(null);
                    }}
                    title={`Step #${st.step} · (R${st.row}, C${st.col}) · ${st.edge_type_from_prev || ""}`}
                    className={`px-1.5 py-0.5 rounded border text-[11px] transition-colors cursor-pointer ${
                      idx === activeStepIdx
                        ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)] font-semibold"
                        : st.is_arrow_transition
                          ? "bg-amber-50 border-amber-300 text-amber-950"
                          : "bg-white border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
                    }`}
                  >
                    {st.is_arrow_transition ? "↓ " : ""}
                    {st.value ?? "∅"}
                  </button>
                ))
              ) : (
                <span className="text-[var(--text-secondary)]">No values extracted.</span>
              )}
            </div>
          </div>

          {/* SECTION B — DECODED ORIGINAL TEXT (CLICKABLE AKSHARA PROVENANCE) */}
          <div className="min-w-0 p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-2.5 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section B — Decoded Original Text (Kannada Unicode NFC · click any akshara to trace its matrix cell)
              </div>
              {result.unicode_validation && (
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-mono-tech ${
                    result.unicode_validation.is_valid
                      ? "bg-emerald-50 text-emerald-800 border border-emerald-200"
                      : "bg-red-50 text-red-800 border border-red-200"
                  }`}
                >
                  {result.unicode_validation.is_valid ? "Unicode NFC OK" : "Unicode Warning"}
                </span>
              )}
            </div>

            {result.character_trace && result.character_trace.length > 0 ? (
              <div
                lang="kn"
                className="font-kannada text-[19px] font-normal leading-[1.9] max-h-[220px] overflow-y-auto"
              >
                {result.character_trace.map((sp) => {
                  if (sp.is_segment_break) {
                    return <span key={`sp-${sp.span_index}`}>{" "}</span>;
                  }
                  const isSel = selectedCharSpan?.span_index === sp.span_index;
                  return (
                    <button
                      key={`sp-${sp.span_index}`}
                      type="button"
                      onClick={() => {
                        setPlaying(false);
                        setSelectedCharSpan(isSel ? null : sp);
                        if (!isSel && sp.source_steps[0]) {
                          setActiveStepIdx(Math.max(0, sp.source_steps[0] - 1));
                        }
                      }}
                      title={`Akshara: ${sp.text} | Steps: #${sp.source_steps.join(", #")} | Values: ${sp.source_values.join(" + ")} | Codepoints: ${sp.unicode_codepoints.join(" ")}`}
                      className={`inline px-[1px] rounded transition-colors cursor-pointer ${
                        isSel
                          ? "bg-amber-200 text-amber-950 ring-1 ring-amber-500"
                          : "hover:bg-amber-100/80"
                      }`}
                    >
                      {sp.text}
                    </button>
                  );
                })}
              </div>
            ) : result.composed_original_text ? (
              <div
                lang="kn"
                className="font-kannada text-[19px] font-normal leading-[1.9] max-h-[220px] overflow-y-auto"
              >
                {result.composed_original_text}
              </div>
            ) : (
              <div className="text-[13px] text-[var(--text-secondary)] break-words">
                Original-language text not composed yet (approve 1–64 numeric-to-phonetic mappings or select the Kannada Character Chakra).
              </div>
            )}

            {/* Per-Śloka Reconstructed Kannada Breakdown (when full multi-śloka Chakra Bandha executes) */}
            {result.shloka_segments && result.shloka_segments.length > 0 && (
              <div className="pt-2 border-t border-[var(--border-neutral)] space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Reconstructed Śloka Breakdown ({result.shloka_segments.length} verified segments)
                </div>
                <div className="grid grid-cols-1 gap-1.5">
                  {result.shloka_segments.map((seg) => (
                    <div
                      key={`${seg.label}-${seg.step_start}`}
                      className="p-2 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] flex flex-col gap-1"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-tech text-[var(--text-secondary)]">
                        <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
                          <span
                            className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: seg.color_hex }}
                          />
                          {seg.label}
                        </span>
                        <span>
                          Steps #{seg.step_start}–#{seg.step_end} ({seg.cell_count} cells) · (R{seg.start_coord.row},C{seg.start_coord.col}) → (R{seg.end_coord.row},C{seg.end_coord.col})
                        </span>
                      </div>
                      <div className="font-kannada text-[16px] leading-relaxed text-[var(--text-primary)] break-words" lang="kn">
                        {seg.decoded_kannada}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Selected Character-to-Cell Provenance Readout */}
            {selectedCharSpan && !selectedCharSpan.is_segment_break && (
              <div className="p-2.5 rounded bg-amber-50 border border-amber-300 text-amber-950 text-[11px] font-mono-tech flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-kannada text-[16px] font-semibold px-1.5 py-0.5 rounded bg-white border border-amber-300" lang="kn">
                    {selectedCharSpan.text}
                  </span>
                  <span>
                    Steps: <strong>#{selectedCharSpan.source_steps.join(", #")}</strong>
                  </span>
                  <span>
                    Cell(s):{" "}
                    <strong>
                      {selectedCharSpan.source_coords.map((c) => `(R${c.row}, C${c.col})`).join(", ")}
                    </strong>
                  </span>
                  <span>
                    Numeric: <strong>{selectedCharSpan.source_values.join(" + ")}</strong>
                  </span>
                  <span>
                    Phonetic: <strong>{selectedCharSpan.phonetic_units.join(" + ") || "—"}</strong>
                  </span>
                  <span>
                    Unicode: <strong>{selectedCharSpan.unicode_codepoints.join(" ")}</strong>
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedCharSpan(null)}
                  className="underline text-amber-900 text-[11px]"
                >
                  Clear highlight
                </button>
              </div>
            )}
          </div>

          {/* SECTION C — PHONETIC BREAKDOWN (64-SYMBOL REFERENCE MAPPING) */}
          <div className="space-y-1.5 min-w-0">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
              Section C — Phonetic Breakdown (Mapped to p. 38 64-Symbol Reference)
            </div>
            <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] max-h-[130px] overflow-y-auto flex flex-wrap gap-1.5 text-[11px] font-mono-tech">
              {result.path.filter((st) => st.decoded_character || st.phonetic_unit).length > 0 ? (
                result.path
                  .filter((st) => st.decoded_character || st.phonetic_unit)
                  .slice(0, 180)
                  .map((st) => (
                    <button
                      key={`ph-${st.step}`}
                      type="button"
                      onClick={() => {
                        setPlaying(false);
                        setActiveStepIdx(Math.max(0, st.step - 1));
                        setSelectedCharSpan(null);
                      }}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-white border border-[var(--border-neutral)] hover:border-[var(--brand-primary)] cursor-pointer"
                      title={`Step #${st.step} · (R${st.row}, C${st.col}) · Mapping: ${st.mapping_status}`}
                    >
                      <span className="text-[var(--text-secondary)]">#{st.value}</span>
                      <span className="font-kannada text-[13px]" lang="kn">
                        {st.decoded_character || "—"}
                      </span>
                      {st.phonetic_unit ? (
                        <span className="text-[var(--brand-primary)]">/{st.phonetic_unit}/</span>
                      ) : null}
                    </button>
                  ))
              ) : (
                <span className="text-[var(--text-secondary)]">No mapped phonetic units in this path.</span>
              )}
              {result.path.filter((st) => st.decoded_character || st.phonetic_unit).length > 180 && (
                <span className="text-[var(--text-secondary)] self-center px-1">
                  (+{result.path.filter((st) => st.decoded_character || st.phonetic_unit).length - 180} more steps in traceability table below)
                </span>
              )}
            </div>
          </div>

          {/* SECTION D — ENGLISH MEANING (FALKORDB GRAPHRAG GROUNDED) */}
          <div className="p-4 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-4 min-w-0 overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[var(--text-secondary)]">
                Section D — English Meaning (Grounded in Historical Corpus via FalkorDB GraphRAG)
              </div>
              {result.language_candidates && result.language_candidates.length > 0 && (
                <div className="text-[11px] font-mono-tech text-[var(--text-secondary)]">
                  Candidate languages:{" "}
                  {result.language_candidates
                    .map((l) => `${l.language} (${l.attested_token_count})`)
                    .join(" · ")}
                </div>
              )}
            </div>

            {/* 1. STEP 1 — INDIVIDUAL WORD-BY-WORD CONTEXTUAL BREAKDOWN FIRST */}
            {result.word_meanings && result.word_meanings.length > 0 && (
              <div className="space-y-1.5 min-w-0">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Step 1 — Individual Word Contextual Meanings ({result.word_meanings.length} analyzed in traversal order · click any word for full dictionary passage)
                </div>
                <div className="max-h-[280px] overflow-auto rounded-[8px] border border-[var(--border-neutral)]">
                  <table className="w-full text-left border-collapse text-[12px]">
                    <thead className="sticky top-0 bg-[var(--bg-surface-secondary)] z-10">
                      <tr className="border-b border-[var(--border-neutral)] text-[11px] text-[var(--text-secondary)]">
                        <th className="py-2 px-3 whitespace-nowrap">Original / Normalized</th>
                        <th className="py-2 px-3 whitespace-nowrap">Candidate Lemma</th>
                        <th className="py-2 px-3 whitespace-nowrap">Language &amp; Role</th>
                        <th className="py-2 px-3">Historical &amp; Contextual Meaning</th>
                        <th className="py-2 px-3 whitespace-nowrap">Source &amp; Conf.</th>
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
                              {wm.original_form || wm.original_word}
                              {wm.normalized_form && wm.normalized_form !== (wm.original_form || wm.original_word) ? (
                                <div className="text-[11px] text-[var(--text-secondary)]">
                                  norm: {wm.normalized_form}
                                </div>
                              ) : null}
                              {wm.transliteration ? (
                                <div className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                                  {wm.transliteration}
                                </div>
                              ) : null}
                            </td>
                            <td className="py-2 px-3 font-kannada whitespace-nowrap" lang="kn">
                              {wm.candidate_lemma || wm.lemma || "—"}
                              {wm.root_word ? (
                                <div className="text-[10px] font-mono-tech text-[var(--text-secondary)]">
                                  root: {wm.root_word}
                                </div>
                              ) : null}
                            </td>
                            <td className="py-2 px-3">
                              <div className="whitespace-nowrap">{wm.language}</div>
                              {wm.grammatical_role || wm.part_of_speech ? (
                                <div className="text-[10px] text-[var(--text-secondary)] max-w-[180px] break-words">
                                  {wm.grammatical_role || wm.part_of_speech}
                                </div>
                              ) : null}
                            </td>
                            <td className="py-2 px-3 break-words space-y-0.5">
                              <div>{wm.historical_meaning || "Unresolved — no historical attestation found"}</div>
                              {wm.contextual_meaning && (
                                <div className="text-[11px] text-[var(--brand-primary)]">
                                  {wm.contextual_meaning}
                                </div>
                              )}
                              {isExp && (
                                <div className="mt-2 p-2.5 rounded bg-[var(--bg-surface-secondary)] text-[11px] space-y-1 border border-[var(--border-neutral)]">
                                  {wm.attested_usage && (
                                    <div>
                                      <strong>Supporting dictionary usage:</strong> {wm.attested_usage}
                                    </div>
                                  )}
                                  {(wm.supporting_source || wm.source_title) && (
                                    <div>
                                      <strong>Supporting source:</strong> {wm.supporting_source || wm.source_title}
                                      {wm.source_author ? ` (${wm.source_author})` : ""}
                                    </div>
                                  )}
                                  {wm.historical_period && (
                                    <div>
                                      <strong>Historical period:</strong> {wm.historical_period}
                                    </div>
                                  )}
                                  {(wm.alternative_interpretations || wm.alternative_meanings).length > 1 && (
                                    <div>
                                      <strong>Alternative interpretations:</strong>{" "}
                                      {(wm.alternative_interpretations || wm.alternative_meanings)
                                        .map((a) => `[${a.language}] ${a.meaning}`)
                                        .join(" | ")}
                                    </div>
                                  )}
                                </div>
                              )}
                            </td>
                            <td className="py-2 px-3 font-mono-tech text-[10px] whitespace-nowrap">
                              <div>{wm.confidence !== undefined ? `${Math.round(wm.confidence * 100)}%` : "—"}</div>
                              <div className="text-[var(--text-secondary)] max-w-[160px] truncate" title={wm.supporting_source || wm.evidence_status}>
                                {wm.page_or_folio || wm.evidence_status}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 2. STEP 2 — STITCHED CLAUSE-BY-CLAUSE & COMPLETE CONTEXTUAL ENGLISH MEANING */}
            <div className="space-y-2.5 min-w-0">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--brand-primary)]">
                Step 2 — Complete Stitched Contextual English Meaning (Synthesized from Explained Words + FalkorDB Evidence)
              </div>

              {/* Word-to-Clause Morpho-Syntactic Stitch Chain */}
              {result.stitched_clauses && result.stitched_clauses.length > 0 && (
                <div className="p-3 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-1.5">
                  <div className="text-[10.5px] font-semibold text-[var(--text-secondary)] uppercase tracking-wider">
                    Clause-by-Clause Grammatical Stitch ({result.stitched_clauses.length} clauses)
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {result.stitched_clauses.map((cl) => (
                      <div
                        key={`cl-${cl.clause_index}`}
                        className="px-2.5 py-1.5 rounded-[6px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] text-[11.5px] space-y-0.5 max-w-full"
                      >
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-kannada font-semibold text-[13px]" lang="kn">
                            {cl.kannada_words.join(" + ")}
                          </span>
                          <span className="text-[9.5px] font-mono-tech px-1.5 py-0.2 rounded bg-white border border-[var(--border-neutral)] text-[var(--text-secondary)]">
                            {cl.grammatical_frame}
                          </span>
                        </div>
                        <div className="text-[var(--text-primary)] break-words">→ {cl.stitched_english}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Final Complete Contextual Meaning Box */}
              {result.shloka_interpretations && result.shloka_interpretations.some((s) => s.english_meaning) ? (
                <div className="space-y-2.5">
                  {result.shloka_interpretations
                    .filter((s) => s.english_meaning)
                    .map((si, idx) => (
                      <div
                        key={`${si.shloka_label}-${idx}`}
                        className="p-4 rounded-[8px] bg-[var(--bg-surface)] border-2 border-[var(--brand-border)] space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="inline-flex items-center gap-2 text-[12px] font-semibold text-[var(--text-primary)]">
                            {si.color_hex && (
                              <span
                                className="inline-block w-2.5 h-2.5 rounded-full shrink-0"
                                style={{ backgroundColor: si.color_hex }}
                              />
                            )}
                            <span>{si.title || si.shloka_label}</span>
                            {si.step_start && si.step_end && (
                              <span className="font-mono-tech text-[10px] font-normal text-[var(--text-secondary)]">
                                Steps #{si.step_start}–#{si.step_end}
                              </span>
                            )}
                          </div>
                          {si.source_reference && (
                            <span className="px-1.5 py-0.5 rounded text-[10px] font-mono-tech bg-emerald-50 text-emerald-900 border border-emerald-200">
                              {si.match_type === "FULL_SHLOKA_WITNESS" ? "Verified Complete Śloka" : "Partial Clause Stitch"} · {Math.round(si.witness_similarity * 100)}%
                            </span>
                          )}
                        </div>
                        <div className="text-[15px] leading-relaxed font-medium text-[var(--text-primary)] break-words">
                          {si.match_type === "PARTIAL_SHLOKA_CLAUSE" && result.stitched_contextual_meaning
                            ? result.stitched_contextual_meaning
                            : si.english_meaning}
                        </div>
                        {si.transliteration && (
                          <div className="text-[11.5px] italic text-[var(--text-secondary)] break-words">
                            <strong>IAST:</strong> {si.transliteration}
                          </div>
                        )}
                        {si.source_reference && (
                          <div className="text-[10.5px] font-mono-tech text-[var(--text-secondary)]">
                            Reference: {si.source_reference}
                          </div>
                        )}
                      </div>
                    ))}
                  {result.historical_interpretation && (
                    <div className="text-[12px] text-[var(--text-secondary)] px-1 break-words">
                      <strong>GraphRAG Synthesis:</strong> {result.historical_interpretation}
                    </div>
                  )}
                </div>
              ) : result.stitched_contextual_meaning || result.english_meaning || result.english_translation ? (
                <div className="p-4 rounded-[8px] bg-[var(--bg-surface)] border-2 border-[var(--brand-border)] space-y-1.5">
                  <div className="text-[15px] leading-relaxed font-medium text-[var(--text-primary)] whitespace-pre-line break-words">
                    {result.stitched_contextual_meaning || result.english_meaning || result.english_translation}
                  </div>
                  {result.historical_interpretation && (
                    <div className="text-[12px] text-[var(--text-secondary)] pt-1 border-t border-[var(--border-neutral)] break-words">
                      <strong>Historical Interpretation:</strong> {result.historical_interpretation}
                    </div>
                  )}
                </div>
              ) : (
                <div className="p-3.5 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[13px] text-[var(--text-secondary)] break-words">
                  Unresolved — no attested historical meanings matched this sequence in the FalkorDB historical corpus. Meaning is withheld rather than fabricated.
                </div>
              )}
            </div>

            {/* 3. Historical Context & Grammar Notes */}
            {result.historical_context && (
              <div className="p-3 rounded-[8px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[12px] space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                  Historical Context &amp; Grammar
                </div>
                <div className="text-[var(--text-primary)] leading-relaxed break-words">
                  {result.historical_context}
                </div>
              </div>
            )}

            {/* 4. Jain Philosophical & Literary Terminology */}
            {result.philosophical_terminology && result.philosophical_terminology.length > 0 && (
              <div className="space-y-1.5 min-w-0">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Jain Philosophical &amp; Literary Terminology ({result.philosophical_terminology.length} attested)
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                  {result.philosophical_terminology.map((pt, idx) => (
                    <div
                      key={`${pt.term}-${idx}`}
                      className="p-2.5 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[12px] space-y-1"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="font-semibold font-kannada" lang="kn">{pt.term}</span>
                        <span className="text-[10px] font-mono-tech px-1.5 py-0.5 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                          {pt.tradition}
                        </span>
                      </div>
                      <div className="text-[var(--text-primary)] leading-snug break-words">{pt.explanation}</div>
                      <div className="text-[10px] font-mono-tech text-[var(--text-secondary)]">{pt.source_reference}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 5. Alternative Scholarly Interpretations */}
            {result.alternative_interpretations && result.alternative_interpretations.length > 0 && (
              <div className="space-y-1.5 min-w-0">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Alternative Scholarly Interpretations ({result.alternative_interpretations.length})
                </div>
                <div className="space-y-1.5">
                  {result.alternative_interpretations.map((alt, idx) => (
                    <div
                      key={`${alt.span}-${idx}`}
                      className="p-2.5 rounded-[6px] bg-amber-50/70 border border-amber-200 text-[12px] space-y-1"
                    >
                      <div className="font-semibold font-kannada text-amber-950" lang="kn">{alt.span}</div>
                      <div className="text-[11.5px] text-amber-950"><strong>Reading A:</strong> {alt.reading_a}</div>
                      <div className="text-[11.5px] text-amber-950"><strong>Reading B:</strong> {alt.reading_b}</div>
                      <div className="text-[11px] text-amber-900/90 italic">{alt.scholarly_note}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 3. Contextual Explanations */}
            {result.contextual_explanations && result.contextual_explanations.length > 0 && (
              <div className="space-y-1 text-[12px]">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Contextual Historical Explanations
                </div>
                <ul className="list-disc ml-5 space-y-1 text-[var(--text-primary)]">
                  {result.contextual_explanations.slice(0, 6).map((note, idx) => (
                    <li key={idx} className="break-words">{note}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* 4. Unresolved Words */}
            {result.unresolved_words && result.unresolved_words.length > 0 && (
              <div className="text-[12px] text-[var(--text-secondary)] break-words">
                <strong>Unresolved spans (not in indexed historical lexicon):</strong>{" "}
                <span className="font-kannada" lang="kn">
                  {result.unresolved_words.slice(0, 15).join(" · ")}
                </span>
              </div>
            )}

            {/* 5. Supporting Source References from FalkorDB GraphRAG */}
            {result.sources_and_evidence && result.sources_and_evidence.length > 0 && (
              <div className="space-y-1.5 min-w-0">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Supporting Historical Source References ({result.sources_and_evidence.length} retrieved from FalkorDB GraphRAG)
                </div>
                <div className="max-h-[200px] overflow-y-auto space-y-1.5">
                  {result.sources_and_evidence.map((ev) => (
                    <div
                      key={ev.citation_id}
                      className="p-2.5 rounded-[6px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] text-[12px] space-y-0.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold">
                          {ev.source_title || ev.source_id || "Historical Source"}
                          {ev.author_or_editor ? ` — ${ev.author_or_editor}` : ""}
                        </span>
                        <span className="text-[10px] font-mono-tech px-1.5 py-0.5 rounded bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
                          {ev.evidence_category || ev.retrieval_channel}
                          {ev.page_or_folio ? ` · ${ev.page_or_folio}` : ""}
                        </span>
                      </div>
                      <div className="font-kannada text-[12px] text-[var(--text-primary)] break-words" lang="kn">
                        {ev.retrieved_passage}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* COLLAPSIBLE TECHNICAL INSPECTION: OCR DIAGNOSTICS & STEP TRACEABILITY */}
          <div className="border-t border-[var(--border-neutral)] pt-3 space-y-2.5 min-w-0">
            <div className="flex flex-wrap items-center gap-4">
              <button
                type="button"
                onClick={() => setTraceOpen((o) => !o)}
                className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-[var(--brand-primary)] hover:underline"
              >
                {traceOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                Step-by-Step Traversal Traceability ({result.trace.length} steps)
              </button>

              {((result.decoding_diagnostics && result.decoding_diagnostics.length > 0) || result.blockers.length > 0) && (
                <button
                  type="button"
                  onClick={() => setDiagnosticsOpen((o) => !o)}
                  className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-amber-800 hover:underline"
                >
                  {diagnosticsOpen ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                  Technical OCR &amp; Verification Diagnostics ({result.decoding_diagnostics?.length || 0} items)
                </button>
              )}
            </div>

            {diagnosticsOpen && (
              <div className="p-3.5 rounded-[8px] bg-amber-50/70 border border-amber-200 text-amber-950 space-y-2.5 text-[12px]">
                {result.blockers.length > 0 && (
                  <ul className="list-disc ml-5 space-y-1">
                    {result.blockers.map((b, i) => (
                      <li key={i}>{b}</li>
                    ))}
                  </ul>
                )}
                {result.provider_system_note && (
                  <div className="text-[11px] font-mono-tech text-amber-900">
                    System note: {result.provider_system_note}
                  </div>
                )}
                {result.decoding_diagnostics && result.decoding_diagnostics.length > 0 && (
                  <div className="max-h-[160px] overflow-y-auto space-y-1 font-mono-tech text-[11px]">
                    {result.decoding_diagnostics.map((d, i) => (
                      <div
                        key={`${d.step}-${i}`}
                        onClick={() => {
                          setPlaying(false);
                          setActiveStepIdx(Math.max(0, d.step - 1));
                        }}
                        className="flex flex-wrap items-center gap-2 px-2 py-1 rounded bg-white border border-amber-200 cursor-pointer hover:bg-amber-100/50"
                      >
                        <span className="font-semibold">Step #{d.step}</span>
                        <span>(R{d.row}, C{d.col})</span>
                        <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-950">
                          {d.error_category || d.error_code}
                        </span>
                        <span>raw: {d.raw_value ?? "EMPTY"}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {traceOpen && (
              <div className="mt-2 max-h-[340px] overflow-auto rounded-[8px] border border-[var(--border-neutral)]">
                <table className="w-full text-left border-collapse text-[12px] font-mono-tech">
                  <thead className="sticky top-0 bg-[var(--bg-surface-secondary)] z-10">
                    <tr className="border-b border-[var(--border-neutral)] text-[11px] text-[var(--text-secondary)]">
                      <th className="py-2 px-3 whitespace-nowrap">Step</th>
                      <th className="py-2 px-3 whitespace-nowrap">Cell</th>
                      <th className="py-2 px-3 whitespace-nowrap">Edge / Arrow</th>
                      <th className="py-2 px-3 whitespace-nowrap">Path</th>
                      <th className="py-2 px-3 whitespace-nowrap">Value</th>
                      <th className="py-2 px-3 whitespace-nowrap">Phonetic</th>
                      <th className="py-2 px-3 whitespace-nowrap">Symbol</th>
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
                        className={`cursor-pointer hover:bg-[var(--brand-surface-light)] ${
                          idx === activeStepIdx ? "bg-[var(--brand-surface-light)] font-semibold" : ""
                        }`}
                      >
                        <td className="py-1.5 px-3 whitespace-nowrap">#{st.step}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">R{st.row}, C{st.col}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">
                          {st.is_arrow_transition ? "↓ " : ""}
                          {st.edge_type_from_prev || st.direction_from_prev || "—"}
                        </td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.path_label || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap font-semibold">{st.value ?? "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap">{st.phonetic_unit || "—"}</td>
                        <td className="py-1.5 px-3 whitespace-nowrap font-kannada" lang="kn">
                          {st.decoded_character || "—"}
                        </td>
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

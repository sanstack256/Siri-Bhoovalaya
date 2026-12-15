"use client";

import React, { useEffect, useMemo, useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw, Grid, Maximize2, Layers } from "lucide-react";
import type {
  BoundaryColorMarker,
  ColourPathDescriptor,
  DigitalCell,
  PathGroupLegendItem,
  TraversalStep,
} from "@/lib/traversalApi";

export type CellDisplayMode = "both" | "aksharas" | "numbers";

interface DigitalMatrixGridProps {
  rows: number;
  columns: number;
  cells: DigitalCell[];
  methodId?: string;
  direction?: string;
  colourPaths?: ColourPathDescriptor[];
  activeColourPathId?: string | null;
  selectedCoord: { row: number; col: number } | null;
  highlightedCoords?: Array<{ row: number; col: number }>;
  path: TraversalStep[];
  pathGroups?: PathGroupLegendItem[];
  boundaryMarkers?: BoundaryColorMarker[];
  activeStepIndex: number;
  onSelectCell: (cell: DigitalCell) => void;
  onSelectColourPath?: (cp: ColourPathDescriptor) => void;
  onSelectNavamankaBlock?: (blockRow: number, blockCol: number) => void;
  onSelectShreniLine?: (startRow: number, startCol: number) => void;
}

const GAP_PX = 2;

const SHRENI_QUICK_LINES = [
  { label: "Line 1 (1S Start)", row: 1, col: 14 },
  { label: "Line 5", row: 9, col: 10 },
  { label: "Line 9", row: 17, col: 6 },
  { label: "Line 14 (Corner)", row: 27, col: 1 },
  { label: "Line 19", row: 10, col: 23 },
  { label: "Line 23", row: 18, col: 19 },
  { label: "Line 27", row: 26, col: 15 },
];

const NAVAMANKA_BLOCKS = [
  { br: 1, bc: 1, id: "B1_1", rMin: 1, rMax: 9, cMin: 1, cMax: 9 },
  { br: 1, bc: 2, id: "B1_2", rMin: 1, rMax: 9, cMin: 10, cMax: 18 },
  { br: 1, bc: 3, id: "B1_3", rMin: 1, rMax: 9, cMin: 19, cMax: 27 },
  { br: 2, bc: 1, id: "B2_1", rMin: 10, rMax: 18, cMin: 1, cMax: 9 },
  { br: 2, bc: 2, id: "B2_2", rMin: 10, rMax: 18, cMin: 10, cMax: 18 },
  { br: 2, bc: 3, id: "B2_3", rMin: 10, rMax: 18, cMin: 19, cMax: 27 },
  { br: 3, bc: 1, id: "B3_1", rMin: 19, rMax: 27, cMin: 1, cMax: 9 },
  { br: 3, bc: 2, id: "B3_2", rMin: 19, rMax: 27, cMin: 10, cMax: 18 },
  { br: 3, bc: 3, id: "B3_3", rMin: 19, rMax: 27, cMin: 19, cMax: 27 },
];

export function DigitalMatrixGrid({
  rows,
  columns,
  cells,
  methodId = "CHAKRA_BANDHA",
  direction = "NORTH_EAST",
  colourPaths = [],
  activeColourPathId = null,
  selectedCoord,
  highlightedCoords = [],
  path,
  pathGroups = [],
  boundaryMarkers = [],
  activeStepIndex,
  onSelectCell,
  onSelectColourPath,
  onSelectNavamankaBlock,
  onSelectShreniLine,
}: DigitalMatrixGridProps) {
  const [zoom, setZoom] = useState<number>(1.0);
  const [focusedPathId, setFocusedPathId] = useState<string | null>(null);
  const [displayMode, setDisplayMode] = useState<CellDisplayMode>("both");
  const [showLines, setShowLines] = useState<boolean>(true);
  const [showBoundaryColors, setShowBoundaryColors] = useState<boolean>(true);
  const [showColourMapTint, setShowColourMapTint] = useState<boolean>(true);
  const [focusNavamanka9x9, setFocusNavamanka9x9] = useState<boolean>(false);

  const normMethod = (methodId || "CHAKRA_BANDHA").toUpperCase();
  const isNavamanka = normMethod === "NAVAMANKA_BANDHA" && rows === 27 && columns === 27;
  const isShreni = normMethod === "SHRENI_BANDHA";
  const isChakra = !isNavamanka && !isShreni;

  // Clear stale path-group filter whenever Bandha or path changes
  useEffect(() => {
    setFocusedPathId(null);
    if (normMethod !== "NAVAMANKA_BANDHA") {
      setFocusNavamanka9x9(false);
    }
  }, [normMethod, path]);

  const cellMap = useMemo(() => {
    const map = new Map<string, DigitalCell>();
    for (const c of cells) {
      map.set(`${c.row}:${c.col}`, c);
    }
    return map;
  }, [cells]);

  const boundaryMap = useMemo(() => {
    const map = new Map<string, BoundaryColorMarker>();
    for (const bm of boundaryMarkers) {
      map.set(`${bm.row}:${bm.col}`, bm);
    }
    return map;
  }, [boundaryMarkers]);

  // Determine active 9×9 Navamanka block from active traversal start or selectedCoord (default B1_1)
  const activeNavamankaBlock = useMemo(() => {
    const refCoord = path[0]
      ? { row: path[0].row, col: path[0].col }
      : selectedCoord ?? { row: 1, col: 1 };
    const br = Math.min(3, Math.max(1, Math.floor((refCoord.row - 1) / 9) + 1));
    const bc = Math.min(3, Math.max(1, Math.floor((refCoord.col - 1) / 9) + 1));
    return (
      NAVAMANKA_BLOCKS.find((b) => b.br === br && b.bc === bc) || NAVAMANKA_BLOCKS[0]
    );
  }, [path, selectedCoord]);

  // Determine which row & column indices are rendered in the grid
  const visibleRowIndices = useMemo(() => {
    if (isNavamanka && focusNavamanka9x9) {
      return Array.from({ length: 9 }, (_, i) => activeNavamankaBlock.rMin + i);
    }
    return Array.from({ length: rows }, (_, i) => i + 1);
  }, [isNavamanka, focusNavamanka9x9, activeNavamankaBlock, rows]);

  const visibleColIndices = useMemo(() => {
    if (isNavamanka && focusNavamanka9x9) {
      return Array.from({ length: 9 }, (_, i) => activeNavamankaBlock.cMin + i);
    }
    return Array.from({ length: columns }, (_, i) => i + 1);
  }, [isNavamanka, focusNavamanka9x9, activeNavamankaBlock, columns]);

  const rowPosMap = useMemo(() => {
    const m = new Map<number, number>();
    visibleRowIndices.forEach((r, idx) => m.set(r, idx));
    return m;
  }, [visibleRowIndices]);

  const colPosMap = useMemo(() => {
    const m = new Map<number, number>();
    visibleColIndices.forEach((c, idx) => m.set(c, idx));
    return m;
  }, [visibleColIndices]);

  // Full path coord set (used for blueprint preview & dimming outside Bandha region)
  const fullPathCoordSet = useMemo(() => {
    const s = new Set<string>();
    for (const st of path) {
      if (!focusedPathId || st.path_id === focusedPathId) {
        s.add(`${st.row}:${st.col}`);
      }
    }
    return s;
  }, [path, focusedPathId]);

  // Visible traversed steps up to activeStepIndex (respecting optional single-path filter)
  const visibleSteps = useMemo(() => {
    const upto = path.slice(0, Math.max(0, activeStepIndex + 1));
    if (!focusedPathId) return upto;
    return upto.filter((st) => st.path_id === focusedPathId);
  }, [path, activeStepIndex, focusedPathId]);

  // Map coord -> list of visible TraversalSteps (preserves revisits & multi-path cells)
  const coordStepsMap = useMemo(() => {
    const map = new Map<string, TraversalStep[]>();
    for (const st of visibleSteps) {
      const k = `${st.row}:${st.col}`;
      const arr = map.get(k);
      if (arr) arr.push(st);
      else map.set(k, [st]);
    }
    return map;
  }, [visibleSteps]);

  const activeStep = path[activeStepIndex] ?? null;
  const startStep = visibleSteps[0] ?? path[0] ?? null;
  const endStep =
    visibleSteps.length > 1 && activeStepIndex >= path.length - 1
      ? visibleSteps[visibleSteps.length - 1]
      : null;

  const prevStep = activeStepIndex > 0 ? path[activeStepIndex - 1] : null;
  const nextStep =
    activeStepIndex >= 0 && activeStepIndex + 1 < path.length ? path[activeStepIndex + 1] : null;

  // Slightly larger cells when focused on a 9×9 Navamanka submatrix
  const focusedScale = isNavamanka && focusNavamanka9x9 ? 1.45 : 1.0;
  const baseCell = (displayMode === "both" ? 34 : 28) * focusedScale;
  const cellPx = Math.round(baseCell * zoom);
  const headerPx = Math.round((isNavamanka && focusNavamanka9x9 ? 42 : 26) * zoom);
  const fontSize = Math.max(9, Math.round(11 * focusedScale * zoom));
  const aksharaSize = Math.max(
    10,
    Math.round((displayMode === "aksharas" ? 13 : 11) * focusedScale * zoom)
  );
  const subNumSize = Math.max(7, Math.round(8.5 * focusedScale * zoom));
  const stepFontSize = Math.max(7, Math.round(8 * focusedScale * zoom));

  const gridRowsCount = visibleRowIndices.length;
  const gridColsCount = visibleColIndices.length;
  const stride = cellPx + GAP_PX;
  const svgWidth = gridColsCount * cellPx + Math.max(0, gridColsCount - 1) * GAP_PX;
  const svgHeight = gridRowsCount * cellPx + Math.max(0, gridRowsCount - 1) * GAP_PX;

  const centerOf = (r: number, c: number) => {
    const ri = rowPosMap.get(r);
    const ci = colPosMap.get(c);
    if (ri === undefined || ci === undefined) return null;
    return {
      x: ci * stride + cellPx / 2,
      y: ri * stride + cellPx / 2,
    };
  };

  const highlightedSet = useMemo(() => {
    const s = new Set<string>();
    for (const pt of highlightedCoords) {
      s.add(`${pt.row}:${pt.col}`);
    }
    return s;
  }, [highlightedCoords]);

  // Build ordered SVG connecting line segments + faint blueprint for remaining un-animated steps
  const { svgSegments, blueprintSegments } = useMemo(() => {
    if (!showLines || path.length < 2) {
      return { svgSegments: [], blueprintSegments: [] };
    }
    type Seg = {
      key: string;
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      mx: number;
      my: number;
      angleDeg: number;
      color: string;
      isCurrentEdge: boolean;
      isArrowTransition: boolean;
    };

    const buildSegs = (stepsArr: TraversalStep[], isActiveLayer: boolean): Seg[] => {
      const segs: Seg[] = [];
      for (let i = 1; i < stepsArr.length; i++) {
        const prev = stepsArr[i - 1];
        const curr = stepsArr[i];
        if (curr.step !== prev.step + 1) continue;
        if (curr.is_wrap_jump || curr.is_toroidal_wrap) continue;
        if (Math.abs(curr.row - prev.row) > 1 || Math.abs(curr.col - prev.col) > 1) continue;
        const isArrowTrans = Boolean(curr.is_arrow_transition);
        if (!isArrowTrans && prev.path_id && curr.path_id && prev.path_id !== curr.path_id) continue;

        const p1 = centerOf(prev.row, prev.col);
        const p2 = centerOf(curr.row, curr.col);
        if (!p1 || !p2) continue;
        const dx = p2.x - p1.x;
        const dy = p2.y - p1.y;
        const angleDeg = (Math.atan2(dy, dx) * 180) / Math.PI;
        segs.push({
          key: `${isActiveLayer ? "act" : "bp"}-${prev.step}-${curr.step}`,
          x1: p1.x,
          y1: p1.y,
          x2: p2.x,
          y2: p2.y,
          mx: (p1.x + p2.x) / 2,
          my: (p1.y + p2.y) / 2,
          angleDeg,
          color: isArrowTrans
            ? prev.path_color_hex || curr.path_color_hex || "#C0392B"
            : curr.path_color_hex || "#C0392B",
          isCurrentEdge: isActiveLayer && activeStep !== null && curr.step === activeStep.step,
          isArrowTransition: isArrowTrans,
        });
      }
      return segs;
    };

    const fullFiltered = focusedPathId
      ? path.filter((st) => st.path_id === focusedPathId)
      : path;
    const bp =
      activeStepIndex < path.length - 1 ? buildSegs(fullFiltered, false) : [];
    const active = buildSegs(visibleSteps, true);
    return { svgSegments: active, blueprintSegments: bp };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showLines, visibleSteps, path, focusedPathId, activeStepIndex, cellPx, activeStep, rowPosMap, colPosMap]);

  // Bandha visual badge config
  const bandhaBadge = isNavamanka
    ? {
        label: `Navamanka-Bandha · Block ${activeNavamankaBlock.id} (R${activeNavamankaBlock.rMin}–${activeNavamankaBlock.rMax}, C${activeNavamankaBlock.cMin}–${activeNavamankaBlock.cMax})`,
        bg: "#EEF2FF",
        border: "#6366F1",
        text: "#312E81",
        ruleNote:
          "Partitions the immutable 27×27 numerical Chakra into nine 9×9 Navamanka submatrices (81 cells each) and sweeps anti-diagonals + 8 downward arrows inside the active 9×9 block.",
      }
    : isShreni
    ? {
        label: `Shreni-Bandha · 27-Cell Anti-Diagonal (${direction})`,
        bg: "#ECFDF5",
        border: "#10B981",
        text: "#065F46",
        ruleNote:
          "Extracts a single 27-cell toroidal anti-diagonal verse line (Shreni) from the selected cell across the immutable 27×27 Chakra without downward arrow jumps.",
      }
    : {
        label: `Chakra-Bandha · 27×27 Full Arrow-Directed Grid (${direction})`,
        bg: "#FEF2F2",
        border: "#DC2626",
        text: "#7F1D1D",
        ruleNote:
          "Sweeps the immutable 27×27 numerical Chakra along SW→NE anti-diagonals bridged by 26 printed vertical downward arrows (↓), forming the 8 colour-coded Puta 1 ślokas.",
      };

  return (
    <div className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] overflow-hidden">
      {/* Header & Zoom / Overlay Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]">
        <div className="flex flex-wrap items-center gap-2.5 text-[12px] text-[var(--text-secondary)]">
          <span className="font-semibold text-[var(--text-primary)]">
            {isNavamanka && focusNavamanka9x9
              ? `Navamanka 9×9 Submatrix (${activeNavamankaBlock.id} · 81 cells)`
              : `Digital Chakra Matrix (${rows} × ${columns} · ${rows * columns} cells)`}
          </span>

          {/* Active Bandha Mode Pill */}
          <span
            className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[11px] font-semibold"
            style={{
              backgroundColor: bandhaBadge.bg,
              borderColor: bandhaBadge.border,
              color: bandhaBadge.text,
            }}
          >
            <Layers className="w-3 h-3 shrink-0" />
            {bandhaBadge.label}
          </span>

          {/* Cell Layer Display Toggle: Both (Number + Akshara) / Aksharas / Numbers */}
          <div
            className="inline-flex rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] p-0.5 text-[11px]"
            role="group"
            aria-label="Matrix cell display mode"
          >
            {(
              [
                { id: "both", label: "Number + Akshara" },
                { id: "aksharas", label: "Aksharas (ಕನ್ನಡ)" },
                { id: "numbers", label: "Numbers (1–64)" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setDisplayMode(opt.id)}
                className={`px-2 py-0.5 rounded-[4px] font-medium transition-colors cursor-pointer ${
                  displayMode === opt.id
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          {/* Navamanka 9×9 Focus View Toggle */}
          {isNavamanka && (
            <button
              type="button"
              onClick={() => setFocusNavamanka9x9((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border text-[11px] font-semibold transition-colors cursor-pointer ${
                focusNavamanka9x9
                  ? "bg-indigo-600 text-white border-indigo-700"
                  : "bg-indigo-50 text-indigo-900 border-indigo-300 hover:bg-indigo-100"
              }`}
              title="Toggle between the partitioned 27×27 Chakra grid and a zoomed 9×9 Navamanka submatrix view"
            >
              {focusNavamanka9x9 ? (
                <>
                  <Maximize2 className="w-3 h-3" /> Show Full 27×27 Grid
                </>
              ) : (
                <>
                  <Grid className="w-3 h-3" /> Focus 9×9 Block ({activeNavamankaBlock.id})
                </>
              )}
            </button>
          )}

          <label className="inline-flex items-center gap-1 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showLines}
              onChange={(e) => setShowLines(e.target.checked)}
              className="accent-[var(--brand-primary)]"
            />
            <span>Path lines &amp; arrows</span>
          </label>
          {isChakra && (
            <>
              <label className="inline-flex items-center gap-1 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showColourMapTint}
                  onChange={(e) => setShowColourMapTint(e.target.checked)}
                  className="accent-[var(--brand-primary)]"
                />
                <span>Colour-path regions</span>
              </label>
              <label className="inline-flex items-center gap-1 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={showBoundaryColors}
                  onChange={(e) => setShowBoundaryColors(e.target.checked)}
                  className="accent-[var(--brand-primary)]"
                />
                <span>Boundary markers</span>
              </label>
            </>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.7, +(z - 0.15).toFixed(2)))}
            className="h-7 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] inline-flex items-center gap-1"
            title="Zoom out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="font-mono-tech text-[11px] w-11 text-center">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(1.6, +(z + 0.15).toFixed(2)))}
            className="h-7 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px] inline-flex items-center gap-1"
            title="Zoom in"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(1.0)}
            className="h-7 px-2 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] hover:bg-[var(--bg-surface-secondary)] text-[12px]"
            title="Reset zoom"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Bandha Geometry Explanation Strip */}
      <div
        className="px-4 py-1.5 border-b border-[var(--border-neutral)] text-[11px] flex flex-wrap items-center justify-between gap-2"
        style={{ backgroundColor: `${bandhaBadge.bg}99`, color: bandhaBadge.text }}
      >
        <span>{bandhaBadge.ruleNote}</span>
        {path.length > 0 && (
          <span className="font-mono-tech font-semibold shrink-0">
            Active Path: {path.length} cell{path.length === 1 ? "" : "s"} · (R{path[0].row},C{path[0].col}) → (R{path[path.length - 1].row},C{path[path.length - 1].col})
          </span>
        )}
      </div>

      {/* BANDHA-SPECIFIC QUICK SELECTOR BAR */}
      {/* 1. CHAKRA_BANDHA: 8 Source Colour-Coded Path Pills */}
      {isChakra && colourPaths.length > 0 && onSelectColourPath && (
        <div className="px-4 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface)] flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-[var(--text-secondary)] mr-1">
            Decode by Colour-Coded Path:
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            {colourPaths.map((cp) => {
              const isAct = activeColourPathId === cp.path_id;
              return (
                <button
                  key={cp.path_id}
                  type="button"
                  onClick={() => onSelectColourPath(cp)}
                  title={`Traverse & decode ONLY ${cp.label} (${cp.color_name}, ${cp.cell_count} cells: (R${cp.start_coord.row},C${cp.start_coord.col}) → (R${cp.end_coord.row},C${cp.end_coord.col}))`}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-mono-tech transition-all cursor-pointer ${
                    isAct ? "ring-2 ring-offset-1 font-semibold shadow-sm" : "opacity-95 hover:opacity-100"
                  }`}
                  style={{
                    backgroundColor: isAct ? cp.color_hex : cp.fill_hex,
                    borderColor: cp.color_hex,
                    color: isAct ? "#FFFFFF" : "#1F2937",
                  }}
                >
                  <span
                    className="w-2.5 h-2.5 rounded-full shrink-0 border border-white/70"
                    style={{ backgroundColor: cp.color_hex }}
                  />
                  <span>{cp.label}</span>
                  <span className="opacity-75">({cp.cell_count})</span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 2. NAVAMANKA_BANDHA: Nine 9×9 Submatrix Block Pills (B1_1 .. B3_3) */}
      {isNavamanka && onSelectNavamankaBlock && (
        <div className="px-4 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface)] flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-indigo-900 mr-1">
            Select 9×9 Navamanka Submatrix (3×3 Blocks):
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            {NAVAMANKA_BLOCKS.map((blk) => {
              const isAct = blk.id === activeNavamankaBlock.id;
              return (
                <button
                  key={blk.id}
                  type="button"
                  onClick={() => onSelectNavamankaBlock(blk.br, blk.bc)}
                  title={`Traverse 9×9 Navamanka Block ${blk.id}: Rows ${blk.rMin}–${blk.rMax}, Cols ${blk.cMin}–${blk.cMax} (81 cells)`}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border text-[11px] font-mono-tech transition-all cursor-pointer ${
                    isAct
                      ? "bg-indigo-600 text-white border-indigo-700 font-semibold ring-2 ring-indigo-300 shadow-sm"
                      : "bg-indigo-50/70 text-indigo-950 border-indigo-200 hover:bg-indigo-100"
                  }`}
                >
                  <span>{blk.id}</span>
                  <span className="opacity-75 text-[10px]">
                    R{blk.rMin}–{blk.rMax},C{blk.cMin}–{blk.cMax}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. SHRENI_BANDHA: Anti-Diagonal Shreni Line Quick Selectors */}
      {isShreni && onSelectShreniLine && (
        <div className="px-4 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface)] flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-emerald-900 mr-1">
            Select Shreni Anti-Diagonal Line (27 cells):
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            {SHRENI_QUICK_LINES.map((ln) => {
              const isAct =
                selectedCoord?.row === ln.row && selectedCoord?.col === ln.col;
              return (
                <button
                  key={ln.label}
                  type="button"
                  onClick={() => onSelectShreniLine(ln.row, ln.col)}
                  title={`Traverse 27-cell Shreni anti-diagonal starting at (R${ln.row}, C${ln.col})`}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border text-[11px] font-mono-tech transition-all cursor-pointer ${
                    isAct
                      ? "bg-emerald-600 text-white border-emerald-700 font-semibold ring-2 ring-emerald-300 shadow-sm"
                      : "bg-emerald-50/70 text-emerald-950 border-emerald-200 hover:bg-emerald-100"
                  }`}
                >
                  <span>{ln.label}</span>
                  <span className="opacity-75 text-[10px]">
                    (R{ln.row},C{ln.col})
                  </span>
                </button>
              );
            })}
            {selectedCoord && (
              <button
                type="button"
                onClick={() =>
                  onSelectShreniLine((selectedCoord.row % rows) + 1, selectedCoord.col)
                }
                className="inline-flex items-center gap-1 px-2 py-1 rounded border border-emerald-300 bg-white text-emerald-900 hover:bg-emerald-50 font-mono-tech text-[11px] cursor-pointer"
                title="Shift down 1 row (↓) to the next parallel Shreni anti-diagonal line"
              >
                Next Parallel Line ↓
              </button>
            )}
          </div>
        </div>
      )}

      {/* Multi-Path Colour Legend & Independent Path Inspection */}
      {pathGroups.length > 1 && (
        <div className="px-4 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/50 flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-[var(--text-secondary)] mr-1">
            Filter Active Overlay ({pathGroups.length} {isNavamanka ? "diagonals" : "paths"}):
          </span>
          <button
            type="button"
            onClick={() => setFocusedPathId(null)}
            className={`px-2 py-0.5 rounded border text-[11px] font-medium transition-colors cursor-pointer ${
              focusedPathId === null
                ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                : "bg-[var(--bg-surface-secondary)] text-[var(--text-primary)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
            }`}
          >
            All
          </button>
          <div className="flex flex-wrap items-center gap-1.5 max-h-[68px] overflow-y-auto">
            {pathGroups.map((pg) => {
              const isFocused = focusedPathId === pg.path_id;
              return (
                <button
                  key={pg.path_id}
                  type="button"
                  onClick={() => setFocusedPathId(isFocused ? null : pg.path_id)}
                  title={`${pg.label} (${pg.color_name}, source hex ${pg.source_measured_hex}) · Steps #${pg.step_start}–#${pg.step_end} · (${pg.start_coord.row},${pg.start_coord.col}) → (${pg.end_coord.row},${pg.end_coord.col})`}
                  className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] font-mono-tech transition-all cursor-pointer ${
                    isFocused
                      ? "ring-2 ring-offset-1 font-semibold shadow-sm"
                      : "opacity-90 hover:opacity-100"
                  }`}
                  style={{
                    backgroundColor: isFocused ? pg.color_hex : pg.fill_hex,
                    borderColor: pg.color_hex,
                    color: isFocused ? "#FFFFFF" : "#1F2937",
                  }}
                >
                  <span
                    className="w-2.5 h-2.5 rounded-full shrink-0 border border-white/60"
                    style={{ backgroundColor: pg.color_hex }}
                  />
                  <span>{pg.label}</span>
                  <span className="opacity-75">
                    (#{pg.step_start}–{pg.step_end})
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Centered Scrollable Native Digital Grid + Bandha Structure & SVG Path Overlay */}
      <div className="w-full overflow-auto p-4 max-h-[76vh]">
        <div className="w-fit mx-auto">
          <div
            className="grid select-none"
            style={{
              gridTemplateColumns: `${headerPx}px ${svgWidth}px`,
              gridTemplateRows: `${headerPx}px ${svgHeight}px`,
              gap: `${GAP_PX}px`,
            }}
          >
            {/* Top-left corner cell */}
            <div
              className="flex items-center justify-center font-mono-tech text-[10px] font-semibold rounded-[3px] border text-center leading-tight"
              style={
                isNavamanka
                  ? {
                      backgroundColor: "#EEF2FF",
                      borderColor: "#6366F1",
                      color: "#312E81",
                    }
                  : isShreni
                  ? {
                      backgroundColor: "#ECFDF5",
                      borderColor: "#10B981",
                      color: "#065F46",
                    }
                  : {
                      backgroundColor: "#FEF9E7",
                      borderColor: "#D4AC0D",
                      color: "#7D6608",
                    }
              }
            >
              {isNavamanka && focusNavamanka9x9 ? activeNavamankaBlock.id : "R\\C"}
            </div>

            {/* Column headers */}
            <div
              className="grid"
              style={{
                gridTemplateColumns: `repeat(${gridColsCount}, ${cellPx}px)`,
                gap: `${GAP_PX}px`,
              }}
            >
              {visibleColIndices.map((c, ci) => {
                const inActiveNavCol =
                  isNavamanka &&
                  c >= activeNavamankaBlock.cMin &&
                  c <= activeNavamankaBlock.cMax;
                return (
                  <div
                    key={`col-${c}`}
                    className="flex flex-col items-center justify-center font-mono-tech font-semibold rounded-[3px] border leading-none"
                    style={
                      isNavamanka
                        ? {
                            fontSize: Math.max(9, Math.round(10 * zoom)),
                            backgroundColor: inActiveNavCol ? "#E0E7FF" : "#F8FAFC",
                            borderColor: inActiveNavCol ? "#6366F1" : "#CBD5E1",
                            color: inActiveNavCol ? "#312E81" : "#94A3B8",
                          }
                        : isShreni
                        ? {
                            fontSize: Math.max(9, fontSize - 1),
                            backgroundColor: "#ECFDF5",
                            borderColor: "#10B981",
                            color: "#065F46",
                          }
                        : {
                            fontSize: Math.max(9, fontSize - 1),
                            backgroundColor: "#FEF9E7",
                            borderColor: "#D4AC0D",
                            color: "#7D6608",
                          }
                    }
                  >
                    {isNavamanka && focusNavamanka9x9 ? (
                      <>
                        <span>{ci + 1}</span>
                        <span className="text-[9px] opacity-70">C{c}</span>
                      </>
                    ) : (
                      c
                    )}
                  </div>
                );
              })}
            </div>

            {/* Row headers */}
            <div
              className="grid"
              style={{
                gridTemplateRows: `repeat(${gridRowsCount}, ${cellPx}px)`,
                gap: `${GAP_PX}px`,
              }}
            >
              {visibleRowIndices.map((r, ri) => {
                const inActiveNavRow =
                  isNavamanka &&
                  r >= activeNavamankaBlock.rMin &&
                  r <= activeNavamankaBlock.rMax;
                return (
                  <div
                    key={`row-${r}`}
                    className="flex flex-col items-center justify-center font-mono-tech font-semibold rounded-[3px] border leading-none"
                    style={
                      isNavamanka
                        ? {
                            fontSize: Math.max(9, Math.round(10 * zoom)),
                            backgroundColor: inActiveNavRow ? "#E0E7FF" : "#F8FAFC",
                            borderColor: inActiveNavRow ? "#6366F1" : "#CBD5E1",
                            color: inActiveNavRow ? "#312E81" : "#94A3B8",
                          }
                        : isShreni
                        ? {
                            fontSize: Math.max(9, fontSize - 1),
                            backgroundColor: "#ECFDF5",
                            borderColor: "#10B981",
                            color: "#065F46",
                          }
                        : {
                            fontSize: Math.max(9, fontSize - 1),
                            backgroundColor: "#FEF9E7",
                            borderColor: "#D4AC0D",
                            color: "#7D6608",
                          }
                    }
                  >
                    {isNavamanka && focusNavamanka9x9 ? (
                      <>
                        <span>{ri + 1}</span>
                        <span className="text-[9px] opacity-70">R{r}</span>
                      </>
                    ) : (
                      r
                    )}
                  </div>
                );
              })}
            </div>

            {/* Inner Cell Grid + Bandha Partition Overlay + Precision SVG Traversal Overlay */}
            <div
              className="relative"
              style={{ width: `${svgWidth}px`, height: `${svgHeight}px` }}
            >
              {/* Native Digital Cells */}
              <div
                className="grid"
                style={{
                  gridTemplateColumns: `repeat(${gridColsCount}, ${cellPx}px)`,
                  gridTemplateRows: `repeat(${gridRowsCount}, ${cellPx}px)`,
                  gap: `${GAP_PX}px`,
                }}
              >
                {visibleRowIndices.map((r) =>
                  visibleColIndices.map((c) => {
                    const key = `${r}:${c}`;
                    const cell = cellMap.get(key);
                    const cellSteps = coordStepsMap.get(key) || [];
                    const primaryStep =
                      cellSteps.length > 0 ? cellSteps[cellSteps.length - 1] : null;
                    const isStart = startStep?.row === r && startStep?.col === c;
                    const isEnd = endStep?.row === r && endStep?.col === c;
                    const isCurrent = activeStep?.row === r && activeStep?.col === c;
                    const isSelected = selectedCoord?.row === r && selectedCoord?.col === c;
                    const isPrev = prevStep?.row === r && prevStep?.col === c;
                    const isNext = nextStep?.row === r && nextStep?.col === c;
                    const isTraversed = primaryStep !== null;
                    const isInFullPath = fullPathCoordSet.has(key);
                    const isMultiVisit = cellSteps.length > 1;
                    const isHighlightedByChar = highlightedSet.has(key);
                    const bMarker =
                      isChakra && showBoundaryColors ? boundaryMap.get(key) : undefined;

                    const inActiveNavBlock =
                      !isNavamanka ||
                      (r >= activeNavamankaBlock.rMin &&
                        r <= activeNavamankaBlock.rMax &&
                        c >= activeNavamankaBlock.cMin &&
                        c <= activeNavamankaBlock.cMax);

                    let bg = "#FFFFFF";
                    let border = "#E5E3DC";
                    let textColor = "#252735";
                    let boxShadow: string | undefined;
                    let cellOpacity = 1;

                    // Bandha-specific base styling
                    if (isNavamanka && !focusNavamanka9x9) {
                      if (!inActiveNavBlock) {
                        bg = "#F8FAFC";
                        border = "#E2E8F0";
                        cellOpacity = 0.28;
                      } else if (!isTraversed) {
                        bg = "#F5F3FF";
                        border = "#C7D2FE";
                      }
                    } else if (isShreni && path.length > 0 && !isInFullPath) {
                      bg = "#F9FAFB";
                      border = "#E5E7EB";
                      cellOpacity = 0.34;
                    } else if (
                      isChakra &&
                      showColourMapTint &&
                      !isTraversed &&
                      cell?.colour_fill_hex &&
                      path.length === 0
                    ) {
                      bg = cell.colour_fill_hex;
                      border = cell.colour_hex ? `${cell.colour_hex}66` : "#E5E3DC";
                    } else if (isChakra && path.length > 0 && path.length < 729 && !isInFullPath) {
                      // Gently dim cells outside a scoped Chakra colour-path so the active path pops
                      cellOpacity = 0.55;
                    }

                    // Faint blueprint styling for upcoming steps in the active Bandha path while animating
                    if (!isTraversed && isInFullPath) {
                      bg = isNavamanka ? "#EEF2FF" : isShreni ? "#D1FAE5" : "#FEF3C7";
                      border = isNavamanka ? "#818CF8" : isShreni ? "#34D399" : "#F59E0B";
                      cellOpacity = 0.92;
                    }

                    if (bMarker && !isTraversed) {
                      bg = bMarker.fill_hex;
                      border = bMarker.display_hex;
                    }

                    if (isTraversed && primaryStep) {
                      bg = primaryStep.path_fill_hex || "#EBF5FB";
                      border = primaryStep.path_color_hex || "#2471A3";
                      textColor = "#111827";
                      cellOpacity = 1;
                    }

                    if (isStart && primaryStep) {
                      bg = primaryStep.path_color_hex || "#C0392B";
                      border = primaryStep.path_color_hex || "#C0392B";
                      textColor = "#FFFFFF";
                      cellOpacity = 1;
                    }

                    if (isEnd && primaryStep) {
                      bg = "#1F2937";
                      border = primaryStep.path_color_hex || "#C0392B";
                      textColor = "#FFFFFF";
                      cellOpacity = 1;
                    }

                    if (isCurrent) {
                      bg = primaryStep?.path_color_hex || "#B96835";
                      border = "#111827";
                      textColor = "#FFFFFF";
                      boxShadow = "0 0 0 2px #111827";
                      cellOpacity = 1;
                    } else if (isSelected && !isTraversed) {
                      bg = "#1E8449";
                      border = "#145A32";
                      textColor = "#FFFFFF";
                      cellOpacity = 1;
                    } else if (isNext) {
                      border = primaryStep?.path_color_hex || "#B96835";
                      boxShadow = "0 0 0 1px #B96835";
                    } else if (isPrev && !isStart) {
                      boxShadow = `0 0 0 1px ${primaryStep?.path_color_hex || "#454A80"}`;
                    }

                    if (isHighlightedByChar) {
                      boxShadow = "0 0 0 3px #D97706";
                      border = "#B45309";
                      cellOpacity = 1;
                    }

                    const displayNum = cell?.value ?? "·";
                    const displayAkshara = cell?.akshara ?? null;
                    const stepNumbersLabel = cellSteps.map((s) => `#${s.step}`).join(", ");
                    const navBlockId = `B${Math.floor((r - 1) / 9) + 1}_${Math.floor((c - 1) / 9) + 1}`;
                    const titleParts = [
                      `Row ${r}, Col ${c}`,
                      isNavamanka ? `Navamanka Block: ${navBlockId}` : "",
                      `Number: ${cell?.value ?? "UNRESOLVED"}`,
                      displayAkshara
                        ? `Akshara: ${displayAkshara}${cell?.phonetic_unit ? ` /${cell.phonetic_unit}/` : ""}`
                        : "",
                      isChakra && cell?.colour_path_label ? `Colour Path: ${cell.colour_path_label}` : "",
                      `Status: ${cell?.review_status ?? "MISSING"}`,
                    ].filter(Boolean);
                    if (bMarker) {
                      titleParts.push(
                        `Source Boundary Marker: ${bMarker.color_name} (${bMarker.label}, PDF p.${bMarker.source_pdf_page})`
                      );
                    }
                    if (primaryStep) {
                      titleParts.push(
                        `Path: ${primaryStep.path_label} (${primaryStep.color_name}, source hex ${primaryStep.source_measured_hex})`
                      );
                      titleParts.push(`Step(s): ${stepNumbersLabel}`);
                      if (primaryStep.is_arrow_transition) {
                        titleParts.push(`Arrow Transition: ${primaryStep.edge_type_from_prev}`);
                      }
                    }

                    return (
                      <button
                        key={key}
                        type="button"
                        disabled={!cell}
                        onClick={() => cell && onSelectCell(cell)}
                        title={titleParts.join(" · ")}
                        className="relative flex flex-col items-center justify-center rounded-[3px] border transition-all cursor-pointer overflow-hidden px-0.5 focus:outline-none focus:ring-2 focus:ring-[var(--brand-primary)]"
                        style={{
                          width: `${cellPx}px`,
                          height: `${cellPx}px`,
                          backgroundColor: bg,
                          borderColor: border,
                          color: textColor,
                          boxShadow,
                          opacity: cellOpacity,
                          zIndex: isCurrent ? 25 : isStart || isEnd ? 15 : 5,
                        }}
                      >
                        {displayMode === "both" ? (
                          <>
                            <span
                              className="block w-full truncate text-center leading-none font-mono-tech opacity-75"
                              style={{ fontSize: `${subNumSize}px` }}
                            >
                              {displayNum}
                            </span>
                            <span
                              lang="kn"
                              className="block w-full truncate text-center leading-[1.15] font-kannada font-semibold"
                              style={{ fontSize: `${aksharaSize}px` }}
                            >
                              {displayAkshara || displayNum}
                            </span>
                          </>
                        ) : displayMode === "aksharas" ? (
                          <span
                            lang="kn"
                            className="block w-full truncate text-center leading-none font-kannada font-semibold"
                            style={{ fontSize: `${aksharaSize}px` }}
                          >
                            {displayAkshara || displayNum}
                          </span>
                        ) : (
                          <span
                            className="block w-full truncate text-center leading-none font-mono-tech font-semibold"
                            style={{ fontSize: `${fontSize}px` }}
                          >
                            {displayNum}
                          </span>
                        )}

                        {/* Step number badge (or S/E marker) inside cell top-right */}
                        {primaryStep && (
                          <span
                            className="absolute top-0 right-0 leading-none px-[2px] rounded-bl-[2px] font-bold pointer-events-none"
                            style={{
                              fontSize: `${stepFontSize}px`,
                              backgroundColor:
                                isCurrent || isStart || isEnd
                                  ? "rgba(0,0,0,0.45)"
                                  : primaryStep.path_color_hex || "#454A80",
                              color: "#FFFFFF",
                            }}
                          >
                            {isStart ? "S" : isEnd ? "E" : primaryStep.step}
                          </span>
                        )}

                        {/* Multi-path / revisit indicator dot in bottom-left */}
                        {isMultiVisit && (
                          <span
                            className="absolute bottom-[1px] left-[1px] w-1.5 h-1.5 rounded-full border border-white pointer-events-none"
                            style={{ backgroundColor: cellSteps[0].path_color_hex || "#111827" }}
                          />
                        )}

                        {/* Source boundary marker tag when not traversed */}
                        {bMarker && !isTraversed && (
                          <span
                            className="absolute bottom-0 right-0 leading-none px-[2px] rounded-tl-[2px] font-bold pointer-events-none"
                            style={{
                              fontSize: `${Math.max(6, stepFontSize - 1)}px`,
                              backgroundColor: bMarker.display_hex,
                              color: "#FFFFFF",
                            }}
                          >
                            {bMarker.label}
                          </span>
                        )}
                      </button>
                    );
                  })
                )}
              </div>

              {/* NAVAMANKA 3×3 (9×9 Submatrix) Structural Partition Overlay on Full 27×27 Grid */}
              {isNavamanka && !focusNavamanka9x9 && (
                <svg
                  className="absolute inset-0 pointer-events-none"
                  width={svgWidth}
                  height={svgHeight}
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  style={{ zIndex: 16 }}
                >
                  {/* 9×9 block grid dividers at index 9 and 18 */}
                  {[9, 18].map((idx) => {
                    const pos = idx * stride - GAP_PX / 2;
                    return (
                      <g key={`nav-div-${idx}`}>
                        <line
                          x1={pos}
                          y1={0}
                          x2={pos}
                          y2={svgHeight}
                          stroke="#4F46E5"
                          strokeWidth={2.5}
                          strokeDasharray="6 3"
                          strokeOpacity={0.75}
                        />
                        <line
                          x1={0}
                          y1={pos}
                          x2={svgWidth}
                          y2={pos}
                          stroke="#4F46E5"
                          strokeWidth={2.5}
                          strokeDasharray="6 3"
                          strokeOpacity={0.75}
                        />
                      </g>
                    );
                  })}

                  {/* Active 9×9 Navamanka Block Frame */}
                  {(() => {
                    const x = (activeNavamankaBlock.cMin - 1) * stride;
                    const y = (activeNavamankaBlock.rMin - 1) * stride;
                    const w = 9 * cellPx + 8 * GAP_PX;
                    const h = 9 * cellPx + 8 * GAP_PX;
                    return (
                      <rect
                        x={x + 1}
                        y={y + 1}
                        width={w - 2}
                        height={h - 2}
                        rx={4}
                        fill="none"
                        stroke="#4338CA"
                        strokeWidth={3.2}
                      />
                    );
                  })()}

                  {/* Subtle Block Watermark Labels on the 8 Inactive 9×9 Blocks */}
                  {NAVAMANKA_BLOCKS.filter((b) => b.id !== activeNavamankaBlock.id).map((b) => {
                    const cx = (b.cMin - 1 + 4.5) * stride - GAP_PX / 2;
                    const cy = (b.rMin - 1 + 4.5) * stride - GAP_PX / 2;
                    return (
                      <text
                        key={`wm-${b.id}`}
                        x={cx}
                        y={cy}
                        textAnchor="middle"
                        dominantBaseline="central"
                        fill="#4338CA"
                        fillOpacity={0.28}
                        fontSize={Math.max(16, Math.round(cellPx * 0.85))}
                        fontWeight={700}
                        fontFamily="monospace"
                      >
                        {b.id}
                      </text>
                    );
                  })}
                </svg>
              )}

              {/* Precision SVG Connecting Lines + Directional Arrowheads (Blueprint + Active Layer) */}
              {showLines && (blueprintSegments.length > 0 || svgSegments.length > 0) && (
                <svg
                  className="absolute inset-0 pointer-events-none"
                  width={svgWidth}
                  height={svgHeight}
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  style={{ zIndex: 18 }}
                >
                  {/* Faint dashed full-path blueprint for upcoming steps during playback */}
                  {blueprintSegments.map((seg) => (
                    <line
                      key={seg.key}
                      x1={seg.x1}
                      y1={seg.y1}
                      x2={seg.x2}
                      y2={seg.y2}
                      stroke={seg.color}
                      strokeWidth={1.3}
                      strokeOpacity={0.32}
                      strokeDasharray="4 4"
                      strokeLinecap="round"
                    />
                  ))}

                  {/* Active traversed path segments & arrowheads */}
                  {svgSegments.map((seg) => (
                    <g key={seg.key}>
                      <line
                        x1={seg.x1}
                        y1={seg.y1}
                        x2={seg.x2}
                        y2={seg.y2}
                        stroke={seg.color}
                        strokeWidth={
                          seg.isCurrentEdge ? 3.2 : seg.isArrowTransition ? 2.6 : 1.9
                        }
                        strokeOpacity={
                          seg.isCurrentEdge || seg.isArrowTransition ? 0.96 : 0.78
                        }
                        strokeLinecap="round"
                      />
                      <polygon
                        points={
                          seg.isArrowTransition
                            ? "-4,-3.2 4.5,0 -4,3.2"
                            : "-3,-2.3 3.5,0 -3,2.3"
                        }
                        fill={seg.color}
                        fillOpacity={
                          seg.isCurrentEdge || seg.isArrowTransition ? 1 : 0.88
                        }
                        transform={`translate(${seg.mx}, ${seg.my}) rotate(${seg.angleDeg})`}
                      />
                    </g>
                  ))}
                </svg>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

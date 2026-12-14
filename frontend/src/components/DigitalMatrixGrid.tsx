"use client";

import React, { useMemo, useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw } from "lucide-react";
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
}

const GAP_PX = 2;

export function DigitalMatrixGrid({
  rows,
  columns,
  cells,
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
}: DigitalMatrixGridProps) {
  const [zoom, setZoom] = useState<number>(1.0);
  const [focusedPathId, setFocusedPathId] = useState<string | null>(null);
  const [displayMode, setDisplayMode] = useState<CellDisplayMode>("both");
  const [showLines, setShowLines] = useState<boolean>(true);
  const [showBoundaryColors, setShowBoundaryColors] = useState<boolean>(true);
  const [showColourMapTint, setShowColourMapTint] = useState<boolean>(true);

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
  const nextStep = activeStepIndex >= 0 && activeStepIndex + 1 < path.length ? path[activeStepIndex + 1] : null;

  // Base cell size: 34px in dual 'Number + Akshara' mode so both render crisply without clipping; 28px in single mode
  const baseCell = displayMode === "both" ? 34 : 28;
  const cellPx = Math.round(baseCell * zoom);
  const headerPx = Math.round(26 * zoom);
  const fontSize = Math.max(9, Math.round(11 * zoom));
  const aksharaSize = Math.max(10, Math.round((displayMode === "aksharas" ? 13 : 11) * zoom));
  const subNumSize = Math.max(7, Math.round(8.5 * zoom));
  const stepFontSize = Math.max(7, Math.round(8 * zoom));

  const stride = cellPx + GAP_PX;
  const svgWidth = columns * cellPx + Math.max(0, columns - 1) * GAP_PX;
  const svgHeight = rows * cellPx + Math.max(0, rows - 1) * GAP_PX;

  const centerOf = (r: number, c: number) => ({
    x: (c - 1) * stride + cellPx / 2,
    y: (r - 1) * stride + cellPx / 2,
  });

  const highlightedSet = useMemo(() => {
    const s = new Set<string>();
    for (const pt of highlightedCoords) {
      s.add(`${pt.row}:${pt.col}`);
    }
    return s;
  }, [highlightedCoords]);

  // Build ordered SVG connecting line segments (strictly following backend traversal order,
  // including both SW->NE diagonal steps and the 26 printed vertical downward transition arrows ↓)
  const svgSegments = useMemo(() => {
    if (!showLines || visibleSteps.length < 2) return [];
    const segs: Array<{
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
    }> = [];

    for (let i = 1; i < visibleSteps.length; i++) {
      const prev = visibleSteps[i - 1];
      const curr = visibleSteps[i];
      // Verify consecutive backend steps when filtered to one path
      if (curr.step !== prev.step + 1) continue;
      // Do not draw lines across toroidal wrap jumps (|dr|>1 or |dc|>1)
      if (curr.is_wrap_jump || curr.is_toroidal_wrap) continue;
      if (Math.abs(curr.row - prev.row) > 1 || Math.abs(curr.col - prev.col) > 1) continue;
      // Across different Shloka paths, still draw explicit vertical transition arrows when viewing all paths
      const isArrowTrans = Boolean(curr.is_arrow_transition);
      if (!isArrowTrans && prev.path_id && curr.path_id && prev.path_id !== curr.path_id) continue;

      const p1 = centerOf(prev.row, prev.col);
      const p2 = centerOf(curr.row, curr.col);
      const dx = p2.x - p1.x;
      const dy = p2.y - p1.y;
      const angleDeg = (Math.atan2(dy, dx) * 180) / Math.PI;
      segs.push({
        key: `${prev.step}-${curr.step}`,
        x1: p1.x,
        y1: p1.y,
        x2: p2.x,
        y2: p2.y,
        mx: (p1.x + p2.x) / 2,
        my: (p1.y + p2.y) / 2,
        angleDeg,
        color: isArrowTrans ? prev.path_color_hex || curr.path_color_hex || "#C0392B" : curr.path_color_hex || "#C0392B",
        isCurrentEdge: activeStep !== null && curr.step === activeStep.step,
        isArrowTransition: isArrowTrans,
      });
    }
    return segs;
  }, [showLines, visibleSteps, cellPx, activeStep]);

  return (
    <div className="w-full min-w-0 rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] overflow-hidden">
      {/* Header & Zoom / Overlay Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]">
        <div className="flex flex-wrap items-center gap-3 text-[12px] text-[var(--text-secondary)]">
          <span className="font-semibold text-[var(--text-primary)]">
            Digital Chakra Matrix ({rows} × {columns} · {rows * columns} cells)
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
                className={`px-2 py-0.5 rounded-[4px] font-medium transition-colors ${
                  displayMode === opt.id
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <label className="inline-flex items-center gap-1 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showLines}
              onChange={(e) => setShowLines(e.target.checked)}
              className="accent-[var(--brand-primary)]"
            />
            <span>Path lines &amp; arrows</span>
          </label>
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

      {/* Source Colour-Coded Path Selector (click any colour to traverse & decode ONLY that colour-coded path) */}
      {colourPaths.length > 0 && onSelectColourPath && (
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

      {/* Multi-Path Colour Legend & Independent Path Inspection (when viewing multiple paths in Full Chakra mode) */}
      {pathGroups.length > 1 && (
        <div className="px-4 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)]/50 flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="font-semibold text-[var(--text-secondary)] mr-1">
            Filter Active Overlay ({pathGroups.length} paths):
          </span>
          <button
            type="button"
            onClick={() => setFocusedPathId(null)}
            className={`px-2 py-0.5 rounded border text-[11px] font-medium transition-colors ${
              focusedPathId === null
                ? "bg-[var(--brand-primary)] text-white border-[var(--brand-primary)]"
                : "bg-[var(--bg-surface-secondary)] text-[var(--text-primary)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)]"
            }`}
          >
            All Paths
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
                  className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] font-mono-tech transition-all ${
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

      {/* Centered Scrollable Native Digital Grid + SVG Path Overlay */}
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
            {/* Top-left corner cell (Yellow source coordinate frame) */}
            <div
              className="flex items-center justify-center font-mono-tech text-[10px] font-semibold rounded-[3px] border"
              style={{
                backgroundColor: "#FEF9E7",
                borderColor: "#D4AC0D",
                color: "#7D6608",
              }}
            >
              R\C
            </div>

            {/* Column headers 1..columns (Source Yellow Boundary Band #BAA80D) */}
            <div
              className="grid"
              style={{
                gridTemplateColumns: `repeat(${columns}, ${cellPx}px)`,
                gap: `${GAP_PX}px`,
              }}
            >
              {Array.from({ length: columns }, (_, i) => i + 1).map((c) => (
                <div
                  key={`col-${c}`}
                  className="flex items-center justify-center font-mono-tech font-semibold rounded-[3px] border"
                  style={{
                    fontSize: Math.max(9, fontSize - 1),
                    backgroundColor: "#FEF9E7",
                    borderColor: "#D4AC0D",
                    color: "#7D6608",
                  }}
                >
                  {c}
                </div>
              ))}
            </div>

            {/* Row headers 1..rows (Source Yellow Boundary Band #BAA80D) */}
            <div
              className="grid"
              style={{
                gridTemplateRows: `repeat(${rows}, ${cellPx}px)`,
                gap: `${GAP_PX}px`,
              }}
            >
              {Array.from({ length: rows }, (_, i) => i + 1).map((r) => (
                <div
                  key={`row-${r}`}
                  className="flex items-center justify-center font-mono-tech font-semibold rounded-[3px] border"
                  style={{
                    fontSize: Math.max(9, fontSize - 1),
                    backgroundColor: "#FEF9E7",
                    borderColor: "#D4AC0D",
                    color: "#7D6608",
                  }}
                >
                  {r}
                </div>
              ))}
            </div>

            {/* Inner 27x27 Cell Grid + Precision SVG Traversal Line Overlay */}
            <div
              className="relative"
              style={{ width: `${svgWidth}px`, height: `${svgHeight}px` }}
            >
              {/* Native Digital Cells */}
              <div
                className="grid"
                style={{
                  gridTemplateColumns: `repeat(${columns}, ${cellPx}px)`,
                  gridTemplateRows: `repeat(${rows}, ${cellPx}px)`,
                  gap: `${GAP_PX}px`,
                }}
              >
                {Array.from({ length: rows }, (_, ri) => ri + 1).map((r) =>
                  Array.from({ length: columns }, (_, ci) => ci + 1).map((c) => {
                    const key = `${r}:${c}`;
                    const cell = cellMap.get(key);
                    const cellSteps = coordStepsMap.get(key) || [];
                    const primaryStep = cellSteps.length > 0 ? cellSteps[cellSteps.length - 1] : null;
                    const isStart = startStep?.row === r && startStep?.col === c;
                    const isEnd = endStep?.row === r && endStep?.col === c;
                    const isCurrent = activeStep?.row === r && activeStep?.col === c;
                    const isSelected = selectedCoord?.row === r && selectedCoord?.col === c;
                    const isPrev = prevStep?.row === r && prevStep?.col === c;
                    const isNext = nextStep?.row === r && nextStep?.col === c;
                    const isTraversed = primaryStep !== null;
                    const isMultiVisit = cellSteps.length > 1;
                    const isHighlightedByChar = highlightedSet.has(key);
                    const bMarker = showBoundaryColors ? boundaryMap.get(key) : undefined;

                    let bg = "#FFFFFF";
                    let border = "#E5E3DC";
                    let textColor = "#252735";
                    let boxShadow: string | undefined;

                    // Subtle source colour-path tint on untraversed cells when colour-path regions are visible
                    if (showColourMapTint && !isTraversed && cell?.colour_fill_hex && path.length === 0) {
                      bg = cell.colour_fill_hex;
                      border = cell.colour_hex ? `${cell.colour_hex}66` : "#E5E3DC";
                    }

                    if (bMarker && !isTraversed) {
                      bg = bMarker.fill_hex;
                      border = bMarker.display_hex;
                    }

                    if (isTraversed && primaryStep) {
                      bg = primaryStep.path_fill_hex || "#EBF5FB";
                      border = primaryStep.path_color_hex || "#2471A3";
                      textColor = "#111827";
                    }

                    if (isStart && primaryStep) {
                      bg = primaryStep.path_color_hex || "#C0392B";
                      border = primaryStep.path_color_hex || "#C0392B";
                      textColor = "#FFFFFF";
                    }

                    if (isEnd && primaryStep) {
                      bg = "#1F2937";
                      border = primaryStep.path_color_hex || "#C0392B";
                      textColor = "#FFFFFF";
                    }

                    if (isCurrent) {
                      bg = primaryStep?.path_color_hex || "#B96835";
                      border = "#111827";
                      textColor = "#FFFFFF";
                      boxShadow = "0 0 0 2px #111827";
                    } else if (isSelected && !isTraversed) {
                      bg = "#1E8449";
                      border = "#145A32";
                      textColor = "#FFFFFF";
                    } else if (isNext) {
                      border = primaryStep?.path_color_hex || "#B96835";
                      boxShadow = "0 0 0 1px #B96835";
                    } else if (isPrev && !isStart) {
                      boxShadow = `0 0 0 1px ${primaryStep?.path_color_hex || "#454A80"}`;
                    }

                    if (isHighlightedByChar) {
                      boxShadow = "0 0 0 3px #D97706";
                      border = "#B45309";
                    }

                    const displayNum = cell?.value ?? "·";
                    const displayAkshara = cell?.akshara ?? null;
                    const stepNumbersLabel = cellSteps.map((s) => `#${s.step}`).join(", ");
                    const titleParts = [
                      `Row ${r}, Col ${c}`,
                      `Number: ${cell?.value ?? "UNRESOLVED"}`,
                      displayAkshara ? `Akshara: ${displayAkshara}${cell?.phonetic_unit ? ` /${cell.phonetic_unit}/` : ""}` : "",
                      cell?.colour_path_label ? `Colour Path: ${cell.colour_path_label}` : "",
                      `Status: ${cell?.review_status ?? "MISSING"}`,
                    ].filter(Boolean);
                    if (bMarker) {
                      titleParts.push(`Source Boundary Marker: ${bMarker.color_name} (${bMarker.label}, PDF p.${bMarker.source_pdf_page})`);
                    }
                    if (primaryStep) {
                      titleParts.push(`Path: ${primaryStep.path_label} (${primaryStep.color_name}, source hex ${primaryStep.source_measured_hex})`);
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
                        className="relative flex flex-col items-center justify-center rounded-[3px] border transition-colors cursor-pointer overflow-hidden px-0.5 focus:outline-none focus:ring-2 focus:ring-[var(--brand-primary)]"
                        style={{
                          width: `${cellPx}px`,
                          height: `${cellPx}px`,
                          backgroundColor: bg,
                          borderColor: border,
                          color: textColor,
                          boxShadow,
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
                              backgroundColor: isCurrent || isStart || isEnd ? "rgba(0,0,0,0.45)" : primaryStep.path_color_hex || "#454A80",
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

              {/* Precision SVG Connecting Lines + Directional Arrowheads (strictly in traversal order) */}
              {showLines && svgSegments.length > 0 && (
                <svg
                  className="absolute inset-0 pointer-events-none"
                  width={svgWidth}
                  height={svgHeight}
                  viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                  style={{ zIndex: 18 }}
                >
                  {svgSegments.map((seg) => (
                    <g key={seg.key}>
                      <line
                        x1={seg.x1}
                        y1={seg.y1}
                        x2={seg.x2}
                        y2={seg.y2}
                        stroke={seg.color}
                        strokeWidth={seg.isCurrentEdge ? 3.2 : seg.isArrowTransition ? 2.6 : 1.8}
                        strokeOpacity={seg.isCurrentEdge || seg.isArrowTransition ? 0.96 : 0.7}
                        strokeLinecap="round"
                      />
                      {/* Directional arrowhead (emphasized on printed vertical transition arrows ↓) */}
                      <polygon
                        points={seg.isArrowTransition ? "-4,-3.2 4.5,0 -4,3.2" : "-3,-2.3 3.5,0 -3,2.3"}
                        fill={seg.color}
                        fillOpacity={seg.isCurrentEdge || seg.isArrowTransition ? 1 : 0.85}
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

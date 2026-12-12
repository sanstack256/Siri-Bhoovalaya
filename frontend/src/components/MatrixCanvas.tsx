"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw } from "lucide-react";
import type { MatrixCell } from "@/lib/types";

interface MatrixCanvasProps {
  rows: number;
  columns: number;
  cells: MatrixCell[];
  selectedCellId: string | null;
  onSelectCell: (cell: MatrixCell) => void;
  onEnterCell?: (cell: MatrixCell) => void;
  onClearSelection?: () => void;
}

const CELL_SIZE = 38;
const HEADER_SIZE = 28;

function getStatusMarker(cell: MatrixCell): {
  fill: string;
  stroke: string;
  symbol: string;
  label: string;
} {
  const lowConf =
    cell.review_status === "UNREVIEWED" &&
    cell.confidence !== null &&
    cell.confidence !== undefined &&
    cell.confidence < 0.6;

  switch (cell.review_status) {
    case "ACCEPTED":
      return {
        fill: "#E9EAF3",
        stroke: "#454A80",
        symbol: "✓",
        label: "Accepted",
      };
    case "CORRECTED":
      return {
        fill: "#E9EAF3",
        stroke: "#30365F",
        symbol: "✎",
        label: "Corrected",
      };
    case "ILLEGIBLE":
      return {
        fill: "#EFEEE9",
        stroke: "#747581",
        symbol: "?",
        label: "Illegible",
      };
    case "BOUNDARY_FLAGGED":
      return {
        fill: "#F6E9DF",
        stroke: "#B96835",
        symbol: "!",
        label: "Boundary Flagged",
      };
    default:
      if (lowConf) {
        return {
          fill: "#F6E9DF",
          stroke: "#E9C7AE",
          symbol: "·",
          label: "Low Confidence",
        };
      }
      return {
        fill: "#FFFFFF",
        stroke: "#E5E3DC",
        symbol: "",
        label: "Unreviewed",
      };
  }
}

export function MatrixCanvas({
  rows,
  columns,
  cells,
  selectedCellId,
  onSelectCell,
  onEnterCell,
  onClearSelection,
}: MatrixCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [zoom, setZoom] = useState(1);

  const cellByCoord = useMemo(() => {
    const map = new Map<string, MatrixCell>();
    for (const c of cells) {
      map.set(`${c.row_number}:${c.column_number}`, c);
    }
    return map;
  }, [cells]);

  const selectedCell = useMemo(
    () => cells.find((c) => c.id === selectedCellId) || null,
    [cells, selectedCellId]
  );

  // Keyboard navigation: Arrows, Enter, Escape
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT")
      ) {
        return;
      }
      if (!selectedCell) return;

      let nr = selectedCell.row_number;
      let nc = selectedCell.column_number;

      if (e.key === "ArrowUp") {
        e.preventDefault();
        nr = Math.max(1, nr - 1);
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        nr = Math.min(rows, nr + 1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        nc = Math.max(1, nc - 1);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        nc = Math.min(columns, nc + 1);
      } else if (e.key === "Enter") {
        e.preventDefault();
        onEnterCell?.(selectedCell);
        return;
      } else if (e.key === "Escape") {
        e.preventDefault();
        onClearSelection?.();
        return;
      } else {
        return;
      }

      const next = cellByCoord.get(`${nr}:${nc}`);
      if (next) {
        onSelectCell(next);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [selectedCell, rows, columns, cellByCoord, onSelectCell, onEnterCell, onClearSelection]);

  const svgWidth = HEADER_SIZE + columns * CELL_SIZE + 8;
  const svgHeight = HEADER_SIZE + rows * CELL_SIZE + 8;
  const isStandardCakra = rows === 27 && columns === 27;

  return (
    <div className="flex flex-col border border-[var(--border-neutral)] rounded-[10px] bg-[var(--bg-surface)] overflow-hidden">
      {/* Toolbar + Accessible Legend */}
      <div className="px-3 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-[var(--text-secondary)]">
          <span className="font-mono-tech font-medium text-[var(--text-primary)]">
            {rows} × {columns}
          </span>
          <span>✓ Accepted</span>
          <span>✎ Corrected</span>
          <span>? Illegible</span>
          <span>! Flagged</span>
          <span>· Low Conf</span>
          <span className="hidden md:inline">Use ↑↓←→ Enter Esc</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.4, Number((z - 0.15).toFixed(2))))}
            className="btn-secondary btn-compact !px-2"
            aria-label="Zoom out matrix"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="text-[12px] font-mono-tech w-[44px] text-center">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.15).toFixed(2))))}
            className="btn-secondary btn-compact !px-2"
            aria-label="Zoom in matrix"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(1)}
            className="btn-secondary btn-compact !px-2"
            aria-label="Reset matrix zoom"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Scrollable SVG Viewport */}
      <div
        ref={containerRef}
        className="overflow-auto max-h-[620px] p-4 bg-[var(--bg-page)]"
      >
        <svg
          width={svgWidth * zoom}
          height={svgHeight * zoom}
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          role="grid"
          aria-label={`Matrix grid ${rows} by ${columns}`}
          className="block"
        >
          {/* Column headers (1-based) */}
          {Array.from({ length: columns }, (_, cIdx) => {
            const x = HEADER_SIZE + cIdx * CELL_SIZE;
            const isSelCol = selectedCell?.column_index === cIdx;
            return (
              <g key={`ch-${cIdx}`}>
                <rect
                  x={x}
                  y={0}
                  width={CELL_SIZE}
                  height={HEADER_SIZE}
                  fill={isSelCol ? "#E9EAF3" : "#EFEEE9"}
                  stroke="#E5E3DC"
                />
                <text
                  x={x + CELL_SIZE / 2}
                  y={HEADER_SIZE / 2 + 4}
                  textAnchor="middle"
                  fontSize={11}
                  fontFamily="var(--font-ibm-plex-mono), monospace"
                  fill={isSelCol ? "#30365F" : "#747581"}
                  fontWeight={isSelCol ? 600 : 400}
                >
                  {cIdx + 1}
                </text>
              </g>
            );
          })}

          {/* Row headers (1-based) */}
          {Array.from({ length: rows }, (_, rIdx) => {
            const y = HEADER_SIZE + rIdx * CELL_SIZE;
            const isSelRow = selectedCell?.row_index === rIdx;
            return (
              <g key={`rh-${rIdx}`}>
                <rect
                  x={0}
                  y={y}
                  width={HEADER_SIZE}
                  height={CELL_SIZE}
                  fill={isSelRow ? "#E9EAF3" : "#EFEEE9"}
                  stroke="#E5E3DC"
                />
                <text
                  x={HEADER_SIZE / 2}
                  y={y + CELL_SIZE / 2 + 4}
                  textAnchor="middle"
                  fontSize={11}
                  fontFamily="var(--font-ibm-plex-mono), monospace"
                  fill={isSelRow ? "#30365F" : "#747581"}
                  fontWeight={isSelRow ? 600 : 400}
                >
                  {rIdx + 1}
                </text>
              </g>
            );
          })}

          {/* Matrix Cells */}
          {Array.from({ length: rows }, (_, rIdx) =>
            Array.from({ length: columns }, (_, cIdx) => {
              const rNum = rIdx + 1;
              const cNum = cIdx + 1;
              const cell = cellByCoord.get(`${rNum}:${cNum}`);
              const x = HEADER_SIZE + cIdx * CELL_SIZE;
              const y = HEADER_SIZE + rIdx * CELL_SIZE;
              const isSelected = cell && cell.id === selectedCellId;

              if (!cell) {
                return (
                  <g key={`empty-${rNum}-${cNum}`}>
                    <rect
                      x={x}
                      y={y}
                      width={CELL_SIZE}
                      height={CELL_SIZE}
                      fill="#F6E9DF"
                      stroke="#E9C7AE"
                      strokeDasharray="3 2"
                    />
                    <text
                      x={x + CELL_SIZE / 2}
                      y={y + CELL_SIZE / 2 + 4}
                      textAnchor="middle"
                      fontSize={10}
                      fill="#9D542B"
                    >
                      —
                    </text>
                  </g>
                );
              }

              const marker = getStatusMarker(cell);
              const displayVal =
                cell.review_status === "ILLEGIBLE"
                  ? "?"
                  : cell.accepted_value ?? cell.raw_ocr ?? "";

              return (
                <g
                  key={cell.id}
                  onClick={() => onSelectCell(cell)}
                  style={{ cursor: "pointer" }}
                  role="gridcell"
                  aria-label={`Row ${rNum}, Column ${cNum}, value ${displayVal || "unknown"}, status ${marker.label}`}
                >
                  <rect
                    x={x}
                    y={y}
                    width={CELL_SIZE}
                    height={CELL_SIZE}
                    fill={isSelected ? "#E9EAF3" : marker.fill}
                    stroke={isSelected ? "#B96835" : marker.stroke}
                    strokeWidth={isSelected ? 2.2 : 1}
                  />
                  {/* Status symbol in top-right corner so status never relies on colour alone */}
                  {marker.symbol && (
                    <text
                      x={x + CELL_SIZE - 4}
                      y={y + 10}
                      textAnchor="end"
                      fontSize={9}
                      fill={
                        cell.review_status === "BOUNDARY_FLAGGED"
                          ? "#9D542B"
                          : "#454A80"
                      }
                    >
                      {marker.symbol}
                    </text>
                  )}
                  <text
                    x={x + CELL_SIZE / 2}
                    y={y + CELL_SIZE / 2 + 5}
                    textAnchor="middle"
                    fontSize={12}
                    fontFamily="var(--font-ibm-plex-mono), 'Noto Sans Kannada', monospace"
                    fill="#252735"
                    fontWeight={cell.accepted_value ? 600 : 400}
                  >
                    {displayVal.slice(0, 4)}
                  </text>
                </g>
              );
            })
          )}

          {/* Nine 9x9 Submatrix dividers for standard 27x27 Cakra */}
          {isStandardCakra &&
            [9, 18].map((idx) => (
              <React.Fragment key={`sub-${idx}`}>
                <line
                  x1={HEADER_SIZE + idx * CELL_SIZE}
                  y1={HEADER_SIZE}
                  x2={HEADER_SIZE + idx * CELL_SIZE}
                  y2={HEADER_SIZE + rows * CELL_SIZE}
                  stroke="#454A80"
                  strokeWidth={2}
                />
                <line
                  x1={HEADER_SIZE}
                  y1={HEADER_SIZE + idx * CELL_SIZE}
                  x2={HEADER_SIZE + columns * CELL_SIZE}
                  y2={HEADER_SIZE + idx * CELL_SIZE}
                  stroke="#454A80"
                  strokeWidth={2}
                />
              </React.Fragment>
            ))}
        </svg>
      </div>
    </div>
  );
}

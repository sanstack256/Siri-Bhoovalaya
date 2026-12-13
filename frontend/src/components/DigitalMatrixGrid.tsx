"use client";

import React, { useMemo, useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw } from "lucide-react";
import type { DigitalCell, TraversalStep } from "@/lib/traversalApi";

interface DigitalMatrixGridProps {
  rows: number;
  columns: number;
  cells: DigitalCell[];
  selectedCoord: { row: number; col: number } | null;
  path: TraversalStep[];
  activeStepIndex: number; // 0-based index into path
  onSelectCell: (cell: DigitalCell) => void;
}

export function DigitalMatrixGrid({
  rows,
  columns,
  cells,
  selectedCoord,
  path,
  activeStepIndex,
  onSelectCell,
}: DigitalMatrixGridProps) {
  const [zoom, setZoom] = useState<number>(100);

  const cellLookup = useMemo(() => {
    const map = new Map<string, DigitalCell>();
    for (const c of cells) {
      map.set(`${c.row}:${c.col}`, c);
    }
    return map;
  }, [cells]);

  // Map coordinate -> step numbers up to activeStepIndex
  const stepState = useMemo(() => {
    const visited = new Map<string, number>();
    let currentKey: string | null = null;
    let startKey: string | null = null;
    let finalKey: string | null = null;

    if (path.length > 0) {
      startKey = `${path[0].row}:${path[0].col}`;
      finalKey = `${path[path.length - 1].row}:${path[path.length - 1].col}`;
      const limit = Math.min(activeStepIndex, path.length - 1);
      for (let i = 0; i <= limit; i++) {
        const st = path[i];
        const k = `${st.row}:${st.col}`;
        visited.set(k, st.step);
        if (i === limit) currentKey = k;
      }
    }
    return { visited, currentKey, startKey, finalKey };
  }, [path, activeStepIndex]);

  const cellPx = Math.round((34 * zoom) / 100);
  const fontPx = Math.max(9, Math.round((11 * zoom) / 100));

  return (
    <div className="rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] overflow-hidden">
      {/* Compact Grid Toolbar */}
      <div className="px-4 py-2.5 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] flex flex-wrap items-center justify-between gap-2 text-[12px]">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono-tech font-semibold text-[var(--text-primary)]">
            {rows} × {columns} Digital Matrix ({rows * columns} cells)
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-600 inline-block" /> Start
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span className="w-2.5 h-2.5 rounded-sm bg-[var(--accent-primary)] inline-block" /> Current
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span className="w-2.5 h-2.5 rounded-sm bg-[var(--brand-surface-light)] border border-[var(--brand-primary)] inline-block" /> Traversed
          </span>
          <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span className="w-2 h-2 rounded-full bg-amber-400 inline-block" /> Unverified OCR
          </span>
        </div>

        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(70, z - 15))}
            aria-label="Zoom out"
            className="h-7 w-7 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] flex items-center justify-center hover:bg-[var(--bg-surface-secondary)]"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="w-11 text-center font-mono-tech text-[11px]">{zoom}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(160, z + 15))}
            aria-label="Zoom in"
            className="h-7 w-7 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] flex items-center justify-center hover:bg-[var(--bg-surface-secondary)]"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(100)}
            aria-label="Reset zoom"
            className="h-7 w-7 rounded border border-[var(--border-neutral)] bg-[var(--bg-surface)] flex items-center justify-center hover:bg-[var(--bg-surface-secondary)]"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Scrollable / Pannable Native Digital Grid */}
      <div className="overflow-auto max-h-[68vh] p-3 bg-[var(--bg-page)]">
        <div
          className="inline-grid gap-[2px] select-none"
          style={{
            gridTemplateColumns: `${Math.max(24, Math.round(cellPx * 0.85))}px repeat(${columns}, ${cellPx}px)`,
          }}
        >
          {/* Corner */}
          <div className="sticky top-0 left-0 z-20 bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] rounded-[3px] flex items-center justify-center font-mono-tech text-[10px] text-[var(--text-secondary)]">
            R\C
          </div>

          {/* Column Headers 1..columns */}
          {Array.from({ length: columns }, (_, cIdx) => (
            <div
              key={`col-${cIdx + 1}`}
              style={{ height: Math.max(22, Math.round(cellPx * 0.72)) }}
              className="sticky top-0 z-10 bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] rounded-[3px] flex items-center justify-center font-mono-tech text-[10px] font-semibold text-[var(--text-secondary)]"
            >
              {cIdx + 1}
            </div>
          ))}

          {/* Matrix Rows 1..rows */}
          {Array.from({ length: rows }, (_, rIdx) => {
            const r = rIdx + 1;
            return (
              <React.Fragment key={`row-${r}`}>
                {/* Row Header */}
                <div
                  style={{ height: cellPx }}
                  className="sticky left-0 z-10 bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] rounded-[3px] flex items-center justify-center font-mono-tech text-[10px] font-semibold text-[var(--text-secondary)]"
                >
                  {r}
                </div>

                {Array.from({ length: columns }, (_, cIdx) => {
                  const c = cIdx + 1;
                  const key = `${r}:${c}`;
                  const cell = cellLookup.get(key);
                  const isSelected = selectedCoord?.row === r && selectedCoord?.col === c;
                  const isStart = stepState.startKey === key;
                  const isCurrent = stepState.currentKey === key;
                  const stepNo = stepState.visited.get(key);

                  let cellClasses =
                    "bg-[var(--bg-surface)] text-[var(--text-primary)] border-[var(--border-neutral)] hover:border-[var(--brand-primary)] hover:bg-[var(--brand-surface-light)]";
                  if (isCurrent && !isStart) {
                    cellClasses =
                      "bg-[var(--accent-primary)] text-white border-[var(--accent-hover)] ring-2 ring-[var(--accent-border)] font-bold z-[5]";
                  } else if (isStart || isSelected) {
                    cellClasses =
                      "bg-emerald-600 text-white border-emerald-700 ring-2 ring-emerald-300 font-bold z-[6]";
                  } else if (stepNo !== undefined) {
                    cellClasses =
                      "bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border-[var(--brand-primary)] font-semibold";
                  }

                  return (
                    <button
                      key={key}
                      type="button"
                      disabled={!cell}
                      onClick={() => cell && onSelectCell(cell)}
                      style={{ height: cellPx, width: cellPx, fontSize: `${fontPx}px` }}
                      title={
                        cell
                          ? `Row ${r}, Col ${c} · Value: ${cell.value ?? "empty"} · Status: ${cell.review_status}`
                          : `Row ${r}, Col ${c}`
                      }
                      className={`relative rounded-[3px] border flex items-center justify-center font-mono-tech transition-colors leading-none ${cellClasses}`}
                    >
                      <span className="truncate px-0.5">{cell?.value || "·"}</span>

                      {/* Step sequence number badge */}
                      {stepNo !== undefined && (
                        <span className="absolute -top-1 -right-1 px-1 rounded bg-black/75 text-white text-[8px] leading-[11px] font-mono-tech">
                          {stepNo}
                        </span>
                      )}

                      {/* Unverified OCR indicator dot */}
                      {cell && cell.is_unresolved && !isStart && !isCurrent && !isSelected && (
                        <span
                          className="absolute bottom-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-amber-400"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                  );
                })}
              </React.Fragment>
            );
          })}
        </div>
      </div>
    </div>
  );
}

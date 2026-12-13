"use client";

import React, { useState } from "react";
import { ZoomIn, ZoomOut, RotateCw, RotateCcw, Layers, Eye } from "lucide-react";
import type { Region } from "@/lib/types";

interface ImageViewportProps {
  originalUrl: string;
  processedUrl?: string | null;
  colorAnalysisUrl?: string | null;
  overlayUrl?: string | null;
  width: number;
  height: number;
  regions?: Region[];
  highlightOriginalBbox?: { x: number; y: number; w: number; h: number } | null;
  highlightPolygon?: number[][] | null;
  title?: string;
}

export function ImageViewport({
  originalUrl,
  processedUrl,
  colorAnalysisUrl,
  overlayUrl,
  width,
  height,
  regions = [],
  highlightOriginalBbox = null,
  highlightPolygon = null,
  title,
}: ImageViewportProps) {
  const [variant, setVariant] = useState<"original" | "processed" | "color_analysis" | "overlay">(
    "original"
  );
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [showOverlays, setShowOverlays] = useState(true);

  const activeUrl =
    variant === "processed" && processedUrl
      ? processedUrl
      : variant === "color_analysis" && colorAnalysisUrl
        ? colorAnalysisUrl
        : variant === "overlay" && overlayUrl
          ? overlayUrl
          : originalUrl;

  const handleMouseDown = (e: React.MouseEvent) => {
    setDragging(true);
    setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!dragging) return;
    setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
  };

  const handleMouseUp = () => setDragging(false);

  const resetView = () => {
    setZoom(1);
    setRotation(0);
    setPan({ x: 0, y: 0 });
  };

  return (
    <div className="flex flex-col border border-[var(--border-neutral)] rounded-[10px] bg-[var(--bg-surface)] overflow-hidden">
      {/* Toolbar */}
      <div className="px-3 py-2 border-b border-[var(--border-neutral)] bg-[var(--bg-surface-secondary)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {title && (
            <span className="text-[12px] font-semibold text-[var(--text-primary)] mr-1">
              {title}
            </span>
          )}
          <div className="inline-flex rounded-[6px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] overflow-hidden">
            <button
              type="button"
              onClick={() => setVariant("original")}
              className={`px-2.5 h-[28px] text-[12px] font-medium ${
                variant === "original"
                  ? "bg-[var(--brand-primary)] text-white"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
              }`}
            >
              Original
            </button>
            <button
              type="button"
              onClick={() => setVariant("processed")}
              disabled={!processedUrl}
              className={`px-2.5 h-[28px] text-[12px] font-medium disabled:opacity-40 ${
                variant === "processed"
                  ? "bg-[var(--brand-primary)] text-white"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
              }`}
            >
              Processed
            </button>
            {colorAnalysisUrl && (
              <button
                type="button"
                onClick={() => setVariant("color_analysis")}
                className={`px-2.5 h-[28px] text-[12px] font-medium ${
                  variant === "color_analysis"
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
                }`}
              >
                Color
              </button>
            )}
            {overlayUrl && (
              <button
                type="button"
                onClick={() => setVariant("overlay")}
                className={`px-2.5 h-[28px] text-[12px] font-medium ${
                  variant === "overlay"
                    ? "bg-[var(--brand-primary)] text-white"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-surface-secondary)]"
                }`}
              >
                Annotations
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => setShowOverlays((v) => !v)}
            className={`btn-secondary btn-compact ${
              showOverlays ? "!border-[var(--brand-primary)] !text-[var(--brand-text-deep)]" : ""
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            Overlays
          </button>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.25, Number((z - 0.25).toFixed(2))))}
            className="btn-secondary btn-compact !px-2"
            title="Zoom out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="text-[12px] font-mono-tech w-[48px] text-center">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(4, Number((z + 0.25).toFixed(2))))}
            className="btn-secondary btn-compact !px-2"
            title="Zoom in"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setRotation((r) => (r - 90 + 360) % 360)}
            className="btn-secondary btn-compact !px-2"
            title="Rotate counter-clockwise"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setRotation((r) => (r + 90) % 360)}
            className="btn-secondary btn-compact !px-2"
            title="Rotate clockwise"
          >
            <RotateCw className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={resetView}
            className="btn-secondary btn-compact"
          >
            <Eye className="w-3.5 h-3.5" />
            Reset
          </button>
        </div>
      </div>

      {/* Interactive Canvas */}
      <div
        className="relative h-[480px] overflow-hidden bg-[#EFEEE9] select-none cursor-grab active:cursor-grabbing flex items-center justify-center"
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
      >
        <div
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom}) rotate(${rotation}deg)`,
            transformOrigin: "center center",
            transition: dragging ? "none" : "transform 100ms ease",
          }}
          className="relative max-w-full max-h-full"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={activeUrl}
            alt={title || "Archival page"}
            draggable={false}
            className="max-h-[440px] w-auto block border border-[var(--border-neutral)] bg-white"
          />
          {showOverlays && width > 0 && height > 0 && (
            <svg
              viewBox={`0 0 ${width} ${height}`}
              className="absolute inset-0 w-full h-full pointer-events-none"
            >
              {regions.map((r) => {
                const pts = r.polygon_json.map((p) => p.join(",")).join(" ");
                const isMatrix =
                  r.region_type === "CAKRA_MATRIX" ||
                  r.region_type === "NUMERICAL_SYMBOL_TABLE";
                return (
                  <polygon
                    key={r.id}
                    points={pts}
                    fill={isMatrix ? "rgba(69, 74, 128, 0.08)" : "rgba(185, 104, 53, 0.08)"}
                    stroke={isMatrix ? "#454A80" : "#B96835"}
                    strokeWidth={Math.max(2, width / 400)}
                  />
                );
              })}

              {highlightOriginalBbox && (
                <rect
                  x={highlightOriginalBbox.x}
                  y={highlightOriginalBbox.y}
                  width={Math.max(4, highlightOriginalBbox.w)}
                  height={Math.max(4, highlightOriginalBbox.h)}
                  fill="rgba(185, 104, 53, 0.25)"
                  stroke="#B96835"
                  strokeWidth={Math.max(3, width / 250)}
                />
              )}

              {highlightPolygon && highlightPolygon.length >= 3 && (
                <polygon
                  points={highlightPolygon.map((p) => p.join(",")).join(" ")}
                  fill="rgba(185, 104, 53, 0.22)"
                  stroke="#B96835"
                  strokeWidth={Math.max(3, width / 250)}
                />
              )}
            </svg>
          )}
        </div>
      </div>
    </div>
  );
}

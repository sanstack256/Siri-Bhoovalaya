"use client";

import React, { useEffect, useState } from "react";
import {
  Check,
  Edit3,
  HelpCircle,
  AlertTriangle,
  RefreshCw,
} from "lucide-react";
import { api } from "@/lib/api";
import type { MatrixCell } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

interface CellInspectorProps {
  matrixId: string;
  cell: MatrixCell | null;
  onUpdated: () => void;
}

export function CellInspector({
  matrixId,
  cell,
  onUpdated,
}: CellInspectorProps) {
  const [cropVariant, setCropVariant] = useState<"original" | "enhanced" | "context">("original");
  const [manualValue, setManualValue] = useState("");
  const [reason, setReason] = useState("");
  const [bboxX, setBboxX] = useState("");
  const [bboxY, setBboxY] = useState("");
  const [bboxW, setBboxW] = useState("");
  const [bboxH, setBboxH] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    setManualValue(cell?.accepted_value ?? cell?.raw_ocr ?? "");
    const b = cell?.bbox_json;
    setBboxX(b ? String(Math.round(b.x)) : "");
    setBboxY(b ? String(Math.round(b.y)) : "");
    setBboxW(b ? String(Math.round(b.w)) : "");
    setBboxH(b ? String(Math.round(b.h)) : "");
    setReason("");
    setMessage(null);
  }, [cell?.id, cell?.accepted_value, cell?.raw_ocr, cell?.bbox_json]);

  if (!cell) {
    return (
      <div className="panel-compact text-center py-10 text-[var(--text-secondary)]">
        Select a cell from the matrix to inspect its preserved glyph crop, OCR
        observations, coordinates, and review actions.
      </div>
    );
  }

  const submitReview = async (
    reviewStatus:
      | "ACCEPTED"
      | "CORRECTED"
      | "ILLEGIBLE"
      | "BOUNDARY_FLAGGED",
    valueOverride?: string | null
  ) => {
    setSaving(true);
    setMessage(null);
    try {
      const parsedBbox =
        bboxX !== "" && bboxY !== "" && bboxW !== "" && bboxH !== ""
          ? {
              x: Number(bboxX),
              y: Number(bboxY),
              w: Math.max(1, Number(bboxW)),
              h: Math.max(1, Number(bboxH)),
            }
          : undefined;
      await api.patchMatrixCells(matrixId, {
        reviewer_id: "researcher",
        reason: reason.trim() || undefined,
        corrections: [
          {
            cell_id: cell.id,
            accepted_value:
              valueOverride !== undefined
                ? valueOverride
                : reviewStatus === "ILLEGIBLE"
                  ? null
                  : manualValue.trim() || null,
            review_status: reviewStatus,
            bbox_json: parsedBbox,
          },
        ],
      });
      setMessage(`Saved as ${reviewStatus.toLowerCase().replace("_", " ")}.`);
      onUpdated();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to save correction.");
    } finally {
      setSaving(false);
    }
  };

  const handleReprocessCell = async () => {
    setSaving(true);
    setMessage(null);
    try {
      await api.reprocessMatrix(matrixId, [cell.id]);
      setMessage("Cell reprocessing job queued.");
      onUpdated();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to queue reprocessing.");
    } finally {
      setSaving(false);
    }
  };

  const origBbox = cell.original_coords_json?.bbox;
  const firstObs = cell.observations?.[0];

  return (
    <div className="panel-compact flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-subheading font-mono-tech">
            Row {cell.row_number}, Col {cell.column_number}
          </div>
          <div className="text-metadata font-mono-tech">
            0-based ({cell.row_index}, {cell.column_index})
          </div>
        </div>
        <StatusBadge status={cell.review_status} compact />
      </div>

      {/* Preserved Cell Crop */}
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <span className="text-[12px] font-medium text-[var(--text-secondary)]">
            Preserved Cell Crop
          </span>
          <div className="inline-flex rounded-[6px] border border-[var(--border-neutral)] overflow-hidden text-[11px]">
            {(["original", "enhanced", "context"] as const).map((v) => (
              <button
                key={v}
                type="button"
                onClick={() => setCropVariant(v)}
                className={`px-2 py-0.5 capitalize ${
                  cropVariant === v
                    ? "bg-[var(--brand-primary)] text-white"
                    : "bg-[var(--bg-surface)] text-[var(--text-secondary)]"
                }`}
              >
                {v}
              </button>
            ))}
          </div>
        </div>
        <div className="h-[120px] rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-page)] flex items-center justify-center overflow-hidden p-2">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={api.cellCropUrl(matrixId, cell.id, cropVariant)}
            alt={`Cell R${cell.row_number} C${cell.column_number} ${cropVariant} crop`}
            className="max-h-full max-w-full object-contain"
          />
        </div>
      </div>

      {/* Raw OCR & Candidates */}
      <div className="p-3 rounded-[8px] bg-[var(--bg-page)] border border-[var(--border-neutral)] flex flex-col gap-2">
        <div className="flex justify-between text-[12px]">
          <span className="text-[var(--text-secondary)]">Raw OCR Output</span>
          <span className="font-mono-tech font-semibold text-[var(--text-primary)]">
            {cell.raw_ocr ?? "unknown"}
          </span>
        </div>
        <div className="flex justify-between text-[12px]">
          <span className="text-[var(--text-secondary)]">Engine Score</span>
          <span className="font-mono-tech">
            {cell.confidence !== null && cell.confidence !== undefined
              ? `${Math.round(cell.confidence * 100)}%`
              : "n/a"}
          </span>
        </div>
        <div className="flex justify-between text-[12px]">
          <span className="text-[var(--text-secondary)]">Segmentation Conf.</span>
          <span className="font-mono-tech">
            {cell.segmentation_confidence !== null &&
            cell.segmentation_confidence !== undefined
              ? `${Math.round(cell.segmentation_confidence * 100)}%`
              : "n/a"}
          </span>
        </div>
        {origBbox && (
          <div className="flex justify-between text-[11px] text-[var(--text-secondary)] font-mono-tech pt-1 border-t border-[var(--border-neutral)]">
            <span>Original Page Loc.</span>
            <span>
              x:{Math.round(origBbox.x)} y:{Math.round(origBbox.y)} ({Math.round(origBbox.w)}×
              {Math.round(origBbox.h)})
            </span>
          </div>
        )}
      </div>

      {/* OCR Candidates */}
      {firstObs && firstObs.candidate_json.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <div className="text-[12px] font-medium text-[var(--text-secondary)]">
            OCR Candidates ({firstObs.model_name})
          </div>
          <div className="flex flex-wrap gap-1.5">
            {firstObs.candidate_json.map((cand, idx) => (
              <button
                key={`${cand.text}-${idx}`}
                type="button"
                disabled={saving}
                onClick={() => submitReview("ACCEPTED", cand.text)}
                className="btn-secondary btn-compact font-mono-tech"
              >
                <span>{cand.text}</span>
                <span className="text-[11px] text-[var(--text-secondary)]">
                  {Math.round(cand.score * 100)}%
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Manual Correction Form */}
      <div className="flex flex-col gap-2">
        <label className="text-[12px] font-medium text-[var(--text-secondary)]">
          Accepted / Corrected Value
        </label>
        <input
          type="text"
          className="input-standard font-mono-tech"
          value={manualValue}
          onChange={(e) => setManualValue(e.target.value)}
          placeholder="Enter verified value"
        />
        <input
          type="text"
          className="input-standard text-[12px]"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Optional review note / justification"
        />
        <div className="grid grid-cols-4 gap-1.5 pt-1">
          <input className="input-standard text-[11px] font-mono-tech" type="number" placeholder="x" value={bboxX} onChange={(e) => setBboxX(e.target.value)} title="Cell boundary X" />
          <input className="input-standard text-[11px] font-mono-tech" type="number" placeholder="y" value={bboxY} onChange={(e) => setBboxY(e.target.value)} title="Cell boundary Y" />
          <input className="input-standard text-[11px] font-mono-tech" type="number" placeholder="w" value={bboxW} onChange={(e) => setBboxW(e.target.value)} title="Cell boundary width" />
          <input className="input-standard text-[11px] font-mono-tech" type="number" placeholder="h" value={bboxH} onChange={(e) => setBboxH(e.target.value)} title="Cell boundary height" />
        </div>
      </div>

      {/* Review Actions */}
      <div className="grid grid-cols-2 gap-2">
        <button
          type="button"
          disabled={saving}
          onClick={() => submitReview("ACCEPTED", cell.raw_ocr ?? manualValue)}
          className="btn-primary btn-compact"
        >
          <Check className="w-3.5 h-3.5" />
          Accept
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => submitReview("CORRECTED", manualValue.trim())}
          className="btn-accent btn-compact"
        >
          <Edit3 className="w-3.5 h-3.5" />
          Save Correction
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => submitReview("ILLEGIBLE", null)}
          className="btn-secondary btn-compact"
        >
          <HelpCircle className="w-3.5 h-3.5" />
          Mark Illegible
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => submitReview("BOUNDARY_FLAGGED")}
          className="btn-secondary btn-compact"
        >
          <AlertTriangle className="w-3.5 h-3.5" />
          Flag Boundary
        </button>
      </div>

      <button
        type="button"
        disabled={saving}
        onClick={handleReprocessCell}
        className="btn-secondary btn-compact w-full"
      >
        <RefreshCw className="w-3.5 h-3.5" />
        Reprocess Selected Cell
      </button>

      {message && (
        <div className="text-[12px] px-3 py-2 rounded-[8px] bg-[var(--brand-surface-light)] text-[var(--brand-text-deep)] border border-[var(--brand-border)]">
          {message}
        </div>
      )}
    </div>
  );
}

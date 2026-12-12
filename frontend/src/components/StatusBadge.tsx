"use client";

import React from "react";
import {
  CheckCircle2,
  Clock,
  AlertTriangle,
  XCircle,
  Edit3,
  HelpCircle,
  Loader2,
} from "lucide-react";

interface StatusBadgeProps {
  status: string;
  compact?: boolean;
}

export function StatusBadge({ status, compact = false }: StatusBadgeProps) {
  const norm = status.toUpperCase();

  let bg = "bg-[var(--bg-surface-secondary)]";
  let text = "text-[var(--text-primary)]";
  let border = "border-[var(--border-neutral)]";
  let Icon = Clock;
  let label = status.replace(/_/g, " ");

  if (
    ["COMPLETED", "APPROVED", "ACCEPTED", "VALID", "HEALTHY", "SYNCED"].includes(norm)
  ) {
    bg = "bg-[var(--brand-surface-light)]";
    text = "text-[var(--brand-text-deep)]";
    border = "border-[var(--brand-border)]";
    Icon = CheckCircle2;
  } else if (["CORRECTED"].includes(norm)) {
    bg = "bg-[var(--brand-surface-light)]";
    text = "text-[var(--brand-primary)]";
    border = "border-[var(--brand-border)]";
    Icon = Edit3;
  } else if (
    [
      "PENDING_REVIEW",
      "VALID_WITH_WARNINGS",
      "INCOMPLETE",
      "PARTIALLY_COMPLETED",
      "BOUNDARY_FLAGGED",
      "UNCERTAIN_DEFERRED",
    ].includes(norm)
  ) {
    bg = "bg-[var(--accent-surface-light)]";
    text = "text-[var(--accent-hover)]";
    border = "border-[var(--accent-border)]";
    Icon = AlertTriangle;
  } else if (["FAILED", "INVALID", "UNHEALTHY", "CANCELLED"].includes(norm)) {
    bg = "bg-[var(--accent-surface-light)]";
    text = "text-[var(--accent-hover)]";
    border = "border-[var(--accent-primary)]";
    Icon = XCircle;
  } else if (["ILLEGIBLE", "UNREVIEWED"].includes(norm)) {
    bg = "bg-[var(--bg-surface-secondary)]";
    text = "text-[var(--text-secondary)]";
    border = "border-[var(--border-neutral)]";
    Icon = HelpCircle;
  } else if (
    [
      "VALIDATING",
      "RENDERING",
      "PREPROCESSING",
      "CLASSIFYING",
      "DETECTING_ARTIFACTS",
      "RECONSTRUCTING_MATRIX",
      "SEGMENTING_CELLS",
      "VALIDATING_MATRIX",
      "UPLOADED",
    ].includes(norm)
  ) {
    bg = "bg-[var(--brand-surface-light)]";
    text = "text-[var(--brand-primary)]";
    border = "border-[var(--brand-border)]";
    Icon = Loader2;
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[6px] border font-medium whitespace-nowrap ${bg} ${text} ${border} ${
        compact ? "px-1.5 py-0.5 text-[11px]" : "px-2 py-0.5 text-[12px]"
      }`}
    >
      <Icon className={compact ? "w-3 h-3 shrink-0" : "w-3.5 h-3.5 shrink-0"} />
      <span className="capitalize">{label.toLowerCase()}</span>
    </span>
  );
}

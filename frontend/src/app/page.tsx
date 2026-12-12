"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  FileText,
  Layers,
  Grid3X3,
  CheckSquare,
  AlertCircle,
  Upload,
  ArrowRight,
  ScanLine,
} from "lucide-react";
import { api } from "@/lib/api";
import type { OverviewStats, Project } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { UploadModal } from "@/components/UploadModal";

export default function OverviewPage() {
  const [stats, setStats] = useState<OverviewStats | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, pr] = await Promise.all([api.getOverview(), api.listProjects()]);
      setStats(ov);
      setProjects(pr.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load overview metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const metricCards = stats
    ? [
        { label: "Uploaded Documents", value: stats.total_documents, icon: FileText },
        { label: "Rendered Pages", value: stats.total_pages, icon: Layers },
        { label: "Detected Regions", value: stats.total_regions, icon: ScanLine },
        { label: "Reconstructed Matrices", value: stats.total_matrices, icon: Grid3X3 },
        { label: "Segmented Cells", value: stats.total_cells, icon: CheckSquare },
        { label: "Unresolved Items", value: stats.unresolved_items, icon: AlertCircle },
        { label: "Failed Jobs", value: stats.failed_jobs, icon: AlertCircle },
      ]
    : [];

  return (
    <div className="flex flex-col gap-[28px]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Archival Research Overview</h1>
          <p className="text-secondary-ui mt-1">
            Live database-backed status of source preservation, digitization, and matrix review.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setUploadOpen(true)}
          className="btn-accent"
        >
          <Upload className="w-4 h-4" />
          Upload Source Document
        </button>
      </div>

      {error && (
        <div className="panel-compact border-[var(--accent-primary)] bg-[var(--accent-surface-light)] text-[var(--accent-hover)] text-[13px]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="panel-surface text-[var(--text-secondary)]">
          Loading archival telemetry…
        </div>
      ) : stats && stats.total_documents === 0 ? (
        <div className="panel-surface py-12 text-center flex flex-col items-center gap-4">
          <div className="w-12 h-12 rounded-[10px] bg-[var(--brand-surface-light)] border border-[var(--brand-border)] flex items-center justify-center">
            <FileText className="w-6 h-6 text-[var(--brand-primary)]" />
          </div>
          <div className="max-w-[460px]">
            <h2 className="text-section-heading">No archival documents uploaded yet</h2>
            <p className="text-body text-[var(--text-secondary)] mt-2">
              Upload a Siri Bhoovalaya PDF scan or high-resolution page photograph to preserve
              the original artifact, render pages, detect Cakra matrices, and segment cells for review.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setUploadOpen(true)}
            className="btn-accent mt-2"
          >
            <Upload className="w-4 h-4" />
            Upload First Document
          </button>
        </div>
      ) : (
        <>
          <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {metricCards.map((m) => {
              const Icon = m.icon;
              return (
                <div
                  key={m.label}
                  className="panel-surface flex flex-col justify-between gap-3"
                >
                  <div className="flex items-center justify-between text-[var(--text-secondary)]">
                    <span className="text-[12px] font-medium">{m.label}</span>
                    <Icon className="w-4 h-4 text-[var(--brand-primary)]" />
                  </div>
                  <div className="text-[26px] font-semibold font-mono-tech text-[var(--text-primary)] leading-none">
                    {m.value.toLocaleString()}
                  </div>
                </div>
              );
            })}
          </section>

          <section className="panel-surface flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <h2 className="text-section-heading">Recent Processing Activity</h2>
              <Link
                href="/processing-history"
                className="text-[12px] font-medium text-[var(--brand-primary)] hover:underline inline-flex items-center gap-1"
              >
                View all jobs
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>

            {stats && stats.recent_activity.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--border-neutral)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                      <th className="py-2 pr-4">Document</th>
                      <th className="py-2 pr-4">Operation</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2 text-right">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-neutral)] text-[13px]">
                    {stats.recent_activity.map((item) => (
                      <tr key={item.id}>
                        <td className="py-3 pr-4 font-medium">
                          <Link
                            href={`/documents/${item.reference_id}`}
                            className="text-[var(--brand-text-deep)] hover:underline"
                          >
                            {item.title}
                          </Link>
                        </td>
                        <td className="py-3 pr-4 font-mono-tech text-[12px] text-[var(--text-secondary)]">
                          {item.kind}
                        </td>
                        <td className="py-3 pr-4">
                          <StatusBadge status={item.status} compact />
                        </td>
                        <td className="py-3 text-right font-mono-tech text-[12px] text-[var(--text-secondary)]">
                          {new Date(item.timestamp).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-secondary-ui">No recent jobs recorded.</p>
            )}
          </section>
        </>
      )}

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        projects={projects}
        onUploaded={load}
      />
    </div>
  );
}

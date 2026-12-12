"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, RotateCw, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import type { ProcessingJob } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function ProcessingHistoryPage() {
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listJobs({ status: statusFilter || undefined });
      setJobs(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load processing history.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const handleRetry = async (jobId: string) => {
    try {
      await api.retryJob(jobId);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed.");
    }
  };

  const handleCancel = async (jobId: string) => {
    try {
      await api.cancelJob(jobId);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancellation failed.");
    }
  };

  return (
    <div className="flex flex-col gap-[28px]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Processing History</h1>
          <p className="text-secondary-ui mt-1">
            Persistent background worker audit log with state transitions, durations, retries, and error diagnostics.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            className="input-standard !w-[180px]"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All statuses</option>
            <option value="COMPLETED">Completed</option>
            <option value="PENDING_REVIEW">Pending Review</option>
            <option value="FAILED">Failed</option>
            <option value="CANCELLED">Cancelled</option>
          </select>
          <button type="button" onClick={load} className="btn-secondary">
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="panel-compact border-[var(--accent-primary)] bg-[var(--accent-surface-light)] text-[var(--accent-hover)] text-[13px]">
          {error}
        </div>
      )}

      <div className="panel-surface p-0 overflow-hidden">
        {loading ? (
          <div className="p-6 text-[var(--text-secondary)]">Loading jobs…</div>
        ) : jobs.length === 0 ? (
          <div className="p-10 text-center text-[var(--text-secondary)]">
            No processing jobs recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  <th className="py-3 px-4">Document</th>
                  <th className="py-3 px-4">Operation</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Duration</th>
                  <th className="py-3 px-4">Retries</th>
                  <th className="py-3 px-4">Started / Completed</th>
                  <th className="py-3 px-4">Error Details</th>
                  <th className="py-3 px-4 text-right">Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-neutral)] text-[12px]">
                {jobs.map((job) => (
                  <tr key={job.id} className="align-top">
                    <td className="py-3 px-4 font-medium">
                      <Link
                        href={`/documents/${job.artifact_id}`}
                        className="text-[var(--brand-text-deep)] hover:underline"
                      >
                        {job.artifact_filename || job.artifact_id.slice(0, 8)}
                      </Link>
                    </td>
                    <td className="py-3 px-4 font-mono-tech text-[var(--text-secondary)]">
                      {job.operation}
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge status={job.status} compact />
                    </td>
                    <td className="py-3 px-4 font-mono-tech">
                      {job.duration_seconds !== null && job.duration_seconds !== undefined
                        ? `${job.duration_seconds}s`
                        : "—"}
                    </td>
                    <td className="py-3 px-4 font-mono-tech">{job.retry_count}</td>
                    <td className="py-3 px-4 font-mono-tech text-[11px] text-[var(--text-secondary)]">
                      <div>S: {job.started_at ? new Date(job.started_at).toLocaleString() : "—"}</div>
                      <div>C: {job.completed_at ? new Date(job.completed_at).toLocaleString() : "—"}</div>
                    </td>
                    <td className="py-3 px-4 max-w-[260px] text-[var(--accent-hover)] break-words">
                      {job.error_details || "—"}
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="inline-flex gap-1.5">
                        {["FAILED", "CANCELLED", "PARTIALLY_COMPLETED"].includes(job.status) && (
                          <button
                            type="button"
                            onClick={() => handleRetry(job.id)}
                            className="btn-secondary btn-compact"
                          >
                            <RotateCw className="w-3.5 h-3.5" />
                            Retry
                          </button>
                        )}
                        {!["COMPLETED", "FAILED", "CANCELLED", "PENDING_REVIEW"].includes(
                          job.status
                        ) && (
                          <button
                            type="button"
                            onClick={() => handleCancel(job.id)}
                            className="btn-secondary btn-compact text-[var(--accent-hover)]"
                          >
                            <XCircle className="w-3.5 h-3.5" />
                            Cancel
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

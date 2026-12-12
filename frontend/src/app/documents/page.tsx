"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Upload, Search, Trash2, Eye, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import type { Artifact, Project } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { UploadModal } from "@/components/UploadModal";

export default function DocumentsPage() {
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [arts, pr] = await Promise.all([
        api.listArtifacts({
          search: search.trim() || undefined,
          status: statusFilter || undefined,
        }),
        api.listProjects(),
      ]);
      setArtifacts(arts.items);
      setProjects(pr.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const handleDelete = async (id: string, filename: string) => {
    if (!window.confirm(`Delete artifact "${filename}" and its derived records?`)) {
      return;
    }
    try {
      await api.deleteArtifact(id);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document.");
    }
  };

  return (
    <div className="flex flex-col gap-[28px]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Source Documents</h1>
          <p className="text-secondary-ui mt-1">
            Immutable archival originals with SHA-256 checksums, page inventories, and digitization status.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button type="button" onClick={load} className="btn-secondary">
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setUploadOpen(true)}
            className="btn-accent"
          >
            <Upload className="w-4 h-4" />
            Upload Document
          </button>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="panel-compact flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-[var(--text-secondary)] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            className="input-standard !pl-9"
            placeholder="Search by filename, edition, or SHA-256…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="w-[200px]">
          <select
            className="input-standard"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All statuses</option>
            <option value="UPLOADED">Uploaded</option>
            <option value="RENDERING">Rendering</option>
            <option value="PENDING_REVIEW">Pending Review</option>
            <option value="COMPLETED">Completed</option>
            <option value="FAILED">Failed</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="panel-compact border-[var(--accent-primary)] bg-[var(--accent-surface-light)] text-[var(--accent-hover)] text-[13px]">
          {error}
        </div>
      )}

      <div className="panel-surface p-0 overflow-hidden">
        {loading ? (
          <div className="p-6 text-[var(--text-secondary)]">Loading documents…</div>
        ) : artifacts.length === 0 ? (
          <div className="p-10 text-center flex flex-col items-center gap-3">
            <p className="text-body text-[var(--text-secondary)]">
              No matching documents found.
            </p>
            <button
              type="button"
              onClick={() => setUploadOpen(true)}
              className="btn-accent"
            >
              <Upload className="w-4 h-4" />
              Upload Document
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[var(--bg-surface-secondary)] border-b border-[var(--border-neutral)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  <th className="py-3 px-4">Filename & Edition</th>
                  <th className="py-3 px-4">MIME / Size</th>
                  <th className="py-3 px-4">SHA-256</th>
                  <th className="py-3 px-4">Pages</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-neutral)] text-[13px]">
                {artifacts.map((art) => (
                  <tr key={art.id} className="hover:bg-[var(--bg-page)]/60">
                    <td className="py-3 px-4">
                      <Link
                        href={`/documents/${art.id}`}
                        className="font-medium text-[var(--brand-text-deep)] hover:underline block"
                      >
                        {art.filename}
                      </Link>
                      {art.source_edition && (
                        <span className="text-[11px] text-[var(--text-secondary)]">
                          {art.source_edition}
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 font-mono-tech text-[12px] text-[var(--text-secondary)]">
                      <div>{art.mime_type}</div>
                      <div>{(art.file_size / 1024).toFixed(1)} KB</div>
                    </td>
                    <td className="py-3 px-4 font-mono-tech text-[11px] text-[var(--text-secondary)]">
                      {art.sha256.slice(0, 14)}…
                    </td>
                    <td className="py-3 px-4 font-mono-tech">{art.page_count}</td>
                    <td className="py-3 px-4">
                      <StatusBadge status={art.status} compact />
                    </td>
                    <td className="py-3 px-4 text-right">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          href={`/documents/${art.id}`}
                          className="btn-secondary btn-compact"
                        >
                          <Eye className="w-3.5 h-3.5" />
                          Inspect
                        </Link>
                        <button
                          type="button"
                          onClick={() => handleDelete(art.id, art.filename)}
                          className="btn-secondary btn-compact !px-2 text-[var(--accent-hover)]"
                          title="Delete document"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        projects={projects}
        onUploaded={load}
      />
    </div>
  );
}

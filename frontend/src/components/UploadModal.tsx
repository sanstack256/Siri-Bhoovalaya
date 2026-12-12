"use client";

import React, { useRef, useState } from "react";
import { Upload, X, FileText, AlertTriangle } from "lucide-react";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

interface UploadModalProps {
  open: boolean;
  onClose: () => void;
  projects: Project[];
  onUploaded: () => void;
}

export function UploadModal({
  open,
  onClose,
  projects,
  onUploaded,
}: UploadModalProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [projectId, setProjectId] = useState<string>(projects[0]?.id || "");
  const [sourceEdition, setSourceEdition] = useState("");
  const [sourceNotes, setSourceNotes] = useState("");
  const [dpi, setDpi] = useState<number>(300);
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const f = e.dataTransfer.files?.[0];
    if (f) {
      setFile(f);
      setError(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Please select a PDF, JPEG, PNG, or TIFF document.");
      return;
    }
    setUploading(true);
    setProgress(0);
    setError(null);
    try {
      await api.uploadArtifact(file, {
        projectId: projectId || projects[0]?.id || undefined,
        sourceEdition: sourceEdition.trim() || undefined,
        sourceNotes: sourceNotes.trim() || undefined,
        dpi,
        onProgress: setProgress,
      });
      setFile(null);
      setSourceEdition("");
      setSourceNotes("");
      onUploaded();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#252735]/40 p-4">
      <div className="bg-[var(--bg-surface)] border border-[var(--border-neutral)] rounded-[12px] w-full max-w-[560px] p-6 shadow-md">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-section-heading">Upload Archival Source</h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-[8px] hover:bg-[var(--bg-surface-secondary)]"
            aria-label="Close modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          {/* Drag-and-drop dropzone */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
            onClick={() => inputRef.current?.click()}
            className={`border border-dashed rounded-[10px] p-6 text-center cursor-pointer transition-colors ${
              dragActive
                ? "border-[var(--brand-primary)] bg-[var(--brand-surface-light)]"
                : "border-[var(--border-neutral)] bg-[var(--bg-page)] hover:border-[var(--brand-supporting)]"
            }`}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) {
                  setFile(f);
                  setError(null);
                }
              }}
            />
            {file ? (
              <div className="flex items-center justify-center gap-3">
                <FileText className="w-5 h-5 text-[var(--brand-primary)]" />
                <div className="text-left">
                  <div className="text-[14px] font-medium text-[var(--text-primary)]">
                    {file.name}
                  </div>
                  <div className="text-[12px] text-[var(--text-secondary)] font-mono-tech">
                    {(file.size / 1024).toFixed(1)} KB
                  </div>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-2">
                <Upload className="w-6 h-6 text-[var(--brand-primary)]" />
                <div className="text-[14px] font-medium">
                  Drop a manuscript scan or click to browse
                </div>
                <div className="text-[12px] text-[var(--text-secondary)]">
                  Supported: PDF, JPG, JPEG, PNG, TIFF (validated by file signature)
                </div>
              </div>
            )}
          </div>

          {projects.length > 0 && (
            <div>
              <label className="block text-[12px] font-medium text-[var(--text-secondary)] mb-1">
                Project Collection
              </label>
              <select
                className="input-standard"
                value={projectId || projects[0].id}
                onChange={(e) => setProjectId(e.target.value)}
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-[12px] font-medium text-[var(--text-secondary)] mb-1">
                Source Edition (optional)
              </label>
              <input
                type="text"
                className="input-standard"
                placeholder="e.g. 1953 Printed Edition"
                value={sourceEdition}
                onChange={(e) => setSourceEdition(e.target.value)}
              />
            </div>
            <div>
              <label className="block text-[12px] font-medium text-[var(--text-secondary)] mb-1">
                PDF Render DPI
              </label>
              <select
                className="input-standard font-mono-tech"
                value={dpi}
                onChange={(e) => setDpi(Number(e.target.value))}
              >
                <option value={200}>200 DPI (Fast)</option>
                <option value={300}>300 DPI (Standard Default)</option>
                <option value={400}>400 DPI (High Detail)</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[var(--text-secondary)] mb-1">
              Archival Provenance Notes (optional)
            </label>
            <textarea
              rows={2}
              className="w-full rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] px-3 py-2 text-[14px] outline-none focus:border-[var(--brand-primary)]"
              placeholder="Volume, folio, archival repository, or scan condition notes"
              value={sourceNotes}
              onChange={(e) => setSourceNotes(e.target.value)}
            />
          </div>

          {uploading && (
            <div className="flex flex-col gap-1">
              <div className="flex justify-between text-[12px] text-[var(--text-secondary)]">
                <span>Uploading and preserving original artifact…</span>
                <span className="font-mono-tech">{progress}%</span>
              </div>
              <div className="h-2 rounded-full bg-[var(--bg-surface-secondary)] overflow-hidden">
                <div
                  className="h-full bg-[var(--brand-primary)] transition-all"
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          {error && (
            <div className="p-3 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[var(--accent-hover)] text-[12px] flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="btn-secondary"
              disabled={uploading}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn-accent"
              disabled={uploading || !file}
            >
              <Upload className="w-4 h-4" />
              {uploading ? "Uploading…" : "Upload & Digitize"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

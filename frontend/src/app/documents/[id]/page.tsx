"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, ChevronLeft, ChevronRight, RefreshCw, Grid3X3 } from "lucide-react";
import { api } from "@/lib/api";
import type { Artifact, Page } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";
import { ImageViewport } from "@/components/ImageViewport";

export default function DocumentViewerPage() {
  const params = useParams<{ id: string }>();
  const artifactId = params?.id;

  const [artifact, setArtifact] = useState<Artifact | null>(null);
  const [pages, setPages] = useState<Page[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reprocessing, setReprocessing] = useState(false);

  const load = useCallback(async () => {
    if (!artifactId) return;
    setLoading(true);
    setError(null);
    try {
      const [art, pg] = await Promise.all([
        api.getArtifact(artifactId),
        api.listArtifactPages(artifactId),
      ]);
      setArtifact(art);
      setPages(pg.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load document.");
    } finally {
      setLoading(false);
    }
  }, [artifactId]);

  useEffect(() => {
    load();
  }, [load]);

  const activePage = pages[selectedIdx] || null;

  const handleRedigitizePage = async () => {
    if (!activePage) return;
    setReprocessing(true);
    try {
      await api.digitisePage(activePage.id);
      setTimeout(load, 1200);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue page digitization.");
    } finally {
      setReprocessing(false);
    }
  };

  if (loading) {
    return <div className="panel-surface text-[var(--text-secondary)]">Loading document viewer…</div>;
  }

  if (error || !artifact) {
    return (
      <div className="panel-surface flex flex-col gap-3">
        <p className="text-[var(--accent-hover)]">{error || "Document not found."}</p>
        <Link href="/documents" className="btn-secondary w-fit">
          <ArrowLeft className="w-4 h-4" />
          Back to Documents
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link href="/documents" className="btn-secondary btn-compact">
            <ArrowLeft className="w-3.5 h-3.5" />
            Documents
          </Link>
          <div>
            <h1 className="text-section-heading">{artifact.filename}</h1>
            <div className="text-metadata font-mono-tech">
              SHA-256: {artifact.sha256.slice(0, 20)}… · {artifact.page_count} page(s)
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={artifact.status} />
          {activePage && (
            <button
              type="button"
              disabled={reprocessing}
              onClick={handleRedigitizePage}
              className="btn-secondary btn-compact"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Re-digitize Page
            </button>
          )}
        </div>
      </div>

      {pages.length === 0 ? (
        <div className="panel-surface text-[var(--text-secondary)]">
          Pages are being rendered from the source file. Refresh in a few seconds.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-[200px_1fr] gap-4">
          {/* Page Thumbnails Rail */}
          <div className="panel-compact flex lg:flex-col gap-2 overflow-auto max-h-[600px]">
            {pages.map((p, idx) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                className={`p-2 rounded-[8px] border text-left flex flex-col gap-1.5 shrink-0 w-[130px] lg:w-full ${
                  idx === selectedIdx
                    ? "border-[var(--brand-primary)] bg-[var(--brand-surface-light)]"
                    : "border-[var(--border-neutral)] bg-[var(--bg-page)] hover:border-[var(--brand-supporting)]"
                }`}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={api.pageImageUrl(p.id, "thumbnail")}
                  alt={`Page ${p.page_number}`}
                  className="w-full h-[96px] object-contain bg-white rounded-[4px] border border-[var(--border-neutral)]"
                />
                <div className="flex items-center justify-between text-[11px] font-mono-tech">
                  <span>Page {p.page_number}</span>
                  <span>{p.matrix_ids.length}M</span>
                </div>
              </button>
            ))}
          </div>

          {/* Main Page Viewer */}
          {activePage && (
            <div className="flex flex-col gap-4 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={selectedIdx === 0}
                    onClick={() => setSelectedIdx((i) => Math.max(0, i - 1))}
                    className="btn-secondary btn-compact"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                    Prev
                  </button>
                  <span className="text-[12px] font-mono-tech">
                    Page {activePage.page_number} of {pages.length}
                  </span>
                  <button
                    type="button"
                    disabled={selectedIdx >= pages.length - 1}
                    onClick={() => setSelectedIdx((i) => Math.min(pages.length - 1, i + 1))}
                    className="btn-secondary btn-compact"
                  >
                    Next
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="flex items-center gap-2">
                  <StatusBadge status={activePage.page_category} compact />
                  {activePage.matrix_ids.map((mId, i) => (
                    <Link
                      key={mId}
                      href={`/matrix-explorer?matrixId=${mId}`}
                      className="btn-primary btn-compact"
                    >
                      <Grid3X3 className="w-3.5 h-3.5" />
                      Open Matrix {activePage.matrix_ids.length > 1 ? i + 1 : ""}
                    </Link>
                  ))}
                </div>
              </div>

              <ImageViewport
                originalUrl={api.pageImageUrl(activePage.id, "original")}
                processedUrl={
                  activePage.processed_uri
                    ? api.pageImageUrl(activePage.id, "processed")
                    : null
                }
                width={activePage.width}
                height={activePage.height}
                regions={activePage.regions}
                title={`Page ${activePage.page_number} (${activePage.width}×${activePage.height}px)`}
              />

              {/* Quality & Detected Regions Metadata */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="panel-compact">
                  <h3 className="text-subheading mb-2">
                    Detected Regions ({activePage.regions.length})
                  </h3>
                  {activePage.regions.length === 0 ? (
                    <p className="text-secondary-ui">No artifact regions detected on this page.</p>
                  ) : (
                    <ul className="divide-y divide-[var(--border-neutral)] text-[12px]">
                      {activePage.regions.map((r) => (
                        <li key={r.id} className="py-2 flex items-center justify-between">
                          <span className="font-medium">{r.region_type.replace(/_/g, " ")}</span>
                          <span className="font-mono-tech text-[var(--text-secondary)]">
                            conf {Math.round(r.confidence * 100)}%
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="panel-compact">
                  <h3 className="text-subheading mb-2">Image Quality Diagnostics</h3>
                  {activePage.quality_json ? (
                    <div className="grid grid-cols-2 gap-2 text-[12px] font-mono-tech">
                      <div>Blur var: {String(activePage.quality_json.blur_laplacian_variance ?? "—")}</div>
                      <div>Skew: {String(activePage.quality_json.skew_angle_deg ?? 0)}°</div>
                      <div>Illum std: {String(activePage.quality_json.illumination_std ?? "—")}</div>
                      <div>Contrast: {String(activePage.quality_json.contrast_span ?? "—")}</div>
                    </div>
                  ) : (
                    <p className="text-secondary-ui">Quality diagnostics pending.</p>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

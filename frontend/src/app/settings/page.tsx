"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Plus, RefreshCw, Server } from "lucide-react";
import { api } from "@/lib/api";
import type { HealthResponse, Project } from "@/lib/types";
import { StatusBadge } from "@/components/StatusBadge";

export default function SettingsPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectName, setProjectName] = useState("");
  const [projectDesc, setProjectDesc] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [h, p] = await Promise.all([
        api.getHealthDependencies(),
        api.listProjects(),
      ]);
      setHealth(h);
      setProjects(p.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system settings.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectName.trim()) return;
    setCreating(true);
    setError(null);
    try {
      await api.createProject({
        name: projectName.trim(),
        description: projectDesc.trim() || undefined,
      });
      setProjectName("");
      setProjectDesc("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="flex flex-col gap-[28px]">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-main-heading">Platform Settings & Infrastructure</h1>
          <p className="text-secondary-ui mt-1">
            Live dependency telemetry for PostgreSQL, FalkorDB, Redis, MinIO, and OCR engines, plus archival project management.
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary">
          <RefreshCw className="w-4 h-4" />
          Check Dependencies
        </button>
      </div>

      {error && (
        <div className="panel-compact border-[var(--accent-primary)] bg-[var(--accent-surface-light)] text-[var(--accent-hover)] text-[13px]">
          {error}
        </div>
      )}

      {/* Infrastructure Health */}
      <section className="panel-surface flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <h2 className="text-section-heading flex items-center gap-2">
            <Server className="w-5 h-5 text-[var(--brand-primary)]" />
            Service Dependencies
          </h2>
          {health && <StatusBadge status={health.status} />}
        </div>

        {health ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {health.dependencies.map((dep) => (
              <div
                key={dep.name}
                className="panel-compact flex flex-col gap-2 bg-[var(--bg-page)]"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[14px] uppercase tracking-wide">
                    {dep.name}
                  </span>
                  <StatusBadge status={dep.status} compact />
                </div>
                <div className="text-[12px] font-mono-tech text-[var(--text-secondary)]">
                  Latency: {dep.latency_ms} ms
                </div>
                {dep.details && (
                  <pre className="text-[11px] font-mono-tech text-[var(--text-secondary)] bg-[var(--bg-surface)] p-2 rounded-[6px] border border-[var(--border-neutral)] overflow-auto">
                    {JSON.stringify(dep.details, null, 2)}
                  </pre>
                )}
                {dep.error && (
                  <div className="text-[12px] text-[var(--accent-hover)]">{dep.error}</div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p className="text-secondary-ui">Checking service connectivity…</p>
        )}
      </section>

      {/* Research Projects */}
      <section className="panel-surface flex flex-col gap-4">
        <h2 className="text-section-heading">Archival Projects</h2>

        <form onSubmit={handleCreateProject} className="grid grid-cols-1 md:grid-cols-[1fr_1fr_auto] gap-3">
          <input
            type="text"
            className="input-standard"
            placeholder="New project name (e.g. Shravanabelagola Edition)"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            required
          />
          <input
            type="text"
            className="input-standard"
            placeholder="Optional description"
            value={projectDesc}
            onChange={(e) => setProjectDesc(e.target.value)}
          />
          <button type="submit" disabled={creating} className="btn-primary">
            <Plus className="w-4 h-4" />
            Create Project
          </button>
        </form>

        <div className="divide-y divide-[var(--border-neutral)] border border-[var(--border-neutral)] rounded-[8px]">
          {projects.length === 0 ? (
            <div className="p-4 text-secondary-ui">No projects created yet.</div>
          ) : (
            projects.map((p) => (
              <div
                key={p.id}
                className="p-3.5 flex flex-wrap items-center justify-between gap-2"
              >
                <div>
                  <div className="font-medium text-[14px]">{p.name}</div>
                  {p.description && (
                    <div className="text-[12px] text-[var(--text-secondary)]">
                      {p.description}
                    </div>
                  )}
                </div>
                <div className="text-[12px] font-mono-tech text-[var(--text-secondary)]">
                  {p.artifact_count} document(s) · {p.id.slice(0, 8)}
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}

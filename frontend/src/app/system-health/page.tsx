"use client";

import React, { useEffect, useState } from "react";
import {
  Activity,
  Database,
  ShieldAlert,
  CheckCircle2,
  RefreshCw,
  Gauge,
  ClipboardCheck,
  AlertTriangle,
} from "lucide-react";
import { stage5Api } from "@/lib/stage5Api";

export default function SystemHealthPage() {
  const [dashboard, setDashboard] = useState<Record<string, unknown> | null>(null);
  const [quality, setQuality] = useState<Record<string, unknown> | null>(null);
  const [evaluation, setEvaluation] = useState<Record<string, unknown> | null>(null);
  const [benchmark, setBenchmark] = useState<Record<string, unknown> | null>(null);
  const [rebuilding, setRebuilding] = useState(false);
  const [benchRunning, setBenchRunning] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadAll() {
    setError(null);
    try {
      const [dash, dq, ev] = await Promise.all([
        stage5Api.getOpsDashboard(),
        stage5Api.getDataQuality(),
        stage5Api.runEvaluation(),
      ]);
      setDashboard(dash);
      setQuality(dq);
      setEvaluation(ev);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system health telemetry.");
    }
  }

  async function handleRebuildGraph() {
    setRebuilding(true);
    setActionMsg(null);
    try {
      const res = await stage5Api.rebuildFalkorDB(false);
      setActionMsg(`FalkorDB rebuilt/reconciled from PostgreSQL in ${String(res.elapsed_ms)} ms.`);
      await loadAll();
    } catch (err) {
      setActionMsg(err instanceof Error ? err.message : "Graph rebuild failed.");
    } finally {
      setRebuilding(false);
    }
  }

  async function handleRunBenchmark() {
    setBenchRunning(true);
    try {
      const res = await stage5Api.runBenchmark(10);
      setBenchmark(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark failed.");
    } finally {
      setBenchRunning(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  const alertsObj = (dashboard?.alerts || null) as Record<string, unknown> | null;
  const activeAlerts = ((alertsObj?.active_alerts || []) as Array<Record<string, unknown>>);
  const depsMs = (alertsObj?.dependencies_ms || {}) as Record<string, number>;
  const metrics = (dashboard?.metrics || {}) as Record<string, unknown>;
  const falkor = (dashboard?.falkordb || {}) as Record<string, unknown>;
  const cache = (dashboard?.cache || {}) as Record<string, unknown>;
  const dqIssues = ((quality?.actionable_issues || []) as Array<Record<string, unknown>>);
  const nodeCounts = (falkor.node_counts_by_label || {}) as Record<string, number>;
  const relCounts = (falkor.relationship_counts_by_type || {}) as Record<string, number>;
  const outbox = (falkor.outbox || {}) as Record<string, unknown>;
  const integrity = (falkor.integrity_checks || {}) as Record<string, unknown>;

  return (
    <div className="space-y-[28px]">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-[26px] font-semibold text-[var(--text-primary)] tracking-tight">
            System Health, FalkorDB Hardening & Data Quality
          </h1>
          <p className="text-[14px] text-[var(--text-secondary)] mt-1">
            Live operational telemetry across PostgreSQL, FalkorDB v4, Redis, MinIO, Intelligence Fabric cache,
            5-domain data quality audits, and cold-vs-warm performance benchmarks.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <a
            href={stage5Api.prometheusMetricsUrl()}
            target="_blank"
            rel="noreferrer"
            className="h-[40px] px-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[13px] font-mono-tech flex items-center"
          >
            Prometheus Metrics
          </a>
          <button
            type="button"
            onClick={loadAll}
            className="h-[40px] px-3 rounded-[8px] border border-[var(--border-neutral)] bg-[var(--bg-surface)] text-[14px] font-medium flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" /> Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-[var(--accent-primary)]" />
          <span>{error}</span>
        </div>
      )}

      {/* Alerts & Dependency Latencies */}
      <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-[19px] font-semibold flex items-center gap-2">
            <Activity className="w-5 h-5 text-[var(--brand-primary)]" />
            Operational Status: {String(alertsObj?.status || "LOADING")}
          </h2>
          <div className="text-[12px] font-mono-tech text-[var(--text-secondary)]">
            Requests: {String(metrics.total_requests ?? 0)} · P50: {String(metrics.overall_p50_ms ?? "n/a")} ms · P95:{" "}
            {String(metrics.overall_p95_ms ?? "n/a")} ms · 5xx: {String(metrics.error_5xx ?? 0)}
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Object.entries(depsMs).map(([name, ms]) => (
            <div key={name} className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
              <div className="text-[11px] uppercase font-semibold text-[var(--text-secondary)]">{name}</div>
              <div className="text-[16px] font-mono-tech font-semibold text-[var(--brand-text-deep)] mt-0.5">
                {ms} ms
              </div>
            </div>
          ))}
        </div>

        {activeAlerts.length === 0 ? (
          <div className="text-[13px] text-[var(--brand-text-deep)] flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-[var(--brand-primary)]" />
            Zero active operational alerts. All mandatory services healthy.
          </div>
        ) : (
          <div className="space-y-2">
            {activeAlerts.map((a, i) => (
              <div
                key={i}
                className="p-3 rounded-[8px] bg-[var(--accent-surface-light)] border border-[var(--accent-border)] text-[13px] flex items-center gap-2"
              >
                <ShieldAlert className="w-4 h-4 text-[var(--accent-primary)] shrink-0" />
                <span className="font-mono-tech text-[12px] font-semibold">[{String(a.severity)}] {String(a.code)}:</span>
                <span>{String(a.message)}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* FalkorDB Graph Health & Rebuild */}
      <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[19px] font-semibold flex items-center gap-2">
              <Database className="w-5 h-5 text-[var(--brand-primary)]" />
              FalkorDB Graph Health Dashboard (Schema v{String(falkor.schema_version ?? "?")})
            </h2>
            <div className="text-[12px] font-mono-tech text-[var(--text-secondary)] mt-0.5">
              Graph: {String(falkor.graph_name || "")} · Nodes: {String(falkor.total_nodes ?? 0)} · Edges:{" "}
              {String(falkor.total_relationships ?? 0)} · Indexes: {String(falkor.indexes_count ?? 0)} · Outbox Pending:{" "}
              {String(outbox.pending ?? 0)} / Failed: {String(outbox.failed ?? 0)} / Synced: {String(outbox.synced ?? 0)}
            </div>
          </div>
          <button
            type="button"
            onClick={handleRebuildGraph}
            disabled={rebuilding}
            className="h-[36px] px-4 rounded-[8px] bg-[var(--brand-primary)] text-white text-[13px] font-medium disabled:opacity-50"
          >
            {rebuilding ? "Rebuilding..." : "Rebuild & Reconcile from PostgreSQL"}
          </button>
        </div>
        {actionMsg && <div className="text-[12px] text-[var(--brand-text-deep)] font-mono-tech">{actionMsg}</div>}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
            <div className="text-[12px] font-semibold mb-2">Nodes by Label</div>
            <div className="space-y-1 text-[12px] font-mono-tech">
              {Object.entries(nodeCounts).map(([k, v]) => (
                <div key={k} className="flex justify-between">
                  <span>{k}</span>
                  <span>{v}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
            <div className="text-[12px] font-semibold mb-2">Relationships by Type</div>
            <div className="space-y-1 text-[12px] font-mono-tech">
              {Object.entries(relCounts).map(([k, v]) => (
                <div key={k} className="flex justify-between">
                  <span>{k}</span>
                  <span>{v}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] space-y-2">
            <div className="text-[12px] font-semibold">Integrity & Cache Telemetry</div>
            <div className="text-[12px] font-mono-tech space-y-1">
              <div>Duplicate ID groups: {String(integrity.duplicate_id_groups ?? 0)}</div>
              <div>Orphan nodes: {String(integrity.orphan_nodes_excluding_meta ?? 0)}</div>
              <div>Cache hits / misses: {String(cache.total_hits ?? 0)} / {String(cache.total_misses ?? 0)}</div>
              <div>Hit ratio: {String(cache.overall_hit_ratio ?? "n/a")}</div>
            </div>
          </div>
        </div>
      </section>

      {/* 5-Domain Data Quality Audit */}
      <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-3">
        <h2 className="text-[19px] font-semibold flex items-center gap-2">
          <ClipboardCheck className="w-5 h-5 text-[var(--brand-primary)]" />
          Data Quality & Research Integrity Audit ({dqIssues.length} actionable items)
        </h2>
        <div className="space-y-2">
          {dqIssues.map((iss, idx) => (
            <div
              key={idx}
              className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)] flex flex-wrap items-center justify-between gap-2 text-[13px]"
            >
              <div>
                <span className="font-mono-tech text-[11px] font-semibold text-[var(--brand-text-deep)] mr-2">
                  [{String(iss.domain)}] {String(iss.code)} (count={String(iss.count)})
                </span>
                <span>{String(iss.action)}</span>
              </div>
              <span className="px-2 py-0.5 rounded text-[11px] font-mono-tech border border-[var(--border-neutral)] bg-[var(--bg-surface)]">
                {String(iss.severity)}
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Gold Dataset Evaluation & Cold-vs-Warm Benchmarks */}
      <section className="p-[20px] rounded-[10px] bg-[var(--bg-surface)] border border-[var(--border-neutral)] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[19px] font-semibold flex items-center gap-2">
            <Gauge className="w-5 h-5 text-[var(--brand-primary)]" />
            Gold Evaluation & Cold-vs-Warm Performance Benchmark
          </h2>
          <button
            type="button"
            onClick={handleRunBenchmark}
            disabled={benchRunning}
            className="h-[36px] px-4 rounded-[8px] bg-[var(--accent-primary)] hover:bg-[var(--accent-hover)] text-white text-[13px] font-medium disabled:opacity-50"
          >
            {benchRunning ? "Benchmarking..." : "Run Cold vs Warm Benchmark (10 iters)"}
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
            <div className="text-[12px] font-semibold mb-2">Live Gold Dataset Evaluation Metrics</div>
            <pre className="text-[11px] font-mono-tech overflow-x-auto whitespace-pre-wrap">
              {JSON.stringify(evaluation || {}, null, 2)}
            </pre>
          </div>
          <div className="p-3 rounded-[8px] bg-[var(--bg-surface-secondary)] border border-[var(--border-neutral)]">
            <div className="text-[12px] font-semibold mb-2">Cold vs Warm Cache Benchmark Results</div>
            <pre className="text-[11px] font-mono-tech overflow-x-auto whitespace-pre-wrap">
              {benchmark ? JSON.stringify(benchmark, null, 2) : "Click 'Run Cold vs Warm Benchmark' to measure live P50/P95 latency."}
            </pre>
          </div>
        </div>
      </section>
    </div>
  );
}

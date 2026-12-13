import { API_BASE } from "./api";

async function s5Req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { ...init, cache: "no-store" });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const b = await res.json();
      if (b?.detail) msg = String(b.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const stage5Api = {
  getOpsDashboard: () => s5Req<Record<string, unknown>>("/ops/dashboard"),
  getDataQuality: () => s5Req<Record<string, unknown>>("/ops/data-quality"),
  rebuildFalkorDB: (clearFirst = false) =>
    s5Req<Record<string, unknown>>("/ops/falkordb/rebuild", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clear_first: clearFirst }),
    }),
  runEvaluation: () => s5Req<Record<string, unknown>>("/evaluation/run"),
  runBenchmark: (iterations = 10) =>
    s5Req<Record<string, unknown>>(`/evaluation/benchmark?iterations=${iterations}`),
  getWorkflowProvenance: (workflowId: string) =>
    s5Req<Record<string, unknown>>(`/fabric/provenance/${workflowId}`),
  reportExportUrl: (workflowId: string, format: "html" | "pdf" | "json", version?: number) => {
    const q = new URLSearchParams({ format });
    if (version) q.set("version", String(version));
    return `${API_BASE}/research/workflows/${workflowId}/report/export?${q.toString()}`;
  },
  prometheusMetricsUrl: () => `${API_BASE}/ops/metrics?format=prometheus`,
  listFabricMemory: (params?: { matrix_version_id?: string; include_invalidated?: boolean }) => {
    const q = new URLSearchParams();
    if (params?.matrix_version_id) q.set("matrix_version_id", params.matrix_version_id);
    if (params?.include_invalidated) q.set("include_invalidated", "true");
    return s5Req<{ items: Array<Record<string, unknown>>; total: number }>(
      `/fabric/memory?${q.toString()}`
    );
  },
};

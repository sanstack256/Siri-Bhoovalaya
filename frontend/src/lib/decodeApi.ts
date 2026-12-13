import { API_BASE } from "./api";

async function dReq<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const b = await res.json();
      if (b?.detail) msg = String(b.detail);
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const decodeApi = {
  getSpecifications: () =>
    dReq<{
      spec_version: string;
      established_count: number;
      unresolved_count: number;
      integrity_errors: string[];
      items: Array<Record<string, unknown>>;
    }>("/decode/specifications"),
  getNavamankaPartition: (rows = 27, cols = 27) =>
    dReq<{
      rows: number;
      columns: number;
      partition_status: string;
      submatrices: Array<Record<string, unknown>>;
    }>(`/decode/navamanka-partition?rows=${rows}&cols=${cols}`),

  listKeys: (params?: { keyKind?: string; matrixId?: string }) => {
    const q = new URLSearchParams();
    if (params?.keyKind) q.set("key_kind", params.keyKind);
    if (params?.matrixId) q.set("matrix_id", params.matrixId);
    const qs = q.toString();
    return dReq<{ items: Array<Record<string, unknown>>; total: number }>(
      `/keys${qs ? `?${qs}` : ""}`
    );
  },
  createKey: (payload: Record<string, unknown>) =>
    dReq<{ item: Record<string, unknown> }>("/keys", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  reviewKey: (keyId: string, reviewStatus: string) =>
    dReq<{ item: Record<string, unknown> }>(`/keys/${keyId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ review_status: reviewStatus, reviewed_by: "researcher" }),
    }),

  listPlugins: (includeTest = false) =>
    dReq<{ items: Array<Record<string, unknown>>; total: number }>(
      `/bandhas/plugins?include_test=${includeTest ? "true" : "false"}`
    ),
  listBandhas: (includeTest = false) =>
    dReq<{ items: Array<Record<string, unknown>>; total: number }>(
      `/bandhas?include_test=${includeTest ? "true" : "false"}`
    ),
  createBandha: (payload: Record<string, unknown>) =>
    dReq<{ item: Record<string, unknown> }>("/bandhas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  createBandhaVersion: (bandhaId: string, payload: Record<string, unknown>) =>
    dReq<{ item: Record<string, unknown> }>(`/bandhas/${bandhaId}/versions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listMappings: () =>
    dReq<{ items: Array<Record<string, unknown>>; total: number }>("/mappings"),
  listCompositionRules: () =>
    dReq<{ items: Array<Record<string, unknown>>; total: number }>("/composition-rules"),

  createPosition: (payload: Record<string, unknown>) =>
    dReq<{ item: Record<string, unknown> }>("/positions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getPositionInsights: (positionId: string, radius = 1) =>
    dReq<Record<string, unknown>>(`/positions/${positionId}/insights?radius=${radius}`),

  previewPath: (payload: Record<string, unknown>) =>
    dReq<Record<string, unknown>>("/decode/preview-path", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  createDecodeRun: (payload: Record<string, unknown>) =>
    dReq<{ item: Record<string, unknown> }>("/decode/runs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listDecodeRuns: (matrixVersionId?: string) => {
    const q = matrixVersionId ? `?matrix_version_id=${encodeURIComponent(matrixVersionId)}` : "";
    return dReq<{ items: Array<Record<string, unknown>>; total: number }>(`/decode/runs${q}`);
  },
  reproduceRun: (runId: string) =>
    dReq<Record<string, unknown>>(`/decode/runs/${runId}/reproduce`, { method: "POST" }),
  compareRuns: (runA: string, runB: string) =>
    dReq<Record<string, unknown>>(`/decode/runs/${runA}/compare?other_run_id=${encodeURIComponent(runB)}`),
};

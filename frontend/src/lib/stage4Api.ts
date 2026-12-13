import { API_BASE } from "./api";

async function s4Req<T>(path: string, init?: RequestInit): Promise<T> {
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
      // ignore non-json error body
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const stage4Api = {
  getSummary: () => s4Req<Record<string, number>>("/stage4/summary"),

  // Reference PDFs
  listReferenceDocuments: () =>
    s4Req<{ items: Array<Record<string, unknown>>; total: number }>("/reference-documents"),
  getReferenceDocument: (docId: string) =>
    s4Req<Record<string, unknown>>(`/reference-documents/${docId}`),
  ingestReferencePdf: (payload?: Record<string, unknown>) =>
    s4Req<Record<string, unknown>>("/reference-documents/ingest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  listReferencePages: (docId: string, classification?: string) => {
    const q = new URLSearchParams({ limit: "200" });
    if (classification) q.set("classification", classification);
    return s4Req<{ items: Array<Record<string, unknown>>; total: number }>(
      `/reference-documents/${docId}/pages?${q.toString()}`
    );
  },
  getReferencePage: (docId: string, pageId: string) =>
    s4Req<Record<string, unknown>>(`/reference-documents/${docId}/pages/${pageId}`),
  referencePageImageUrl: (
    docId: string,
    pageId: string,
    variant: "original" | "processed" | "thumbnail" | "overlay" = "processed"
  ) => `${API_BASE}/reference-documents/${docId}/pages/${pageId}/image?variant=${variant}`,
  getReferenceDocGraph: (docId: string) =>
    s4Req<Record<string, unknown>>(`/reference-documents/${docId}/graph`),

  // Matrix Exemplars
  listMatrixExemplars: (docId: string, layout?: string) => {
    const q = new URLSearchParams({ limit: "200" });
    if (layout) q.set("layout_classification", layout);
    return s4Req<{ items: Array<Record<string, unknown>>; total: number }>(
      `/reference-documents/${docId}/matrix-exemplars?${q.toString()}`
    );
  },
  getMatrixExemplar: (exemplarId: string) =>
    s4Req<Record<string, unknown>>(`/matrix-exemplars/${exemplarId}`),
  getMatrixExemplarFeatures: (exemplarId: string) =>
    s4Req<Record<string, unknown>>(`/matrix-exemplars/${exemplarId}/features`),
  matrixExemplarImageUrl: (
    exemplarId: string,
    variant: "original" | "crop" | "overlay" = "overlay"
  ) => `${API_BASE}/matrix-exemplars/${exemplarId}/image?variant=${variant}`,
  reviewMatrixExemplar: (exemplarId: string, payload: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/matrix-exemplars/${exemplarId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  // Poems
  listPoems: () =>
    s4Req<{ items: Array<Record<string, unknown>>; total: number }>("/poems"),
  digitisePoem: (refDocId: string) =>
    s4Req<Record<string, unknown>>(`/poems/digitise/${refDocId}`, { method: "POST" }),
  listPoemVerses: (poemId: string, reviewerStatus?: string) => {
    const q = new URLSearchParams({ limit: "300" });
    if (reviewerStatus) q.set("reviewer_status", reviewerStatus);
    return s4Req<{ items: Array<Record<string, unknown>>; total: number }>(
      `/poems/${poemId}/verses?${q.toString()}`
    );
  },
  getPoemVerse: (verseId: string) =>
    s4Req<{
      item: Record<string, unknown>;
      transcriptions: Array<Record<string, unknown>>;
    }>(`/poem-verses/${verseId}`),
  poemVerseImageUrl: (verseId: string) => `${API_BASE}/poem-verses/${verseId}/image`,
  reviewPoemVerse: (verseId: string, payload: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/poem-verses/${verseId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  searchPoems: (payload: Record<string, unknown>) =>
    s4Req<{
      query: string;
      exact_matches: Array<Record<string, unknown>>;
      near_and_partial_matches: Array<Record<string, unknown>>;
      total_verses_searched: number;
      generic_short_query_warning?: boolean;
      policy_note?: string;
    }>("/poems/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  // Models & Research Workflows
  getModelsStatus: () => s4Req<Record<string, unknown>>("/models/status"),
  probeModels: () => s4Req<Record<string, unknown>>("/models/probe", { method: "POST" }),
  listWorkflows: () =>
    s4Req<{ items: Array<Record<string, unknown>>; total: number }>("/research/workflows"),
  createWorkflow: (payload: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>("/research/workflows", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  pauseWorkflow: (workflowId: string, payload?: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/research/workflows/${workflowId}/pause`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  resumeWorkflow: (workflowId: string, payload?: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/research/workflows/${workflowId}/resume`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  retryWorkflow: (workflowId: string, payload?: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/research/workflows/${workflowId}/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  cancelWorkflow: (workflowId: string, payload?: Record<string, unknown>) =>
    s4Req<{ item: Record<string, unknown> }>(`/research/workflows/${workflowId}/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {}),
    }),
  getWorkflow: (workflowId: string) =>
    s4Req<Record<string, unknown>>(`/research/workflows/${workflowId}`),
  getWorkflowEvidence: (workflowId: string) =>
    s4Req<Record<string, unknown>>(`/research/workflows/${workflowId}/evidence`),
  getWorkflowHypotheses: (workflowId: string) =>
    s4Req<{ items: Array<Record<string, unknown>>; total: number }>(
      `/research/workflows/${workflowId}/hypotheses`
    ),
  verifyWorkflow: (workflowId: string) =>
    s4Req<Record<string, unknown>>(`/research/workflows/${workflowId}/verify`, {
      method: "POST",
    }),
  recordDecision: (workflowId: string, payload: Record<string, unknown>) =>
    s4Req<Record<string, unknown>>(`/research/workflows/${workflowId}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getWorkflowReport: (workflowId: string, version?: number) => {
    const q = version ? `?version=${version}` : "";
    return s4Req<{ item: Record<string, unknown> }>(
      `/research/workflows/${workflowId}/report${q}`
    );
  },
};

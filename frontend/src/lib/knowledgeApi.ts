import { API_BASE } from "./api";

async function kReq<T>(path: string, init?: RequestInit): Promise<T> {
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

export interface KnowledgeOverview {
  languages: number;
  language_varieties: number;
  scripts: number;
  script_characters: number;
  glyph_variants: number;
  phonetic_units: number;
  mula_varnas: number;
  historical_periods: number;
  regions: number;
  historical_witnesses: number;
  sources: number;
  passages: number;
  verified_claims: number;
  pending_reviews: number;
  contradictory_claims: number;
  outbox_pending: number;
  outbox_failed: number;
  qdrant_status: { enabled: boolean; note: string };
}

export interface GraphExploreResponse {
  latency_ms: number;
  nodes: Array<{ key: string; label: string; id: string; title: string }>;
  edges: Array<{
    id: string;
    source: string;
    target: string;
    type: string;
    source_id?: string | null;
    reviewer_status?: string | null;
  }>;
}

export const knowledgeApi = {
  getOverview: () => kReq<KnowledgeOverview>("/knowledge/overview"),

  listLanguages: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(`/knowledge/languages${q}`);
  },
  getLanguage: (id: string) =>
    kReq<{
      item: Record<string, unknown>;
      varieties: Array<Record<string, unknown>>;
      witnesses: Array<Record<string, unknown>>;
      claims: Array<Record<string, unknown>>;
    }>(`/knowledge/languages/${id}`),
  createLanguage: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown>; duplicate_candidates: Array<Record<string, unknown>> }>(
      "/knowledge/languages",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),

  listScripts: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(`/knowledge/scripts${q}`);
  },
  getScript: (id: string) =>
    kReq<{ item: Record<string, unknown>; characters: Array<Record<string, unknown>> }>(
      `/knowledge/scripts/${id}`
    ),
  createScript: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/scripts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  createScriptCharacter: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/script-characters", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listGlyphVariants: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/glyph-variants"),
  glyphImageUrl: (variantId: string) =>
    `${API_BASE}/knowledge/glyph-variants/${variantId}/image`,

  listPhoneticUnits: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/phonetic-units"),
  createPhoneticUnit: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/phonetic-units", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listMulaVarnas: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/mula-varnas"),
  createMulaVarna: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/mula-varnas", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listPeriods: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/periods"),
  listRegions: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/regions"),

  listWitnesses: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(`/knowledge/witnesses${q}`);
  },
  getWitness: (id: string) =>
    kReq<{ item: Record<string, unknown>; passages: Array<Record<string, unknown>> }>(
      `/knowledge/witnesses/${id}`
    ),
  createWitness: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown>; chronology_warnings: string[] }>("/knowledge/witnesses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listSources: (search?: string) => {
    const q = search ? `?search=${encodeURIComponent(search)}` : "";
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(`/knowledge/sources${q}`);
  },
  createSource: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/sources", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listClaims: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/claims"),
  getClaimProvenance: (claimId: string) =>
    kReq<{
      claim: Record<string, unknown>;
      supporting: Array<Record<string, unknown>>;
      contradicting: Array<Record<string, unknown>>;
    }>(`/knowledge/claims/${claimId}/provenance`),

  reviewEntity: (
    entityType: string,
    entityId: string,
    reviewerStatus: "APPROVED" | "REJECTED" | "NEEDS_REVISION" | "PENDING_REVIEW",
    reason?: string
  ) =>
    kReq<Record<string, unknown>>(`/knowledge/review/${entityType}/${entityId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reviewer_status: reviewerStatus,
        reviewer_id: "researcher",
        reason,
      }),
    }),

  importDefaultSeed: async () => {
    const batch = await kReq<{ item: { id: string } }>("/knowledge/imports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_name: "stage2_initial_catalogue",
        use_default_seed: true,
        created_by: "researcher",
      }),
    });
    await kReq(`/knowledge/imports/${batch.item.id}/validate`, { method: "POST" });
    return kReq<{ report: Record<string, unknown> }>(
      `/knowledge/imports/${batch.item.id}/approve`,
      { method: "POST" }
    );
  },

  exploreGraph: (params?: { seedLabel?: string; seedId?: string; depth?: number; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.seedLabel) q.set("seed_label", params.seedLabel);
    if (params?.seedId) q.set("seed_id", params.seedId);
    if (params?.depth) q.set("depth", String(params.depth));
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return kReq<GraphExploreResponse>(`/graph/explore${qs ? `?${qs}` : ""}`);
  },
  reconcileGraph: () => kReq<Record<string, unknown>>("/graph/reconcile", { method: "POST" }),
};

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
  graphemes?: number;
  phonetic_units: number;
  mula_varnas: number;
  reference_64_entries?: number;
  reference_64_approved?: number;
  numeric_mappings?: number;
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

export interface HybridSearchResponse {
  query: string;
  normalized_query?: string;
  match_mode: string;
  exact_matches: Array<Record<string, unknown>>;
  approximate_comparisons: Array<Record<string, unknown>>;
  graph_relationships: Array<Record<string, unknown>>;
  semantic_retrieval: { enabled: boolean; note: string };
  epistemic_notice?: string;
}

export interface GlyphComparisonResult {
  overall_visual_similarity: number;
  shape_similarity: number;
  structural_similarity: number;
  topology_similarity: number;
  ssim_32x32?: number | null;
  binary_iou_32x32?: number | null;
  topology_comparison?: Record<string, unknown>;
  palaeographic_caution: string;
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

  listLanguageFamilies: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/language-families"),
  createLanguageVariety: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/language-varieties", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listScriptFamilies: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/script-families"),
  createGlyphVariant: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/glyph-variants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  uploadGlyphVariantImage: (variantId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return kReq<Record<string, unknown>>(`/knowledge/glyph-variants/${variantId}/image`, {
      method: "POST",
      body: form,
    });
  },
  compareGlyphs: (payload: {
    entity_a_type: "reference_entry" | "glyph_variant";
    entity_a_id: string;
    entity_b_type: "reference_entry" | "glyph_variant";
    entity_b_id: string;
  }) =>
    kReq<{
      glyph_a: Record<string, unknown>;
      glyph_b: Record<string, unknown>;
      comparison: GlyphComparisonResult;
    }>("/knowledge/glyphs/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  findSimilarGlyphs: (
    entityType: "reference_entry" | "glyph_variant",
    entityId: string,
    topK = 8
  ) =>
    kReq<{
      target: Record<string, unknown>;
      matches: Array<Record<string, unknown>>;
      palaeographic_caution: string;
    }>(`/knowledge/glyphs/${entityType}/${entityId}/similar?top_k=${topK}`),

  listGraphemes: (scriptId?: string) => {
    const q = scriptId ? `?script_id=${encodeURIComponent(scriptId)}` : "";
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(`/knowledge/graphemes${q}`);
  },
  createGrapheme: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/graphemes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listPhoneticRealizations: () =>
    kReq<{ items: Array<Record<string, unknown>>; total: number }>("/knowledge/phonetic-realizations"),
  createPhoneticRealization: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/phonetic-realizations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  // 1–64 Symbol Reference Table
  digitizeReference64: (opts?: { pdf_page_index?: number; force_reprocess?: boolean }) =>
    kReq<{
      table: Record<string, unknown>;
      entry_count: number;
      status_summary: Record<string, number>;
    }>("/knowledge/reference-64/digitize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pdf_page_index: opts?.pdf_page_index ?? 1,
        force_reprocess: opts?.force_reprocess ?? false,
      }),
    }),
  listReference64Entries: (params?: {
    tableId?: string;
    mappingStatus?: string;
    includeHistory?: boolean;
  }) => {
    const q = new URLSearchParams();
    if (params?.tableId) q.set("table_id", params.tableId);
    if (params?.mappingStatus) q.set("mapping_status", params.mappingStatus);
    if (params?.includeHistory) q.set("include_history", "true");
    const qs = q.toString();
    return kReq<{
      table: Record<string, unknown> | null;
      items: Array<Record<string, unknown>>;
      total: number;
      status_summary: Record<string, number>;
    }>(`/knowledge/reference-64/entries${qs ? `?${qs}` : ""}`);
  },
  getReference64Entry: (entryId: string) =>
    kReq<{
      item: Record<string, unknown>;
      version_history: Array<Record<string, unknown>>;
      numeric_mappings: Array<Record<string, unknown>>;
    }>(`/knowledge/reference-64/entries/${entryId}`),
  reviewReference64Entry: (entryId: string, payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown>; superseded_entry_id: string }>(
      `/knowledge/reference-64/entries/${entryId}/review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  reference64CropUrl: (entryId: string, variant: "glyph" | "enhanced" | "pair" = "glyph") =>
    `${API_BASE}/knowledge/reference-64/entries/${entryId}/crop?variant=${variant}`,
  reference64TableImageUrl: (tableId: string, variant: "original" | "overlay" = "overlay") =>
    `${API_BASE}/knowledge/reference-64/tables/${tableId}/image?variant=${variant}`,

  // 9-Layer Numeric-Phonetic Mappings
  listNumericMappings: (params?: { numericValue?: number; includeSuperseded?: boolean }) => {
    const q = new URLSearchParams();
    if (params?.numericValue) q.set("numeric_value", String(params.numericValue));
    if (params?.includeSuperseded) q.set("include_superseded", "true");
    const qs = q.toString();
    return kReq<{ items: Array<Record<string, unknown>>; total: number }>(
      `/knowledge/numeric-mappings${qs ? `?${qs}` : ""}`
    );
  },
  createNumericMapping: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/numeric-mappings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  supersedeNumericMapping: (mappingId: string, payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown>; superseded_mapping_id: string }>(
      `/knowledge/numeric-mappings/${mappingId}/supersede`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  reviewNumericMapping: (
    mappingId: string,
    reviewStatus: "UNRESOLVED" | "OCR_PROPOSED" | "HUMAN_REVIEWED" | "APPROVED" | "REJECTED",
    reason?: string
  ) =>
    kReq<{ item: Record<string, unknown>; graph_sync: Record<string, unknown> }>(
      `/knowledge/numeric-mappings/${mappingId}/review`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          review_status: reviewStatus,
          reviewer_id: "researcher",
          reason,
        }),
      }
    ),

  createClaim: (payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>("/knowledge/claims", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  attachEvidence: (claimId: string, payload: Record<string, unknown>) =>
    kReq<{ item: Record<string, unknown> }>(`/knowledge/claims/${claimId}/evidence`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  evaluateChronology: (payload: Record<string, unknown>) =>
    kReq<Record<string, unknown>>("/knowledge/chronology/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  hybridSearch: (params: {
    q: string;
    matchMode?: string;
    languageId?: string;
    scriptId?: string;
    sourceCategory?: string;
    periodMin?: number;
    periodMax?: number;
  }) => {
    const sp = new URLSearchParams({ q: params.q });
    if (params.matchMode) sp.set("match_mode", params.matchMode);
    if (params.languageId) sp.set("language_id", params.languageId);
    if (params.scriptId) sp.set("script_id", params.scriptId);
    if (params.sourceCategory) sp.set("source_category", params.sourceCategory);
    if (params.periodMin !== undefined) sp.set("period_min", String(params.periodMin));
    if (params.periodMax !== undefined) sp.set("period_max", String(params.periodMax));
    return kReq<HybridSearchResponse>(`/knowledge/search?${sp.toString()}`);
  },

  exploreGraph: (params?: {
    seedLabel?: string;
    seedId?: string;
    periodId?: string;
    languageId?: string;
    scriptId?: string;
    labelFilter?: string;
    depth?: number;
    limit?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.seedLabel) q.set("seed_label", params.seedLabel);
    if (params?.seedId) q.set("seed_id", params.seedId);
    if (params?.periodId) q.set("period_id", params.periodId);
    if (params?.languageId) q.set("language_id", params.languageId);
    if (params?.scriptId) q.set("script_id", params.scriptId);
    if (params?.labelFilter) q.set("label_filter", params.labelFilter);
    if (params?.depth) q.set("depth", String(params.depth));
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return kReq<GraphExploreResponse>(`/graph/explore${qs ? `?${qs}` : ""}`);
  },
  exploreNumericSubgraph: (numericValue: number) =>
    kReq<GraphExploreResponse>(`/graph/numeric/${numericValue}`),
  reconcileGraph: () => kReq<Record<string, unknown>>("/graph/reconcile", { method: "POST" }),
};

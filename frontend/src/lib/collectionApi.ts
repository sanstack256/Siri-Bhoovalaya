import { API_BASE } from "./api";

export interface CollectionKPIs {
  total_matrix_occurrences: number;
  confirmed_unique_matrices: number;
  matrices_digitised: number;
  matrices_approved: number;
  matrices_analysed: number;
  matrices_partially_analysed: number;
  matrices_awaiting_analysis: number;
  matrices_with_failed_jobs: number;
  matrices_with_unresolved_cells: number;
  matrices_with_verified_traversal: number;
  matrices_with_candidate_mappings: number;
  matrices_with_historical_evidence: number;
  matrices_with_generated_reports: number;
  matrices_awaiting_expert_review: number;
  cross_matrix_links_total: number;
  duplicate_or_transform_candidates: number;
}

export interface CollectionMatrixItem {
  matrix_id: string;
  label: string;
  matrix_type: string;
  page_category: string;
  pdf_page_index: number | null;
  printed_page_number: string | null;
  dimensions: string;
  rows: number;
  columns: number;
  active_version: number;
  matrix_status: string;
  is_reference_chakra: boolean;
  expected_cells: number;
  populated_cells: number;
  verified_cells: number;
  unresolved_cells: number;
  analysis_run_id: string | null;
  analysis_status: string;
  has_bandha_available: boolean;
  has_verified_traversal: boolean;
  has_candidate_mappings: boolean;
  has_historical_evidence: boolean;
  has_generated_report: boolean;
  review_status: string;
  confidence_score: number | null;
  confidence_tier: string | null;
  pattern_count: number;
  cross_matrix_link_count: number;
  is_duplicate_candidate: boolean;
  has_images: boolean;
  analyzed_at: string | null;
}

export interface BatchJobSummary {
  job_id: string;
  scope: string;
  status: string;
  total_matrices: number;
  completed_count: number;
  partial_count: number;
  failed_count: number;
  created_at: string;
  completed_at: string | null;
}

export interface CollectionDashboardResponse {
  kpis: CollectionKPIs;
  total_filtered: number;
  items: CollectionMatrixItem[];
  recent_batch_jobs: BatchJobSummary[];
  facets: {
    dimensions: string[];
    page_categories: string[];
    analysis_statuses: string[];
    review_statuses: string[];
  };
}

export interface DetectedPatternItem {
  id: string;
  pattern_type: string;
  title: string;
  coordinates: Array<{ row: number; col: number }>;
  detection_method: string;
  supporting_observations: Record<string, unknown>;
  confidence: number;
  alternative_explanations: string[];
  review_status: string;
  reviewer_id?: string | null;
  reviewer_note?: string | null;
}

export interface CrossMatrixLinkItem {
  id: string;
  source?: { matrix_id: string; matrix_type?: string; rows?: number; columns?: number; pdf_page_index?: number | null };
  target?: { matrix_id: string; matrix_type?: string; rows?: number; columns?: number; pdf_page_index?: number | null };
  peer?: { matrix_id: string; matrix_type?: string; rows?: number; columns?: number; pdf_page_index?: number | null };
  relationship_type: string;
  dimensions: Record<string, number>;
  composite_score: number;
  confidence: number;
  is_duplicate_candidate: boolean;
  transform_label: string | null;
  evidence: Record<string, unknown>;
  explanation: string;
  review_status: string;
}

export interface MatrixAnalysisDetailResponse {
  matrix_id: string;
  matrix_type: string;
  matrix_status?: string;
  dimensions: { rows: number; columns: number };
  active_version?: number;
  analysis_status: string;
  run: {
    analysis_run_id: string;
    matrix_version_id: string;
    status: string;
    pdf_page_index: number | null;
    printed_page_number: string | null;
    analysis_engine_version: string;
    mapping_version: string;
    bandha_spec_version: string;
    graphrag_corpus_version: string;
    matrix_content_sha256: string;
    stage_statuses: Record<string, { status: string; reason: string | null }>;
    structural: Record<string, any>;
    cell_summary: Record<string, any>;
    position_summary: Record<string, any>;
    pattern_summary: Record<string, any>;
    traversal: Record<string, any>;
    mapping: Record<string, any>;
    research: Record<string, any>;
    hypotheses: Array<Record<string, any>>;
    verification: Record<string, any>;
    confidence: Record<string, any>;
    unresolved_questions: string[];
    report: Record<string, any>;
    reproducibility_manifest: Record<string, any>;
    review_status: string;
    reviewer_id: string | null;
    reviewer_notes: string | null;
    warnings: string[];
    elapsed_ms: number | null;
    completed_at: string | null;
    created_at: string;
  } | null;
  patterns?: DetectedPatternItem[];
  cross_matrix_links?: CrossMatrixLinkItem[];
  decisions?: Array<{
    decision_id: string;
    target_type: string;
    target_id: string;
    decision: string;
    reviewer_id: string;
    rationale: string | null;
    created_at: string;
  }>;
  analysis_history?: Array<{
    analysis_run_id: string;
    matrix_version_id: string;
    status: string;
    is_latest: boolean;
    analysis_engine_version: string;
    matrix_content_sha256: string;
    elapsed_ms: number | null;
    created_at: string;
  }>;
}

export interface CellPositionIntelligence {
  matrix_id: string;
  matrix_version_id: string;
  coordinate: { row: number; col: number; convention: string };
  cell_id: string;
  original_ocr_value: string | null;
  accepted_value: string | null;
  effective_value: string | null;
  ocr_confidence: number | null;
  review_status: string;
  alternative_readings: Array<Record<string, any>>;
  token_and_mapping: Record<string, any>;
  geometry: Record<string, any>;
  symmetry_partners: Record<string, { row: number; col: number; value: string | null }>;
  neighbors: Array<{ row: number; col: number; dr: number; dc: number; relation: string; value: string | null; matches_center_value: boolean }>;
  same_value_occurrences_count: number;
  sample_same_value_coords: Array<{ row: number; col: number }>;
  source_provenance: Record<string, any>;
}

async function cReq<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { ...init, cache: "no-store" });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const b = await res.json();
      if (b?.detail) msg = String(b.detail);
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const collectionApi = {
  getDashboard: (params?: Record<string, string | number | boolean | undefined>) => {
    const sp = new URLSearchParams();
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== "" && v !== false) {
          sp.set(k, String(v));
        }
      }
    }
    const qs = sp.toString();
    return cReq<CollectionDashboardResponse>(`/collection/dashboard${qs ? `?${qs}` : ""}`);
  },
  digitizeAll: (body?: { dpi?: number; ocr_workers?: number; async_mode?: boolean }) =>
    cReq<Record<string, any>>("/collection/digitize-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }),
  runBatch: (body: {
    scope: string;
    matrix_ids?: string[];
    concurrency?: number;
    force_reanalyze?: boolean;
    async_mode?: boolean;
  }) =>
    cReq<Record<string, any>>("/collection/batch/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  analyzeSingle: (matrixId: string, force = false) =>
    cReq<Record<string, any>>(`/collection/matrices/${matrixId}/analyze`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force }),
    }),
  getMatrixAnalysis: (matrixId: string, autoRunIfMissing = false) =>
    cReq<MatrixAnalysisDetailResponse>(
      `/collection/matrices/${matrixId}/analysis${autoRunIfMissing ? "?auto_run_if_missing=true" : ""}`
    ),
  getCellPosition: (matrixId: string, row: number, col: number, radius = 1) =>
    cReq<CellPositionIntelligence>(`/collection/matrices/${matrixId}/positions/${row}/${col}?radius=${radius}`),
  getRelationships: (params?: { relationship_type?: string; duplicates_only?: boolean; min_score?: number }) => {
    const sp = new URLSearchParams();
    if (params?.relationship_type) sp.set("relationship_type", params.relationship_type);
    if (params?.duplicates_only) sp.set("duplicates_only", "true");
    if (params?.min_score) sp.set("min_score", String(params.min_score));
    const qs = sp.toString();
    return cReq<{ total: number; items: CrossMatrixLinkItem[] }>(`/collection/relationships${qs ? `?${qs}` : ""}`);
  },
  compareMatrices: (matrixIds: string[]) =>
    cReq<{ matrices: Array<Record<string, any>>; pairwise_comparisons: Array<Record<string, any>> }>(
      `/collection/compare?matrix_ids=${encodeURIComponent(matrixIds.join(","))}`
    ),
  recordDecision: (payload: {
    matrix_id: string;
    target_type: string;
    target_id: string;
    decision: string;
    reviewer_id?: string;
    rationale?: string;
    analysis_run_id?: string;
  }) =>
    cReq<Record<string, any>>("/collection/decisions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer_id: "researcher", ...payload }),
    }),
  imageUrl: (matrixId: string, kind: "original" | "rectified") =>
    `${API_BASE}/collection/matrices/${matrixId}/image/${kind}`,
};

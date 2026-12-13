import { API_BASE } from "./api";

export interface DigitalMatrixSummary {
  id: string;
  label: string;
  matrix_type: string;
  rows: number;
  columns: number;
  active_version: number;
  active_version_id: string | null;
  status: string;
  traversal_eligible: boolean;
  stats: {
    expected_cells: number;
    total_cells: number;
    populated_cells: number;
    verified_cells: number;
    unresolved_cells: number;
  };
}

export interface DigitalCell {
  cell_id: string;
  row: number;
  col: number;
  value: string | null;
  accepted_value: string | null;
  raw_ocr: string | null;
  confidence: number | null;
  review_status: string;
  is_verified: boolean;
  is_unresolved: boolean;
}

export interface DocumentedMethod {
  method_id: string;
  name: string;
  rule_status: string;
  missing_information: string[];
  unresolved_interpretations: string[];
}

export interface TraversalStep {
  step: number;
  row: number;
  col: number;
  cell_id?: string;
  value: string | null;
  review_status?: string;
  direction_from_prev?: string;
  is_revisit?: boolean;
  phonetic_unit?: string | null;
  mula_varna?: string | null;
  decoded_character?: string | null;
  mapping_status?: string | null;
}

export interface DecodingDiagnostic {
  step: number;
  row: number;
  col: number;
  raw_value: string | null;
  error_code: string;
  message: string;
}

export interface UnicodeValidationReport {
  is_valid: boolean;
  nfc_normalized: boolean;
  char_count: number;
  issues: string[];
  codepoints_sample: string[];
}

export interface TraversalExecuteResult {
  matrix_id: string;
  matrix_version_id: string;
  dimensions: { rows: number; columns: number };
  starting_cell: {
    cell_id: string;
    row: number;
    col: number;
    value: string | null;
    review_status: string;
    symbol_lookup: Record<string, unknown>;
  };
  method: {
    method_id: string;
    name: string;
    rule_status: string;
    missing_information?: string[];
    unresolved_interpretations?: string[];
  };
  decoding_status: string;
  status_label: string;
  path: TraversalStep[];
  extracted_sequence: Array<string | null>;
  phonetic_sequence?: Array<string | null>;
  decoded_characters: Array<string | null>;
  composed_original_text: string | null;
  unicode_validation?: UnicodeValidationReport;
  decoding_diagnostics?: DecodingDiagnostic[];
  english_translation: string | null;
  translation_status: string;
  translation_notes: string | null;
  blockers: string[];
  trace: TraversalStep[];
  decode_run_id: string | null;
  integrity_hash: string;
  cache_hit: boolean;
  elapsed_ms: number;
}

async function tReq<T>(path: string, init?: RequestInit): Promise<T> {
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

export const traversalApi = {
  listMatrices: () => tReq<{ items: DigitalMatrixSummary[]; total: number }>("/traversal/matrices"),
  getMatrix: (matrixId: string) =>
    tReq<{ matrix: DigitalMatrixSummary; cells: DigitalCell[] }>(`/traversal/matrices/${matrixId}`),
  verifyCell: (
    matrixId: string,
    payload: {
      reviewer_id: string;
      corrections: Array<{
        cell_id: string;
        accepted_value: string | null;
        review_status: string;
        reason?: string;
      }>;
    }
  ) =>
    tReq<{ updated_count: number }>(`/traversal/matrices/${matrixId}/cells`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listMethods: () =>
    tReq<{
      spec_version: string;
      methods: DocumentedMethod[];
      established_executable_count: number;
    }>("/traversal/methods"),
  executeTraversal: (payload: {
    matrix_id: string;
    start_row: number;
    start_col: number;
    method_id?: string;
    params?: Record<string, unknown>;
  }) =>
    tReq<TraversalExecuteResult>("/traversal/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};

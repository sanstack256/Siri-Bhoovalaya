import { API_BASE } from "./api";

export interface DigitalMatrixSummary {
  id: string;
  label: string;
  matrix_type: string;
  data_layer?: string;
  rows: number;
  columns: number;
  active_version: number;
  active_version_id: string | null;
  status: string;
  is_immutable_verified?: boolean;
  content_sha256?: string | null;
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
  akshara?: string | null;
  phonetic_unit?: string | null;
  colour_path_id?: string | null;
  colour_path_label?: string | null;
  colour_hex?: string | null;
  colour_fill_hex?: string | null;
  accepted_value: string | null;
  raw_ocr: string | null;
  confidence: number | null;
  review_status: string;
  is_verified: boolean;
  is_unresolved: boolean;
}

export interface ColourPathDescriptor {
  path_id: string;
  path_index: number;
  shloka_label: string;
  label: string;
  color_id: string;
  color_name: string;
  color_hex: string;
  fill_hex: string;
  source_measured_hex: string;
  step_start: number;
  step_end: number;
  cell_count: number;
  start_coord: { row: number; col: number };
  end_coord: { row: number; col: number };
  started_mid_path?: boolean;
  direction?: string;
  traversed_steps?: number;
}

export interface StitchedClause {
  clause_index: number;
  kannada_words: string[];
  transliteration: string | null;
  grammatical_frame: string;
  stitched_english: string;
  sources: string[];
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
  edge_type_from_prev?: string | null;
  is_arrow_transition?: boolean;
  is_toroidal_wrap?: boolean;
  arrow_mark?: string | null;
  shreni_line?: number;
  is_revisit?: boolean;
  mapping_id?: string | null;
  phonetic_unit?: string | null;
  mula_varna?: string | null;
  decoded_character?: string | null;
  mapping_status?: string | null;
  spec_version?: string;
  path_id?: string;
  path_index?: number;
  path_label?: string;
  path_color_hex?: string;
  path_fill_hex?: string;
  source_measured_hex?: string;
  color_name?: string;
  is_boundary_cell?: boolean;
  is_wrap_jump?: boolean;
  is_multi_path_cell?: boolean;
  cell_path_associations?: Array<{ path_id: string; step: number; color_hex: string }>;
}

export interface CharacterTraceSpan {
  span_index: number;
  text: string;
  is_segment_break: boolean;
  char_start: number;
  char_end: number;
  unicode_codepoints: string[];
  source_steps: number[];
  source_coords: Array<{ row: number; col: number }>;
  source_values: Array<string | null>;
  mapping_ids: string[];
  phonetic_units: string[];
}

export interface PathGroupLegendItem {
  path_id: string;
  path_index: number;
  label: string;
  color_id: string;
  color_name: string;
  color_hex: string;
  fill_hex: string;
  source_measured_hex: string;
  is_source_observed_color: boolean;
  step_start: number;
  step_end: number;
  cell_count: number;
  start_coord: { row: number; col: number };
  end_coord: { row: number; col: number };
}

export interface BoundaryColorMarker {
  row: number;
  col: number;
  label: string;
  color_id: string;
  color_name: string;
  display_hex: string;
  fill_hex: string;
  source_measured_hex: string;
  source_pdf_page: number;
  printed_page: string;
}

export interface DecodingDiagnostic {
  step: number;
  row: number;
  col: number;
  raw_value: string | null;
  error_code: string;
  error_category?: string;
  severity?: string;
  message: string;
}

export interface UnicodeValidationReport {
  is_valid: boolean;
  nfc_normalized: boolean;
  char_count: number;
  issues: string[];
  codepoints_sample: string[];
}

export interface HistoricalWordMeaning {
  original_word: string;
  original_form?: string;
  normalized_form?: string | null;
  candidate_lemma?: string | null;
  lemma: string | null;
  root_word: string | null;
  language: string;
  historical_stage: string | null;
  transliteration: string | null;
  phonetic_representation: string | null;
  part_of_speech: string | null;
  morphological_form: string | null;
  grammatical_role?: string | null;
  historical_meaning: string | null;
  contextual_meaning?: string | null;
  supporting_source?: string | null;
  confidence?: number;
  alternative_interpretations?: Array<{
    language: string;
    lemma: string;
    meaning: string;
    evidence_type: string;
    source_title: string | null;
    page_or_folio: string | null;
  }>;
  alternative_meanings: Array<{
    language: string;
    lemma: string;
    meaning: string;
    evidence_type: string;
    source_title: string | null;
    page_or_folio: string | null;
  }>;
  evidence_status: string;
  source_id: string | null;
  source_title: string | null;
  source_author: string | null;
  page_or_folio: string | null;
  historical_period: string | null;
  attested_usage: string | null;
}

export interface ShlokaSegment {
  label: string;
  color_id: string;
  color_hex: string;
  step_start: number;
  step_end: number;
  start_coord: { row: number; col: number };
  end_coord: { row: number; col: number };
  cell_count: number;
  decoded_kannada: string;
}

export interface PhilosophicalTerm {
  term: string;
  tradition: string;
  explanation: string;
  source_reference: string;
}

export interface AlternativeScholarlyInterpretation {
  span: string;
  reading_a: string;
  reading_b: string;
  scholarly_note: string;
}

export interface ShlokaInterpretation {
  shloka_label: string;
  title: string;
  step_start: number | null;
  step_end: number | null;
  color_hex: string | null;
  decoded_kannada: string;
  published_witness_kannada: string | null;
  transliteration: string | null;
  english_meaning: string | null;
  historical_context: string | null;
  philosophical_terms: PhilosophicalTerm[];
  alternative_interpretations: AlternativeScholarlyInterpretation[];
  match_type: string;
  witness_similarity: number;
  citation_id: string | null;
  source_reference: string | null;
}

export interface HistoricalEvidenceSource {
  citation_id: string;
  source_id: string | null;
  source_title: string | null;
  author_or_editor: string | null;
  page_or_folio: string | null;
  retrieved_passage: string;
  historical_period: string | null;
  evidence_category: string | null;
  retrieval_channel: string;
  vector_distance: number | null;
}

export interface TraversalExecuteResult {
  matrix_id: string;
  matrix_version_id: string;
  dimensions: { rows: number; columns: number };
  traversal_scope?: string;
  active_colour_path?: ColourPathDescriptor | null;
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
    spec_version?: string;
    plugin?: string;
    explanation?: string;
    missing_information?: string[];
    unresolved_interpretations?: string[];
  };
  decoding_status: string;
  status_label: string;
  path: TraversalStep[];
  path_groups?: PathGroupLegendItem[];
  boundary_color_markers?: BoundaryColorMarker[];
  extracted_sequence: Array<string | null>;
  phonetic_sequence?: Array<string | null>;
  decoded_characters: Array<string | null>;
  composed_original_text: string | null;
  character_trace?: CharacterTraceSpan[];
  shloka_segments?: ShlokaSegment[];
  unicode_validation?: UnicodeValidationReport;
  decoding_diagnostics?: DecodingDiagnostic[];
  word_meanings?: HistoricalWordMeaning[];
  stitched_clauses?: StitchedClause[];
  stitched_contextual_meaning?: string | null;
  sources_and_evidence?: HistoricalEvidenceSource[];
  language_candidates?: Array<{ language: string; attested_token_count: number }>;
  unresolved_words?: string[];
  interpretation_status?: string;
  english_meaning?: string | null;
  english_translation: string | null;
  historical_interpretation?: string | null;
  historical_context?: string | null;
  shloka_interpretations?: ShlokaInterpretation[];
  philosophical_terminology?: PhilosophicalTerm[];
  alternative_interpretations?: AlternativeScholarlyInterpretation[];
  contextual_explanations?: string[];
  translation_status: string;
  translation_notes: string | null;
  provider_system_note?: string | null;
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
    tReq<{ matrix: DigitalMatrixSummary; colour_paths?: ColourPathDescriptor[]; cells: DigitalCell[] }>(
      `/traversal/matrices/${matrixId}`
    ),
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

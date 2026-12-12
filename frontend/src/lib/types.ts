export interface DependencyStatus {
  name: string;
  status: "healthy" | "unhealthy";
  latency_ms: number;
  details?: Record<string, unknown> | null;
  error?: string | null;
}

export interface HealthResponse {
  status: "healthy" | "degraded" | "unhealthy";
  service: string;
  version: string;
  dependencies: DependencyStatus[];
}

export interface Project {
  id: string;
  owner_id: string;
  name: string;
  description?: string | null;
  created_at: string;
  artifact_count: number;
}

export interface Artifact {
  id: string;
  project_id: string;
  filename: string;
  sha256: string;
  mime_type: string;
  file_size: number;
  storage_uri: string;
  source_edition?: string | null;
  source_notes?: string | null;
  page_count: number;
  status: string;
  created_at: string;
}

export interface Region {
  id: string;
  page_id: string;
  region_type: string;
  polygon_json: number[][];
  bbox_json?: { x: number; y: number; w: number; h: number } | null;
  confidence: number;
  crop_uri?: string | null;
  metadata_json?: Record<string, unknown> | null;
  created_at: string;
}

export interface Page {
  id: string;
  artifact_id: string;
  page_number: number;
  original_uri: string;
  processed_uri?: string | null;
  thumbnail_uri?: string | null;
  derived_uris_json?: Record<string, string> | null;
  width: number;
  height: number;
  render_dpi?: number | null;
  page_category: string;
  category_confidence?: number | null;
  quality_json?: Record<string, unknown> | null;
  transforms_json?: Array<Record<string, unknown>> | null;
  status: string;
  created_at: string;
  regions: Region[];
  matrix_ids: string[];
}

export interface CellObservation {
  id: string;
  matrix_cell_id: string;
  model_name: string;
  model_version?: string | null;
  preprocessing_recipe?: string | null;
  candidate_json: Array<{ text: string; score: number }>;
  raw_text?: string | null;
  confidence?: number | null;
  crop_uri?: string | null;
  review_status: string;
  created_at: string;
}

export interface MatrixCell {
  id: string;
  matrix_version_id: string;
  row_number: number;
  column_number: number;
  row_index: number;
  column_index: number;
  bbox_json?: { x: number; y: number; w: number; h: number } | null;
  polygon_json?: number[][] | null;
  original_coords_json?: {
    bbox?: { x: number; y: number; w: number; h: number };
    polygon?: number[][];
  } | null;
  rectified_coords_json?: {
    bbox?: { x: number; y: number; w: number; h: number };
    polygon?: number[][];
  } | null;
  raw_ocr?: string | null;
  accepted_value?: string | null;
  confidence?: number | null;
  segmentation_confidence?: number | null;
  crop_uri?: string | null;
  enhanced_crop_uri?: string | null;
  context_crop_uri?: string | null;
  review_status:
    | "UNREVIEWED"
    | "ACCEPTED"
    | "CORRECTED"
    | "ILLEGIBLE"
    | "BOUNDARY_FLAGGED";
  created_at: string;
  observations: CellObservation[];
  spatial_features?: Record<string, unknown> | null;
}

export interface MatrixSummaryStats {
  expected_cells: number;
  detected_cells: number;
  reviewed_cells: number;
  accepted_cells: number;
  corrected_cells: number;
  illegible_cells: number;
  flagged_boundary_cells: number;
  unresolved_cells: number;
}

export interface Matrix {
  id: string;
  page_id: string;
  region_id?: string | null;
  matrix_type: string;
  rows: number;
  columns: number;
  active_version: number;
  status: string;
  validation_status: string;
  validation_json?: Record<string, unknown> | null;
  rectified_uri?: string | null;
  source_quad_json?: number[][] | null;
  created_at: string;
  stats?: MatrixSummaryStats | null;
}

export interface MatrixVersion {
  id: string;
  matrix_id: string;
  version_number: number;
  transform_json?: Record<string, unknown> | null;
  recognition_model_version?: string | null;
  created_by: string;
  approved_at?: string | null;
  created_at: string;
}

export interface MatrixValidation {
  matrix_id: string;
  version_number: number;
  status: "VALID" | "VALID_WITH_WARNINGS" | "INCOMPLETE" | "INVALID" | "PENDING_REVIEW";
  rows: number;
  columns: number;
  expected_cells: number;
  detected_cells: number;
  missing_coordinates: number[][];
  duplicate_coordinates: number[][];
  out_of_bounds_coordinates: number[][];
  overlapping_cells: Array<Record<string, unknown>>;
  missing_crops: number;
  reversibility_ok: boolean;
  warnings: string[];
  errors: string[];
}

export interface ProcessingJob {
  id: string;
  artifact_id: string;
  artifact_filename?: string | null;
  page_id?: string | null;
  celery_task_id?: string | null;
  operation: string;
  status: string;
  progress: number;
  retry_count: number;
  state_history_json: Array<{ state: string; timestamp: string }>;
  metrics_json?: Record<string, unknown> | null;
  started_at?: string | null;
  completed_at?: string | null;
  duration_seconds?: number | null;
  error_details?: string | null;
  created_at: string;
}

export interface OverviewStats {
  total_projects: number;
  total_documents: number;
  total_pages: number;
  total_regions: number;
  total_matrices: number;
  total_cells: number;
  unresolved_items: number;
  failed_jobs: number;
  recent_activity: Array<{
    id: string;
    kind: string;
    title: string;
    status: string;
    timestamp: string;
    reference_id: string;
  }>;
}

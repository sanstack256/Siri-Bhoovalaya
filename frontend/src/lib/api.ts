import type {
  Artifact,
  HealthResponse,
  Matrix,
  MatrixCell,
  MatrixValidation,
  MatrixVersion,
  OverviewStats,
  Page,
  ProcessingJob,
  Project,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  getOverview: () => request<OverviewStats>("/overview"),
  getHealthDependencies: () => request<HealthResponse>("/health/dependencies"),

  listProjects: () => request<{ items: Project[]; total: number }>("/projects"),
  createProject: (payload: { name: string; description?: string; owner_id?: string }) =>
    request<Project>("/projects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listArtifacts: (params?: { search?: string; status?: string; project_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.search) q.set("search", params.search);
    if (params?.status) q.set("status", params.status);
    if (params?.project_id) q.set("project_id", params.project_id);
    const qs = q.toString();
    return request<{ items: Artifact[]; total: number }>(`/artifacts${qs ? `?${qs}` : ""}`);
  },
  getArtifact: (id: string) => request<Artifact>(`/artifacts/${id}`),
  deleteArtifact: (id: string) =>
    request<void>(`/artifacts/${id}`, { method: "DELETE" }),

  uploadArtifact: (
    file: File,
    opts: {
      projectId?: string;
      sourceEdition?: string;
      sourceNotes?: string;
      dpi?: number;
      onProgress?: (pct: number) => void;
    }
  ): Promise<{ artifact: Artifact; job_id: string }> => {
    return new Promise((resolve, reject) => {
      const form = new FormData();
      form.append("file", file);
      if (opts.projectId) form.append("project_id", opts.projectId);
      if (opts.sourceEdition) form.append("source_edition", opts.sourceEdition);
      if (opts.sourceNotes) form.append("source_notes", opts.sourceNotes);
      if (opts.dpi) form.append("dpi", String(opts.dpi));

      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/artifacts`);
      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && opts.onProgress) {
          opts.onProgress(Math.round((ev.loaded / ev.total) * 100));
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(JSON.parse(xhr.responseText));
        } else {
          try {
            const err = JSON.parse(xhr.responseText);
            reject(new Error(err.detail || `Upload failed (${xhr.status})`));
          } catch {
            reject(new Error(`Upload failed (${xhr.status})`));
          }
        }
      };
      xhr.onerror = () => reject(new Error("Network error during upload."));
      xhr.send(form);
    });
  },

  listArtifactPages: (artifactId: string) =>
    request<{ items: Page[]; total: number }>(`/artifacts/${artifactId}/pages`),
  getPage: (pageId: string) => request<Page>(`/pages/${pageId}`),
  digitisePage: (pageId: string) =>
    request<{ job_id: string; page_id: string }>(`/pages/${pageId}/digitise`, {
      method: "POST",
    }),
  pageImageUrl: (
    pageId: string,
    variant:
      | "original"
      | "processed"
      | "thumbnail"
      | "grayscale"
      | "thresholded"
      | "color_analysis"
      | "overlay" = "original"
  ) => `${API_BASE}/pages/${pageId}/image?variant=${variant}`,

  listMatrices: (params?: { page_id?: string; artifact_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.page_id) q.set("page_id", params.page_id);
    if (params?.artifact_id) q.set("artifact_id", params.artifact_id);
    const qs = q.toString();
    return request<{ items: Matrix[]; total: number }>(`/matrices${qs ? `?${qs}` : ""}`);
  },
  getMatrix: (id: string) => request<Matrix>(`/matrices/${id}`),
  matrixImageUrl: (id: string) => `${API_BASE}/matrices/${id}/image`,
  getMatrixCells: (id: string, version?: number, includeSpatial = false) => {
    const q = new URLSearchParams();
    if (version) q.set("version", String(version));
    if (includeSpatial) q.set("include_spatial", "true");
    const qs = q.toString();
    return request<{
      matrix_id: string;
      version_number: number;
      rows: number;
      columns: number;
      cells: MatrixCell[];
      total: number;
    }>(`/matrices/${id}/cells${qs ? `?${qs}` : ""}`);
  },
  cellCropUrl: (
    matrixId: string,
    cellId: string,
    variant: "original" | "enhanced" | "context" = "original"
  ) => `${API_BASE}/matrices/${matrixId}/cells/${cellId}/crop?variant=${variant}`,
  getMatrixValidation: (id: string) =>
    request<MatrixValidation>(`/matrices/${id}/validation`),
  listMatrixVersions: (id: string) =>
    request<MatrixVersion[]>(`/matrices/${id}/versions`),
  patchMatrixCells: (
    matrixId: string,
    payload: {
      reviewer_id?: string;
      reason?: string;
      corrections: Array<{
        cell_id: string;
        accepted_value?: string | null;
        review_status:
          | "UNREVIEWED"
          | "ACCEPTED"
          | "CORRECTED"
          | "ILLEGIBLE"
          | "BOUNDARY_FLAGGED";
        bbox_json?: { x: number; y: number; w: number; h: number };
        reason?: string;
      }>;
    }
  ) =>
    request<{ matrix_id: string; version_number: number; updated_count: number }>(
      `/matrices/${matrixId}/cells`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  approveMatrix: (matrixId: string, reviewerId = "researcher", reason?: string) =>
    request<MatrixVersion>(`/matrices/${matrixId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer_id: reviewerId, reason }),
    }),
  rejectMatrix: (matrixId: string, reviewerId = "researcher", reason: string) =>
    request<MatrixVersion>(`/matrices/${matrixId}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reviewer_id: reviewerId, reason }),
    }),
  updateMatrixDimensions: (
    matrixId: string,
    payload: { rows: number; columns: number; reviewer_id?: string; reason?: string }
  ) =>
    request<MatrixVersion>(`/matrices/${matrixId}/dimensions`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  compareMatrixVersions: (matrixId: string, v1: number, v2: number) =>
    request<{
      matrix_id: string;
      v1: number;
      v2: number;
      changed_count: number;
      diffs: Array<Record<string, unknown>>;
    }>(`/matrices/${matrixId}/versions/compare?v1=${v1}&v2=${v2}`),
  reprocessMatrix: (matrixId: string, cellIds?: string[]) =>
    request<{ job_id: string }>(`/matrices/${matrixId}/reprocess`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cell_ids: cellIds }),
    }),

  listJobs: (params?: { status?: string; artifact_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set("status", params.status);
    if (params?.artifact_id) q.set("artifact_id", params.artifact_id);
    const qs = q.toString();
    return request<{ items: ProcessingJob[]; total: number }>(`/jobs${qs ? `?${qs}` : ""}`);
  },
  retryJob: (jobId: string) =>
    request<ProcessingJob>(`/jobs/${jobId}/retry`, { method: "POST" }),
  cancelJob: (jobId: string) =>
    request<ProcessingJob>(`/jobs/${jobId}/cancel`, { method: "POST" }),
};

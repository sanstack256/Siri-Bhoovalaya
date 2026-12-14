import { API_BASE } from "./api";

export interface IntelGraphNode {
  id: string;
  node_type: string;
  name: string;
  cluster: string;
  puta_id: string | null;
  chakra_id: string | null;
  bandha_id: string | null;
  language: string | null;
  verification_status: string;
  color: string;
  group: string;
  radius: number;
  in_degree: number;
  out_degree: number;
  degree: number;
  is_center?: boolean;
  metadata: Record<string, unknown>;
}

export interface IntelGraphEdge {
  edge_id: string;
  source: string;
  target: string;
  relationship_type: string;
  edge_category: string;
  verification_status: string;
  score: number;
  dimensions: Record<string, number>;
  explanation: string;
  discovery_id: string | null;
  discovery_method: string;
  source_ids: string[];
  algorithm_version: string;
  timestamp: string;
  style: {
    label: string;
    dash: number[];
    color: string;
    width: number;
  };
  neighbor_id?: string;
  neighbor_name?: string;
  neighbor_type?: string;
}

export interface IntelGraphPayload {
  mode: "GLOBAL" | "LOCAL";
  center_node_id?: string;
  depth?: number;
  include_cells?: boolean;
  nodes: IntelGraphNode[];
  edges: IntelGraphEdge[];
  returned_counts: { nodes: number; edges: number };
  graph_totals?: {
    nodes_by_type: Record<string, number>;
    edges_by_type: Record<string, number>;
    total_nodes: number;
    total_edges: number;
  };
  legend: {
    nodes: Record<string, { color: string; group: string; default_radius: number; global_default: boolean }>;
    edges: Record<string, { label: string; dash: number[]; color: string; width: number }>;
  };
}

export interface IntelNodeDetail {
  node: IntelGraphNode;
  outgoing_relationships: IntelGraphEdge[];
  incoming_relationships: IntelGraphEdge[];
  total_connections: number;
}

export interface IntelRelationshipDetail {
  relationship: IntelGraphEdge;
  source_node: { id: string; name: string; node_type: string };
  target_node: { id: string; name: string; node_type: string };
}

export interface IntelDiscoveryItem {
  discovery_id: string;
  discovery_type: string;
  relationship_type: string;
  source_node_id: string;
  source_node_type: string;
  target_node_id: string;
  target_node_type: string;
  puta_ids: string[];
  chakra_ids: string[];
  bandha_ids: string[];
  languages: string[];
  similarity: Record<string, number>;
  composite_rank_score: number;
  weighting_profile: string;
  matched_elements: Record<string, unknown>;
  evidence_ids: string[];
  explanation: string;
  discovery_method: string;
  algorithm_version: string;
  source_content_hash: string;
  verification_status: string;
  verified_by: string | null;
  verification_note: string | null;
  verified_at: string | null;
}

export interface IntelWorkspaceOverview {
  sync_status: Record<string, unknown>;
  corpus_summary: {
    verified_putas: number;
    verified_chakras: number;
    verified_bandhas: number;
    verified_shlokas: number;
    total_bandha_comparisons: number;
    total_shloka_comparisons: number;
    accepted_discoveries: number;
    rejected_discoveries: number;
    candidate_discoveries: number;
  };
  data_limitations: string[];
  bandha_geometries: Array<Record<string, unknown>>;
  similar_bandhas: IntelDiscoveryItem[];
  similar_shlokas: IntelDiscoveryItem[];
  repeated_numerical_patterns: Array<{
    pattern_id: string;
    numeric_subsequence: number[];
    length: number;
    mula_varna_sequence: string[];
    phonetic_sequence: string[];
    shloka_count: number;
    total_occurrences: number;
    shloka_ids: string[];
    shloka_labels: string[];
    explanation: string;
  }>;
  repeated_phonetic_patterns: Array<{
    pattern_id: string;
    phonetic_ngram: string[];
    phonetic_string: string;
    length: number;
    shloka_count: number;
    total_occurrences: number;
    shloka_ids: string[];
    shloka_labels: string[];
    explanation: string;
  }>;
  shared_vocabulary: Array<{
    lemma: string;
    normalized_forms: string[];
    surface_forms: string[];
    language: string;
    transliteration: string | null;
    historical_meaning: string | null;
    supporting_source: string | null;
    shloka_count: number;
    shloka_ids: string[];
    shloka_labels: string[];
  }>;
  shared_concepts: Array<{
    concept_id: string;
    name: string;
    tradition: string | null;
    description: string | null;
    source_reference: string | null;
    shloka_count: number;
    shloka_ids: string[];
    shloka_labels: string[];
    trigger_words: string[];
  }>;
  cross_puta_relationships: IntelDiscoveryItem[];
  candidate_relationships: IntelDiscoveryItem[];
  accepted_relationships: IntelDiscoveryItem[];
  recommendations: Array<{
    recommendation_type: string;
    title: string;
    summary: string;
    target_discovery_id: string;
    priority_score: number;
  }>;
  weighting_profiles: Record<string, { description: string; weights: Record<string, number> }>;
}

async function iReq<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { ...init, cache: "no-store" });
  if (!res.ok) {
    let msg = `Intelligence API failed (${res.status})`;
    try {
      const b = await res.json();
      if (b?.detail) msg = String(b.detail);
    } catch {
      // ignore non-json error
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

function toQS(params: Record<string, string | number | boolean | null | undefined>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const intelligenceApi = {
  sync: (forceRebuild = false) =>
    iReq<Record<string, unknown>>("/intelligence/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force_rebuild: forceRebuild }),
    }),
  getGlobalGraph: (params: {
    node_types?: string;
    relationship_types?: string;
    puta_id?: string;
    bandha_id?: string;
    language?: string;
    concept_id?: string;
    search?: string;
    include_cells?: boolean;
    include_symbols?: boolean;
    include_rejected?: boolean;
    min_score?: number;
    limit_nodes?: number;
    limit_edges?: number;
  } = {}) => iReq<IntelGraphPayload>(`/intelligence/graph/global${toQS(params)}`),
  getLocalGraph: (
    nodeId: string,
    params: { depth?: number; include_cells?: boolean; include_rejected?: boolean; limit_nodes?: number } = {}
  ) =>
    iReq<IntelGraphPayload>(
      `/intelligence/graph/local/${encodeURIComponent(nodeId)}${toQS(params)}`
    ),
  expandCells: (nodeId: string, limit = 36) =>
    iReq<{ expanded_cells_count: number; local_graph: IntelGraphPayload }>(
      `/intelligence/graph/local/${encodeURIComponent(nodeId)}/expand-cells`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ limit }),
      }
    ),
  getNodeDetails: (nodeId: string) =>
    iReq<IntelNodeDetail>(`/intelligence/nodes/${encodeURIComponent(nodeId)}`),
  getRelationshipDetails: (edgeId: string) =>
    iReq<IntelRelationshipDetail>(`/intelligence/relationships/${encodeURIComponent(edgeId)}`),
  getWorkspace: () => iReq<IntelWorkspaceOverview>("/intelligence/workspace"),
  listDiscoveries: (params: {
    discovery_type?: string;
    puta_id?: string;
    bandha_id?: string;
    language?: string;
    similarity_type?: string;
    min_confidence?: number;
    verification_status?: string;
    include_rejected?: boolean;
    limit?: number;
    offset?: number;
  } = {}) =>
    iReq<{ total: number; items: IntelDiscoveryItem[] }>(`/intelligence/discoveries${toQS(params)}`),
  verifyDiscovery: (
    discoveryId: string,
    payload: { decision: "ACCEPTED" | "REJECTED" | "CANDIDATE"; reviewer_id?: string; note?: string }
  ) =>
    iReq<{ discovery_id: string; verification_status: string; falkordb_edges_updated: number }>(
      `/intelligence/discoveries/${encodeURIComponent(discoveryId)}/verify`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
};

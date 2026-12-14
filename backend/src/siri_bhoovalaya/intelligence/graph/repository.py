"""FalkorDB Intelligence Knowledge Graph Repository — Sync, Global/Local Retrieval, Expansion & Explanation.

Source of truth for the Obsidian-style Knowledge Graph.
- Never dumps all 729 MatrixCells into the Global Graph by default (`include_cells=False`).
- Supports progressive Local Graph expansion (Depth 1, 2, 3, or custom 1..4) AND on-demand
  MatrixCell expansion when inspecting a Chakra or TraversalPath.
- Preserves full provenance on every node and edge (discovery method, score, dimensions,
  explanation, source IDs, algorithm version, verification status, timestamp).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.intelligence.graph.schema import (
    EDGE_STYLE_LEGEND,
    NODE_TYPES,
    NODE_VISUAL_PALETTE,
    RELATIONSHIP_TYPES,
    initialize_intelligence_graph_schema,
)


def _safe_json_load(val: Any, default: Any) -> Any:
    if val is None:
        return default
    if isinstance(val, (dict, list)):
        return val
    try:
        return json.loads(str(val))
    except Exception:  # noqa: BLE001
        return default


class IntelligenceGraphRepository:
    """Typed FalkorDB repository powering Global Graph, Local Graph, Node Details & Edge Explanations."""

    def __init__(self, graph_name: str | None = None) -> None:
        self.graph_name = graph_name

    def _graph(self):
        return get_graph(self.graph_name)

    def ensure_schema(self) -> dict[str, Any]:
        return initialize_intelligence_graph_schema(self.graph_name)

    def clear_intelligence_projection(self) -> None:
        """Retract ONLY intelligence-layer nodes/edges cleanly without affecting Stage 1–5 graph records."""
        g = self._graph()
        g.query("MATCH (n {intelligence_layer: true}) DETACH DELETE n")

    def upsert_node(
        self,
        *,
        label: str,
        node_id: str,
        name: str,
        cluster: str | None = None,
        puta_id: str | None = None,
        chakra_id: str | None = None,
        bandha_id: str | None = None,
        language: str | None = None,
        verification_status: str = "VERIFIED",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if label not in NODE_TYPES:
            raise ValueError(f"Unsupported intelligence node label: {label}")
        g = self._graph()
        vis = NODE_VISUAL_PALETTE.get(label, {})
        g.query(
            f"MERGE (n:{label} {{id: $id}}) "
            "SET n.intelligence_layer = true, n.node_type = $ntype, n.name = $name, "
            "n.cluster = $cluster, n.puta_id = $puta_id, n.chakra_id = $chakra_id, "
            "n.bandha_id = $bandha_id, n.language = $lang, "
            "n.verification_status = $vstat, n.color = $color, "
            "n.global_default = $gdef, n.metadata_json = $meta, n.updated_at = $ts",
            {
                "id": node_id,
                "ntype": label,
                "name": name,
                "cluster": cluster or puta_id or label,
                "puta_id": puta_id or "",
                "chakra_id": chakra_id or "",
                "bandha_id": bandha_id or "",
                "lang": language or "",
                "vstat": verification_status,
                "color": vis.get("color", "#64748B"),
                "gdef": bool(vis.get("global_default", True)),
                "meta": json.dumps(metadata or {}, ensure_ascii=False),
                "ts": datetime.now(timezone.utc).isoformat(),
            },
        )

    def upsert_relationship(
        self,
        *,
        edge_id: str,
        source_id: str,
        target_id: str,
        rel_type: str,
        edge_category: str = "VERIFIED",
        verification_status: str = "VERIFIED",
        score: float | None = None,
        dimensions: dict[str, Any] | None = None,
        explanation: str = "",
        discovery_id: str | None = None,
        discovery_method: str = "SOURCE_VERIFIED_STRUCTURAL",
        source_ids: list[str] | None = None,
        algorithm_version: str = "intel-engine-1.0.0",
    ) -> None:
        if rel_type not in RELATIONSHIP_TYPES:
            raise ValueError(f"Unsupported intelligence relationship type: {rel_type}")
        g = self._graph()
        g.query(
            "MATCH (a {id: $sid, intelligence_layer: true}), (b {id: $tid, intelligence_layer: true}) "
            f"MERGE (a)-[r:{rel_type} {{edge_id: $eid}}]->(b) "
            "SET r.edge_category = $ecat, r.verification_status = $vstat, r.score = $score, "
            "r.dimensions_json = $dims, r.explanation = $exp, r.discovery_id = $did, "
            "r.discovery_method = $dmeth, r.source_ids_json = $sids, "
            "r.algorithm_version = $aver, r.timestamp = $ts",
            {
                "sid": source_id,
                "tid": target_id,
                "eid": edge_id,
                "ecat": edge_category,
                "vstat": verification_status,
                "score": float(score) if score is not None else 1.0,
                "dims": json.dumps(dimensions or {}, ensure_ascii=False),
                "exp": explanation,
                "did": discovery_id or "",
                "dmeth": discovery_method,
                "sids": json.dumps(source_ids or [], ensure_ascii=False),
                "aver": algorithm_version,
                "ts": datetime.now(timezone.utc).isoformat(),
            },
        )

    def update_discovery_edge_status(
        self,
        *,
        discovery_id: str,
        verification_status: str,
        reviewer_note: str | None = None,
    ) -> int:
        """Synchronize researcher Accept/Reject verification decision onto FalkorDB relationship(s)."""
        g = self._graph()
        if verification_status == "ACCEPTED":
            ecat = "COMPUTED_SIMILARITY"
        elif verification_status == "REJECTED":
            ecat = "CONTRADICTED"
        else:
            ecat = "CANDIDATE"
        res = g.query(
            "MATCH (a {intelligence_layer: true})-[r {discovery_id: $did}]->(b {intelligence_layer: true}) "
            "SET r.verification_status = $vstat, r.edge_category = $ecat, r.reviewer_note = $note "
            "RETURN count(r)",
            {
                "did": discovery_id,
                "vstat": verification_status,
                "ecat": ecat,
                "note": reviewer_note or "",
            },
        )
        return int(res.result_set[0][0]) if res.result_set else 0

    def _serialize_node_row(self, row: list[Any]) -> dict[str, Any]:
        ntype = str(row[1] or "Node")
        vis = NODE_VISUAL_PALETTE.get(ntype, {})
        meta = _safe_json_load(row[9], {})
        return {
            "id": str(row[0]),
            "node_type": ntype,
            "name": str(row[2] or row[0]),
            "cluster": str(row[3] or ntype),
            "puta_id": row[4] or None,
            "chakra_id": row[5] or None,
            "bandha_id": row[6] or None,
            "language": row[7] or None,
            "verification_status": str(row[8] or "VERIFIED"),
            "color": vis.get("color", "#64748B"),
            "group": vis.get("group", "other"),
            "radius": vis.get("default_radius", 9),
            "metadata": meta,
        }

    def _serialize_edge_row(self, row: list[Any]) -> dict[str, Any]:
        ecat = str(row[4] or "VERIFIED")
        style = EDGE_STYLE_LEGEND.get(ecat, EDGE_STYLE_LEGEND["VERIFIED"])
        return {
            "edge_id": str(row[0]),
            "source": str(row[1]),
            "target": str(row[2]),
            "relationship_type": str(row[3]),
            "edge_category": ecat,
            "verification_status": str(row[5] or "VERIFIED"),
            "score": round(float(row[6]), 4) if row[6] is not None else 1.0,
            "dimensions": _safe_json_load(row[7], {}),
            "explanation": str(row[8] or ""),
            "discovery_id": row[9] or None,
            "discovery_method": str(row[10] or ""),
            "source_ids": _safe_json_load(row[11], []),
            "algorithm_version": str(row[12] or ""),
            "timestamp": str(row[13] or ""),
            "style": style,
        }

    def get_global_graph(
        self,
        *,
        node_types: list[str] | None = None,
        relationship_types: list[str] | None = None,
        puta_id: str | None = None,
        bandha_id: str | None = None,
        language: str | None = None,
        concept_id: str | None = None,
        search: str | None = None,
        include_cells: bool = False,
        include_symbols: bool = False,
        include_rejected: bool = False,
        min_score: float = 0.0,
        limit_nodes: int = 300,
        limit_edges: int = 800,
    ) -> dict[str, Any]:
        """Retrieve filtered, bounded Global Knowledge Graph from FalkorDB (excludes MatrixCells by default)."""
        g = self._graph()
        where_clauses = ["n.intelligence_layer = true"]
        params: dict[str, Any] = {"limit_n": min(max(limit_nodes, 1), 1500), "limit_e": min(max(limit_edges, 1), 3000)}

        if node_types:
            clean_nt = [nt for nt in node_types if nt in NODE_TYPES]
            if clean_nt:
                where_clauses.append("n.node_type IN $ntypes")
                params["ntypes"] = clean_nt
        else:
            excluded = []
            if not include_cells:
                excluded.append("MatrixCell")
            if not include_symbols:
                excluded.extend(["NumericalValue", "MulaVarna"])
            if excluded:
                where_clauses.append("NOT (n.node_type IN $excluded)")
                params["excluded"] = excluded

        if puta_id:
            where_clauses.append("(n.puta_id = $puta_id OR n.puta_id = '')")
            params["puta_id"] = puta_id
        if bandha_id:
            where_clauses.append("(n.bandha_id = $bandha_id OR n.id = $bandha_node OR n.bandha_id = '')")
            params["bandha_id"] = bandha_id
            params["bandha_node"] = f"bandha:{bandha_id}"
        if language:
            where_clauses.append("(toLower(n.language) CONTAINS toLower($lang) OR n.language = '')")
            params["lang"] = language
        if search:
            where_clauses.append("(toLower(n.name) CONTAINS toLower($q) OR toLower(n.metadata_json) CONTAINS toLower($q))")
            params["q"] = search.strip()

        where_sql = " AND ".join(where_clauses)
        n_res = g.query(
            f"MATCH (n) WHERE {where_sql} "
            "RETURN n.id, n.node_type, n.name, n.cluster, n.puta_id, n.chakra_id, "
            "n.bandha_id, n.language, n.verification_status, n.metadata_json "
            "LIMIT $limit_n",
            params,
        )
        nodes = [self._serialize_node_row(r) for r in n_res.result_set]

        # If concept_id filter is provided, restrict to concept + its 2-hop neighborhood
        if concept_id:
            c_res = g.query(
                "MATCH (c {id: $cid, intelligence_layer: true})-[*1..2]-(m {intelligence_layer: true}) "
                "RETURN DISTINCT m.id",
                {"cid": concept_id},
            )
            allowed_ids = {concept_id} | {str(r[0]) for r in c_res.result_set}
            nodes = [n for n in nodes if n["id"] in allowed_ids]

        node_ids = [n["id"] for n in nodes]
        edges: list[dict[str, Any]] = []
        if node_ids:
            e_where = ["a.id IN $ids", "b.id IN $ids", "r.score >= $min_score"]
            e_params: dict[str, Any] = {
                "ids": node_ids,
                "min_score": float(min_score),
                "limit_e": params["limit_e"],
            }
            if not include_rejected:
                e_where.append("r.verification_status <> 'REJECTED'")
            if relationship_types:
                clean_rt = [rt for rt in relationship_types if rt in RELATIONSHIP_TYPES]
                if clean_rt:
                    e_where.append("type(r) IN $rtypes")
                    e_params["rtypes"] = clean_rt
            e_res = g.query(
                f"MATCH (a)-[r]->(b) WHERE {' AND '.join(e_where)} "
                "RETURN r.edge_id, a.id, b.id, type(r), r.edge_category, r.verification_status, "
                "r.score, r.dimensions_json, r.explanation, r.discovery_id, r.discovery_method, "
                "r.source_ids_json, r.algorithm_version, r.timestamp "
                "LIMIT $limit_e",
                e_params,
            )
            edges = [self._serialize_edge_row(r) for r in e_res.result_set]

        # Compute node degrees and clusters summary
        deg_in: dict[str, int] = {}
        deg_out: dict[str, int] = {}
        for e in edges:
            deg_out[e["source"]] = deg_out.get(e["source"], 0) + 1
            deg_in[e["target"]] = deg_in.get(e["target"], 0) + 1
        for n in nodes:
            n["in_degree"] = deg_in.get(n["id"], 0)
            n["out_degree"] = deg_out.get(n["id"], 0)
            n["degree"] = n["in_degree"] + n["out_degree"]

        # Count totals across full FalkorDB intelligence layer
        tot_n = g.query("MATCH (n {intelligence_layer: true}) RETURN n.node_type, count(n)").result_set
        tot_e = g.query("MATCH (a {intelligence_layer: true})-[r]->(b {intelligence_layer: true}) RETURN type(r), count(r)").result_set

        return {
            "mode": "GLOBAL",
            "nodes": nodes,
            "edges": edges,
            "returned_counts": {"nodes": len(nodes), "edges": len(edges)},
            "graph_totals": {
                "nodes_by_type": {str(r[0]): int(r[1]) for r in tot_n},
                "edges_by_type": {str(r[0]): int(r[1]) for r in tot_e},
                "total_nodes": sum(int(r[1]) for r in tot_n),
                "total_edges": sum(int(r[1]) for r in tot_e),
            },
            "legend": {
                "nodes": NODE_VISUAL_PALETTE,
                "edges": EDGE_STYLE_LEGEND,
            },
        }

    def get_local_graph(
        self,
        *,
        center_node_id: str,
        depth: int = 1,
        include_cells: bool = False,
        include_rejected: bool = False,
        limit_nodes: int = 180,
    ) -> dict[str, Any]:
        """Retrieve depth-bounded Local Graph around any Chakra, Shloka, Bandha, Word, Concept, or Source."""
        eff_depth = max(1, min(int(depth), 4))
        g = self._graph()

        # Verify center node exists
        c_res = g.query(
            "MATCH (n {id: $nid, intelligence_layer: true}) "
            "RETURN n.id, n.node_type, n.name, n.cluster, n.puta_id, n.chakra_id, "
            "n.bandha_id, n.language, n.verification_status, n.metadata_json",
            {"nid": center_node_id},
        )
        if not c_res.result_set:
            raise LookupError(f"Graph node '{center_node_id}' not found in FalkorDB intelligence graph.")

        nodes_map: dict[str, dict[str, Any]] = {}
        center_node = self._serialize_node_row(c_res.result_set[0])
        nodes_map[center_node["id"]] = center_node

        cell_filter = "" if include_cells else "AND m.node_type <> 'MatrixCell'"
        nb_res = g.query(
            f"MATCH (n {{id: $nid, intelligence_layer: true}})-[*1..{eff_depth}]-(m {{intelligence_layer: true}}) "
            f"WHERE m.id <> $nid {cell_filter} "
            "RETURN DISTINCT m.id, m.node_type, m.name, m.cluster, m.puta_id, m.chakra_id, "
            "m.bandha_id, m.language, m.verification_status, m.metadata_json "
            "LIMIT $lim",
            {"nid": center_node_id, "lim": min(max(limit_nodes, 1), 600)},
        )
        for r in nb_res.result_set:
            nd = self._serialize_node_row(r)
            nodes_map[nd["id"]] = nd

        ids = list(nodes_map.keys())
        rej_filter = "" if include_rejected else "AND r.verification_status <> 'REJECTED'"
        e_res = g.query(
            f"MATCH (a)-[r]->(b) WHERE a.id IN $ids AND b.id IN $ids {rej_filter} "
            "RETURN r.edge_id, a.id, b.id, type(r), r.edge_category, r.verification_status, "
            "r.score, r.dimensions_json, r.explanation, r.discovery_id, r.discovery_method, "
            "r.source_ids_json, r.algorithm_version, r.timestamp "
            "LIMIT 1200",
            {"ids": ids},
        )
        edges = [self._serialize_edge_row(r) for r in e_res.result_set]

        deg_in: dict[str, int] = {}
        deg_out: dict[str, int] = {}
        for e in edges:
            deg_out[e["source"]] = deg_out.get(e["source"], 0) + 1
            deg_in[e["target"]] = deg_in.get(e["target"], 0) + 1
        nodes = list(nodes_map.values())
        for n in nodes:
            n["in_degree"] = deg_in.get(n["id"], 0)
            n["out_degree"] = deg_out.get(n["id"], 0)
            n["degree"] = n["in_degree"] + n["out_degree"]
            n["is_center"] = n["id"] == center_node_id

        return {
            "mode": "LOCAL",
            "center_node_id": center_node_id,
            "depth": eff_depth,
            "include_cells": include_cells,
            "nodes": nodes,
            "edges": edges,
            "returned_counts": {"nodes": len(nodes), "edges": len(edges)},
            "legend": {
                "nodes": NODE_VISUAL_PALETTE,
                "edges": EDGE_STYLE_LEGEND,
            },
        }

    def get_node_details(self, node_id: str) -> dict[str, Any]:
        """Return rich detail panel payload for a selected node plus categorized incoming & outgoing relationships."""
        g = self._graph()
        c_res = g.query(
            "MATCH (n {id: $nid, intelligence_layer: true}) "
            "RETURN n.id, n.node_type, n.name, n.cluster, n.puta_id, n.chakra_id, "
            "n.bandha_id, n.language, n.verification_status, n.metadata_json",
            {"nid": node_id},
        )
        if not c_res.result_set:
            raise LookupError(f"Graph node '{node_id}' not found.")
        node = self._serialize_node_row(c_res.result_set[0])

        out_res = g.query(
            "MATCH (n {id: $nid, intelligence_layer: true})-[r]->(b {intelligence_layer: true}) "
            "RETURN r.edge_id, n.id, b.id, type(r), r.edge_category, r.verification_status, "
            "r.score, r.dimensions_json, r.explanation, r.discovery_id, r.discovery_method, "
            "r.source_ids_json, r.algorithm_version, r.timestamp, b.name, b.node_type "
            "LIMIT 200",
            {"nid": node_id},
        )
        in_res = g.query(
            "MATCH (a {intelligence_layer: true})-[r]->(n {id: $nid, intelligence_layer: true}) "
            "RETURN r.edge_id, a.id, n.id, type(r), r.edge_category, r.verification_status, "
            "r.score, r.dimensions_json, r.explanation, r.discovery_id, r.discovery_method, "
            "r.source_ids_json, r.algorithm_version, r.timestamp, a.name, a.node_type "
            "LIMIT 200",
            {"nid": node_id},
        )

        outgoing = [
            {**self._serialize_edge_row(r[:14]), "neighbor_id": str(r[2]), "neighbor_name": str(r[14]), "neighbor_type": str(r[15])}
            for r in out_res.result_set
        ]
        incoming = [
            {**self._serialize_edge_row(r[:14]), "neighbor_id": str(r[1]), "neighbor_name": str(r[14]), "neighbor_type": str(r[15])}
            for r in in_res.result_set
        ]
        return {
            "node": node,
            "outgoing_relationships": outgoing,
            "incoming_relationships": incoming,
            "total_connections": len(outgoing) + len(incoming),
        }

    def get_relationship_details(self, edge_id: str) -> dict[str, Any]:
        """Explain WHY a specific edge exists, with full source/target nodes, scores, evidence & provenance."""
        g = self._graph()
        res = g.query(
            "MATCH (a {intelligence_layer: true})-[r {edge_id: $eid}]->(b {intelligence_layer: true}) "
            "RETURN r.edge_id, a.id, b.id, type(r), r.edge_category, r.verification_status, "
            "r.score, r.dimensions_json, r.explanation, r.discovery_id, r.discovery_method, "
            "r.source_ids_json, r.algorithm_version, r.timestamp, "
            "a.name, a.node_type, b.name, b.node_type "
            "LIMIT 1",
            {"eid": edge_id},
        )
        if not res.result_set:
            raise LookupError(f"Relationship '{edge_id}' not found.")
        row = res.result_set[0]
        edge = self._serialize_edge_row(row[:14])
        return {
            "relationship": edge,
            "source_node": {"id": edge["source"], "name": str(row[14]), "node_type": str(row[15])},
            "target_node": {"id": edge["target"], "name": str(row[16]), "node_type": str(row[17])},
        }

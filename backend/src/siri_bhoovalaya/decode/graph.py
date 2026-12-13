"""Stage 3 FalkorDB Graph Schema v3, Repositories, Outbox Projection, and Bounded Queries.

FalkorDB is the mandatory graph database; Neo4j is strictly prohibited.
"""

from datetime import datetime, timezone
import time

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.graph.schema import STAGE1_INDEX_SPECS, _existing_indexes
from siri_bhoovalaya.knowledge.graph.graph_schema import STAGE2_INDEX_SPECS
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

STAGE3_GRAPH_SCHEMA_VERSION = 3

STAGE3_INDEX_SPECS: list[tuple[str, str]] = [
    ("MatrixVersion", "id"),
    ("Position", "id"),
    ("Bandha", "id"),
    ("BandhaVersion", "id"),
    ("DecodingKey", "id"),
    ("MappingVersion", "id"),
    ("DecodeRun", "id"),
]


def initialize_stage3_graph_schema(graph_name: str | None = None) -> dict:
    settings = get_settings()
    graph = get_graph(graph_name)
    timeout = settings.falkordb_query_timeout_ms

    existing = _existing_indexes(graph)
    created: list[str] = []
    for label, prop in STAGE1_INDEX_SPECS + STAGE2_INDEX_SPECS + STAGE3_INDEX_SPECS:
        if (label, prop) in existing:
            continue
        try:
            graph.query(f"CREATE INDEX FOR (n:{label}) ON (n.{prop})", timeout=timeout)
            created.append(f"{label}.{prop}")
        except Exception as exc:  # noqa: BLE001
            if "already indexed" in str(exc).lower():
                continue
            raise

    graph.query(
        """
        MERGE (m:SchemaMeta {id: 'siri_bhoovalaya_schema'})
        SET m.version = CASE WHEN m.version IS NOT NULL AND m.version > $version THEN m.version ELSE $version END,
            m.stage = CASE WHEN m.stage IS NOT NULL AND m.stage > 3 THEN m.stage ELSE 3 END,
            m.updated_at = $updated_at
        RETURN m.version
        """,
        params={"version": STAGE3_GRAPH_SCHEMA_VERSION, "updated_at": datetime.now(timezone.utc).isoformat()},
        timeout=timeout,
    )
    return {"schema_version": STAGE3_GRAPH_SCHEMA_VERSION, "created_indexes": created}


class DecodeGraphRepository:
    def __init__(self, graph_name: str | None = None) -> None:
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graph_name
        self.timeout_ms = self.settings.falkordb_query_timeout_ms

    @property
    def graph(self):
        return get_graph(self.graph_name)

    def _write(self, cypher: str, params: dict) -> list:
        res = self.graph.query(cypher, params=params, timeout=self.timeout_ms)
        return res.result_set

    def _read(self, cypher: str, params: dict | None = None) -> tuple[list, float]:
        t0 = time.perf_counter()
        res = self.graph.ro_query(cypher, params=params or {}, timeout=self.timeout_ms)
        return res.result_set, round((time.perf_counter() - t0) * 1000.0, 2)

    def upsert_position(
        self,
        id: str,
        matrix_id: str,
        matrix_version_id: str,
        row_no: int,
        col_no: int,
        selection_kind: str,
        cell_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (m:Matrix {id: $matrix_id})
            MERGE (mv:MatrixVersion {id: $mv_id})
            MERGE (m)-[:HAS_VERSION]->(mv)
            MERGE (p:Position {id: $id})
            SET p.row_no = $row_no,
                p.col_no = $col_no,
                p.selection_kind = $selection_kind,
                p.matrix_version_id = $mv_id
            """,
            {
                "id": id,
                "matrix_id": matrix_id,
                "mv_id": matrix_version_id,
                "row_no": row_no,
                "col_no": col_no,
                "selection_kind": selection_kind,
            },
        )
        if cell_id:
            self._write(
                """
                MERGE (p:Position {id: $pid})
                MERGE (c:Cell {id: $cid})
                MERGE (mv:MatrixVersion {id: $mv_id})
                MERGE (mv)-[:HAS_CELL]->(c)
                MERGE (p)-[:MAPS_TO]->(c)
                """,
                {"pid": id, "cid": cell_id, "mv_id": matrix_version_id},
            )

    def upsert_bandha_version(
        self,
        bandha_id: str,
        canonical_name: str,
        bandha_version_id: str,
        version: str,
        plugin_name: str,
        plugin_version: str,
        review_status: str,
        is_synthetic_test_only: bool = False,
    ) -> None:
        self._write(
            """
            MERGE (b:Bandha {id: $bid})
            SET b.canonical_name = $canonical_name,
                b.is_synthetic_test_only = $synth
            MERGE (bv:BandhaVersion {id: $bvid})
            SET bv.version = $version,
                bv.plugin_name = $plugin_name,
                bv.plugin_version = $plugin_version,
                bv.review_status = $review_status
            MERGE (b)-[:HAS_VERSION]->(bv)
            """,
            {
                "bid": bandha_id,
                "canonical_name": canonical_name,
                "synth": bool(is_synthetic_test_only),
                "bvid": bandha_version_id,
                "version": version,
                "plugin_name": plugin_name,
                "plugin_version": plugin_version,
                "review_status": review_status,
            },
        )

    def upsert_decode_run(
        self,
        run_id: str,
        matrix_version_id: str,
        position_id: str,
        bandha_version_id: str,
        mapping_version_id: str | None,
        output_status: str,
        integrity_hash: str,
        visited_cells: list[dict],
        chapter_key_id: str | None = None,
        submatrix_key_id: str | None = None,
    ) -> None:
        self._write(
            """
            MERGE (dr:DecodeRun {id: $run_id})
            SET dr.output_status = $output_status,
                dr.integrity_hash = $integrity_hash,
                dr.matrix_version_id = $mv_id
            MERGE (p:Position {id: $pos_id})
            MERGE (bv:BandhaVersion {id: $bv_id})
            MERGE (mv:MatrixVersion {id: $mv_id})
            MERGE (dr)-[:USES_POSITION]->(p)
            MERGE (dr)-[:USES_BANDHA]->(bv)
            MERGE (bv)-[:TRAVERSES]->(mv)
            """,
            {
                "run_id": run_id,
                "output_status": output_status,
                "integrity_hash": integrity_hash,
                "mv_id": matrix_version_id,
                "pos_id": position_id,
                "bv_id": bandha_version_id,
            },
        )
        if mapping_version_id:
            self._write(
                """
                MERGE (dr:DecodeRun {id: $run_id})
                MERGE (mapv:MappingVersion {id: $mapv_id})
                MERGE (dr)-[:USES_MAPPING]->(mapv)
                """,
                {"run_id": run_id, "mapv_id": mapping_version_id},
            )
        if chapter_key_id:
            self._write(
                """
                MERGE (dr:DecodeRun {id: $run_id})
                MERGE (dk:DecodingKey {id: $kid})
                MERGE (dr)-[:USES_CHAPTER_KEY]->(dk)
                """,
                {"run_id": run_id, "kid": chapter_key_id},
            )
        if submatrix_key_id:
            self._write(
                """
                MERGE (dr:DecodeRun {id: $run_id})
                MERGE (dk:DecodingKey {id: $kid})
                MERGE (dr)-[:USES_SUBMATRIX_KEY]->(dk)
                """,
                {"run_id": run_id, "kid": submatrix_key_id},
            )
        # Bound visited-cell edges to first 200 steps in graph projection (full trace lives in PostgreSQL)
        for vc in visited_cells[:200]:
            if not vc.get("cell_id"):
                continue
            self._write(
                """
                MERGE (dr:DecodeRun {id: $run_id})
                MERGE (c:Cell {id: $cid})
                MERGE (dr)-[r:VISITS {step_index: $step}]->(c)
                SET r.row = $row, r.col = $col
                """,
                {
                    "run_id": run_id,
                    "cid": vc["cell_id"],
                    "step": int(vc["step_index"]),
                    "row": int(vc["row"]),
                    "col": int(vc["col"]),
                },
            )

    def get_decode_run_ordered_cells(self, run_id: str, limit: int = 200) -> dict:
        rows, ms = self._read(
            """
            MATCH (dr:DecodeRun {id: $run_id})-[r:VISITS]->(c:Cell)
            RETURN r.step_index, r.row, r.col, c.id
            ORDER BY r.step_index ASC
            LIMIT $lim
            """,
            {"run_id": run_id, "lim": max(1, min(limit, 500))},
        )
        return {
            "run_id": run_id,
            "latency_ms": ms,
            "cells": [
                {"step_index": x[0], "row": x[1], "col": x[2], "cell_id": x[3]}
                for x in rows
            ],
        }

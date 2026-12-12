"""Dedicated FalkorDB graph repository.

All Cypher queries for Stage 1 live inside this module, using parameterized
queries, stable PostgreSQL-synchronized IDs, idempotent MERGE writes,
and bounded traversals.
"""

from datetime import datetime, timezone
import time
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import GraphProjectionOutbox
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)


class FalkorGraphRepository:
    def __init__(self, graph_name: str | None = None):
        self.settings = get_settings()
        self.graph_name = graph_name or self.settings.falkordb_graph_name
        self.timeout_ms = self.settings.falkordb_query_timeout_ms

    @property
    def graph(self):
        return get_graph(self.graph_name)

    def _run_write(self, cypher: str, params: dict) -> list:
        start = time.perf_counter()
        result = self.graph.query(cypher, params=params, timeout=self.timeout_ms)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.debug("falkordb_write_query", elapsed_ms=round(elapsed_ms, 2))
        return result.result_set

    def _run_read(self, cypher: str, params: dict | None = None) -> list:
        start = time.perf_counter()
        result = self.graph.ro_query(cypher, params=params or {}, timeout=self.timeout_ms)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.debug("falkordb_read_query", elapsed_ms=round(elapsed_ms, 2))
        return result.result_set

    def upsert_artifact(
        self,
        artifact_id: str,
        project_id: str,
        filename: str,
        sha256: str,
        mime_type: str,
        status: str,
    ) -> None:
        self._run_write(
            """
            MERGE (a:Artifact {id: $id})
            SET a.project_id = $project_id,
                a.filename = $filename,
                a.sha256 = $sha256,
                a.mime_type = $mime_type,
                a.status = $status
            RETURN a.id
            """,
            {
                "id": artifact_id,
                "project_id": project_id,
                "filename": filename,
                "sha256": sha256,
                "mime_type": mime_type,
                "status": status,
            },
        )

    def upsert_page(
        self,
        page_id: str,
        artifact_id: str,
        page_number: int,
        width: int,
        height: int,
        page_category: str,
        status: str,
    ) -> None:
        self._run_write(
            """
            MERGE (a:Artifact {id: $artifact_id})
            MERGE (p:Page {id: $id})
            SET p.artifact_id = $artifact_id,
                p.page_number = $page_number,
                p.width = $width,
                p.height = $height,
                p.page_category = $page_category,
                p.status = $status
            MERGE (a)-[:HAS_PAGE {page_number: $page_number}]->(p)
            RETURN p.id
            """,
            {
                "id": page_id,
                "artifact_id": artifact_id,
                "page_number": page_number,
                "width": width,
                "height": height,
                "page_category": page_category,
                "status": status,
            },
        )

    def upsert_region(
        self,
        region_id: str,
        page_id: str,
        region_type: str,
        confidence: float,
    ) -> None:
        self._run_write(
            """
            MERGE (p:Page {id: $page_id})
            MERGE (r:Region {id: $id})
            SET r.page_id = $page_id,
                r.region_type = $region_type,
                r.confidence = $confidence
            MERGE (p)-[:HAS_REGION]->(r)
            RETURN r.id
            """,
            {
                "id": region_id,
                "page_id": page_id,
                "region_type": region_type,
                "confidence": float(confidence),
            },
        )

    def upsert_matrix(
        self,
        matrix_id: str,
        page_id: str,
        rows: int,
        columns: int,
        active_version: int,
        matrix_type: str,
        validation_status: str,
    ) -> None:
        self._run_write(
            """
            MERGE (p:Page {id: $page_id})
            MERGE (m:Matrix {id: $id})
            SET m.page_id = $page_id,
                m.rows = $rows,
                m.columns = $columns,
                m.active_version = $active_version,
                m.matrix_type = $matrix_type,
                m.validation_status = $validation_status
            MERGE (p)-[:HAS_MATRIX]->(m)
            RETURN m.id
            """,
            {
                "id": matrix_id,
                "page_id": page_id,
                "rows": rows,
                "columns": columns,
                "active_version": active_version,
                "matrix_type": matrix_type,
                "validation_status": validation_status,
            },
        )

    def upsert_cell(
        self,
        cell_id: str,
        matrix_id: str,
        version_number: int,
        row_number: int,
        column_number: int,
        raw_ocr: str | None,
        accepted_value: str | None,
        review_status: str,
    ) -> None:
        self._run_write(
            """
            MERGE (m:Matrix {id: $matrix_id})
            MERGE (c:Cell {id: $id})
            SET c.matrix_id = $matrix_id,
                c.version_number = $version_number,
                c.row_number = $row_number,
                c.column_number = $column_number,
                c.raw_ocr = $raw_ocr,
                c.accepted_value = $accepted_value,
                c.review_status = $review_status
            MERGE (m)-[:HAS_CELL {row: $row_number, col: $column_number}]->(c)
            RETURN c.id
            """,
            {
                "id": cell_id,
                "matrix_id": matrix_id,
                "version_number": version_number,
                "row_number": row_number,
                "column_number": column_number,
                "raw_ocr": raw_ocr or "",
                "accepted_value": accepted_value or "",
                "review_status": review_status,
            },
        )

    def upsert_glyph_candidate(
        self,
        candidate_id: str,
        cell_id: str,
        text: str,
        score: float,
        model_name: str,
    ) -> None:
        self._run_write(
            """
            MERGE (c:Cell {id: $cell_id})
            MERGE (g:GlyphCandidate {id: $id})
            SET g.text = $text,
                g.score = $score,
                g.model_name = $model_name
            MERGE (c)-[:HAS_CANDIDATE]->(g)
            RETURN g.id
            """,
            {
                "id": candidate_id,
                "cell_id": cell_id,
                "text": text,
                "score": float(score),
                "model_name": model_name,
            },
        )

    def get_artifact_subgraph(self, artifact_id: str, limit: int = 200) -> dict:
        """Bounded retrieval of an Artifact's projected Pages and Matrices."""
        bounded_limit = max(1, min(limit, 1000))
        rows = self._run_read(
            """
            MATCH (a:Artifact {id: $artifact_id})
            OPTIONAL MATCH (a)-[:HAS_PAGE]->(p:Page)
            OPTIONAL MATCH (p)-[:HAS_MATRIX]->(m:Matrix)
            RETURN a.id, a.filename, p.id, p.page_number, m.id, m.rows, m.columns
            LIMIT $limit
            """,
            {"artifact_id": artifact_id, "limit": bounded_limit},
        )
        pages: dict[str, dict] = {}
        matrices: dict[str, dict] = {}
        artifact_info = None
        for row in rows:
            if row[0] and artifact_info is None:
                artifact_info = {"id": row[0], "filename": row[1]}
            if row[2]:
                pages[row[2]] = {"id": row[2], "page_number": row[3]}
            if row[4]:
                matrices[row[4]] = {"id": row[4], "rows": row[5], "columns": row[6]}
        return {
            "artifact": artifact_info,
            "pages": list(pages.values()),
            "matrices": list(matrices.values()),
        }

    def get_matrix_cells(self, matrix_id: str, limit: int = 1000) -> list[dict]:
        bounded_limit = max(1, min(limit, 2000))
        rows = self._run_read(
            """
            MATCH (m:Matrix {id: $matrix_id})-[:HAS_CELL]->(c:Cell)
            RETURN c.id, c.row_number, c.column_number, c.raw_ocr, c.accepted_value, c.review_status
            ORDER BY c.row_number, c.column_number
            LIMIT $limit
            """,
            {"matrix_id": matrix_id, "limit": bounded_limit},
        )
        return [
            {
                "id": r[0],
                "row_number": r[1],
                "column_number": r[2],
                "raw_ocr": r[3],
                "accepted_value": r[4],
                "review_status": r[5],
            }
            for r in rows
        ]

    def delete_artifact_projection(self, artifact_id: str) -> None:
        self._run_write(
            """
            MATCH (a:Artifact {id: $artifact_id})
            OPTIONAL MATCH (a)-[:HAS_PAGE]->(p:Page)
            OPTIONAL MATCH (p)-[:HAS_REGION]->(r:Region)
            OPTIONAL MATCH (p)-[:HAS_MATRIX]->(m:Matrix)
            OPTIONAL MATCH (m)-[:HAS_CELL]->(c:Cell)
            OPTIONAL MATCH (c)-[:HAS_CANDIDATE]->(g:GlyphCandidate)
            DETACH DELETE g, c, m, r, p, a
            """,
            {"artifact_id": artifact_id},
        )

    def apply_outbox_entry(self, entry: GraphProjectionOutbox) -> None:
        p = entry.payload_json or {}
        op = entry.operation
        if op == "UPSERT_ARTIFACT":
            self.upsert_artifact(**p)
        elif op == "UPSERT_PAGE":
            self.upsert_page(**p)
        elif op == "UPSERT_REGION":
            self.upsert_region(**p)
        elif op == "UPSERT_MATRIX":
            self.upsert_matrix(**p)
        elif op == "UPSERT_CELL":
            self.upsert_cell(**p)
        elif op == "UPSERT_GLYPH_CANDIDATE":
            self.upsert_glyph_candidate(**p)
        elif op == "DELETE_ARTIFACT":
            self.delete_artifact_projection(entry.entity_id)
        else:
            raise ValueError(f"Unsupported graph projection operation: {op}")


def enqueue_graph_projection(
    db: Session,
    entity_type: str,
    entity_id: str,
    operation: str,
    payload: dict,
) -> GraphProjectionOutbox:
    """Record a durable graph projection event inside the PostgreSQL transaction."""
    entry = GraphProjectionOutbox(
        entity_type=entity_type,
        entity_id=entity_id,
        operation=operation,
        payload_json=payload,
        status="PENDING",
    )
    db.add(entry)
    return entry


def reconcile_graph_outbox(db: Session, batch_size: int = 100) -> dict:
    """Process pending/failed graph projection outbox entries into FalkorDB."""
    repo = FalkorGraphRepository()
    entries = (
        db.query(GraphProjectionOutbox)
        .filter(GraphProjectionOutbox.status.in_(["PENDING", "FAILED"]))
        .order_by(GraphProjectionOutbox.created_at.asc())
        .limit(batch_size)
        .all()
    )
    synced = 0
    failed = 0
    for entry in entries:
        entry.attempts += 1
        try:
            repo.apply_outbox_entry(entry)
            entry.status = "SYNCED"
            entry.last_error = None
            entry.processed_at = datetime.now(timezone.utc)
            synced += 1
        except Exception as exc:  # noqa: BLE001
            entry.status = "FAILED"
            entry.last_error = str(exc)
            failed += 1
            logger.warning(
                "graph_outbox_sync_failed",
                outbox_id=entry.id,
                operation=entry.operation,
                error=str(exc),
            )
    db.commit()
    return {"processed": len(entries), "synced": synced, "failed": failed}

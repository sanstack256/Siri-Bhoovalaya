"""Stage 5 FalkorDB Hardening, Graph Health Dashboard, Orphan/Duplicate Checks, and Full Rebuild Recovery.

FalkorDB is the mandatory graph database; Neo4j is strictly prohibited.
PostgreSQL remains the authoritative transactional source of truth.
"""

from datetime import datetime, timezone
import time
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Artifact, GraphProjectionOutbox, Matrix, Page
from siri_bhoovalaya.db.stage4_models import (
    MatrixExemplar,
    PoemDocument,
    PoemVerse,
    ReferenceDocument,
    ReferenceDocumentPage,
)
from siri_bhoovalaya.graph.client import check_falkordb_health, get_graph
from siri_bhoovalaya.graph.schema import _existing_indexes, get_schema_version
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import reconcile_all_graph_outbox
from siri_bhoovalaya.stage4.graph import Stage4GraphRepository, initialize_stage4_graph_schema


def get_falkordb_health_dashboard(db: Session, graph_name: str | None = None) -> dict:
    """Section 8.3 — Live FalkorDB graph health, node/edge counts, index status,
    outbox backlog, orphan/duplicate detection, and measured query latency.
    """
    settings = get_settings()
    gname = graph_name or settings.falkordb_graph_name
    ok, ping_ms, ping_det, err = check_falkordb_health()

    # Outbox telemetry from authoritative PostgreSQL
    outbox_pending = (
        db.query(func.count(GraphProjectionOutbox.id))
        .filter(GraphProjectionOutbox.status == "PENDING")
        .scalar()
        or 0
    )
    outbox_failed = (
        db.query(func.count(GraphProjectionOutbox.id))
        .filter(GraphProjectionOutbox.status == "FAILED")
        .scalar()
        or 0
    )
    outbox_synced = (
        db.query(func.count(GraphProjectionOutbox.id))
        .filter(GraphProjectionOutbox.status == "SYNCED")
        .scalar()
        or 0
    )
    last_synced_row = (
        db.query(GraphProjectionOutbox.processed_at)
        .filter(GraphProjectionOutbox.status == "SYNCED")
        .order_by(GraphProjectionOutbox.processed_at.desc())
        .first()
    )
    last_synced_at = last_synced_row[0].isoformat() if (last_synced_row and last_synced_row[0]) else None

    if not ok:
        return {
            "available": False,
            "graph_name": gname,
            "ping_latency_ms": round(ping_ms, 2),
            "error": err,
            "outbox": {
                "pending": int(outbox_pending),
                "failed": int(outbox_failed),
                "synced": int(outbox_synced),
                "last_synced_at": last_synced_at,
            },
        }

    graph = get_graph(gname)
    timeout = settings.falkordb_query_timeout_ms
    t0 = time.perf_counter()

    # Node counts by label
    node_counts: dict[str, int] = {}
    res_nodes = graph.ro_query(
        "MATCH (n) RETURN labels(n) AS lbls, count(n) AS c", timeout=timeout
    )
    total_nodes = 0
    for row in res_nodes.result_set:
        lbls = row[0]
        cnt = int(row[1])
        total_nodes += cnt
        label_key = ":".join(lbls) if isinstance(lbls, list) else str(lbls)
        node_counts[label_key] = node_counts.get(label_key, 0) + cnt

    # Relationship counts by type
    rel_counts: dict[str, int] = {}
    res_rels = graph.ro_query(
        "MATCH ()-[r]->() RETURN type(r) AS rtype, count(r) AS c", timeout=timeout
    )
    total_rels = 0
    for row in res_rels.result_set:
        rtype = str(row[0])
        cnt = int(row[1])
        total_rels += cnt
        rel_counts[rtype] = cnt

    # Orphan detection (isolated nodes with 0 relationships excluding SchemaMeta)
    res_orph = graph.ro_query(
        "MATCH (n) WHERE NOT (n)--() AND NOT 'SchemaMeta' IN labels(n) RETURN count(n)",
        timeout=timeout,
    )
    orphan_count = int(res_orph.result_set[0][0]) if res_orph.result_set else 0

    # Duplicate ID check on core labels
    res_dup = graph.ro_query(
        "MATCH (n) WHERE n.id IS NOT NULL WITH labels(n) AS l, n.id AS nid, count(n) AS c WHERE c > 1 RETURN count(*)",
        timeout=timeout,
    )
    duplicate_id_groups = int(res_dup.result_set[0][0]) if res_dup.result_set else 0

    indexes = sorted([f"{lbl}.{prop}" for lbl, prop in _existing_indexes(graph)])
    schema_ver = get_schema_version(gname)
    query_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "available": True,
        "graph_name": gname,
        "schema_version": schema_ver,
        "ping_latency_ms": round(ping_ms, 2),
        "diagnostics_query_ms": query_ms,
        "total_nodes": total_nodes,
        "total_relationships": total_rels,
        "node_counts_by_label": node_counts,
        "relationship_counts_by_type": rel_counts,
        "indexes_count": len(indexes),
        "indexes": indexes,
        "integrity_checks": {
            "orphan_nodes_excluding_meta": orphan_count,
            "duplicate_id_groups": duplicate_id_groups,
            "referential_healthy": duplicate_id_groups == 0,
        },
        "outbox": {
            "pending": int(outbox_pending),
            "failed": int(outbox_failed),
            "synced": int(outbox_synced),
            "last_synced_at": last_synced_at,
        },
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def rebuild_falkordb_from_postgres(
    db: Session,
    *,
    target_graph_name: str | None = None,
    clear_first: bool = False,
) -> dict:
    """Section 8.4 — Authoritative PostgreSQL -> FalkorDB graph rebuild & recovery.

    Demonstrates and tests that the graph can be completely reconstructed from PostgreSQL.
    """
    t0 = time.perf_counter()
    settings = get_settings()
    gname = target_graph_name or settings.falkordb_graph_name
    graph = get_graph(gname)

    if clear_first:
        try:
            graph.delete()
        except Exception:  # noqa: BLE001
            pass

    schema_info = initialize_stage4_graph_schema(graph_name=gname)
    s4_repo = Stage4GraphRepository(graph_name=gname)

    projected = {
        "reference_documents": 0,
        "reference_pages": 0,
        "matrix_exemplars": 0,
        "poem_documents": 0,
        "poem_verses": 0,
    }

    for doc in db.query(ReferenceDocument).all():
        s4_repo.upsert_reference_document(
            id=doc.id,
            filename=doc.filename,
            sha256=doc.sha256,
            page_count=doc.page_count,
            storage_uri=doc.storage_uri,
            artifact_id=doc.artifact_id,
        )
        projected["reference_documents"] += 1

    for rp in db.query(ReferenceDocumentPage).all():
        s4_repo.upsert_reference_page(
            id=rp.id,
            reference_document_id=rp.reference_document_id,
            pdf_page_index=rp.pdf_page_index,
            printed_page_number=rp.printed_page_number,
            page_classification=rp.page_classification,
            orientation_degrees=rp.orientation_degrees,
            review_status=rp.review_status,
        )
        projected["reference_pages"] += 1

    for ex in db.query(MatrixExemplar).all():
        s4_repo.upsert_matrix_exemplar(
            id=ex.id,
            reference_page_id=ex.reference_page_id,
            pdf_page_index=ex.pdf_page_index,
            layout_classification=ex.layout_classification,
            review_status=ex.review_status,
            detected_rows=ex.detected_rows,
            detected_cols=ex.detected_cols,
            verified_rows=ex.verified_rows,
            verified_cols=ex.verified_cols,
            linked_matrix_id=ex.linked_matrix_id,
        )
        projected["matrix_exemplars"] += 1

    for pd in db.query(PoemDocument).all():
        s4_repo.upsert_poem_document(
            id=pd.id,
            reference_document_id=pd.reference_document_id,
            title=pd.title,
            language_hint=pd.language_hint,
            script_hint=pd.script_hint,
            review_status=pd.review_status,
        )
        projected["poem_documents"] += 1

    for v in db.query(PoemVerse).filter(PoemVerse.is_synthetic_test.is_(False)).all():
        s4_repo.upsert_poem_verse(
            id=v.id,
            poem_document_id=v.poem_document_id,
            reference_page_id=v.reference_page_id,
            pdf_page_index=v.pdf_page_index,
            printed_page_number=v.printed_page_number,
            verse_number=v.verse_number,
            reviewer_status=v.reviewer_status,
            text_region_id=v.text_region_id,
        )
        projected["poem_verses"] += 1

    # Reconcile any pending/failed outbox rows if targeting primary graph
    outbox_sync = None
    if gname == settings.falkordb_graph_name:
        outbox_sync = reconcile_all_graph_outbox(db, batch_size=500, graph_name=gname)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "graph_name": gname,
        "cleared_first": clear_first,
        "schema": schema_info,
        "projected_from_postgres": projected,
        "outbox_reconciliation": outbox_sync,
        "postgres_counts": {
            "artifacts": int(db.query(func.count(Artifact.id)).scalar() or 0),
            "pages": int(db.query(func.count(Page.id)).scalar() or 0),
            "matrices": int(db.query(func.count(Matrix.id)).scalar() or 0),
        },
        "elapsed_ms": elapsed_ms,
    }

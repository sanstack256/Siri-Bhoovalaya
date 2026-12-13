"""Outbox-backed PostgreSQL -> FalkorDB projection and reconciliation for Stage 2 Knowledge entities.

Only APPROVED / SOURCE_VERIFIED / EXPERT_REVIEWED records enter the trusted graph projection by default.
"""

from datetime import datetime, timezone
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.models import GraphProjectionOutbox
from siri_bhoovalaya.graph.repository import FalkorGraphRepository, enqueue_graph_projection
from siri_bhoovalaya.knowledge.graph.repositories.knowledge_repository import KnowledgeGraphRepository
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.stage4.graph import Stage4GraphRepository

logger = get_logger(__name__)

TRUSTED_REVIEW_STATUSES = {"APPROVED", "SOURCE_VERIFIED", "EXPERT_REVIEWED"}

STAGE4_OPERATIONS = {
    "S4_UPSERT_REF_DOC": "upsert_reference_document",
    "S4_UPSERT_REF_PAGE": "upsert_reference_page",
    "S4_UPSERT_EXEMPLAR": "upsert_matrix_exemplar",
    "S4_UPSERT_POEM_DOC": "upsert_poem_document",
    "S4_UPSERT_POEM_VERSE": "upsert_poem_verse",
    "S4_UPSERT_MATRIX_POEM_LINK": "upsert_matrix_poem_link",
    "S4_UPSERT_HYPOTHESIS": "upsert_hypothesis_graph",
}

STAGE2_OPERATIONS = {
    "K_UPSERT_LANGUAGE_FAMILY": "upsert_language_family",
    "K_UPSERT_LANGUAGE": "upsert_language",
    "K_UPSERT_LANGUAGE_VARIETY": "upsert_language_variety",
    "K_UPSERT_SCRIPT_FAMILY": "upsert_script_family",
    "K_UPSERT_SCRIPT": "upsert_script",
    "K_UPSERT_SCRIPT_CHARACTER": "upsert_script_character",
    "K_UPSERT_GLYPH_VARIANT": "upsert_glyph_variant",
    "K_UPSERT_PHONETIC_UNIT": "upsert_phonetic_unit",
    "K_UPSERT_MULA_VARNA": "upsert_mula_varna",
    "K_UPSERT_PHONETIC_REALIZATION": "upsert_phonetic_realization",
    "K_UPSERT_PERIOD": "upsert_period",
    "K_UPSERT_REGION": "upsert_region",
    "K_UPSERT_GENRE": "upsert_genre",
    "K_UPSERT_SOURCE": "upsert_source",
    "K_UPSERT_WITNESS": "upsert_witness",
    "K_UPSERT_PASSAGE": "upsert_passage",
    "K_UPSERT_CLAIM": "upsert_claim",
    "K_UPSERT_EVIDENCE": "upsert_evidence_relationship",
    "K_UPSERT_GRAPHEME": "upsert_grapheme",
    "K_UPSERT_REFERENCE_ENTRY": "upsert_reference_entry",
    "K_UPSERT_NUMERIC_MAPPING": "upsert_numeric_phonetic_mapping",
}


def enqueue_knowledge_projection(
    db: Session,
    entity_type: str,
    entity_id: str,
    operation: str,
    payload: dict,
    reviewer_status: str = "APPROVED",
    allow_unreviewed: bool = False,
) -> GraphProjectionOutbox | None:
    """Enqueue a Stage 2 graph projection event if the record is approved (or explicitly allowed)."""
    if not allow_unreviewed and reviewer_status not in TRUSTED_REVIEW_STATUSES:
        return None
    return enqueue_graph_projection(
        db=db,
        entity_type=entity_type,
        entity_id=entity_id,
        operation=operation,
        payload=payload,
    )


def reconcile_all_graph_outbox(
    db: Session, batch_size: int = 200, graph_name: str | None = None
) -> dict:
    """Reconcile Stages 1, 2, 3, and 4 pending/failed outbox entries into FalkorDB."""
    stage1_repo = FalkorGraphRepository(graph_name=graph_name)
    stage2_repo = KnowledgeGraphRepository(graph_name=graph_name)
    stage4_repo = Stage4GraphRepository(graph_name=graph_name)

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
            if entry.operation in STAGE2_OPERATIONS:
                method = getattr(stage2_repo, STAGE2_OPERATIONS[entry.operation])
                method(**(entry.payload_json or {}))
            elif entry.operation in STAGE4_OPERATIONS:
                method = getattr(stage4_repo, STAGE4_OPERATIONS[entry.operation])
                method(**(entry.payload_json or {}))
            else:
                stage1_repo.apply_outbox_entry(entry)
            entry.status = "SYNCED"
            entry.last_error = None
            entry.processed_at = datetime.now(timezone.utc)
            synced += 1
        except Exception as exc:  # noqa: BLE001
            entry.status = "FAILED"
            entry.last_error = str(exc)
            failed += 1
            logger.warning(
                "knowledge_graph_outbox_failed",
                outbox_id=entry.id,
                operation=entry.operation,
                error=str(exc),
            )
    db.commit()
    return {"processed": len(entries), "synced": synced, "failed": failed}

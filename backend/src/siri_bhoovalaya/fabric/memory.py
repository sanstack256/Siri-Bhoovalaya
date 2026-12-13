"""Stage 4/5 Persistent Knowledge Memory (Intelligence Fabric).

Strictly stores ONLY:
- Human-APPROVED / SOURCE_VERIFIED interpretations
- Explicitly REJECTED hypotheses with counter-evidence
- Deterministic verified position/decode baselines

NEVER promotes unverified/speculative AI outputs into persistent confirmed memory.
Automatically marks impacted memory invalidated when upstream dependencies change.
"""

from datetime import datetime, timezone
import hashlib
import json
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.stage4_models import KnowledgeMemoryItem


ALLOWED_MEMORY_STATUSES = {"APPROVED", "REJECTED", "SOURCE_VERIFIED"}


def _evidence_hash(obj: dict) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def record_verified_memory(
    db: Session,
    *,
    memory_type: str,
    verification_status: str,
    summary: str,
    details: dict,
    workflow_id: str | None = None,
    hypothesis_id: str | None = None,
    decision_id: str | None = None,
    matrix_version_id: str | None = None,
    position_id: str | None = None,
    bandha_version_id: str | None = None,
    mapping_version_id: str | None = None,
    created_by: str = "intelligence_fabric",
) -> KnowledgeMemoryItem:
    """Persist a verified knowledge memory item. Rejects unverified/proposed records."""
    if verification_status not in ALLOWED_MEMORY_STATUSES:
        raise PermissionError(
            f"Cannot store unverified memory item (status={verification_status}); "
            f"allowed statuses: {sorted(ALLOWED_MEMORY_STATUSES)}."
        )
    ev_hash = _evidence_hash(
        {
            "memory_type": memory_type,
            "verification_status": verification_status,
            "summary": summary,
            "details": details,
            "matrix_version_id": matrix_version_id,
            "position_id": position_id,
            "bandha_version_id": bandha_version_id,
            "mapping_version_id": mapping_version_id,
        }
    )
    item = KnowledgeMemoryItem(
        id=str(uuid.uuid4()),
        memory_type=memory_type,
        workflow_id=workflow_id,
        hypothesis_id=hypothesis_id,
        decision_id=decision_id,
        matrix_version_id=matrix_version_id,
        position_id=position_id,
        bandha_version_id=bandha_version_id,
        mapping_version_id=mapping_version_id,
        verification_status=verification_status,
        summary=summary,
        details_json=details,
        evidence_hash=ev_hash,
        created_by=created_by,
    )
    db.add(item)
    db.flush()
    return item


def query_verified_memory(
    db: Session,
    *,
    matrix_version_id: str | None = None,
    position_id: str | None = None,
    bandha_version_id: str | None = None,
    mapping_version_id: str | None = None,
    include_invalidated: bool = False,
    limit: int = 25,
) -> list[KnowledgeMemoryItem]:
    q = db.query(KnowledgeMemoryItem)
    if not include_invalidated:
        q = q.filter(KnowledgeMemoryItem.invalidated_at.is_(None))
    if matrix_version_id:
        q = q.filter(KnowledgeMemoryItem.matrix_version_id == matrix_version_id)
    if position_id:
        q = q.filter(KnowledgeMemoryItem.position_id == position_id)
    if bandha_version_id:
        q = q.filter(KnowledgeMemoryItem.bandha_version_id == bandha_version_id)
    if mapping_version_id:
        q = q.filter(KnowledgeMemoryItem.mapping_version_id == mapping_version_id)
    return q.order_by(KnowledgeMemoryItem.created_at.desc()).limit(limit).all()


def invalidate_memory_for_dependency(
    db: Session,
    *,
    entity_type: str,
    entity_id: str,
    reason: str,
) -> int:
    """Mark active verified memory items depending on changed upstream artifacts as invalidated."""
    q = db.query(KnowledgeMemoryItem).filter(KnowledgeMemoryItem.invalidated_at.is_(None))
    if entity_type in ("matrix_version", "matrix_cell"):
        q = q.filter(KnowledgeMemoryItem.matrix_version_id == entity_id)
    elif entity_type == "position":
        q = q.filter(KnowledgeMemoryItem.position_id == entity_id)
    elif entity_type == "bandha_version":
        q = q.filter(KnowledgeMemoryItem.bandha_version_id == entity_id)
    elif entity_type == "mapping_version":
        q = q.filter(KnowledgeMemoryItem.mapping_version_id == entity_id)
    else:
        return 0

    now = datetime.now(timezone.utc)
    rows = q.all()
    for row in rows:
        row.invalidated_at = now
        row.invalidation_reason = f"{entity_type}:{entity_id} — {reason}"
    if rows:
        db.flush()
    return len(rows)

"""Intelligence Layer & Obsidian Knowledge Graph REST API.

Dedicated endpoints for:
  - Global Graph (filtered, bounded, excludes MatrixCells by default)
  - Local Graph (depth 1/2/3/custom + on-demand MatrixCell expansion)
  - Node Details (full side-panel data + incoming/outgoing edges)
  - Relationship Details (why a link exists + provenance + dimensions)
  - Similar Bandhas, Similar Shlokas, Shared Words, Shared Concepts
  - Discovery Workspace Overview & Filtered Discovery Results
  - Researcher Verification (Accept / Reject with audit trail)
  - Version-Aware Sync & Cache Invalidation
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.intelligence.service import get_intelligence_service

router = APIRouter(prefix="/intelligence", tags=["Intelligence Layer & Obsidian Knowledge Graph"])


class VerifyDiscoveryRequest(BaseModel):
    decision: str = Field(..., description="ACCEPTED | REJECTED | CANDIDATE")
    reviewer_id: str = Field(default="researcher", min_length=1, max_length=128)
    note: str | None = Field(default=None, max_length=2000)
    evidence_ids: list[str] | None = None


class SyncRequest(BaseModel):
    force_rebuild: bool = False


class ExpandCellsRequest(BaseModel):
    limit: int = Field(default=36, ge=1, le=108)


@router.post("/sync")
def api_sync_intelligence_layer(body: SyncRequest | None = None, db: Session = Depends(get_db)):
    """Version-aware sync of verified corpus discoveries and FalkorDB Knowledge Graph."""
    svc = get_intelligence_service()
    return svc.ensure_synced(db, force_rebuild=bool(body.force_rebuild) if body else False)


@router.post("/cache/invalidate")
def api_invalidate_intelligence_cache(db: Session = Depends(get_db)):
    """Explicitly invalidate intelligence sync cache so next query recomputes from current DB state."""
    return get_intelligence_service().invalidate_cache(db)


@router.get("/graph/global")
def api_get_global_knowledge_graph(
    node_types: str | None = Query(default=None, description="Comma-separated node types"),
    relationship_types: str | None = Query(default=None, description="Comma-separated relationship types"),
    puta_id: str | None = Query(default=None),
    bandha_id: str | None = Query(default=None),
    language: str | None = Query(default=None),
    concept_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    include_cells: bool = Query(default=False),
    include_symbols: bool = Query(default=False),
    include_rejected: bool = Query(default=False),
    min_score: float = Query(default=0.0, ge=0.0, le=1.0),
    limit_nodes: int = Query(default=280, ge=1, le=1500),
    limit_edges: int = Query(default=750, ge=1, le=3000),
    db: Session = Depends(get_db),
):
    """Retrieve bounded, filterable Global Knowledge Graph directly from FalkorDB."""
    svc = get_intelligence_service()
    svc.ensure_synced(db)
    nt_list = [x.strip() for x in node_types.split(",") if x.strip()] if node_types else None
    rt_list = [x.strip() for x in relationship_types.split(",") if x.strip()] if relationship_types else None
    return svc.repo.get_global_graph(
        node_types=nt_list,
        relationship_types=rt_list,
        puta_id=puta_id,
        bandha_id=bandha_id,
        language=language,
        concept_id=concept_id,
        search=search,
        include_cells=include_cells,
        include_symbols=include_symbols,
        include_rejected=include_rejected,
        min_score=min_score,
        limit_nodes=limit_nodes,
        limit_edges=limit_edges,
    )


@router.get("/graph/local/{node_id:path}")
def api_get_local_knowledge_graph(
    node_id: str,
    depth: int = Query(default=1, ge=1, le=4),
    include_cells: bool = Query(default=False),
    include_rejected: bool = Query(default=False),
    limit_nodes: int = Query(default=180, ge=1, le=600),
    db: Session = Depends(get_db),
):
    """Retrieve depth-bounded Local Graph centered on a selected Chakra, Shloka, Bandha, Word, or Concept."""
    svc = get_intelligence_service()
    svc.ensure_synced(db)
    try:
        return svc.repo.get_local_graph(
            center_node_id=node_id,
            depth=depth,
            include_cells=include_cells,
            include_rejected=include_rejected,
            limit_nodes=limit_nodes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/graph/local/{node_id:path}/expand-cells")
def api_expand_local_matrix_cells(
    node_id: str,
    body: ExpandCellsRequest | None = None,
    db: Session = Depends(get_db),
):
    """On-demand MatrixCell expansion into Local Graph (keeps Global Graph uncluttered)."""
    svc = get_intelligence_service()
    try:
        return svc.expand_matrix_cells_for_node(db, node_id=node_id, limit=body.limit if body else 36)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/nodes/{node_id:path}")
def api_get_graph_node_details(node_id: str, db: Session = Depends(get_db)):
    """Return full researcher side-panel metadata + incoming/outgoing connections for a node."""
    svc = get_intelligence_service()
    svc.ensure_synced(db)
    try:
        return svc.repo.get_node_details(node_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/relationships/{edge_id:path}")
def api_get_relationship_details(edge_id: str, db: Session = Depends(get_db)):
    """Explain why a relationship exists with scores, dimensions, evidence IDs & provenance."""
    svc = get_intelligence_service()
    svc.ensure_synced(db)
    try:
        return svc.repo.get_relationship_details(edge_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/bandhas/similar")
def api_get_similar_bandhas(
    bandha_id: str | None = Query(default=None),
    chakra_id: str | None = Query(default=None),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    verification_status: str | None = Query(default=None),
    include_rejected: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Return Cross-Bandha mathematical comparisons with separated path, direction, geometric & numerical scores."""
    svc = get_intelligence_service()
    sync_info = svc.ensure_synced(db)
    snap = svc._get_cached_snapshot(db, sync_info["corpus_fingerprint"])
    res = svc.list_discoveries(
        db,
        discovery_type="BANDHA_SIMILARITY",
        bandha_id=bandha_id,
        chakra_id=chakra_id,
        min_confidence=min_confidence,
        verification_status=verification_status,
        include_rejected=include_rejected,
        limit=limit,
        offset=offset,
    )
    return {**res, "bandha_geometries": snap.get("bandha_geometries") or []}


@router.get("/shlokas/similar")
def api_get_similar_shlokas(
    puta_id: str | None = Query(default=None),
    chakra_id: str | None = Query(default=None),
    language: str | None = Query(default=None),
    similarity_type: str | None = Query(default=None, description="numerical | phonetic | lexical | grammatical | semantic | historical"),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    verification_status: str | None = Query(default=None),
    include_rejected: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Return Cross-Shloka comparisons with all 6 independent similarity dimensions preserved separately."""
    return get_intelligence_service().list_discoveries(
        db,
        discovery_type="SHLOKA_SIMILARITY",
        puta_id=puta_id,
        chakra_id=chakra_id,
        language=language,
        similarity_type=similarity_type,
        min_confidence=min_confidence,
        verification_status=verification_status,
        include_rejected=include_rejected,
        limit=limit,
        offset=offset,
    )


@router.get("/shared-words")
def api_get_shared_words(
    language: str | None = Query(default=None),
    min_shlokas: int = Query(default=2, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Return shared Kannada words & historical lemmas recurring across verified ślokas."""
    return get_intelligence_service().get_shared_words(db, language=language, min_shlokas=min_shlokas)


@router.get("/shared-concepts")
def api_get_shared_concepts(
    min_shlokas: int = Query(default=2, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Return shared Jain philosophical & literary concepts across verified ślokas."""
    return get_intelligence_service().get_shared_concepts(db, min_shlokas=min_shlokas)


@router.get("/discoveries")
def api_list_discoveries(
    discovery_type: str | None = Query(default=None),
    puta_id: str | None = Query(default=None),
    chakra_id: str | None = Query(default=None),
    bandha_id: str | None = Query(default=None),
    language: str | None = Query(default=None),
    similarity_type: str | None = Query(default=None),
    min_confidence: float = Query(default=0.0, ge=0.0, le=1.0),
    verification_status: str | None = Query(default=None),
    include_rejected: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Filterable, paginated access to persisted Intelligence Memory discoveries."""
    return get_intelligence_service().list_discoveries(
        db,
        discovery_type=discovery_type,
        puta_id=puta_id,
        chakra_id=chakra_id,
        bandha_id=bandha_id,
        language=language,
        similarity_type=similarity_type,
        min_confidence=min_confidence,
        verification_status=verification_status,
        include_rejected=include_rejected,
        limit=limit,
        offset=offset,
    )


@router.get("/workspace")
def api_get_discovery_workspace(db: Session = Depends(get_db)):
    """Complete Discovery Workspace overview powered by FalkorDB + Intelligence Memory."""
    return get_intelligence_service().get_discovery_workspace_overview(db)


@router.post("/discoveries/{discovery_id:path}/verify")
def api_verify_discovery(
    discovery_id: str,
    body: VerifyDiscoveryRequest,
    db: Session = Depends(get_db),
):
    """Accept or Reject a candidate discovery with immutable audit history and FalkorDB edge sync."""
    svc = get_intelligence_service()
    try:
        return svc.verify_discovery(
            db,
            discovery_id=discovery_id,
            decision=body.decision,
            reviewer_id=body.reviewer_id,
            note=body.note,
            evidence_ids=body.evidence_ids,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

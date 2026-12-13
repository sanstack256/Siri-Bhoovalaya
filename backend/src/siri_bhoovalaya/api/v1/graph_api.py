"""Stage 2 FalkorDB Knowledge Graph Query & Reconciliation REST API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import reconcile_all_graph_outbox
from siri_bhoovalaya.knowledge.graph.queries.knowledge_queries import KnowledgeGraphQueries
from siri_bhoovalaya.workers.celery_app import cache_get_json, cache_set_json

router = APIRouter(prefix="/graph", tags=["Knowledge Graph (FalkorDB)"])


@router.get("/languages/{language_id}")
def graph_language_profile(
    language_id: str,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    cache_key = f"sb:k:lang_profile:{language_id}:{limit}"
    cached = cache_get_json(cache_key)
    if isinstance(cached, dict):
        return {**cached, "cached": True}
    res = KnowledgeGraphQueries().get_language_profile(language_id, limit=limit)
    if not res.get("found"):
        raise HTTPException(status_code=404, detail="Language not found in FalkorDB graph (ensure record is approved and synced).")
    cache_set_json(cache_key, res, ttl_seconds=300)
    return {**res, "cached": False}


@router.get("/scripts/{script_id}")
def graph_script_profile(
    script_id: str,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    cache_key = f"sb:k:script_profile:{script_id}:{limit}"
    cached = cache_get_json(cache_key)
    if isinstance(cached, dict):
        return {**cached, "cached": True}
    res = KnowledgeGraphQueries().get_script_profile(script_id, limit=limit)
    if not res.get("found"):
        raise HTTPException(status_code=404, detail="Script not found in FalkorDB graph.")
    cache_set_json(cache_key, res, ttl_seconds=300)
    return {**res, "cached": False}


@router.get("/witnesses")
def graph_discover_witnesses(
    language_id: str | None = Query(default=None),
    script_id: str | None = Query(default=None),
    period_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return KnowledgeGraphQueries().discover_witnesses(
        language_id=language_id,
        script_id=script_id,
        period_id=period_id,
        region_id=region_id,
        limit=limit,
    )


@router.get("/period-discovery")
def graph_period_discovery(
    year_min: int = Query(...),
    year_max: int = Query(...),
    region_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    if year_min > year_max:
        raise HTTPException(status_code=400, detail="year_min must be <= year_max.")
    return KnowledgeGraphQueries().discover_period_compatible_languages(
        year_min=year_min, year_max=year_max, region_id=region_id, limit=limit
    )


@router.get("/relationships")
def graph_language_script_relationships(
    language_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return KnowledgeGraphQueries().get_language_script_relationships(language_id=language_id, limit=limit)


@router.get("/evidence/{claim_id}")
def graph_evidence_provenance(
    claim_id: str,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    res = KnowledgeGraphQueries().get_claim_evidence_provenance(claim_id, limit=limit)
    if not res.get("found"):
        raise HTTPException(status_code=404, detail="Claim not found in FalkorDB graph.")
    return res


@router.get("/glyphs/{character_id}")
def graph_glyph_exemplars(
    character_id: str,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return KnowledgeGraphQueries().get_glyph_exemplars(character_id, limit=limit)


@router.get("/phonetics/{mula_varna_id}")
def graph_phonetic_relationships(
    mula_varna_id: str,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    return KnowledgeGraphQueries().get_phonetic_relationships(mula_varna_id, limit=limit)


@router.get("/numeric/{numeric_value}")
def graph_numeric_mapping_subgraph(
    numeric_value: int,
    limit: int = Query(default=60, ge=1, le=150),
) -> dict:
    return KnowledgeGraphQueries().get_numeric_mapping_subgraph(numeric_value, limit=limit)


@router.get("/explore")
def graph_explore(
    seed_label: str | None = Query(default=None),
    seed_id: str | None = Query(default=None),
    period_id: str | None = Query(default=None),
    language_id: str | None = Query(default=None),
    script_id: str | None = Query(default=None),
    label_filter: str | None = Query(default=None),
    depth: int = Query(default=1, ge=1, le=2),
    limit: int = Query(default=80, ge=1, le=150),
) -> dict:
    return KnowledgeGraphQueries().explore_graph(
        seed_label=seed_label,
        seed_id=seed_id,
        depth=depth,
        limit=limit,
        period_id=period_id,
        language_id=language_id,
        script_id=script_id,
        label_filter=label_filter,
    )


@router.post("/reconcile")
def graph_reconcile(
    batch_size: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> dict:
    return reconcile_all_graph_outbox(db, batch_size=batch_size)

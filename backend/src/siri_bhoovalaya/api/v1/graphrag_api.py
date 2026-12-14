"""FastAPI endpoints for the Historical Knowledge GraphRAG subsystem (FalkorDB GraphRAG SDK)."""

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.graphrag_models import HistoricalRagDocument, HistoricalRagIngestionLog
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.graphrag.evaluation import run_graphrag_evaluation
from siri_bhoovalaya.graphrag.ontology import ontology_summary
from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service

router = APIRouter(prefix="/graphrag", tags=["Historical Knowledge GraphRAG"])


class HistoricalSourceIngestRequest(BaseModel):
    id: str | None = None
    title: str = Field(..., min_length=1, max_length=512)
    author: str | None = None
    editor: str | None = None
    publication_year: int | None = None
    historical_period: str | None = None
    language: str = Field(default="Old Kannada")
    edition: str | None = None
    publisher: str | None = None
    source_category: str = Field(default="HISTORICAL_DICTIONARY")
    source_url: str | None = None
    licence: str = Field(default="UNSPECIFIED")
    copyright_status: str = Field(default="UNVERIFIED")
    extraction_method: str = Field(default="STRUCTURED_IMPORT")
    ocr_status: str = Field(default="NOT_REQUIRED")
    source_quality: str = Field(default="TIER_B")
    page_or_folio: str | None = None
    review_status: str = Field(default="PENDING_REVIEW")
    entries: list[dict[str, Any]] = Field(default_factory=list)
    passages: list[dict[str, Any]] = Field(default_factory=list)
    raw_text: str | None = None
    chunk_type: str | None = None
    force_update: bool = False


class GraphRAGRetrieveRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    language: str | None = None
    historical_period: str | None = None
    top_k: int = Field(default=10, ge=1, le=25)


class GraphRAGInterpretRequest(BaseModel):
    decoded_text: str = Field(..., min_length=1, max_length=4000)
    decoding_status: str = Field(default="PARTIALLY_DECODED")
    detected_script: str | None = Field(default="Kannada")
    top_k: int = Field(default=8, ge=1, le=20)


@router.get("/health")
def api_graphrag_health(db: Session = Depends(get_db)):
    svc = get_historical_graphrag_service()
    return svc.health_and_status(db)


@router.get("/ontology")
def api_graphrag_ontology():
    return ontology_summary()


@router.get("/sources")
def api_graphrag_list_sources(db: Session = Depends(get_db)):
    docs = db.query(HistoricalRagDocument).order_by(HistoricalRagDocument.created_at.desc()).all()
    return {
        "total": len(docs),
        "items": [
            {
                "id": d.id,
                "source_id": d.source_id,
                "title": d.title,
                "author": d.author,
                "editor": d.editor,
                "publication_year": d.publication_year,
                "historical_period": d.historical_period,
                "language": d.language,
                "source_category": d.source_category,
                "source_quality": d.source_quality,
                "licence": d.licence,
                "review_status": d.review_status,
                "sha256": d.sha256,
                "ingestion_version": d.ingestion_version,
                "processing_status": d.processing_status,
                "graph_sync_status": d.graph_sync_status,
                "chunks_count": d.chunks_count,
                "entities_count": d.entities_count,
                "relationships_count": d.relationships_count,
                "embedding_model_version": d.embedding_model_version,
                "ontology_version": d.ontology_version,
                "last_error": d.last_error,
                "ingested_at": d.ingested_at.isoformat() if d.ingested_at else None,
            }
            for d in docs
        ],
    }


@router.post("/ingest/default-corpus")
def api_graphrag_ingest_default(force_update: bool = Query(default=False), db: Session = Depends(get_db)):
    svc = get_historical_graphrag_service()
    return svc.ingest_default_historical_corpus(db, force_update=force_update)


@router.post("/ingest/source")
def api_graphrag_ingest_source(body: HistoricalSourceIngestRequest, db: Session = Depends(get_db)):
    svc = get_historical_graphrag_service()
    payload = body.model_dump(exclude={"force_update"})
    return svc.ingest_source_payload(db, payload, force_update=body.force_update)


@router.delete("/documents/{document_id}")
def api_graphrag_delete_document(document_id: str, db: Session = Depends(get_db)):
    doc = db.query(HistoricalRagDocument).filter(HistoricalRagDocument.id == document_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail=f"HistoricalRagDocument '{document_id}' not found.")
    svc = get_historical_graphrag_service()
    res = svc.delete_document_projection(db, document_id)
    db.delete(doc)
    db.commit()
    return res


@router.get("/logs")
def api_graphrag_logs(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    logs = (
        db.query(HistoricalRagIngestionLog)
        .order_by(HistoricalRagIngestionLog.created_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "total": len(logs),
        "items": [
            {
                "id": row.id,
                "document_id": row.document_id,
                "operation": row.operation,
                "status": row.status,
                "chunks_processed": row.chunks_processed,
                "entities_created": row.entities_created,
                "relationships_created": row.relationships_created,
                "latency_ms": row.latency_ms,
                "embedding_model": row.embedding_model,
                "llm_model": row.llm_model,
                "error_message": row.error_message,
                "created_at": row.created_at.isoformat(),
            }
            for row in logs
        ],
    }


@router.post("/retrieve")
def api_graphrag_retrieve(body: GraphRAGRetrieveRequest, db: Session = Depends(get_db)):
    svc = get_historical_graphrag_service()
    return svc.hybrid_retrieve(
        db,
        query=body.query,
        language=body.language,
        historical_period=body.historical_period,
        top_k=body.top_k,
    )


@router.post("/interpret")
def api_graphrag_interpret(body: GraphRAGInterpretRequest, db: Session = Depends(get_db)):
    svc = get_historical_graphrag_service()
    return svc.interpret_decoded_text(
        db,
        decoded_text=body.decoded_text,
        decoding_status=body.decoding_status,
        detected_script=body.detected_script,
        top_k=body.top_k,
    )


@router.get("/evaluate")
def api_graphrag_evaluate(k: int = Query(default=5, ge=1, le=15), db: Session = Depends(get_db)):
    return run_graphrag_evaluation(db, k=k)

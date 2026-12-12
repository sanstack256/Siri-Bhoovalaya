"""Stage 2 Historical Knowledge Base REST API endpoints."""

from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.knowledge_models import (
    EvidenceRelationship,
    Genre,
    GeoRegion,
    GlyphVariant,
    HistoricalClaim,
    HistoricalPeriod,
    HistoricalWitness,
    KnowledgeRecordVersion,
    Language,
    LanguageFamily,
    LanguageVariety,
    MulaVarna,
    Passage,
    PhoneticRealization,
    PhoneticUnit,
    Script,
    ScriptCharacter,
    ScriptFamily,
    SeedImportBatch,
    Source,
)
from siri_bhoovalaya.db.models import GraphProjectionOutbox
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import (
    enqueue_knowledge_projection,
    reconcile_all_graph_outbox,
)
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.knowledge.services.qdrant_adapter import QdrantRetrievalAdapter
from siri_bhoovalaya.knowledge.services.seed_import import (
    execute_idempotent_seed_import,
    load_default_seed_file,
    validate_seed_payload,
)
from siri_bhoovalaya.knowledge.services.validation import (
    find_duplicate_language_candidates,
    find_duplicate_script_candidates,
    find_duplicate_source_candidates,
    validate_date_interval,
    validate_witness_dates,
)
from siri_bhoovalaya.schemas.knowledge import (
    ClaimCreate,
    EvidenceCreate,
    GeoRegionCreate,
    GlyphVariantCreate,
    HistoricalPeriodCreate,
    HistoricalWitnessCreate,
    KnowledgeOverviewResponse,
    LanguageCreate,
    LanguageUpdate,
    LanguageVarietyCreate,
    MulaVarnaCreate,
    PassageCreate,
    PhoneticRealizationCreate,
    PhoneticUnitCreate,
    ReviewDecisionRequest,
    ScriptCharacterCreate,
    ScriptCreate,
    SeedImportCreate,
    SourceCreate,
)
from siri_bhoovalaya.services.validation import FileValidationError, validate_upload_bytes
from siri_bhoovalaya.storage.minio_adapter import get_storage
from siri_bhoovalaya.workers.celery_app import get_redis_cache

router = APIRouter(prefix="/knowledge", tags=["Historical Knowledge"])


def _row_dict(obj) -> dict:
    out = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        if isinstance(val, datetime):
            out[col.name] = val.isoformat()
        else:
            out[col.name] = val
    return out


def _record_version(
    db: Session,
    entity_type: str,
    entity_id: str,
    version_number: int,
    prev: dict | None,
    new: dict,
    review_status: str,
    editor_id: str = "researcher",
    reason: str | None = None,
) -> None:
    db.add(
        KnowledgeRecordVersion(
            id=str(uuid.uuid4()),
            entity_type=entity_type,
            entity_id=entity_id,
            version_number=version_number,
            previous_snapshot_json=prev,
            new_snapshot_json=new,
            change_reason=reason,
            editor_id=editor_id,
            review_status=review_status,
        )
    )


def _invalidate_knowledge_cache(prefix: str = "sb:k:") -> None:
    try:
        rc = get_redis_cache()
        keys = rc.keys(f"{prefix}*")
        if keys:
            rc.delete(*keys)
    except Exception:  # noqa: BLE001
        pass


# --- Overview Dashboard ---
@router.get("/overview", response_model=KnowledgeOverviewResponse)
def knowledge_overview(db: Session = Depends(get_db)) -> KnowledgeOverviewResponse:
    pending_reviews = (
        (db.query(func.count(Language.id)).filter(Language.reviewer_status.in_(["DRAFT", "PENDING_REVIEW"])).scalar() or 0)
        + (db.query(func.count(Script.id)).filter(Script.reviewer_status.in_(["DRAFT", "PENDING_REVIEW"])).scalar() or 0)
        + (db.query(func.count(HistoricalWitness.id)).filter(HistoricalWitness.reviewer_status.in_(["DRAFT", "PENDING_REVIEW"])).scalar() or 0)
        + (db.query(func.count(HistoricalClaim.id)).filter(HistoricalClaim.reviewer_status.in_(["DRAFT", "PENDING_REVIEW"])).scalar() or 0)
    )
    return KnowledgeOverviewResponse(
        languages=db.query(func.count(Language.id)).scalar() or 0,
        language_varieties=db.query(func.count(LanguageVariety.id)).scalar() or 0,
        scripts=db.query(func.count(Script.id)).scalar() or 0,
        script_characters=db.query(func.count(ScriptCharacter.id)).scalar() or 0,
        glyph_variants=db.query(func.count(GlyphVariant.id)).scalar() or 0,
        phonetic_units=db.query(func.count(PhoneticUnit.id)).scalar() or 0,
        mula_varnas=db.query(func.count(MulaVarna.id)).scalar() or 0,
        historical_periods=db.query(func.count(HistoricalPeriod.id)).scalar() or 0,
        regions=db.query(func.count(GeoRegion.id)).scalar() or 0,
        historical_witnesses=db.query(func.count(HistoricalWitness.id)).scalar() or 0,
        sources=db.query(func.count(Source.id)).scalar() or 0,
        passages=db.query(func.count(Passage.id)).scalar() or 0,
        verified_claims=db.query(func.count(HistoricalClaim.id)).filter(HistoricalClaim.reviewer_status == "APPROVED").scalar() or 0,
        pending_reviews=pending_reviews,
        contradictory_claims=db.query(func.count(EvidenceRelationship.id)).filter(EvidenceRelationship.relationship_type == "CONTRADICTS").scalar() or 0,
        outbox_pending=db.query(func.count(GraphProjectionOutbox.id)).filter(GraphProjectionOutbox.status == "PENDING").scalar() or 0,
        outbox_failed=db.query(func.count(GraphProjectionOutbox.id)).filter(GraphProjectionOutbox.status == "FAILED").scalar() or 0,
        qdrant_status=QdrantRetrievalAdapter().status(),
        timestamp=datetime.now(timezone.utc),
    )


# --- Languages ---
@router.post("/languages", status_code=status.HTTP_201_CREATED)
def create_language(payload: LanguageCreate, db: Session = Depends(get_db)) -> dict:
    date_errs = validate_date_interval("Earliest attestation", payload.earliest_attestation_min, payload.earliest_attestation_max)
    date_errs += validate_date_interval("Latest attestation", payload.latest_attestation_min, payload.latest_attestation_max)
    if date_errs:
        raise HTTPException(status_code=400, detail="; ".join(date_errs))

    dups = find_duplicate_language_candidates(db, payload.canonical_name, payload.alternate_names)
    lang = Language(
        id=payload.id or str(uuid.uuid4()),
        canonical_name=payload.canonical_name.strip(),
        native_name=payload.native_name,
        alternate_names=payload.alternate_names,
        language_family_id=payload.language_family_id,
        language_branch_id=payload.language_branch_id,
        language_type=payload.language_type,
        historical_stage=payload.historical_stage,
        geographic_scope=payload.geographic_scope,
        earliest_attestation_min=payload.earliest_attestation_min,
        earliest_attestation_max=payload.earliest_attestation_max,
        latest_attestation_min=payload.latest_attestation_min,
        latest_attestation_max=payload.latest_attestation_max,
        description=payload.description,
        status=payload.status,
        reviewer_status="DRAFT",
        source_ids=payload.source_ids,
    )
    db.add(lang)
    db.flush()
    _record_version(db, "Language", lang.id, 1, None, _row_dict(lang), "DRAFT", reason="Initial creation")
    db.commit()
    db.refresh(lang)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(lang), "duplicate_candidates": dups}


@router.get("/languages")
def list_languages(
    search: str | None = Query(default=None),
    reviewer_status: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(Language)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(Language.canonical_name.ilike(pat) | Language.geographic_scope.ilike(pat))
    if reviewer_status:
        q = q.filter(Language.reviewer_status == reviewer_status)
    if status_filter:
        q = q.filter(Language.status == status_filter)
    total = q.count()
    items = q.order_by(Language.canonical_name.asc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(x) for x in items], "total": total, "limit": limit, "offset": offset}


@router.get("/languages/{language_id}")
def get_language(language_id: str, db: Session = Depends(get_db)) -> dict:
    lang = db.query(Language).filter(Language.id == language_id).first()
    if lang is None:
        raise HTTPException(status_code=404, detail="Language not found.")
    varieties = db.query(LanguageVariety).filter(LanguageVariety.parent_language_id == lang.id).all()
    witnesses = db.query(HistoricalWitness).filter(HistoricalWitness.language_id == lang.id).all()
    claims = db.query(HistoricalClaim).filter(HistoricalClaim.subject_type == "Language", HistoricalClaim.subject_id == lang.id).all()
    return {
        "item": _row_dict(lang),
        "varieties": [_row_dict(v) for v in varieties],
        "witnesses": [_row_dict(w) for w in witnesses],
        "claims": [_row_dict(c) for c in claims],
    }


@router.patch("/languages/{language_id}")
def update_language(language_id: str, payload: LanguageUpdate, db: Session = Depends(get_db)) -> dict:
    lang = db.query(Language).filter(Language.id == language_id).first()
    if lang is None:
        raise HTTPException(status_code=404, detail="Language not found.")
    prev = _row_dict(lang)
    data = payload.model_dump(exclude_unset=True, exclude={"change_reason", "editor_id"})
    for k, v in data.items():
        setattr(lang, k, v)
    lang.version += 1
    db.flush()
    _record_version(
        db, "Language", lang.id, lang.version, prev, _row_dict(lang),
        lang.reviewer_status, editor_id=payload.editor_id, reason=payload.change_reason
    )
    if lang.reviewer_status == "APPROVED":
        enqueue_knowledge_projection(
            db, "Language", lang.id, "K_UPSERT_LANGUAGE",
            {
                "id": lang.id, "canonical_name": lang.canonical_name, "native_name": lang.native_name,
                "historical_stage": lang.historical_stage, "geographic_scope": lang.geographic_scope,
                "earliest_attestation_min": lang.earliest_attestation_min,
                "earliest_attestation_max": lang.earliest_attestation_max,
                "status": lang.status, "reviewer_status": lang.reviewer_status,
                "language_family_id": lang.language_family_id,
            },
            reviewer_status=lang.reviewer_status,
        )
    db.commit()
    reconcile_all_graph_outbox(db, batch_size=50)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(lang)}


# --- Language Varieties ---
@router.post("/language-varieties", status_code=status.HTTP_201_CREATED)
def create_language_variety(payload: LanguageVarietyCreate, db: Session = Depends(get_db)) -> dict:
    parent = db.query(Language).filter(Language.id == payload.parent_language_id).first()
    if parent is None:
        raise HTTPException(status_code=404, detail="Parent language not found.")
    v = LanguageVariety(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(v)
    db.commit()
    db.refresh(v)
    return {"item": _row_dict(v)}


@router.get("/language-varieties")
def list_language_varieties(parent_language_id: str | None = Query(default=None), db: Session = Depends(get_db)) -> dict:
    q = db.query(LanguageVariety)
    if parent_language_id:
        q = q.filter(LanguageVariety.parent_language_id == parent_language_id)
    items = q.order_by(LanguageVariety.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/language-varieties/{variety_id}")
def get_language_variety(variety_id: str, db: Session = Depends(get_db)) -> dict:
    v = db.query(LanguageVariety).filter(LanguageVariety.id == variety_id).first()
    if v is None:
        raise HTTPException(status_code=404, detail="Language variety not found.")
    return {"item": _row_dict(v)}


# --- Scripts ---
@router.post("/scripts", status_code=status.HTTP_201_CREATED)
def create_script(payload: ScriptCreate, db: Session = Depends(get_db)) -> dict:
    errs = validate_date_interval("Script start", payload.period_start_min, payload.period_start_max)
    errs += validate_date_interval("Script end", payload.period_end_min, payload.period_end_max)
    if errs:
        raise HTTPException(status_code=400, detail="; ".join(errs))
    dups = find_duplicate_script_candidates(db, payload.canonical_name, payload.alternate_names)
    sc = Script(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(sc)
    db.flush()
    _record_version(db, "Script", sc.id, 1, None, _row_dict(sc), "DRAFT", reason="Initial creation")
    db.commit()
    db.refresh(sc)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(sc), "duplicate_candidates": dups}


@router.get("/scripts")
def list_scripts(
    search: str | None = Query(default=None),
    reviewer_status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(Script)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(Script.canonical_name.ilike(pat) | Script.geographic_region.ilike(pat))
    if reviewer_status:
        q = q.filter(Script.reviewer_status == reviewer_status)
    total = q.count()
    items = q.order_by(Script.canonical_name.asc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(x) for x in items], "total": total, "limit": limit, "offset": offset}


@router.get("/scripts/{script_id}")
def get_script(script_id: str, db: Session = Depends(get_db)) -> dict:
    sc = db.query(Script).filter(Script.id == script_id).first()
    if sc is None:
        raise HTTPException(status_code=404, detail="Script not found.")
    chars = db.query(ScriptCharacter).filter(ScriptCharacter.script_id == sc.id).all()
    return {"item": _row_dict(sc), "characters": [_row_dict(c) for c in chars]}


# --- Script Characters ---
@router.post("/script-characters", status_code=status.HTTP_201_CREATED)
def create_script_character(payload: ScriptCharacterCreate, db: Session = Depends(get_db)) -> dict:
    sc = db.query(Script).filter(Script.id == payload.script_id).first()
    if sc is None:
        raise HTTPException(status_code=404, detail="Parent script not found.")
    ch = ScriptCharacter(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return {"item": _row_dict(ch)}


@router.get("/scripts/{script_id}/characters")
def list_script_characters(script_id: str, db: Session = Depends(get_db)) -> dict:
    items = db.query(ScriptCharacter).filter(ScriptCharacter.script_id == script_id).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/script-characters/{char_id}")
def get_script_character(char_id: str, db: Session = Depends(get_db)) -> dict:
    ch = db.query(ScriptCharacter).filter(ScriptCharacter.id == char_id).first()
    if ch is None:
        raise HTTPException(status_code=404, detail="Script character not found.")
    variants = db.query(GlyphVariant).filter(GlyphVariant.script_character_id == ch.id).all()
    return {"item": _row_dict(ch), "variants": [_row_dict(v) for v in variants]}


# --- Glyph Variants (supports MinIO exemplar image preservation) ---
@router.post("/glyph-variants", status_code=status.HTTP_201_CREATED)
def create_glyph_variant(payload: GlyphVariantCreate, db: Session = Depends(get_db)) -> dict:
    ch = db.query(ScriptCharacter).filter(ScriptCharacter.id == payload.script_character_id).first()
    if ch is None:
        raise HTTPException(status_code=404, detail="Script character not found.")
    gv = GlyphVariant(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(gv)
    db.commit()
    db.refresh(gv)
    return {"item": _row_dict(gv)}


@router.post("/glyph-variants/{variant_id}/image")
async def upload_glyph_variant_image(
    variant_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)
) -> dict:
    gv = db.query(GlyphVariant).filter(GlyphVariant.id == variant_id).first()
    if gv is None:
        raise HTTPException(status_code=404, detail="Glyph variant not found.")
    data = await file.read()
    try:
        validated = validate_upload_bytes(data, file.filename)
    except FileValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not validated.detected_mime.startswith("image/"):
        raise HTTPException(status_code=400, detail="Glyph exemplar must be an image file.")
    settings = get_settings()
    stored = get_storage().put_bytes(
        bucket=settings.minio_bucket_derived,
        key=f"knowledge/glyphs/{gv.id}/exemplar{validated.canonical_extension}",
        data=data,
        content_type=validated.detected_mime,
    )
    gv.glyph_image_uri = stored.uri
    db.commit()
    return {"id": gv.id, "glyph_image_uri": stored.uri, "sha256": stored.sha256}


@router.get("/glyph-variants/{variant_id}/image")
def get_glyph_variant_image(variant_id: str, db: Session = Depends(get_db)) -> Response:
    gv = db.query(GlyphVariant).filter(GlyphVariant.id == variant_id).first()
    if gv is None or not gv.glyph_image_uri:
        raise HTTPException(status_code=404, detail="Glyph exemplar image not found.")
    data = get_storage().get_bytes(gv.glyph_image_uri)
    return Response(content=data, media_type="image/png")


@router.get("/glyph-variants")
def list_glyph_variants(
    script_character_id: str | None = Query(default=None),
    historical_period_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(GlyphVariant)
    if script_character_id:
        q = q.filter(GlyphVariant.script_character_id == script_character_id)
    if historical_period_id:
        q = q.filter(GlyphVariant.historical_period_id == historical_period_id)
    if region_id:
        q = q.filter(GlyphVariant.region_id == region_id)
    items = q.order_by(GlyphVariant.created_at.desc()).limit(200).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/glyph-variants/{variant_id}")
def get_glyph_variant(variant_id: str, db: Session = Depends(get_db)) -> dict:
    gv = db.query(GlyphVariant).filter(GlyphVariant.id == variant_id).first()
    if gv is None:
        raise HTTPException(status_code=404, detail="Glyph variant not found.")
    return {"item": _row_dict(gv)}


# --- Phonetic Catalogue & Mula-Varna ---
@router.post("/phonetic-units", status_code=status.HTTP_201_CREATED)
def create_phonetic_unit(payload: PhoneticUnitCreate, db: Session = Depends(get_db)) -> dict:
    pu = PhoneticUnit(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(pu)
    db.commit()
    db.refresh(pu)
    return {"item": _row_dict(pu)}


@router.get("/phonetic-units")
def list_phonetic_units(db: Session = Depends(get_db)) -> dict:
    items = db.query(PhoneticUnit).order_by(PhoneticUnit.canonical_identifier.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.post("/mula-varnas", status_code=status.HTTP_201_CREATED)
def create_mula_varna(payload: MulaVarnaCreate, db: Session = Depends(get_db)) -> dict:
    mv = MulaVarna(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(mv)
    db.commit()
    db.refresh(mv)
    return {"item": _row_dict(mv)}


@router.get("/mula-varnas")
def list_mula_varnas(db: Session = Depends(get_db)) -> dict:
    items = db.query(MulaVarna).order_by(MulaVarna.canonical_identifier.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.post("/phonetic-realizations", status_code=status.HTTP_201_CREATED)
def create_phonetic_realization(payload: PhoneticRealizationCreate, db: Session = Depends(get_db)) -> dict:
    pr = PhoneticRealization(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(pr)
    db.commit()
    db.refresh(pr)
    return {"item": _row_dict(pr)}


# --- Historical Periods, Regions, Genres ---
@router.post("/periods", status_code=status.HTTP_201_CREATED)
def create_period(payload: HistoricalPeriodCreate, db: Session = Depends(get_db)) -> dict:
    errs = validate_date_interval("Period start", payload.start_year_min, payload.start_year_max)
    errs += validate_date_interval("Period end", payload.end_year_min, payload.end_year_max)
    if errs:
        raise HTTPException(status_code=400, detail="; ".join(errs))
    p = HistoricalPeriod(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"item": _row_dict(p)}


@router.get("/periods")
def list_periods(db: Session = Depends(get_db)) -> dict:
    items = db.query(HistoricalPeriod).order_by(HistoricalPeriod.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.post("/regions", status_code=status.HTTP_201_CREATED)
def create_region(payload: GeoRegionCreate, db: Session = Depends(get_db)) -> dict:
    r = GeoRegion(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(r)
    db.commit()
    db.refresh(r)
    return {"item": _row_dict(r)}


@router.get("/regions")
def list_regions(db: Session = Depends(get_db)) -> dict:
    items = db.query(GeoRegion).order_by(GeoRegion.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/genres")
def list_genres(db: Session = Depends(get_db)) -> dict:
    items = db.query(Genre).order_by(Genre.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


# --- Sources ---
@router.post("/sources", status_code=status.HTTP_201_CREATED)
def create_source(payload: SourceCreate, db: Session = Depends(get_db)) -> dict:
    dups = find_duplicate_source_candidates(db, payload.title, payload.doi, payload.isbn)
    src = Source(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(src)
    db.commit()
    db.refresh(src)
    return {"item": _row_dict(src), "duplicate_candidates": dups}


@router.get("/sources")
def list_sources(
    search: str | None = Query(default=None),
    source_quality: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(Source)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(Source.title.ilike(pat) | Source.author.ilike(pat))
    if source_quality:
        q = q.filter(Source.source_quality == source_quality)
    total = q.count()
    items = q.order_by(Source.created_at.desc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(x) for x in items], "total": total, "limit": limit, "offset": offset}


@router.get("/sources/{source_id}")
def get_source(source_id: str, db: Session = Depends(get_db)) -> dict:
    src = db.query(Source).filter(Source.id == source_id).first()
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    claims = db.query(HistoricalClaim).filter(HistoricalClaim.source_id == src.id).all()
    return {"item": _row_dict(src), "claims": [_row_dict(c) for c in claims]}


# --- Historical Witnesses ---
@router.post("/witnesses", status_code=status.HTTP_201_CREATED)
def create_witness(payload: HistoricalWitnessCreate, db: Session = Depends(get_db)) -> dict:
    date_check = validate_witness_dates(
        payload.composition_date_min,
        payload.composition_date_max,
        payload.manuscript_date_min,
        payload.manuscript_date_max,
        payload.edition_date_min,
        payload.edition_date_max,
    )
    if not date_check["valid"]:
        raise HTTPException(status_code=400, detail="; ".join(date_check["errors"]))

    w = HistoricalWitness(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(w)
    db.flush()
    _record_version(db, "HistoricalWitness", w.id, 1, None, _row_dict(w), "DRAFT", reason="Initial creation")
    db.commit()
    db.refresh(w)
    return {"item": _row_dict(w), "chronology_warnings": date_check["warnings"]}


@router.get("/witnesses")
def list_witnesses(
    search: str | None = Query(default=None),
    language_id: str | None = Query(default=None),
    script_id: str | None = Query(default=None),
    witness_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(HistoricalWitness)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(HistoricalWitness.title.ilike(pat) | HistoricalWitness.author_or_attribution.ilike(pat))
    if language_id:
        q = q.filter(HistoricalWitness.language_id == language_id)
    if script_id:
        q = q.filter(HistoricalWitness.script_id == script_id)
    if witness_type:
        q = q.filter(HistoricalWitness.witness_type == witness_type)
    total = q.count()
    items = q.order_by(HistoricalWitness.created_at.desc()).offset(offset).limit(limit).all()
    return {"items": [_row_dict(x) for x in items], "total": total, "limit": limit, "offset": offset}


@router.get("/witnesses/{witness_id}")
def get_witness(witness_id: str, db: Session = Depends(get_db)) -> dict:
    w = db.query(HistoricalWitness).filter(HistoricalWitness.id == witness_id).first()
    if w is None:
        raise HTTPException(status_code=404, detail="Historical witness not found.")
    passages = db.query(Passage).filter(Passage.witness_id == w.id).all()
    return {"item": _row_dict(w), "passages": [_row_dict(p) for p in passages]}


# --- Passages ---
@router.post("/passages", status_code=status.HTTP_201_CREATED)
def create_passage(payload: PassageCreate, db: Session = Depends(get_db)) -> dict:
    w = db.query(HistoricalWitness).filter(HistoricalWitness.id == payload.witness_id).first()
    if w is None:
        raise HTTPException(status_code=404, detail="Parent witness not found.")
    norm = normalize_passage_text(payload.original_text)
    p = Passage(
        id=payload.id or str(uuid.uuid4()),
        **payload.model_dump(exclude={"id"}),
        normalization_version=norm["normalization_version"],
        normalized_text=norm["normalized_text"],
        normalization_rules_json=norm["rules_applied"],
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"item": _row_dict(p)}


@router.get("/passages")
def list_passages(witness_id: str | None = Query(default=None), db: Session = Depends(get_db)) -> dict:
    q = db.query(Passage)
    if witness_id:
        q = q.filter(Passage.witness_id == witness_id)
    items = q.order_by(Passage.created_at.desc()).limit(100).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/passages/{passage_id}")
def get_passage(passage_id: str, db: Session = Depends(get_db)) -> dict:
    p = db.query(Passage).filter(Passage.id == passage_id).first()
    if p is None:
        raise HTTPException(status_code=404, detail="Passage not found.")
    return {"item": _row_dict(p)}


# --- Claims & Evidence ---
@router.post("/claims", status_code=status.HTTP_201_CREATED)
def create_claim(payload: ClaimCreate, db: Session = Depends(get_db)) -> dict:
    errs = validate_date_interval("Claim date", payload.date_min, payload.date_max)
    if errs:
        raise HTTPException(status_code=400, detail="; ".join(errs))
    c = HistoricalClaim(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(c)
    db.flush()
    _record_version(db, "HistoricalClaim", c.id, 1, None, _row_dict(c), "DRAFT", reason="Initial claim")
    db.commit()
    db.refresh(c)
    return {"item": _row_dict(c)}


@router.get("/claims")
def list_claims(
    subject_type: str | None = Query(default=None),
    subject_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(HistoricalClaim)
    if subject_type:
        q = q.filter(HistoricalClaim.subject_type == subject_type)
    if subject_id:
        q = q.filter(HistoricalClaim.subject_id == subject_id)
    items = q.order_by(HistoricalClaim.created_at.desc()).limit(100).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/claims/{claim_id}")
def get_claim(claim_id: str, db: Session = Depends(get_db)) -> dict:
    c = db.query(HistoricalClaim).filter(HistoricalClaim.id == claim_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Historical claim not found.")
    ev = db.query(EvidenceRelationship).filter(EvidenceRelationship.claim_id == c.id).all()
    return {"item": _row_dict(c), "evidence": [_row_dict(e) for e in ev]}


@router.post("/claims/{claim_id}/evidence", status_code=status.HTTP_201_CREATED)
def attach_evidence(claim_id: str, payload: EvidenceCreate, db: Session = Depends(get_db)) -> dict:
    c = db.query(HistoricalClaim).filter(HistoricalClaim.id == claim_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Historical claim not found.")
    src = db.query(Source).filter(Source.id == payload.source_id).first()
    if src is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    ev = EvidenceRelationship(
        id=payload.id or str(uuid.uuid4()),
        claim_id=claim_id,
        **payload.model_dump(exclude={"id"}),
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return {"item": _row_dict(ev)}


@router.get("/claims/{claim_id}/provenance")
def get_claim_provenance(claim_id: str, db: Session = Depends(get_db)) -> dict:
    c = db.query(HistoricalClaim).filter(HistoricalClaim.id == claim_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Historical claim not found.")
    rels = db.query(EvidenceRelationship).filter(EvidenceRelationship.claim_id == c.id).all()
    src_ids = list({r.source_id for r in rels} | ({c.source_id} if c.source_id else set()))
    sources = {s.id: _row_dict(s) for s in db.query(Source).filter(Source.id.in_(src_ids)).all()} if src_ids else {}
    supporting = []
    contradicting = []
    other = []
    for r in rels:
        entry = {**_row_dict(r), "source": sources.get(r.source_id)}
        if r.relationship_type == "SUPPORTS":
            supporting.append(entry)
        elif r.relationship_type == "CONTRADICTS":
            contradicting.append(entry)
        else:
            other.append(entry)
    return {
        "claim": _row_dict(c),
        "primary_source": sources.get(c.source_id) if c.source_id else None,
        "supporting": supporting,
        "contradicting": contradicting,
        "qualifying_or_uncertain": other,
    }


# --- Unified Reviewer Approval Workflow & FalkorDB Projection ---
_ENTITY_MODEL_MAP = {
    "Language": (Language, "reviewer_status", "K_UPSERT_LANGUAGE"),
    "LanguageVariety": (LanguageVariety, "reviewer_status", "K_UPSERT_LANGUAGE_VARIETY"),
    "Script": (Script, "reviewer_status", "K_UPSERT_SCRIPT"),
    "ScriptCharacter": (ScriptCharacter, "reviewer_status", "K_UPSERT_SCRIPT_CHARACTER"),
    "GlyphVariant": (GlyphVariant, "review_status", "K_UPSERT_GLYPH_VARIANT"),
    "PhoneticUnit": (PhoneticUnit, "review_status", "K_UPSERT_PHONETIC_UNIT"),
    "MulaVarna": (MulaVarna, "review_status", "K_UPSERT_MULA_VARNA"),
    "PhoneticRealization": (PhoneticRealization, "review_status", "K_UPSERT_PHONETIC_REALIZATION"),
    "HistoricalPeriod": (HistoricalPeriod, "reviewer_status", "K_UPSERT_PERIOD"),
    "Region": (GeoRegion, "reviewer_status", "K_UPSERT_REGION"),
    "Source": (Source, "verification_status", "K_UPSERT_SOURCE"),
    "HistoricalWitness": (HistoricalWitness, "reviewer_status", "K_UPSERT_WITNESS"),
    "Passage": (Passage, "reviewer_status", "K_UPSERT_PASSAGE"),
    "HistoricalClaim": (HistoricalClaim, "reviewer_status", "K_UPSERT_CLAIM"),
    "EvidenceRelationship": (EvidenceRelationship, "reviewer_status", "K_UPSERT_EVIDENCE"),
}


def _build_projection_payload(entity_type: str, obj) -> dict:
    if entity_type == "Language":
        return {
            "id": obj.id, "canonical_name": obj.canonical_name, "native_name": obj.native_name,
            "historical_stage": obj.historical_stage, "geographic_scope": obj.geographic_scope,
            "earliest_attestation_min": obj.earliest_attestation_min,
            "earliest_attestation_max": obj.earliest_attestation_max,
            "status": obj.status, "reviewer_status": obj.reviewer_status,
            "language_family_id": obj.language_family_id,
        }
    if entity_type == "LanguageVariety":
        return {
            "id": obj.id, "parent_language_id": obj.parent_language_id,
            "canonical_name": obj.canonical_name, "variety_type": obj.variety_type,
            "historical_stage": obj.historical_stage, "geographic_region": obj.geographic_region,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "Script":
        return {
            "id": obj.id, "canonical_name": obj.canonical_name, "historical_type": obj.historical_type,
            "geographic_region": obj.geographic_region, "writing_direction": obj.writing_direction,
            "unicode_status": obj.unicode_status, "reviewer_status": obj.reviewer_status,
            "script_family_id": obj.script_family_id,
        }
    if entity_type == "ScriptCharacter":
        return {
            "id": obj.id, "script_id": obj.script_id, "canonical_character": obj.canonical_character,
            "unicode_codepoint": obj.unicode_codepoint, "transliteration": obj.transliteration,
            "character_category": obj.character_category, "glyph_image_uri": obj.glyph_image_uri,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "GlyphVariant":
        return {
            "id": obj.id, "script_character_id": obj.script_character_id,
            "variant_type": obj.variant_type, "glyph_image_uri": obj.glyph_image_uri,
            "shape_description": obj.shape_description, "dating_basis": obj.dating_basis,
            "historical_period_id": obj.historical_period_id, "region_id": obj.region_id,
            "source_id": obj.source_id, "review_status": obj.review_status,
        }
    if entity_type == "PhoneticUnit":
        return {
            "id": obj.id, "canonical_identifier": obj.canonical_identifier,
            "ipa_or_description": obj.ipa_or_description, "review_status": obj.review_status,
        }
    if entity_type == "MulaVarna":
        return {
            "id": obj.id, "canonical_identifier": obj.canonical_identifier,
            "source_label": obj.source_label, "source_id": obj.source_id,
            "review_status": obj.review_status,
        }
    if entity_type == "PhoneticRealization":
        return {
            "id": obj.id, "mula_varna_id": obj.mula_varna_id,
            "phonetic_unit_id": obj.phonetic_unit_id, "script_character_id": obj.script_character_id,
            "source_id": obj.source_id, "mapping_version": obj.mapping_version,
            "confidence": obj.confidence, "review_status": obj.review_status,
        }
    if entity_type == "HistoricalPeriod":
        return {
            "id": obj.id, "canonical_name": obj.canonical_name,
            "start_year_min": obj.start_year_min, "start_year_max": obj.start_year_max,
            "end_year_min": obj.end_year_min, "end_year_max": obj.end_year_max,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "Region":
        return {
            "id": obj.id, "canonical_name": obj.canonical_name,
            "geographic_type": obj.geographic_type, "modern_comparator": obj.modern_comparator,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "Source":
        return {
            "id": obj.id, "title": obj.title, "source_type": obj.source_type,
            "author": obj.author, "publication_year": obj.publication_year,
            "source_quality": obj.source_quality, "licence": obj.licence,
            "verification_status": obj.verification_status,
        }
    if entity_type == "HistoricalWitness":
        return {
            "id": obj.id, "title": obj.title, "witness_type": obj.witness_type,
            "dating_basis": obj.dating_basis,
            "composition_date_min": obj.composition_date_min, "composition_date_max": obj.composition_date_max,
            "manuscript_date_min": obj.manuscript_date_min, "manuscript_date_max": obj.manuscript_date_max,
            "edition_date_min": obj.edition_date_min, "edition_date_max": obj.edition_date_max,
            "language_id": obj.language_id, "language_variety_id": obj.language_variety_id,
            "script_id": obj.script_id, "period_id": obj.period_id,
            "region_id": obj.region_id, "genre_id": obj.genre_id,
            "source_id": obj.source_id, "reliability": obj.reliability,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "Passage":
        return {
            "id": obj.id, "witness_id": obj.witness_id, "source_id": obj.source_id,
            "language_variety_id": obj.language_variety_id, "script_id": obj.script_id,
            "segment_type": obj.segment_type, "page_or_folio_start": obj.page_or_folio_start,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "HistoricalClaim":
        return {
            "id": obj.id, "subject_type": obj.subject_type, "subject_id": obj.subject_id,
            "predicate": obj.predicate, "claim_text": obj.claim_text,
            "epistemic_category": obj.epistemic_category, "source_id": obj.source_id,
            "page_or_folio": obj.page_or_folio, "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "EvidenceRelationship":
        return {
            "id": obj.id, "claim_id": obj.claim_id, "source_id": obj.source_id,
            "relationship_type": obj.relationship_type, "page_or_folio": obj.page_or_folio,
            "notes": obj.notes, "confidence": obj.confidence,
            "reviewer_status": obj.reviewer_status,
        }
    raise ValueError(f"Unsupported entity type: {entity_type}")


@router.post("/review/{entity_type}/{entity_id}")
def review_knowledge_record(
    entity_type: str,
    entity_id: str,
    payload: ReviewDecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    if entity_type not in _ENTITY_MODEL_MAP:
        raise HTTPException(status_code=400, detail=f"Unsupported entity type: {entity_type}")
    model_cls, status_attr, proj_op = _ENTITY_MODEL_MAP[entity_type]
    obj = db.query(model_cls).filter(model_cls.id == entity_id).first()
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{entity_type} not found.")

    prev = _row_dict(obj)
    setattr(obj, status_attr, payload.reviewer_status)
    if hasattr(obj, "version"):
        obj.version += 1
    ver_num = getattr(obj, "version", 1)
    db.flush()
    _record_version(
        db, entity_type, entity_id, ver_num, prev, _row_dict(obj),
        payload.reviewer_status, editor_id=payload.reviewer_id, reason=payload.reason
    )
    if payload.reviewer_status == "APPROVED":
        enqueue_knowledge_projection(
            db=db,
            entity_type=entity_type,
            entity_id=entity_id,
            operation=proj_op,
            payload=_build_projection_payload(entity_type, obj),
            reviewer_status="APPROVED",
        )
    db.commit()
    sync_res = reconcile_all_graph_outbox(db, batch_size=100)
    _invalidate_knowledge_cache()
    return {"entity_type": entity_type, "entity_id": entity_id, "reviewer_status": payload.reviewer_status, "graph_sync": sync_res}


# --- Seed Imports ---
@router.post("/imports", status_code=status.HTTP_201_CREATED)
def create_seed_import(payload: SeedImportCreate, db: Session = Depends(get_db)) -> dict:
    data = load_default_seed_file() if payload.use_default_seed else (payload.payload or {})
    batch = SeedImportBatch(
        id=str(uuid.uuid4()),
        source_name=payload.source_name,
        file_format=payload.file_format,
        status="DRAFT",
        payload_json=data,
        created_by=payload.created_by,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return {"item": _row_dict(batch)}


@router.get("/imports/{import_id}")
def get_seed_import(import_id: str, db: Session = Depends(get_db)) -> dict:
    batch = db.query(SeedImportBatch).filter(SeedImportBatch.id == import_id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Seed import batch not found.")
    return {"item": _row_dict(batch)}


@router.post("/imports/{import_id}/validate")
def validate_seed_import(import_id: str, db: Session = Depends(get_db)) -> dict:
    batch = db.query(SeedImportBatch).filter(SeedImportBatch.id == import_id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Seed import batch not found.")
    report = validate_seed_payload(batch.payload_json)
    batch.validation_report_json = report
    batch.status = "VALIDATED" if report["valid"] else "FAILED"
    db.commit()
    return {"import_id": batch.id, "validation": report}


@router.post("/imports/{import_id}/approve")
def approve_seed_import(
    import_id: str,
    reviewer_id: str = Query(default="researcher"),
    db: Session = Depends(get_db),
) -> dict:
    batch = db.query(SeedImportBatch).filter(SeedImportBatch.id == import_id).first()
    if batch is None:
        raise HTTPException(status_code=404, detail="Seed import batch not found.")
    try:
        report = execute_idempotent_seed_import(db, batch, approved_by=reviewer_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_knowledge_cache()
    return {"import_id": batch.id, "status": batch.status, "report": report}

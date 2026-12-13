"""Stage 2 Historical Knowledge Base REST API endpoints."""

from datetime import datetime, timezone
import os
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
    Grapheme,
    HistoricalClaim,
    HistoricalPeriod,
    HistoricalWitness,
    KnowledgeRecordVersion,
    Language,
    LanguageFamily,
    LanguageVariety,
    MulaVarna,
    NumericPhoneticMapping,
    Passage,
    PhoneticRealization,
    PhoneticUnit,
    Script,
    ScriptCharacter,
    ScriptFamily,
    SeedImportBatch,
    Source,
    SymbolReferenceEntry,
    SymbolReferenceTable,
)
from siri_bhoovalaya.db.models import GraphProjectionOutbox
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import (
    enqueue_knowledge_projection,
    reconcile_all_graph_outbox,
)
from siri_bhoovalaya.knowledge.services.glyph_visual_comparison import (
    compare_glyph_descriptors,
    extract_glyph_visual_descriptor,
)
from siri_bhoovalaya.knowledge.services.hybrid_search import hybrid_historical_search
from siri_bhoovalaya.knowledge.services.normalization import normalize_passage_text
from siri_bhoovalaya.knowledge.services.qdrant_adapter import QdrantRetrievalAdapter
from siri_bhoovalaya.knowledge.services.reference_1_64 import (
    digitize_1_64_reference_from_pdf,
    review_reference_entry_create_version,
)
from siri_bhoovalaya.knowledge.services.seed_import import (
    execute_idempotent_seed_import,
    load_default_seed_file,
    validate_seed_payload,
)
from siri_bhoovalaya.knowledge.services.validation import (
    evaluate_chronological_compatibility,
    find_duplicate_language_candidates,
    find_duplicate_script_candidates,
    find_duplicate_source_candidates,
    validate_date_interval,
    validate_witness_dates,
)
from siri_bhoovalaya.schemas.knowledge import (
    ChronologyEvaluateRequest,
    ClaimCreate,
    EvidenceCreate,
    GeoRegionCreate,
    GlyphCompareRequest,
    GlyphVariantCreate,
    GraphemeCreate,
    HistoricalPeriodCreate,
    HistoricalWitnessCreate,
    KnowledgeOverviewResponse,
    LanguageCreate,
    LanguageUpdate,
    LanguageVarietyCreate,
    MulaVarnaCreate,
    NumericPhoneticMappingCreate,
    NumericPhoneticMappingReviewRequest,
    NumericPhoneticMappingSupersedeRequest,
    PassageCreate,
    PhoneticRealizationCreate,
    PhoneticUnitCreate,
    Reference64DigitizeRequest,
    Reference64EntryReviewRequest,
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
        graphemes=db.query(func.count(Grapheme.id)).scalar() or 0,
        phonetic_units=db.query(func.count(PhoneticUnit.id)).scalar() or 0,
        mula_varnas=db.query(func.count(MulaVarna.id)).scalar() or 0,
        reference_64_entries=(
            db.query(func.count(SymbolReferenceEntry.id))
            .filter(SymbolReferenceEntry.is_current.is_(True))
            .scalar()
            or 0
        ),
        reference_64_approved=(
            db.query(func.count(SymbolReferenceEntry.id))
            .filter(
                SymbolReferenceEntry.is_current.is_(True),
                SymbolReferenceEntry.mapping_status == "APPROVED",
            )
            .scalar()
            or 0
        ),
        numeric_mappings=(
            db.query(func.count(NumericPhoneticMapping.id))
            .filter(NumericPhoneticMapping.review_status != "SUPERSEDED")
            .scalar()
            or 0
        ),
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
        literary_tradition=payload.literary_tradition,
        phonological_inventory_json=payload.phonological_inventory_json,
        morphological_features_json=payload.morphological_features_json,
        grammatical_features_json=payload.grammatical_features_json,
        vocabulary_notes_json=payload.vocabulary_notes_json,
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
    try:
        gv.visual_features = extract_glyph_visual_descriptor(data)
    except Exception:  # noqa: BLE001
        pass
    db.commit()
    return {
        "id": gv.id,
        "glyph_image_uri": stored.uri,
        "sha256": stored.sha256,
        "visual_features": gv.visual_features,
    }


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


@router.get("/phonetic-realizations")
def list_phonetic_realizations(
    mula_varna_id: str | None = Query(default=None),
    phonetic_unit_id: str | None = Query(default=None),
    language_variety_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(PhoneticRealization)
    if mula_varna_id:
        q = q.filter(PhoneticRealization.mula_varna_id == mula_varna_id)
    if phonetic_unit_id:
        q = q.filter(PhoneticRealization.phonetic_unit_id == phonetic_unit_id)
    if language_variety_id:
        q = q.filter(PhoneticRealization.language_variety_id == language_variety_id)
    items = q.order_by(PhoneticRealization.created_at.desc()).limit(200).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


# --- Language & Script Families ---
@router.get("/language-families")
def list_language_families(db: Session = Depends(get_db)) -> dict:
    items = db.query(LanguageFamily).order_by(LanguageFamily.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.get("/script-families")
def list_script_families(db: Session = Depends(get_db)) -> dict:
    items = db.query(ScriptFamily).order_by(ScriptFamily.canonical_name.asc()).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


# --- Graphemes (Concept D) ---
@router.post("/graphemes", status_code=status.HTTP_201_CREATED)
def create_grapheme(payload: GraphemeCreate, db: Session = Depends(get_db)) -> dict:
    g = Grapheme(id=payload.id or str(uuid.uuid4()), **payload.model_dump(exclude={"id"}))
    db.add(g)
    db.flush()
    _record_version(db, "Grapheme", g.id, 1, None, _row_dict(g), "DRAFT", reason="Initial creation")
    db.commit()
    db.refresh(g)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(g)}


@router.get("/graphemes")
def list_graphemes(
    script_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(Grapheme)
    if script_id:
        q = q.filter(Grapheme.script_id == script_id)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(Grapheme.canonical_symbol.ilike(pat) | Grapheme.unicode_sequence.ilike(pat))
    items = q.order_by(Grapheme.canonical_symbol.asc()).limit(250).all()
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


# --- 1–64 Numbered Symbol Reference Table (PDF Page 1 First-Class Artifact) ---
def _resolve_default_reference_pdf_path(explicit_path: str | None) -> str:
    if explicit_path and os.path.exists(explicit_path):
        return explicit_path
    candidates = [
        "/app/data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf",
        os.path.abspath("data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
        os.path.abspath("../data/reference/WhatsApp Image 2026-12-13 at 19.49.pdf"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    raise HTTPException(
        status_code=404,
        detail="Supplied 69-page reference PDF not found in workspace or container mount.",
    )


@router.post("/reference-64/digitize", status_code=status.HTTP_201_CREATED)
def digitize_reference_64(
    payload: Reference64DigitizeRequest,
    db: Session = Depends(get_db),
) -> dict:
    pdf_path = _resolve_default_reference_pdf_path(payload.pdf_path)
    try:
        table = digitize_1_64_reference_from_pdf(
            db,
            pdf_path,
            pdf_page_index=payload.pdf_page_index,
            render_dpi=payload.render_dpi,
            reference_document_id=payload.reference_document_id,
            artifact_id=payload.artifact_id,
            page_id=payload.page_id,
            force_reprocess=payload.force_reprocess,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    entries = (
        db.query(SymbolReferenceEntry)
        .filter(
            SymbolReferenceEntry.table_id == table.id,
            SymbolReferenceEntry.is_current.is_(True),
        )
        .order_by(SymbolReferenceEntry.numeric_value.asc())
        .all()
    )
    status_counts: dict[str, int] = {}
    for e in entries:
        status_counts[e.mapping_status] = status_counts.get(e.mapping_status, 0) + 1
    _invalidate_knowledge_cache()
    return {
        "table": _row_dict(table),
        "entry_count": len(entries),
        "status_summary": status_counts,
    }


@router.get("/reference-64/tables")
def list_reference_64_tables(db: Session = Depends(get_db)) -> dict:
    tables = db.query(SymbolReferenceTable).order_by(SymbolReferenceTable.created_at.desc()).all()
    return {"items": [_row_dict(t) for t in tables], "total": len(tables)}


@router.get("/reference-64/tables/{table_id}/image")
def get_reference_64_table_image(
    table_id: str,
    variant: str = Query(default="overlay", pattern="^(original|overlay)$"),
    db: Session = Depends(get_db),
) -> Response:
    table = db.query(SymbolReferenceTable).filter(SymbolReferenceTable.id == table_id).first()
    if table is None:
        raise HTTPException(status_code=404, detail="1–64 reference table not found.")
    uri = table.overlay_image_uri if variant == "overlay" else table.page_image_uri
    if not uri:
        raise HTTPException(status_code=404, detail=f"Table image variant '{variant}' unavailable.")
    data = get_storage().get_bytes(uri)
    return Response(content=data, media_type="image/png")


@router.get("/reference-64/entries")
def list_reference_64_entries(
    table_id: str | None = Query(default=None),
    mapping_status: str | None = Query(default=None),
    include_history: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict:
    target_table = None
    if table_id:
        target_table = db.query(SymbolReferenceTable).filter(SymbolReferenceTable.id == table_id).first()
    else:
        target_table = (
            db.query(SymbolReferenceTable)
            .order_by(SymbolReferenceTable.created_at.desc())
            .first()
        )
    if target_table is None:
        return {"table": None, "items": [], "total": 0, "status_summary": {}}

    q = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.table_id == target_table.id)
    if not include_history:
        q = q.filter(SymbolReferenceEntry.is_current.is_(True))
    if mapping_status:
        q = q.filter(SymbolReferenceEntry.mapping_status == mapping_status)
    items = q.order_by(SymbolReferenceEntry.numeric_value.asc(), SymbolReferenceEntry.version.desc()).all()

    all_current = (
        db.query(SymbolReferenceEntry)
        .filter(
            SymbolReferenceEntry.table_id == target_table.id,
            SymbolReferenceEntry.is_current.is_(True),
        )
        .all()
    )
    summary: dict[str, int] = {}
    for row in all_current:
        summary[row.mapping_status] = summary.get(row.mapping_status, 0) + 1

    return {
        "table": _row_dict(target_table),
        "items": [_row_dict(x) for x in items],
        "total": len(items),
        "status_summary": summary,
    }


@router.get("/reference-64/entries/{entry_id}")
def get_reference_64_entry(entry_id: str, db: Session = Depends(get_db)) -> dict:
    entry = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.id == entry_id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="1–64 reference entry not found.")
    history = (
        db.query(SymbolReferenceEntry)
        .filter(
            SymbolReferenceEntry.table_id == entry.table_id,
            SymbolReferenceEntry.numeric_value == entry.numeric_value,
        )
        .order_by(SymbolReferenceEntry.version.desc())
        .all()
    )
    linked_mappings = (
        db.query(NumericPhoneticMapping)
        .filter(NumericPhoneticMapping.numeric_value == entry.numeric_value)
        .order_by(NumericPhoneticMapping.version.desc())
        .all()
    )
    return {
        "item": _row_dict(entry),
        "version_history": [_row_dict(h) for h in history],
        "numeric_mappings": [_row_dict(m) for m in linked_mappings],
    }


@router.get("/reference-64/entries/{entry_id}/crop")
def get_reference_64_entry_crop(
    entry_id: str,
    variant: str = Query(default="glyph", pattern="^(glyph|enhanced|pair)$"),
    db: Session = Depends(get_db),
) -> Response:
    entry = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.id == entry_id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="1–64 reference entry not found.")
    uri = {
        "glyph": entry.glyph_crop_uri,
        "enhanced": entry.enhanced_crop_uri,
        "pair": entry.pair_crop_uri,
    }.get(variant)
    if not uri:
        raise HTTPException(status_code=404, detail=f"Crop variant '{variant}' unavailable for this entry.")
    data = get_storage().get_bytes(uri)
    return Response(content=data, media_type="image/png")


@router.post("/reference-64/entries/{entry_id}/review")
def review_reference_64_entry(
    entry_id: str,
    payload: Reference64EntryReviewRequest,
    db: Session = Depends(get_db),
) -> dict:
    try:
        new_entry = review_reference_entry_create_version(
            db,
            entry_id,
            mapping_status=payload.mapping_status,
            reviewer_id=payload.reviewer_id,
            human_transcription=payload.human_transcription,
            phonetic_interpretation=payload.phonetic_interpretation,
            alternative_interpretations=payload.alternative_interpretations,
            script_id=payload.script_id,
            grapheme_id=payload.grapheme_id,
            script_character_id=payload.script_character_id,
            phonetic_unit_id=payload.phonetic_unit_id,
            mula_varna_id=payload.mula_varna_id,
            source_evidence=payload.source_evidence,
            review_notes=payload.review_notes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _invalidate_knowledge_cache()
    return {"item": _row_dict(new_entry), "superseded_entry_id": entry_id}


# --- 9-Layer Versioned Numeric -> Phonetic / Mula-Varna / Grapheme Mappings ---
@router.post("/numeric-mappings", status_code=status.HTTP_201_CREATED)
def create_numeric_phonetic_mapping(
    payload: NumericPhoneticMappingCreate,
    db: Session = Depends(get_db),
) -> dict:
    mapping = NumericPhoneticMapping(
        id=payload.id or str(uuid.uuid4()),
        **payload.model_dump(exclude={"id"}),
        review_status="UNRESOLVED",
        version=1,
    )
    db.add(mapping)
    db.flush()
    _record_version(
        db, "NumericPhoneticMapping", mapping.id, 1, None, _row_dict(mapping), "UNRESOLVED", reason="Initial mapping"
    )
    db.commit()
    db.refresh(mapping)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(mapping)}


@router.get("/numeric-mappings")
def list_numeric_phonetic_mappings(
    numeric_value: int | None = Query(default=None, ge=1),
    mapping_type: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    include_superseded: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(NumericPhoneticMapping)
    if numeric_value is not None:
        q = q.filter(NumericPhoneticMapping.numeric_value == numeric_value)
    if mapping_type:
        q = q.filter(NumericPhoneticMapping.mapping_type == mapping_type)
    if review_status:
        q = q.filter(NumericPhoneticMapping.review_status == review_status)
    elif not include_superseded:
        q = q.filter(NumericPhoneticMapping.review_status != "SUPERSEDED")
    items = (
        q.order_by(NumericPhoneticMapping.numeric_value.asc(), NumericPhoneticMapping.version.desc())
        .limit(300)
        .all()
    )
    return {"items": [_row_dict(x) for x in items], "total": len(items)}


@router.post("/numeric-mappings/{mapping_id}/supersede", status_code=status.HTTP_201_CREATED)
def supersede_numeric_phonetic_mapping(
    mapping_id: str,
    payload: NumericPhoneticMappingSupersedeRequest,
    db: Session = Depends(get_db),
) -> dict:
    prev = db.query(NumericPhoneticMapping).filter(NumericPhoneticMapping.id == mapping_id).first()
    if prev is None:
        raise HTTPException(status_code=404, detail="Numeric-phonetic mapping not found.")
    new_id = str(uuid.uuid4())
    new_ver = prev.version + 1
    new_mapping = NumericPhoneticMapping(
        id=new_id,
        numeric_value=prev.numeric_value,
        reference_entry_id=prev.reference_entry_id,
        mula_varna_id=payload.mula_varna_id if payload.mula_varna_id is not None else prev.mula_varna_id,
        phonetic_unit_id=payload.phonetic_unit_id if payload.phonetic_unit_id is not None else prev.phonetic_unit_id,
        grapheme_id=payload.grapheme_id if payload.grapheme_id is not None else prev.grapheme_id,
        script_character_id=(
            payload.script_character_id if payload.script_character_id is not None else prev.script_character_id
        ),
        glyph_variant_id=payload.glyph_variant_id if payload.glyph_variant_id is not None else prev.glyph_variant_id,
        language_variety_id=(
            payload.language_variety_id if payload.language_variety_id is not None else prev.language_variety_id
        ),
        transliteration=payload.transliteration if payload.transliteration is not None else prev.transliteration,
        orthographic_representation=(
            payload.orthographic_representation
            if payload.orthographic_representation is not None
            else prev.orthographic_representation
        ),
        mapping_type=payload.mapping_type or prev.mapping_type,
        applicable_context=(
            payload.applicable_context if payload.applicable_context is not None else prev.applicable_context
        ),
        source_id=payload.source_id if payload.source_id is not None else prev.source_id,
        evidence_passage_id=(
            payload.evidence_passage_id if payload.evidence_passage_id is not None else prev.evidence_passage_id
        ),
        page_or_folio=payload.page_or_folio if payload.page_or_folio is not None else prev.page_or_folio,
        historical_period_id=(
            payload.historical_period_id if payload.historical_period_id is not None else prev.historical_period_id
        ),
        confidence=payload.confidence if payload.confidence is not None else prev.confidence,
        confidence_methodology=(
            payload.confidence_methodology
            if payload.confidence_methodology is not None
            else prev.confidence_methodology
        ),
        review_status="HUMAN_REVIEWED",
        version=new_ver,
        supersedes_mapping_id=prev.id,
        reviewer_id=payload.reviewer_id,
        notes=payload.notes if payload.notes is not None else prev.notes,
    )
    prev_snap = _row_dict(prev)
    prev.review_status = "SUPERSEDED"
    db.add(new_mapping)
    db.flush()
    _record_version(
        db,
        "NumericPhoneticMapping",
        new_mapping.id,
        new_ver,
        prev_snap,
        _row_dict(new_mapping),
        "HUMAN_REVIEWED",
        editor_id=payload.reviewer_id,
        reason=payload.notes or f"Superseded mapping {prev.id} (v{prev.version})",
    )
    db.commit()
    db.refresh(new_mapping)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(new_mapping), "superseded_mapping_id": prev.id}


@router.post("/numeric-mappings/{mapping_id}/review")
def review_numeric_phonetic_mapping(
    mapping_id: str,
    payload: NumericPhoneticMappingReviewRequest,
    db: Session = Depends(get_db),
) -> dict:
    m = db.query(NumericPhoneticMapping).filter(NumericPhoneticMapping.id == mapping_id).first()
    if m is None:
        raise HTTPException(status_code=404, detail="Numeric-phonetic mapping not found.")
    if payload.review_status == "APPROVED":
        has_source = bool(m.source_id or m.evidence_passage_id or m.reference_entry_id)
        if not has_source:
            raise HTTPException(
                status_code=400,
                detail="Cannot approve a numeric-phonetic mapping without traceable source evidence (source_id, evidence_passage_id, or reference_entry_id).",
            )
        has_target = any(
            [
                m.mula_varna_id,
                m.phonetic_unit_id,
                m.grapheme_id,
                m.script_character_id,
                m.transliteration,
                m.orthographic_representation,
            ]
        )
        if not has_target:
            raise HTTPException(
                status_code=400,
                detail="Cannot approve an empty numeric-phonetic mapping; link at least one phonetic/symbolic interpretation.",
            )
    prev = _row_dict(m)
    m.review_status = payload.review_status
    m.reviewer_id = payload.reviewer_id
    db.flush()
    _record_version(
        db,
        "NumericPhoneticMapping",
        m.id,
        m.version,
        prev,
        _row_dict(m),
        payload.review_status,
        editor_id=payload.reviewer_id,
        reason=payload.reason,
    )
    if payload.review_status == "APPROVED":
        enqueue_knowledge_projection(
            db=db,
            entity_type="NumericPhoneticMapping",
            entity_id=m.id,
            operation="K_UPSERT_NUMERIC_MAPPING",
            payload=_build_projection_payload("NumericPhoneticMapping", m),
            reviewer_status="APPROVED",
        )
    db.commit()
    sync_res = reconcile_all_graph_outbox(db, batch_size=50)
    _invalidate_knowledge_cache()
    return {"item": _row_dict(m), "graph_sync": sync_res}


# --- CV Visual Glyph Comparison & Similar Exemplar Retrieval ---
def _load_glyph_entity(db: Session, entity_type: str, entity_id: str) -> tuple[dict, bytes | None, dict]:
    storage = get_storage()
    if entity_type == "reference_entry":
        e = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.id == entity_id).first()
        if e is None:
            raise HTTPException(status_code=404, detail=f"SymbolReferenceEntry {entity_id} not found.")
        img_bytes = storage.get_bytes(e.glyph_crop_uri) if e.glyph_crop_uri else None
        desc = e.visual_descriptor_json
        if not desc and img_bytes:
            desc = extract_glyph_visual_descriptor(img_bytes)
            e.visual_descriptor_json = desc
            db.commit()
        meta = {
            "entity_type": "reference_entry",
            "id": e.id,
            "label": f"1–64 #{e.numeric_value} ({e.human_transcription or e.raw_ocr or 'unreviewed'})",
            "numeric_value": e.numeric_value,
            "mapping_status": e.mapping_status,
            "image_url": f"/api/v1/knowledge/reference-64/entries/{e.id}/crop?variant=glyph",
        }
        return desc or {"is_empty": True}, img_bytes, meta

    gv = db.query(GlyphVariant).filter(GlyphVariant.id == entity_id).first()
    if gv is None:
        raise HTTPException(status_code=404, detail=f"GlyphVariant {entity_id} not found.")
    img_bytes = storage.get_bytes(gv.glyph_image_uri) if gv.glyph_image_uri else None
    desc = gv.visual_features
    if not desc and img_bytes:
        desc = extract_glyph_visual_descriptor(img_bytes)
        gv.visual_features = desc
        db.commit()
    meta = {
        "entity_type": "glyph_variant",
        "id": gv.id,
        "label": f"GlyphVariant {gv.variant_type} ({gv.shape_description or gv.id[:8]})",
        "script_character_id": gv.script_character_id,
        "review_status": gv.review_status,
        "image_url": f"/api/v1/knowledge/glyph-variants/{gv.id}/image" if gv.glyph_image_uri else None,
    }
    return desc or {"is_empty": True}, img_bytes, meta


@router.post("/glyphs/compare")
def compare_two_glyphs(payload: GlyphCompareRequest, db: Session = Depends(get_db)) -> dict:
    desc_a, bytes_a, meta_a = _load_glyph_entity(db, payload.entity_a_type, payload.entity_a_id)
    desc_b, bytes_b, meta_b = _load_glyph_entity(db, payload.entity_b_type, payload.entity_b_id)
    comparison = compare_glyph_descriptors(desc_a, desc_b, image_bytes_a=bytes_a, image_bytes_b=bytes_b)
    return {
        "glyph_a": meta_a,
        "glyph_b": meta_b,
        "comparison": comparison,
    }


@router.get("/glyphs/{entity_type}/{entity_id}/similar")
def find_visually_similar_glyphs(
    entity_type: str,
    entity_id: str,
    top_k: int = Query(default=8, ge=1, le=30),
    db: Session = Depends(get_db),
) -> dict:
    if entity_type not in ("reference_entry", "glyph_variant"):
        raise HTTPException(status_code=400, detail="entity_type must be 'reference_entry' or 'glyph_variant'.")
    target_desc, _, target_meta = _load_glyph_entity(db, entity_type, entity_id)
    candidates: list[dict] = []

    for e in (
        db.query(SymbolReferenceEntry)
        .filter(
            SymbolReferenceEntry.is_current.is_(True),
            SymbolReferenceEntry.visual_descriptor_json.is_not(None),
        )
        .all()
    ):
        if entity_type == "reference_entry" and e.id == entity_id:
            continue
        comp = compare_glyph_descriptors(target_desc, e.visual_descriptor_json or {})
        candidates.append(
            {
                "entity_type": "reference_entry",
                "id": e.id,
                "label": f"1–64 #{e.numeric_value} ({e.human_transcription or e.raw_ocr or 'unreviewed'})",
                "numeric_value": e.numeric_value,
                "image_url": f"/api/v1/knowledge/reference-64/entries/{e.id}/crop?variant=glyph",
                **comp,
            }
        )

    for gv in db.query(GlyphVariant).filter(GlyphVariant.visual_features.is_not(None)).all():
        if entity_type == "glyph_variant" and gv.id == entity_id:
            continue
        comp = compare_glyph_descriptors(target_desc, gv.visual_features or {})
        candidates.append(
            {
                "entity_type": "glyph_variant",
                "id": gv.id,
                "label": f"GlyphVariant {gv.variant_type} ({gv.shape_description or gv.id[:8]})",
                "script_character_id": gv.script_character_id,
                "image_url": f"/api/v1/knowledge/glyph-variants/{gv.id}/image" if gv.glyph_image_uri else None,
                **comp,
            }
        )

    candidates.sort(key=lambda x: x["overall_visual_similarity"], reverse=True)
    return {
        "target": target_meta,
        "matches": candidates[:top_k],
        "palaeographic_caution": (
            "Visual matches are ranked by shape, spatial structure, and stroke topology only. "
            "Visual similarity does NOT prove historical script descent or phonetic equivalence."
        ),
    }


# --- Chronology Compatibility Evaluation ---
@router.post("/chronology/evaluate")
def evaluate_chronology(payload: ChronologyEvaluateRequest) -> dict:
    return evaluate_chronological_compatibility(
        payload.period_a_min,
        payload.period_a_max,
        payload.period_b_min,
        payload.period_b_max,
        label_a=payload.label_a,
        label_b=payload.label_b,
    )


# --- Hybrid Historical Research & Search ---
@router.get("/search")
def search_historical_knowledge(
    q: str = Query(..., min_length=1),
    match_mode: str = Query(
        default="all",
        pattern="^(all|exact|normalized|transliteration|phonetic|script_character|vocabulary)$",
    ),
    language_id: str | None = Query(default=None),
    script_id: str | None = Query(default=None),
    period_min: int | None = Query(default=None),
    period_max: int | None = Query(default=None),
    region_id: str | None = Query(default=None),
    source_id: str | None = Query(default=None),
    source_category: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    include_graph: bool = Query(default=True),
    limit: int = Query(default=40, ge=1, le=150),
    db: Session = Depends(get_db),
) -> dict:
    return hybrid_historical_search(
        db,
        query=q,
        match_mode=match_mode,
        language_id=language_id,
        script_id=script_id,
        period_min=period_min,
        period_max=period_max,
        region_id=region_id,
        source_id=source_id,
        source_category=source_category,
        review_status=review_status,
        include_graph=include_graph,
        limit=limit,
    )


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
    source_category: str | None = Query(default=None),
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
    if source_category:
        q = q.filter(Source.source_category == source_category)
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
        insc_min=payload.inscription_date_min,
        insc_max=payload.inscription_date_max,
        pub_min=payload.publication_date_min,
        pub_max=payload.publication_date_max,
        comm_min=payload.commentary_date_min,
        comm_max=payload.commentary_date_max,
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
    "Grapheme": (Grapheme, "reviewer_status", "K_UPSERT_GRAPHEME"),
    "NumericPhoneticMapping": (NumericPhoneticMapping, "review_status", "K_UPSERT_NUMERIC_MAPPING"),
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
            "language_variety_id": obj.language_variety_id,
            "source_id": obj.source_id, "mapping_version": obj.mapping_version,
            "confidence": obj.confidence, "review_status": obj.review_status,
        }
    if entity_type == "Grapheme":
        return {
            "id": obj.id,
            "canonical_symbol": obj.canonical_symbol,
            "script_id": obj.script_id,
            "unicode_sequence": obj.unicode_sequence,
            "grapheme_category": obj.grapheme_category,
            "reviewer_status": obj.reviewer_status,
        }
    if entity_type == "NumericPhoneticMapping":
        return {
            "id": obj.id,
            "numeric_value": obj.numeric_value,
            "mapping_type": obj.mapping_type,
            "reference_entry_id": obj.reference_entry_id,
            "mula_varna_id": obj.mula_varna_id,
            "phonetic_unit_id": obj.phonetic_unit_id,
            "grapheme_id": obj.grapheme_id,
            "script_character_id": obj.script_character_id,
            "glyph_variant_id": obj.glyph_variant_id,
            "language_variety_id": obj.language_variety_id,
            "transliteration": obj.transliteration,
            "orthographic_representation": obj.orthographic_representation,
            "source_id": obj.source_id,
            "historical_period_id": obj.historical_period_id,
            "supersedes_mapping_id": obj.supersedes_mapping_id,
            "version": obj.version,
            "reviewer_id": obj.reviewer_id,
            "review_status": obj.review_status,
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
            "source_quality": obj.source_quality, "source_category": obj.source_category,
            "licence": obj.licence, "verification_status": obj.verification_status,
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

    if entity_type == "NumericPhoneticMapping" and payload.reviewer_status == "APPROVED":
        if not (obj.source_id or obj.evidence_passage_id or obj.reference_entry_id):
            raise HTTPException(
                status_code=400,
                detail="Cannot approve a NumericPhoneticMapping without traceable source evidence.",
            )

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

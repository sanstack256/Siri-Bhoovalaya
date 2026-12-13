"""Stage 3 REST API endpoints: Positions, Bandhas, Mappings, Composition Rules, Traversal, and Deterministic Decoding."""

from datetime import datetime, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import (
    Bandha,
    BandhaVersion,
    CompositionRule,
    CompositionRuleSet,
    CompositionRuleVersion,
    DecodeRun,
    DecodingKey,
    MappingEntry,
    MappingSet,
    MappingVersion,
    Position,
)
from siri_bhoovalaya.db.models import Matrix, MatrixVersion, Page
from siri_bhoovalaya.db.session import get_db
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.graph import DecodeGraphRepository
from siri_bhoovalaya.decode.keys import compute_navamanka_submatrix_bounds
from siri_bhoovalaya.decode.orchestrator import (
    execute_deterministic_decode_run,
    preview_bandha_path,
    reproduce_decode_run,
)
from siri_bhoovalaya.decode.positions import (
    compute_position_insights,
    validate_position_coordinates,
)
from siri_bhoovalaya.decode.specification import (
    SPEC_VERSION,
    list_specifications,
    specification_integrity_errors,
)

router = APIRouter(tags=["Stage 3 Decoding & Position Intelligence"])


def _d(obj) -> dict:
    out = {}
    for col in obj.__table__.columns:
        v = getattr(obj, col.name)
        out[col.name] = v.isoformat() if isinstance(v, datetime) else v
    return out


# --- Pydantic Contracts ---
class PositionCreate(BaseModel):
    matrix_id: str
    matrix_version_id: str | None = None
    row_no: int = Field(ge=1)
    col_no: int = Field(ge=1)
    selection_kind: str = "SINGLE_CELL"  # SINGLE_CELL | ROW | COLUMN | REGION
    selection_definition_json: dict | None = None
    chapter_id: str | None = None
    optional_bandha_id: str | None = None
    created_by: str = "researcher"


class PositionPatch(BaseModel):
    chapter_id: str | None = None
    optional_bandha_id: str | None = None
    review_status: str | None = None


class BandhaCreate(BaseModel):
    canonical_name: str = Field(min_length=1, max_length=255)
    aliases: list[str] = Field(default_factory=list)
    description: str | None = None
    is_synthetic_test_only: bool = False


class BandhaVersionCreate(BaseModel):
    version: str = Field(min_length=1, max_length=64)
    plugin_name: str
    plugin_version: str
    category: str | None = None
    chapter_key_requirement: str | None = None
    submatrix_key_requirement: str | None = None
    revisit_policy: str = "PROHIBITED"
    coverage_policy: str = "FULL_MATRIX"
    definition_json: dict = Field(default_factory=dict)
    source_reference_ids: list[str] = Field(default_factory=list)
    historical_basis: str | None = None
    known_ambiguities: list[str] = Field(default_factory=list)
    review_status: str = "DRAFT"


class DecodingKeyCreate(BaseModel):
    key_kind: str = Field(pattern="^(CHAPTER_KEY|SUBMATRIX_KEY)$")
    key_name: str = Field(min_length=1, max_length=255)
    key_value: str = Field(min_length=1, max_length=255)
    key_value_json: dict | None = None
    matrix_id: str | None = None
    source_id: str | None = None
    historical_interpretation: str | None = None
    version: str = Field(default="1.0.0", min_length=1, max_length=64)
    applicability_json: dict = Field(default_factory=dict)
    validation_rules_json: dict = Field(default_factory=dict)
    created_by: str = "researcher"


class DecodingKeyReviewRequest(BaseModel):
    review_status: str = Field(pattern="^(DRAFT|PENDING_REVIEW|APPROVED|REJECTED|SUPERSEDED)$")
    reviewed_by: str = "researcher"


class MappingSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    is_synthetic_test_only: bool = False


class MappingEntryIn(BaseModel):
    input_value: str
    output_symbol: str
    mula_varna_id: str | None = None
    phonetic_value: str | None = None
    source_id: str | None = None
    evidence_json: dict | None = None
    review_status: str = "DRAFT"
    ambiguity_group_id: str | None = None


class MappingVersionCreate(BaseModel):
    version: str
    input_domain: str = "NUMERIC_STRING"
    output_domain: str = "MULA_VARNA"
    scope_json: dict = Field(default_factory=dict)
    source_manifest_json: list[str] = Field(default_factory=list)
    review_status: str = "DRAFT"
    created_by: str = "researcher"
    entries: list[MappingEntryIn] = Field(default_factory=list)


class CompositionRuleIn(BaseModel):
    priority: int = 100
    input_pattern: str
    output_replacement: str
    applicability: str | None = None
    source_basis: str | None = None
    known_limitations: str | None = None
    review_status: str = "DRAFT"


class CompositionRuleSetCreate(BaseModel):
    name: str
    description: str | None = None
    version: str = "1.0.0"
    source_basis: str | None = None
    review_status: str = "DRAFT"
    rules: list[CompositionRuleIn] = Field(default_factory=list)


class PreviewPathRequest(BaseModel):
    matrix_version_id: str
    start_row: int = Field(ge=1)
    start_col: int = Field(ge=1)
    bandha_version_id: str
    params: dict = Field(default_factory=dict)
    selection_kind: str = "SINGLE_CELL"
    selection_definition_json: dict | None = None
    chapter_key_id: str | None = None
    submatrix_key_id: str | None = None
    allow_draft_keys: bool = True


class DecodeRunCreate(BaseModel):
    position_id: str
    bandha_version_id: str
    params: dict = Field(default_factory=dict)
    mapping_version_id: str | None = None
    use_stage2_mappings: bool = False
    composition_rule_version_id: str | None = None
    chapter_key_id: str | None = None
    submatrix_key_id: str | None = None
    requested_by: str = "researcher"
    allow_synthetic_or_draft: bool = False


# --- 13.1 Position APIs ---
@router.post("/positions", status_code=status.HTTP_201_CREATED)
def create_position(payload: PositionCreate, db: Session = Depends(get_db)) -> dict:
    matrix = db.query(Matrix).filter(Matrix.id == payload.matrix_id).first()
    if matrix is None:
        raise HTTPException(status_code=404, detail="Matrix not found.")
    page = db.query(Page).filter(Page.id == matrix.page_id).first()
    if page is None:
        raise HTTPException(status_code=404, detail="Parent page not found.")

    if payload.matrix_version_id:
        mv = db.query(MatrixVersion).filter(
            MatrixVersion.id == payload.matrix_version_id,
            MatrixVersion.matrix_id == matrix.id,
        ).first()
    else:
        mv = db.query(MatrixVersion).filter(
            MatrixVersion.matrix_id == matrix.id,
            MatrixVersion.version_number == matrix.active_version,
        ).first()
    if mv is None:
        raise HTTPException(status_code=404, detail="MatrixVersion not found for this matrix.")

    errs = validate_position_coordinates(
        matrix.rows,
        matrix.columns,
        payload.row_no,
        payload.col_no,
        payload.selection_kind,
        payload.selection_definition_json,
    )
    if errs:
        raise HTTPException(status_code=400, detail="; ".join(errs))

    pos = Position(
        id=str(uuid.uuid4()),
        artifact_id=page.artifact_id,
        page_id=page.id,
        chapter_id=payload.chapter_id,
        matrix_id=matrix.id,
        matrix_version_id=mv.id,
        row_no=payload.row_no,
        col_no=payload.col_no,
        coordinate_system="ONE_BASED",
        selection_kind=payload.selection_kind,
        selection_definition_json=payload.selection_definition_json,
        optional_bandha_id=payload.optional_bandha_id,
        created_by=payload.created_by,
    )
    db.add(pos)
    db.commit()
    db.refresh(pos)
    return {"item": _d(pos)}


@router.get("/positions/{position_id}")
def get_position(position_id: str, db: Session = Depends(get_db)) -> dict:
    pos = db.query(Position).filter(Position.id == position_id).first()
    if pos is None:
        raise HTTPException(status_code=404, detail="Position not found.")
    return {"item": _d(pos)}


@router.get("/matrices/{matrix_id}/positions")
def list_matrix_positions(matrix_id: str, db: Session = Depends(get_db)) -> dict:
    items = db.query(Position).filter(Position.matrix_id == matrix_id).order_by(Position.created_at.desc()).all()
    return {"items": [_d(x) for x in items], "total": len(items)}


@router.get("/positions/{position_id}/insights")
def get_position_insights(
    position_id: str,
    radius: int = Query(default=1, ge=1, le=3),
    db: Session = Depends(get_db),
) -> dict:
    pos = db.query(Position).filter(Position.id == position_id).first()
    if pos is None:
        raise HTTPException(status_code=404, detail="Position not found.")
    return compute_position_insights(db, pos, neighborhood_radius=radius)


@router.patch("/positions/{position_id}")
def patch_position(position_id: str, payload: PositionPatch, db: Session = Depends(get_db)) -> dict:
    pos = db.query(Position).filter(Position.id == position_id).first()
    if pos is None:
        raise HTTPException(status_code=404, detail="Position not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(pos, k, v)
    db.commit()
    db.refresh(pos)
    return {"item": _d(pos)}


# --- 13.0 Formal Decoding Specification & Navamanka Partition ---
@router.get("/decode/specifications")
def get_decoding_specifications() -> dict:
    specs = list_specifications()
    return {
        "spec_version": SPEC_VERSION,
        "established_count": sum(1 for s in specs if s["implementable"]),
        "unresolved_count": sum(1 for s in specs if not s["implementable"]),
        "integrity_errors": specification_integrity_errors(),
        "items": specs,
    }


@router.get("/decode/navamanka-partition")
def get_navamanka_partition(
    rows: int = Query(default=27, ge=3, le=81),
    cols: int = Query(default=27, ge=3, le=81),
) -> dict:
    if rows % 3 != 0 or cols % 3 != 0:
        raise HTTPException(
            status_code=400,
            detail=f"Navamanka 3x3 partitioning requires dimensions divisible by 3 (got {rows}x{cols}).",
        )
    return {
        "rows": rows,
        "columns": cols,
        "partition_status": "GEOMETRIC_PARTITION_ONLY_UNVERIFIED_TRAVERSAL_RULE",
        "submatrices": [compute_navamanka_submatrix_bounds(rows, cols, idx) for idx in range(1, 10)],
    }


# --- 13.1b First-Class Chapter & Submatrix Keys ---
@router.get("/keys")
def list_decoding_keys(
    key_kind: str | None = Query(default=None),
    matrix_id: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(DecodingKey)
    if key_kind:
        q = q.filter(DecodingKey.key_kind == key_kind)
    if matrix_id:
        q = q.filter(DecodingKey.matrix_id == matrix_id)
    if review_status:
        q = q.filter(DecodingKey.review_status == review_status)
    items = q.order_by(DecodingKey.created_at.desc()).all()
    return {"items": [_d(k) for k in items], "total": len(items)}


@router.post("/keys", status_code=status.HTTP_201_CREATED)
def create_decoding_key(payload: DecodingKeyCreate, db: Session = Depends(get_db)) -> dict:
    if payload.matrix_id:
        m = db.query(Matrix).filter(Matrix.id == payload.matrix_id).first()
        if m is None:
            raise HTTPException(status_code=404, detail="Target Matrix not found for DecodingKey.")
    k = DecodingKey(id=str(uuid.uuid4()), **payload.model_dump())
    db.add(k)
    db.commit()
    db.refresh(k)
    return {"item": _d(k)}


@router.post("/keys/{key_id}/review")
def review_decoding_key(
    key_id: str,
    payload: DecodingKeyReviewRequest,
    db: Session = Depends(get_db),
) -> dict:
    k = db.query(DecodingKey).filter(DecodingKey.id == key_id).first()
    if k is None:
        raise HTTPException(status_code=404, detail="DecodingKey not found.")
    if payload.review_status == "APPROVED" and not k.source_id and not k.historical_interpretation:
        raise HTTPException(
            status_code=400,
            detail="Cannot approve a DecodingKey without source_id or historical_interpretation.",
        )
    k.review_status = payload.review_status
    k.reviewed_by = payload.reviewed_by
    db.commit()
    db.refresh(k)
    return {"item": _d(k)}


# --- 13.2 Bandha APIs ---
@router.get("/bandhas/plugins")
def list_registered_plugins(
    category: str | None = Query(default=None),
    include_test: bool = Query(default=True),
) -> dict:
    cats = {category} if category else None
    plugins = get_bandha_registry().list_plugins(categories=cats, include_test=include_test)
    return {"items": plugins, "total": len(plugins)}


@router.get("/bandhas")
def list_bandhas(
    include_test: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(Bandha)
    if not include_test:
        q = q.filter(Bandha.is_synthetic_test_only.is_(False))
    items = q.order_by(Bandha.created_at.desc()).all()
    out = []
    for b in items:
        vers = db.query(BandhaVersion).filter(BandhaVersion.bandha_id == b.id).all()
        out.append({**_d(b), "versions": [_d(v) for v in vers]})
    return {"items": out, "total": len(out)}


@router.get("/bandhas/{bandha_id}")
def get_bandha(bandha_id: str, db: Session = Depends(get_db)) -> dict:
    b = db.query(Bandha).filter(Bandha.id == bandha_id).first()
    if b is None:
        raise HTTPException(status_code=404, detail="Bandha not found.")
    vers = db.query(BandhaVersion).filter(BandhaVersion.bandha_id == b.id).all()
    return {"item": _d(b), "versions": [_d(v) for v in vers]}


@router.get("/bandhas/{bandha_id}/versions")
def list_bandha_versions(bandha_id: str, db: Session = Depends(get_db)) -> dict:
    vers = db.query(BandhaVersion).filter(BandhaVersion.bandha_id == bandha_id).all()
    return {"items": [_d(v) for v in vers], "total": len(vers)}


@router.post("/bandhas", status_code=status.HTTP_201_CREATED)
def create_bandha(payload: BandhaCreate, db: Session = Depends(get_db)) -> dict:
    b = Bandha(id=str(uuid.uuid4()), **payload.model_dump())
    db.add(b)
    db.commit()
    db.refresh(b)
    return {"item": _d(b)}


@router.post("/bandhas/{bandha_id}/versions", status_code=status.HTTP_201_CREATED)
def create_bandha_version(bandha_id: str, payload: BandhaVersionCreate, db: Session = Depends(get_db)) -> dict:
    b = db.query(Bandha).filter(Bandha.id == bandha_id).first()
    if b is None:
        raise HTTPException(status_code=404, detail="Bandha not found.")
    plugin = get_bandha_registry().get(payload.plugin_name, payload.plugin_version)
    if plugin is None:
        raise HTTPException(status_code=400, detail=f"Plugin {payload.plugin_name}@{payload.plugin_version} is not registered.")
    bv = BandhaVersion(
        id=str(uuid.uuid4()),
        bandha_id=b.id,
        version=payload.version,
        plugin_name=payload.plugin_name,
        plugin_version=payload.plugin_version,
        category=payload.category or plugin.category,
        chapter_key_requirement=payload.chapter_key_requirement or plugin.chapter_key_requirement,
        submatrix_key_requirement=payload.submatrix_key_requirement or plugin.submatrix_key_requirement,
        parameter_schema_json=plugin.parameter_schema(),
        supported_dimensions_json=plugin.supported_dimensions,
        revisit_policy=payload.revisit_policy,
        coverage_policy=payload.coverage_policy,
        definition_json=payload.definition_json,
        source_reference_ids=payload.source_reference_ids,
        historical_basis=payload.historical_basis,
        known_ambiguities=payload.known_ambiguities,
        review_status=payload.review_status,
        reviewed_at=datetime.now(timezone.utc) if payload.review_status == "APPROVED" else None,
    )
    db.add(bv)
    b.current_version_id = bv.id
    db.commit()
    db.refresh(bv)
    return {"item": _d(bv)}


@router.post("/bandhas/{bandha_id}/validate-parameters")
def validate_bandha_parameters(bandha_id: str, params: dict, db: Session = Depends(get_db)) -> dict:
    b = db.query(Bandha).filter(Bandha.id == bandha_id).first()
    if b is None or not b.current_version_id:
        raise HTTPException(status_code=404, detail="Bandha or current version not found.")
    bv = db.query(BandhaVersion).filter(BandhaVersion.id == b.current_version_id).first()
    plugin = get_bandha_registry().get(bv.plugin_name, bv.plugin_version)
    if plugin is None:
        raise HTTPException(status_code=400, detail="Plugin not registered.")
    errs = plugin.validate_parameters(params)
    return {"valid": len(errs) == 0, "errors": errs}


# --- 13.3 Mapping APIs ---
@router.get("/mappings")
def list_mapping_sets(db: Session = Depends(get_db)) -> dict:
    sets = db.query(MappingSet).order_by(MappingSet.created_at.desc()).all()
    out = []
    for ms in sets:
        vers = db.query(MappingVersion).filter(MappingVersion.mapping_set_id == ms.id).all()
        out.append({**_d(ms), "versions": [_d(v) for v in vers]})
    return {"items": out, "total": len(out)}


@router.get("/mappings/{mapping_set_id}/versions")
def list_mapping_versions(mapping_set_id: str, db: Session = Depends(get_db)) -> dict:
    vers = db.query(MappingVersion).filter(MappingVersion.mapping_set_id == mapping_set_id).all()
    return {"items": [_d(v) for v in vers], "total": len(vers)}


@router.get("/mappings/{mapping_set_id}/entries")
def list_mapping_entries(
    mapping_set_id: str,
    version_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    ms = db.query(MappingSet).filter(MappingSet.id == mapping_set_id).first()
    if ms is None:
        raise HTTPException(status_code=404, detail="MappingSet not found.")
    vid = version_id or ms.current_version_id
    if not vid:
        return {"items": [], "total": 0}
    entries = db.query(MappingEntry).filter(MappingEntry.mapping_version_id == vid).all()
    return {"items": [_d(e) for e in entries], "total": len(entries)}


@router.post("/mappings", status_code=status.HTTP_201_CREATED)
def create_mapping_set(payload: MappingSetCreate, db: Session = Depends(get_db)) -> dict:
    ms = MappingSet(id=str(uuid.uuid4()), **payload.model_dump())
    db.add(ms)
    db.commit()
    db.refresh(ms)
    return {"item": _d(ms)}


@router.post("/mappings/{mapping_set_id}/versions", status_code=status.HTTP_201_CREATED)
def create_mapping_version(mapping_set_id: str, payload: MappingVersionCreate, db: Session = Depends(get_db)) -> dict:
    ms = db.query(MappingSet).filter(MappingSet.id == mapping_set_id).first()
    if ms is None:
        raise HTTPException(status_code=404, detail="MappingSet not found.")
    mv = MappingVersion(
        id=str(uuid.uuid4()),
        mapping_set_id=ms.id,
        version=payload.version,
        input_domain=payload.input_domain,
        output_domain=payload.output_domain,
        scope_json=payload.scope_json,
        source_manifest_json=payload.source_manifest_json,
        review_status=payload.review_status,
        created_by=payload.created_by,
    )
    db.add(mv)
    db.flush()
    for e in payload.entries:
        db.add(MappingEntry(id=str(uuid.uuid4()), mapping_version_id=mv.id, **e.model_dump()))
    ms.current_version_id = mv.id
    db.commit()
    db.refresh(mv)
    return {"item": _d(mv), "entry_count": len(payload.entries)}


@router.post("/mappings/{mapping_set_id}/validate")
def validate_mapping_set(mapping_set_id: str, db: Session = Depends(get_db)) -> dict:
    ms = db.query(MappingSet).filter(MappingSet.id == mapping_set_id).first()
    if ms is None or not ms.current_version_id:
        raise HTTPException(status_code=404, detail="MappingSet or current version not found.")
    entries = db.query(MappingEntry).filter(MappingEntry.mapping_version_id == ms.current_version_id).all()
    counts: dict[str, int] = {}
    for e in entries:
        counts[e.input_value] = counts.get(e.input_value, 0) + 1
    ambiguous = [k for k, v in counts.items() if v > 1]
    return {
        "mapping_set_id": ms.id,
        "version_id": ms.current_version_id,
        "entry_count": len(entries),
        "ambiguous_inputs": ambiguous,
        "valid": len(entries) > 0,
    }


# --- Composition Rules ---
@router.get("/composition-rules")
def list_composition_rules(db: Session = Depends(get_db)) -> dict:
    sets = db.query(CompositionRuleSet).all()
    out = []
    for s in sets:
        vers = db.query(CompositionRuleVersion).filter(CompositionRuleVersion.rule_set_id == s.id).all()
        out.append({**_d(s), "versions": [_d(v) for v in vers]})
    return {"items": out, "total": len(out)}


@router.post("/composition-rules", status_code=status.HTTP_201_CREATED)
def create_composition_rule_set(payload: CompositionRuleSetCreate, db: Session = Depends(get_db)) -> dict:
    rs = CompositionRuleSet(id=str(uuid.uuid4()), name=payload.name, description=payload.description)
    db.add(rs)
    db.flush()
    rv = CompositionRuleVersion(
        id=str(uuid.uuid4()),
        rule_set_id=rs.id,
        version=payload.version,
        source_basis=payload.source_basis,
        review_status=payload.review_status,
    )
    db.add(rv)
    db.flush()
    for r in payload.rules:
        db.add(CompositionRule(id=str(uuid.uuid4()), rule_version_id=rv.id, **r.model_dump()))
    db.commit()
    return {"rule_set": _d(rs), "rule_version": _d(rv), "rule_count": len(payload.rules)}


# --- 13.4 & 13.5 Traversal & Decode APIs ---
@router.post("/decode/preview-path")
@router.post("/decode/validate-path")
def preview_or_validate_path(payload: PreviewPathRequest, db: Session = Depends(get_db)) -> dict:
    try:
        return preview_bandha_path(
            db,
            matrix_version_id=payload.matrix_version_id,
            start_row=payload.start_row,
            start_col=payload.start_col,
            bandha_version_id=payload.bandha_version_id,
            params=payload.params,
            selection_kind=payload.selection_kind,
            selection_definition_json=payload.selection_definition_json,
            chapter_key_id=payload.chapter_key_id,
            submatrix_key_id=payload.submatrix_key_id,
            allow_draft_keys=payload.allow_draft_keys,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/decode/runs", status_code=status.HTTP_201_CREATED)
def create_decode_run(payload: DecodeRunCreate, db: Session = Depends(get_db)) -> dict:
    try:
        run = execute_deterministic_decode_run(
            db,
            position_id=payload.position_id,
            bandha_version_id=payload.bandha_version_id,
            params=payload.params,
            mapping_version_id=payload.mapping_version_id,
            use_stage2_mappings=payload.use_stage2_mappings,
            composition_rule_version_id=payload.composition_rule_version_id,
            chapter_key_id=payload.chapter_key_id,
            submatrix_key_id=payload.submatrix_key_id,
            requested_by=payload.requested_by,
            allow_synthetic_or_draft=payload.allow_synthetic_or_draft,
        )
        return {"item": _d(run)}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/decode/runs")
def list_decode_runs(
    matrix_version_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    q = db.query(DecodeRun)
    if matrix_version_id:
        q = q.filter(DecodeRun.matrix_version_id == matrix_version_id)
    items = q.order_by(DecodeRun.created_at.desc()).limit(limit).all()
    return {"items": [_d(x) for x in items], "total": len(items)}


@router.get("/decode/runs/{run_id}")
def get_decode_run(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="DecodeRun not found.")
    return {"item": _d(run)}


@router.get("/decode/runs/{run_id}/path")
def get_decode_run_path(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="DecodeRun not found.")
    return {"run_id": run.id, "traversal": run.traversal_json}


@router.get("/decode/runs/{run_id}/trace")
def get_decode_run_trace(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="DecodeRun not found.")
    return {
        "run_id": run.id,
        "input_manifest": run.input_manifest_json,
        "extraction": run.extraction_json,
        "substitution": run.substitution_json,
        "composition": run.composition_json,
        "output_status": run.output_status,
        "decision": run.decision,
        "integrity_hash": run.integrity_hash,
    }


@router.get("/decode/runs/{run_id}/validation")
def get_decode_run_validation(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="DecodeRun not found.")
    return {"run_id": run.id, "validation": run.validation_json}


@router.get("/decode/runs/{run_id}/compare")
def compare_decode_runs(
    run_id: str,
    other_run_id: str = Query(...),
    db: Session = Depends(get_db),
) -> dict:
    r1 = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    r2 = db.query(DecodeRun).filter(DecodeRun.id == other_run_id).first()
    if r1 is None or r2 is None:
        raise HTTPException(status_code=404, detail="One or both DecodeRuns not found.")
    return {
        "run_a": {
            "id": r1.id,
            "manifest": r1.input_manifest_json,
            "output_status": r1.output_status,
            "output_text": r1.output_text,
            "integrity_hash": r1.integrity_hash,
        },
        "run_b": {
            "id": r2.id,
            "manifest": r2.input_manifest_json,
            "output_status": r2.output_status,
            "output_text": r2.output_text,
            "integrity_hash": r2.integrity_hash,
        },
        "differences": {
            "same_path": r1.traversal_json.get("path_hash") == r2.traversal_json.get("path_hash"),
            "same_extraction": r1.extraction_json.get("extraction_hash") == r2.extraction_json.get("extraction_hash"),
            "same_substitution": r1.substitution_json.get("substitution_hash") == r2.substitution_json.get("substitution_hash"),
            "same_output_text": r1.output_text == r2.output_text,
            "same_integrity_hash": r1.integrity_hash == r2.integrity_hash,
        },
    }


@router.post("/decode/runs/{run_id}/reproduce")
def reproduce_run_endpoint(run_id: str, db: Session = Depends(get_db)) -> dict:
    run = db.query(DecodeRun).filter(DecodeRun.id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="DecodeRun not found.")
    return reproduce_decode_run(db, run)


@router.get("/decode/runs/{run_id}/graph")
def get_decode_run_graph(run_id: str) -> dict:
    return DecodeGraphRepository().get_decode_run_ordered_cells(run_id)

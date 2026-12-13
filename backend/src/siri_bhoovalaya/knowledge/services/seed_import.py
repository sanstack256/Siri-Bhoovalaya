"""Idempotent, schema-validated seed import workflow for Stage 2 Historical Knowledge Base."""

from datetime import datetime, timezone
import json
from pathlib import Path
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import (
    Genre,
    GeoRegion,
    HistoricalPeriod,
    Language,
    LanguageFamily,
    LanguageVariety,
    Script,
    ScriptFamily,
    SeedImportBatch,
    Source,
)
from siri_bhoovalaya.knowledge.graph.projections.postgres_to_graph import (
    enqueue_knowledge_projection,
    reconcile_all_graph_outbox,
)

ALLOWED_SECTIONS = {
    "language_families",
    "languages",
    "language_varieties",
    "script_families",
    "scripts",
    "historical_periods",
    "regions",
    "genres",
    "sources",
}


def validate_seed_payload(payload: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    counts: dict[str, int] = {}

    if not isinstance(payload, dict):
        return {"valid": False, "errors": ["Seed payload must be a JSON object."], "warnings": [], "counts": {}}

    for key, val in payload.items():
        if key in ("manifest_version", "notes"):
            continue
        if key not in ALLOWED_SECTIONS:
            warnings.append(f"Unrecognized seed section ignored: {key}")
            continue
        if not isinstance(val, list):
            errors.append(f"Section '{key}' must be a list of records.")
            continue
        counts[key] = len(val)
        seen_ids: set[str] = set()
        for idx, item in enumerate(val):
            if not isinstance(item, dict):
                errors.append(f"{key}[{idx}] must be an object.")
                continue
            rid = item.get("id")
            if not rid or not isinstance(rid, str):
                errors.append(f"{key}[{idx}] missing required stable 'id'.")
            elif rid in seen_ids:
                errors.append(f"{key}[{idx}] duplicate id '{rid}' in batch.")
            else:
                seen_ids.add(rid)
            if key == "sources":
                if not item.get("title"):
                    errors.append(f"sources[{idx}] missing 'title'.")
            else:
                if not item.get("canonical_name"):
                    errors.append(f"{key}[{idx}] missing 'canonical_name'.")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "counts": counts}


def execute_idempotent_seed_import(
    db: Session,
    batch: SeedImportBatch,
    approved_by: str = "researcher",
) -> dict:
    """Idempotently import validated seed records into PostgreSQL and project approved ones to FalkorDB."""
    validation = validate_seed_payload(batch.payload_json)
    batch.validation_report_json = validation
    if not validation["valid"]:
        batch.status = "FAILED"
        db.commit()
        raise ValueError(f"Seed validation failed: {validation['errors']}")

    payload = batch.payload_json
    created: dict[str, int] = {}
    skipped: dict[str, int] = {}

    def _upsert(model_cls, section: str, builder, projection_op: str | None = None, entity_type: str | None = None):
        c_count = 0
        s_count = 0
        for item in payload.get(section, []):
            existing = db.query(model_cls).filter(model_cls.id == item["id"]).first()
            if existing is not None:
                s_count += 1
                continue
            obj, proj_payload = builder(item)
            db.add(obj)
            c_count += 1
            if projection_op and entity_type and proj_payload is not None:
                rev_status = getattr(obj, "reviewer_status", "DRAFT")
                enqueue_knowledge_projection(
                    db=db,
                    entity_type=entity_type,
                    entity_id=obj.id,
                    operation=projection_op,
                    payload=proj_payload,
                    reviewer_status=rev_status,
                )
        created[section] = c_count
        skipped[section] = s_count
        db.flush()

    _upsert(
        Genre,
        "genres",
        lambda i: (
            Genre(id=i["id"], canonical_name=i["canonical_name"], description=i.get("description")),
            {"id": i["id"], "canonical_name": i["canonical_name"]},
        ),
        projection_op="K_UPSERT_GENRE",
        entity_type="Genre",
    )
    _upsert(
        Source,
        "sources",
        lambda i: (
            Source(
                id=i["id"],
                source_type=i.get("source_type", "SCHOLARLY_REFERENCE"),
                title=i["title"],
                author=i.get("author"),
                publication_year=i.get("publication_year"),
                licence=i.get("licence", "UNSPECIFIED"),
                source_quality=i.get("source_quality", "TIER_C"),
                verification_status=i.get("verification_status", "PENDING_REVIEW"),
            ),
            {
                "id": i["id"],
                "title": i["title"],
                "source_type": i.get("source_type", "SCHOLARLY_REFERENCE"),
                "author": i.get("author"),
                "publication_year": i.get("publication_year"),
                "source_quality": i.get("source_quality", "TIER_C"),
                "licence": i.get("licence", "UNSPECIFIED"),
                "verification_status": i.get("verification_status", "PENDING_REVIEW"),
            },
        ),
        projection_op="K_UPSERT_SOURCE",
        entity_type="Source",
    )
    _upsert(
        LanguageFamily,
        "language_families",
        lambda i: (
            LanguageFamily(
                id=i["id"],
                canonical_name=i["canonical_name"],
                alternate_names=i.get("alternate_names", []),
                description=i.get("description"),
                source_ids=i.get("source_ids", []),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {"id": i["id"], "canonical_name": i["canonical_name"], "reviewer_status": i.get("reviewer_status", "DRAFT")},
        ),
        projection_op="K_UPSERT_LANGUAGE_FAMILY",
        entity_type="LanguageFamily",
    )
    _upsert(
        Language,
        "languages",
        lambda i: (
            Language(
                id=i["id"],
                canonical_name=i["canonical_name"],
                native_name=i.get("native_name"),
                alternate_names=i.get("alternate_names", []),
                language_family_id=i.get("language_family_id"),
                language_type=i.get("language_type", "HISTORICAL"),
                historical_stage=i.get("historical_stage"),
                geographic_scope=i.get("geographic_scope"),
                description=i.get("description"),
                status=i.get("status", "RESEARCH_PENDING"),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
                source_ids=i.get("source_ids", []),
            ),
            {
                "id": i["id"],
                "canonical_name": i["canonical_name"],
                "native_name": i.get("native_name"),
                "historical_stage": i.get("historical_stage"),
                "geographic_scope": i.get("geographic_scope"),
                "status": i.get("status", "RESEARCH_PENDING"),
                "reviewer_status": i.get("reviewer_status", "DRAFT"),
                "language_family_id": i.get("language_family_id"),
            },
        ),
        projection_op="K_UPSERT_LANGUAGE",
        entity_type="Language",
    )
    _upsert(
        LanguageVariety,
        "language_varieties",
        lambda i: (
            LanguageVariety(
                id=i["id"],
                parent_language_id=i["parent_language_id"],
                canonical_name=i["canonical_name"],
                variety_type=i.get("variety_type", "HISTORICAL_STAGE"),
                historical_stage=i.get("historical_stage"),
                geographic_region=i.get("geographic_region"),
                alternate_names=i.get("alternate_names", []),
                source_ids=i.get("source_ids", []),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {
                "id": i["id"],
                "parent_language_id": i["parent_language_id"],
                "canonical_name": i["canonical_name"],
                "variety_type": i.get("variety_type", "HISTORICAL_STAGE"),
                "historical_stage": i.get("historical_stage"),
                "geographic_region": i.get("geographic_region"),
                "reviewer_status": i.get("reviewer_status", "DRAFT"),
            },
        ),
        projection_op="K_UPSERT_LANGUAGE_VARIETY",
        entity_type="LanguageVariety",
    )
    _upsert(
        ScriptFamily,
        "script_families",
        lambda i: (
            ScriptFamily(
                id=i["id"],
                canonical_name=i["canonical_name"],
                alternate_names=i.get("alternate_names", []),
                description=i.get("description"),
                source_ids=i.get("source_ids", []),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {"id": i["id"], "canonical_name": i["canonical_name"], "reviewer_status": i.get("reviewer_status", "DRAFT")},
        ),
        projection_op="K_UPSERT_SCRIPT_FAMILY",
        entity_type="ScriptFamily",
    )
    _upsert(
        Script,
        "scripts",
        lambda i: (
            Script(
                id=i["id"],
                canonical_name=i["canonical_name"],
                alternate_names=i.get("alternate_names", []),
                script_family_id=i.get("script_family_id"),
                historical_type=i.get("historical_type", "ABUGIDA"),
                geographic_region=i.get("geographic_region"),
                writing_direction=i.get("writing_direction", "LTR"),
                unicode_status=i.get("unicode_status", "PARTIAL_OR_UNENCODED"),
                palaeographic_description=i.get("palaeographic_description"),
                source_ids=i.get("source_ids", []),
                status=i.get("status", "RESEARCH_PENDING"),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {
                "id": i["id"],
                "canonical_name": i["canonical_name"],
                "historical_type": i.get("historical_type", "ABUGIDA"),
                "geographic_region": i.get("geographic_region"),
                "writing_direction": i.get("writing_direction", "LTR"),
                "unicode_status": i.get("unicode_status", "PARTIAL_OR_UNENCODED"),
                "reviewer_status": i.get("reviewer_status", "DRAFT"),
                "script_family_id": i.get("script_family_id"),
            },
        ),
        projection_op="K_UPSERT_SCRIPT",
        entity_type="Script",
    )
    _upsert(
        HistoricalPeriod,
        "historical_periods",
        lambda i: (
            HistoricalPeriod(
                id=i["id"],
                canonical_name=i["canonical_name"],
                start_year_min=i.get("start_year_min"),
                start_year_max=i.get("start_year_max"),
                end_year_min=i.get("end_year_min"),
                end_year_max=i.get("end_year_max"),
                chronology_system=i.get("chronology_system", "CE"),
                geographic_scope=i.get("geographic_scope"),
                description=i.get("description"),
                source_ids=i.get("source_ids", []),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {
                "id": i["id"],
                "canonical_name": i["canonical_name"],
                "start_year_min": i.get("start_year_min"),
                "start_year_max": i.get("start_year_max"),
                "end_year_min": i.get("end_year_min"),
                "end_year_max": i.get("end_year_max"),
                "reviewer_status": i.get("reviewer_status", "DRAFT"),
            },
        ),
        projection_op="K_UPSERT_PERIOD",
        entity_type="HistoricalPeriod",
    )
    _upsert(
        GeoRegion,
        "regions",
        lambda i: (
            GeoRegion(
                id=i["id"],
                canonical_name=i["canonical_name"],
                alternate_names=i.get("alternate_names", []),
                geographic_type=i.get("geographic_type", "HISTORICAL_REGION"),
                modern_comparator=i.get("modern_comparator"),
                historical_description=i.get("historical_description"),
                source_ids=i.get("source_ids", []),
                reviewer_status=i.get("reviewer_status", "DRAFT"),
            ),
            {
                "id": i["id"],
                "canonical_name": i["canonical_name"],
                "geographic_type": i.get("geographic_type", "HISTORICAL_REGION"),
                "modern_comparator": i.get("modern_comparator"),
                "reviewer_status": i.get("reviewer_status", "DRAFT"),
            },
        ),
        projection_op="K_UPSERT_REGION",
        entity_type="Region",
    )

    batch.status = "IMPORTED"
    batch.approved_by = approved_by
    batch.approved_at = datetime.now(timezone.utc)
    db.commit()

    sync_res = reconcile_all_graph_outbox(db, batch_size=500)
    report = {
        "created": created,
        "skipped_existing": skipped,
        "graph_sync": sync_res,
    }
    batch.import_report_json = report
    db.commit()
    return report


def load_default_seed_file() -> dict:
    candidates = [
        Path("/app/data/seed/stage2_initial_catalogue.json"),
        Path("../data/seed/stage2_initial_catalogue.json"),
        Path("data/seed/stage2_initial_catalogue.json"),
        Path(__file__).resolve().parents[5] / "data" / "seed" / "stage2_initial_catalogue.json",
    ]
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("Default Stage 2 seed catalogue JSON not found.")

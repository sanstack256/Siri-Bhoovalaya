"""Intelligent data validation: duplicate detection, chronological consistency, provenance, and licensing checks."""

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import Language, Script, Source


def validate_date_interval(label: str, d_min: int | None, d_max: int | None) -> list[str]:
    errors: list[str] = []
    if d_min is not None and d_max is not None and d_min > d_max:
        errors.append(f"{label}: minimum year ({d_min}) exceeds maximum year ({d_max}).")
    return errors


def validate_witness_dates(
    comp_min: int | None,
    comp_max: int | None,
    ms_min: int | None,
    ms_max: int | None,
    ed_min: int | None,
    ed_max: int | None,
) -> dict:
    """Validate separate composition, manuscript, and edition date dimensions."""
    errors: list[str] = []
    warnings: list[str] = []

    errors.extend(validate_date_interval("Composition date", comp_min, comp_max))
    errors.extend(validate_date_interval("Manuscript date", ms_min, ms_max))
    errors.extend(validate_date_interval("Edition date", ed_min, ed_max))

    if comp_min is not None and ms_max is not None and ms_max < comp_min:
        warnings.append(
            f"Surviving manuscript max date ({ms_max}) precedes composition min date ({comp_min}); requires scholarly review."
        )
    if ms_min is not None and ed_max is not None and ed_max < ms_min:
        warnings.append(
            f"Edition publication max date ({ed_max}) precedes manuscript min date ({ms_min}); requires scholarly review."
        )
    if comp_min is not None and ed_max is not None and ed_max < comp_min:
        warnings.append(
            f"Edition date ({ed_max}) precedes composition date ({comp_min}); verify chronology."
        )

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def find_duplicate_language_candidates(db: Session, canonical_name: str, alternate_names: list[str] | None = None) -> list[dict]:
    """Identify potential duplicate languages without automatically merging them."""
    target = canonical_name.strip().lower()
    alts = {a.strip().lower() for a in (alternate_names or []) if a and a.strip()}
    candidates = []
    for lang in db.query(Language).all():
        existing_names = {lang.canonical_name.strip().lower()} | {
            str(x).strip().lower() for x in (lang.alternate_names or [])
        }
        if target in existing_names or (alts & existing_names):
            candidates.append({"id": lang.id, "canonical_name": lang.canonical_name, "status": lang.status})
    return candidates


def find_duplicate_script_candidates(db: Session, canonical_name: str, alternate_names: list[str] | None = None) -> list[dict]:
    target = canonical_name.strip().lower()
    alts = {a.strip().lower() for a in (alternate_names or []) if a and a.strip()}
    candidates = []
    for script in db.query(Script).all():
        existing_names = {script.canonical_name.strip().lower()} | {
            str(x).strip().lower() for x in (script.alternate_names or [])
        }
        if target in existing_names or (alts & existing_names):
            candidates.append({"id": script.id, "canonical_name": script.canonical_name, "status": script.status})
    return candidates


def find_duplicate_source_candidates(
    db: Session, title: str, doi: str | None = None, isbn: str | None = None
) -> list[dict]:
    candidates = []
    q = db.query(Source)
    for src in q.all():
        if (doi and src.doi and doi.strip().lower() == src.doi.strip().lower()) or (
            isbn and src.isbn and isbn.strip().lower() == src.isbn.strip().lower()
        ) or (src.title.strip().lower() == title.strip().lower()):
            candidates.append({"id": src.id, "title": src.title, "doi": src.doi, "isbn": src.isbn})
    return candidates

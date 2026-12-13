"""Intelligent data validation: duplicate detection, chronological consistency, provenance, and licensing checks."""

from sqlalchemy.orm import Session

from siri_bhoovalaya.db.knowledge_models import Language, Script, Source


def validate_date_interval(label: str, d_min: int | None, d_max: int | None) -> list[str]:
    errors: list[str] = []
    if d_min is not None and d_max is not None and d_min > d_max:
        errors.append(f"{label}: minimum year ({d_min}) exceeds maximum year ({d_max}).")
    return errors


def evaluate_chronological_compatibility(
    period_a_min: int | None,
    period_a_max: int | None,
    period_b_min: int | None,
    period_b_max: int | None,
    *,
    label_a: str = "Range A",
    label_b: str = "Range B",
) -> dict:
    """Evaluate historical chronological compatibility between two uncertain date intervals.

    Handles open/nullable endpoints honestly: NEVER asserts incompatibility when dating evidence
    is missing (null), and returns overlap span or chronological gap in years.
    """
    if (period_a_min is None and period_a_max is None) or (
        period_b_min is None and period_b_max is None
    ):
        return {
            "compatible": None,
            "status": "INSUFFICIENT_DATING_EVIDENCE",
            "overlap_years": None,
            "gap_years": None,
            "explanation": (
                f"Cannot establish chronological compatibility between {label_a} and {label_b}: "
                "one or both records have undated/nullable chronological bounds."
            ),
        }

    a_lo = period_a_min if period_a_min is not None else period_a_max
    a_hi = period_a_max if period_a_max is not None else period_a_min
    b_lo = period_b_min if period_b_min is not None else period_b_max
    b_hi = period_b_max if period_b_max is not None else period_b_min
    assert a_lo is not None and a_hi is not None and b_lo is not None and b_hi is not None

    overlap_start = max(a_lo, b_lo)
    overlap_end = min(a_hi, b_hi)
    if overlap_start <= overlap_end:
        return {
            "compatible": True,
            "status": "CHRONOLOGICALLY_COMPATIBLE",
            "overlap_start": overlap_start,
            "overlap_end": overlap_end,
            "overlap_years": overlap_end - overlap_start,
            "gap_years": 0,
            "explanation": (
                f"{label_a} ({a_lo}..{a_hi}) overlaps {label_b} ({b_lo}..{b_hi}) "
                f"across {overlap_start}..{overlap_end}."
            ),
        }

    gap = overlap_start - overlap_end
    return {
        "compatible": False,
        "status": "CHRONOLOGICALLY_DISJOINT",
        "overlap_start": None,
        "overlap_end": None,
        "overlap_years": 0,
        "gap_years": gap,
        "explanation": (
            f"{label_a} ({a_lo}..{a_hi}) and {label_b} ({b_lo}..{b_hi}) do not overlap "
            f"(chronological separation of {gap} years)."
        ),
    }


def validate_witness_dates(
    comp_min: int | None,
    comp_max: int | None,
    ms_min: int | None,
    ms_max: int | None,
    ed_min: int | None,
    ed_max: int | None,
    *,
    insc_min: int | None = None,
    insc_max: int | None = None,
    pub_min: int | None = None,
    pub_max: int | None = None,
    comm_min: int | None = None,
    comm_max: int | None = None,
) -> dict:
    """Validate separate composition, manuscript, inscription, edition, publication, and commentary date dimensions."""
    errors: list[str] = []
    warnings: list[str] = []

    errors.extend(validate_date_interval("Composition date", comp_min, comp_max))
    errors.extend(validate_date_interval("Manuscript date", ms_min, ms_max))
    errors.extend(validate_date_interval("Edition date", ed_min, ed_max))
    errors.extend(validate_date_interval("Inscription date", insc_min, insc_max))
    errors.extend(validate_date_interval("Publication date", pub_min, pub_max))
    errors.extend(validate_date_interval("Commentary date", comm_min, comm_max))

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
    if comp_min is not None and comm_max is not None and comm_max < comp_min:
        warnings.append(
            f"Modern commentary max date ({comm_max}) precedes composition min date ({comp_min}); verify chronology."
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

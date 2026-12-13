"""Stage 5 Comprehensive Data Quality & Research Integrity Framework (Section 9).

Audits all five mandatory domains and produces actionable issue records (not just opaque scores):
9.1 Matrix quality
9.2 Historical catalogue quality
9.3 Poem corpus quality
9.4 Evidence quality
9.5 Research & verification quality
"""

from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import Bandha, BandhaVersion, MappingVersion
from siri_bhoovalaya.db.knowledge_models import (
    EvidenceRelationship,
    HistoricalClaim,
    HistoricalWitness,
    Language,
    Script,
    Source,
)
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.db.stage4_models import (
    ConstraintResult,
    EvidencePackItem,
    Hypothesis,
    MatrixAnnotation,
    MatrixExemplar,
    PoemTranscription,
    PoemVerse,
    ResearchWorkflow,
    VerificationFinding,
)


def run_data_quality_audit(db: Session) -> dict:
    """Execute live SQL-backed data quality checks across Stages 1–5."""
    issues: list[dict] = []

    # 9.1 Matrix Quality
    total_matrices = db.query(func.count(Matrix.id)).scalar() or 0
    unreviewed_cells = (
        db.query(func.count(MatrixCell.id))
        .filter(MatrixCell.review_status.in_(["UNREVIEWED", "BOUNDARY_FLAGGED"]))
        .scalar()
        or 0
    )
    illegible_cells = (
        db.query(func.count(MatrixCell.id))
        .filter(MatrixCell.review_status == "ILLEGIBLE")
        .scalar()
        or 0
    )
    unapproved_matrix_versions = (
        db.query(func.count(MatrixVersion.id))
        .filter(MatrixVersion.approved_at.is_(None))
        .scalar()
        or 0
    )
    if unreviewed_cells > 0:
        issues.append(
            {
                "domain": "MATRIX_QUALITY",
                "severity": "MEDIUM",
                "code": "DQ_UNREVIEWED_MATRIX_CELLS",
                "count": int(unreviewed_cells),
                "action": "Review and accept/correct pending matrix cells in /matrix-explorer before production decoding.",
            }
        )

    # 9.2 Historical Catalogue Quality
    witnesses = db.query(HistoricalWitness).all()
    invalid_date_ranges = 0
    missing_source_witnesses = 0
    unspecified_dating_basis = 0
    for w in witnesses:
        if (
            (w.composition_date_min and w.composition_date_max and w.composition_date_min > w.composition_date_max)
            or (w.manuscript_date_min and w.manuscript_date_max and w.manuscript_date_min > w.manuscript_date_max)
            or (w.edition_date_min and w.edition_date_max and w.edition_date_min > w.edition_date_max)
        ):
            invalid_date_ranges += 1
        if not w.source_id:
            missing_source_witnesses += 1
        if w.dating_basis == "UNCERTAIN_ATTRIBUTION":
            unspecified_dating_basis += 1

    unreviewed_claims = (
        db.query(func.count(HistoricalClaim.id))
        .filter(HistoricalClaim.reviewer_status.in_(["DRAFT", "RESEARCH_PENDING"]))
        .scalar()
        or 0
    )
    contradictory_links = (
        db.query(func.count(EvidenceRelationship.id))
        .filter(EvidenceRelationship.relationship_type == "CONTRADICTS")
        .scalar()
        or 0
    )
    if invalid_date_ranges > 0:
        issues.append(
            {
                "domain": "HISTORICAL_CATALOGUE",
                "severity": "HIGH",
                "code": "DQ_INVALID_WITNESS_DATE_RANGE",
                "count": invalid_date_ranges,
                "action": "Correct witness date intervals where min > max in /knowledge/witnesses.",
            }
        )
    if len(witnesses) == 0:
        issues.append(
            {
                "domain": "HISTORICAL_CATALOGUE",
                "severity": "INFO",
                "code": "DQ_WITNESS_CORPUS_EMPTY",
                "count": 0,
                "action": "Ingest reviewed Tier A/B primary manuscripts, inscriptions, and critical editions in /knowledge/witnesses.",
            }
        )

    # 9.3 Poem Corpus Quality
    real_verses = db.query(PoemVerse).filter(PoemVerse.is_synthetic_test.is_(False)).all()
    unreviewed_verses = sum(1 for v in real_verses if v.reviewer_status == "RAW_OCR_ONLY")
    missing_verse_nums = sum(1 for v in real_verses if not v.verse_number)
    missing_page_links = sum(1 for v in real_verses if not v.reference_page_id or not v.original_image_region_uri)
    total_transcriptions = db.query(func.count(PoemTranscription.id)).scalar() or 0
    if unreviewed_verses > 0:
        issues.append(
            {
                "domain": "POEM_CORPUS",
                "severity": "HIGH",
                "code": "DQ_POEM_VERSES_RAW_OCR_ONLY",
                "count": unreviewed_verses,
                "action": "Proofread raw Kannada OCR verse blocks against original crops in /poems to establish reviewed transcriptions.",
            }
        )
    if missing_verse_nums > 0:
        issues.append(
            {
                "domain": "POEM_CORPUS",
                "severity": "MEDIUM",
                "code": "DQ_POEM_MISSING_VERSE_NUMBERS",
                "count": missing_verse_nums,
                "action": "Segment and assign exact printed verse numbers (|| 1 ||..|| 125 ||) during review in /poems.",
            }
        )

    # 9.4 Evidence Quality
    ev_items_total = db.query(func.count(EvidencePackItem.id)).scalar() or 0
    ev_missing_citation = (
        db.query(func.count(EvidencePackItem.id))
        .filter(
            EvidencePackItem.source_id.is_(None),
            EvidencePackItem.poem_verse_id.is_(None),
            EvidencePackItem.passage_id.is_(None),
        )
        .scalar()
        or 0
    )
    if ev_missing_citation > 0:
        issues.append(
            {
                "domain": "EVIDENCE_QUALITY",
                "severity": "MEDIUM",
                "code": "DQ_EVIDENCE_WITHOUT_PRIMARY_LINK",
                "count": int(ev_missing_citation),
                "action": "Attach explicit Stage 2 Source/Passage or PoemVerse identifiers to evidence pack items.",
            }
        )

    # 9.5 Research & Matrix Exemplar Quality
    unverified_exemplars = (
        db.query(func.count(MatrixExemplar.id))
        .filter(MatrixExemplar.review_status.in_(["AWAITING_REVIEW", "UNREVIEWED"]))
        .scalar()
        or 0
    )
    unresolved_annotations = (
        db.query(func.count(MatrixAnnotation.id))
        .filter(MatrixAnnotation.interpretation_status == "UNRESOLVED")
        .scalar()
        or 0
    )
    approved_non_synth_bandhas = (
        db.query(func.count(BandhaVersion.id))
        .join(Bandha, Bandha.id == BandhaVersion.bandha_id)
        .filter(Bandha.is_synthetic_test_only.is_(False), BandhaVersion.review_status == "APPROVED")
        .scalar()
        or 0
    )
    approved_mappings = (
        db.query(func.count(MappingVersion.id))
        .filter(MappingVersion.review_status == "APPROVED")
        .scalar()
        or 0
    )
    blocking_adv_findings = (
        db.query(func.count(VerificationFinding.id))
        .filter(VerificationFinding.blocking.is_(True))
        .scalar()
        or 0
    )
    if unverified_exemplars > 0:
        issues.append(
            {
                "domain": "RESEARCH_QUALITY",
                "severity": "HIGH",
                "code": "DQ_UNVERIFIED_MATRIX_EXEMPLARS",
                "count": int(unverified_exemplars),
                "action": "Verify grid dimensions, printed page numbers, and layout classes in /reference-pdf.",
            }
        )
    if unresolved_annotations > 0:
        issues.append(
            {
                "domain": "RESEARCH_QUALITY",
                "severity": "MEDIUM",
                "code": "DQ_UNRESOLVED_COLOUR_AND_VISUAL_ANNOTATIONS",
                "count": int(unresolved_annotations),
                "action": "Keep colour/highlight/diagonal annotations marked UNRESOLVED until documented evidence confirms their meaning.",
            }
        )
    if approved_non_synth_bandhas == 0:
        issues.append(
            {
                "domain": "RESEARCH_QUALITY",
                "severity": "INFO",
                "code": "DQ_NO_APPROVED_HISTORICAL_BANDHA",
                "count": 0,
                "action": "Register and approve a documented non-synthetic Bandha plugin before claiming historical decodes.",
            }
        )
    if approved_mappings == 0:
        issues.append(
            {
                "domain": "RESEARCH_QUALITY",
                "severity": "INFO",
                "code": "DQ_NO_APPROVED_SYMBOL_MAPPING",
                "count": 0,
                "action": "Verify and approve a source-backed 1–64 numeric-to-Mula-Varna mapping version.",
            }
        )

    return {
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "domains": {
            "matrix_quality": {
                "total_matrices": int(total_matrices),
                "unreviewed_cells": int(unreviewed_cells),
                "illegible_cells": int(illegible_cells),
                "unapproved_matrix_versions": int(unapproved_matrix_versions),
            },
            "historical_catalogue_quality": {
                "languages": int(db.query(func.count(Language.id)).scalar() or 0),
                "scripts": int(db.query(func.count(Script.id)).scalar() or 0),
                "sources": int(db.query(func.count(Source.id)).scalar() or 0),
                "witnesses": len(witnesses),
                "invalid_date_ranges": invalid_date_ranges,
                "missing_source_witnesses": missing_source_witnesses,
                "unspecified_dating_basis": unspecified_dating_basis,
                "unreviewed_claims": int(unreviewed_claims),
                "contradictory_evidence_preserved": int(contradictory_links),
            },
            "poem_corpus_quality": {
                "real_verses_total": len(real_verses),
                "raw_ocr_only_verses": unreviewed_verses,
                "missing_verse_numbers": missing_verse_nums,
                "missing_page_links": missing_page_links,
                "total_transcription_versions": int(total_transcriptions),
            },
            "evidence_quality": {
                "total_evidence_pack_items": int(ev_items_total),
                "items_without_primary_link": int(ev_missing_citation),
            },
            "research_quality": {
                "unverified_matrix_exemplars": int(unverified_exemplars),
                "unresolved_visual_annotations": int(unresolved_annotations),
                "approved_non_synthetic_bandhas": int(approved_non_synth_bandhas),
                "approved_mapping_versions": int(approved_mappings),
                "research_workflows": int(db.query(func.count(ResearchWorkflow.id)).scalar() or 0),
                "hypotheses": int(db.query(func.count(Hypothesis.id)).scalar() or 0),
                "failed_hard_constraints": int(
                    db.query(func.count(ConstraintResult.id)).filter(ConstraintResult.passed.is_(False)).scalar() or 0
                ),
                "blocking_adversarial_findings": int(blocking_adv_findings),
            },
        },
        "actionable_issues": issues,
        "issue_count": len(issues),
    }

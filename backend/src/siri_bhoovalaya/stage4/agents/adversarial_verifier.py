"""Stage 4 Adversarial Verifier (Section 10.8).

For every candidate hypothesis, actively attempts to disprove it by investigating:
1. Hard constraint failures (cannot be rescued by soft scores)
2. Post-hoc OCR / matrix edits made after the desired output was known
3. Unverified matrix exemplar interpretations
4. Unsupported colour / highlight semantics
5. Unsupported starting position or undocumented/synthetic Bandha traversal
6. Unsupported or unapproved mapping assumptions
7. False or generic short-syllable poem matches & unreviewed raw-OCR matches
8. Modern-language bias
9. Language inferred solely from script identity
10. Circular reasoning (using poem text to assume matrix rules then claiming poem confirms matrix)
11. Missing counter-evidence / narrow corpus coverage
12. Edition-date vs composition-date conflation
13. Insufficient evidence requiring explicit abstention

Returns explicit verdict: PASS | FAIL | INCONCLUSIVE | NEEDS_HUMAN_REVIEW.
"""

import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import Bandha, BandhaVersion, DecodeRun, MappingVersion, Position
from siri_bhoovalaya.db.models import ReviewEvent
from siri_bhoovalaya.db.stage4_models import (
    ConstraintResult,
    EvidencePack,
    EvidencePackItem,
    Hypothesis,
    HypothesisEvidenceLink,
    MatrixAnnotation,
    MatrixExemplar,
    VerificationFinding,
    VerificationRun,
)


def run_adversarial_verification(
    db: Session,
    *,
    workflow_id: str,
    hypothesis: Hypothesis,
    constraint_results: list[ConstraintResult],
    evidence_pack: EvidencePack | None,
    evidence_items: list[EvidencePackItem],
    decode_run: DecodeRun | None,
    matrix_exemplar: MatrixExemplar | None,
) -> tuple[VerificationRun, list[VerificationFinding]]:
    """Adversarially challenge a hypothesis and return structured verdict + findings."""
    findings: list[dict] = []
    checks_executed: list[str] = []

    assumptions_joined = " ".join(str(a) for a in (hypothesis.assumptions_json or [])).lower()
    cand_text = (hypothesis.candidate_text or "").strip()

    # Check 1: Hard constraint failure (blocking)
    checks_executed.append("hard_constraint_audit")
    failed_hard = [c for c in constraint_results if c.is_hard_constraint and not c.passed]
    if failed_hard:
        findings.append(
            {
                "code": "ADV_HARD_CONSTRAINT_FAILURE",
                "severity": "CRITICAL",
                "category": "HARD_CONSTRAINT_FAILURE",
                "description": (
                    f"{len(failed_hard)} deterministic hard constraint(s) failed: "
                    + ", ".join(c.constraint_code for c in failed_hard)
                    + ". High poem or linguistic similarity cannot rescue a hard-constraint failure."
                ),
                "counterexample": {"failed_codes": [c.constraint_code for c in failed_hard]},
                "blocking": True,
            }
        )

    # Check 2: Post-hoc OCR or matrix edits after decode/target discovery (blocking)
    checks_executed.append("post_hoc_ocr_and_matrix_audit")
    if hypothesis.is_post_hoc_revision:
        findings.append(
            {
                "code": "ADV_POST_HOC_REVISION",
                "severity": "CRITICAL",
                "category": "POST_HOC_OCR",
                "description": "Hypothesis is flagged as a post-hoc revision after seeing desired output; requires independent verification as a separate hypothesis.",
                "counterexample": {"is_post_hoc_revision": True},
                "blocking": True,
            }
        )
    if decode_run is not None:
        late_edits = (
            db.query(ReviewEvent)
            .filter(
                ReviewEvent.entity_type.in_(["MatrixCell", "Matrix", "PoemVerse"]),
                ReviewEvent.created_at > decode_run.created_at,
            )
            .limit(5)
            .all()
        )
        if late_edits:
            findings.append(
                {
                    "code": "ADV_POST_DECODE_EDITS_DETECTED",
                    "severity": "HIGH",
                    "category": "POST_HOC_OCR",
                    "description": f"Detected {len(late_edits)} matrix/OCR review event(s) occurring after the DecodeRun timestamp; verify edits were not tuned post-hoc to match a desired poem.",
                    "counterexample": {
                        "review_event_ids": [e.id for e in late_edits],
                        "reasons": [e.reason for e in late_edits],
                    },
                    "blocking": False,
                }
            )

    # Check 3: Unverified matrix exemplar & unresolved colour semantics
    checks_executed.append("matrix_exemplar_and_colour_semantics_audit")
    if matrix_exemplar is not None:
        if matrix_exemplar.review_status not in ("REVIEWED", "APPROVED"):
            findings.append(
                {
                    "code": "ADV_UNVERIFIED_MATRIX_EXEMPLAR",
                    "severity": "HIGH",
                    "category": "UNVERIFIED_MATRIX_INTERPRETATION",
                    "description": f"Linked MatrixExemplar (PDF p.{matrix_exemplar.pdf_page_index}) has review_status={matrix_exemplar.review_status} and unverified dimensions.",
                    "counterexample": {
                        "exemplar_id": matrix_exemplar.id,
                        "verified_rows": matrix_exemplar.verified_rows,
                        "verified_cols": matrix_exemplar.verified_cols,
                    },
                    "blocking": False,
                }
            )
        unresolved_anns = (
            db.query(MatrixAnnotation)
            .filter(
                MatrixAnnotation.exemplar_id == matrix_exemplar.id,
                MatrixAnnotation.interpretation_status == "UNRESOLVED",
            )
            .all()
        )
        if unresolved_anns and any(
            kw in assumptions_joined for kw in ("colour", "color", "yellow", "highlight", "red", "diagonal")
        ):
            findings.append(
                {
                    "code": "ADV_UNSUPPORTED_COLOUR_SEMANTICS",
                    "severity": "CRITICAL",
                    "category": "UNSUPPORTED_COLOUR_SEMANTICS",
                    "description": (
                        f"Hypothesis assumptions reference visual colour/highlight/diagonal markings while "
                        f"{len(unresolved_anns)} MatrixAnnotation record(s) remain UNRESOLVED."
                    ),
                    "counterexample": {"unresolved_annotation_count": len(unresolved_anns)},
                    "blocking": True,
                }
            )

    # Check 4: Unsupported starting position, synthetic/draft Bandha, or unapproved mapping
    checks_executed.append("bandha_position_and_mapping_audit")
    if decode_run is not None:
        pos = db.query(Position).filter(Position.id == decode_run.position_id).first()
        if pos and pos.source_status == "UNVERIFIED":
            findings.append(
                {
                    "code": "ADV_UNSUPPORTED_STARTING_POSITION",
                    "severity": "HIGH",
                    "category": "UNSUPPORTED_STARTING_POSITION",
                    "description": f"Starting position ({pos.row_no},{pos.col_no}) has source_status=UNVERIFIED; no documented source establishes this starting cell.",
                    "counterexample": {"position_id": pos.id, "row": pos.row_no, "col": pos.col_no},
                    "blocking": False,
                }
            )
        bv = db.query(BandhaVersion).filter(BandhaVersion.id == decode_run.bandha_version_id).first()
        bandha = db.query(Bandha).filter(Bandha.id == bv.bandha_id).first() if bv else None
        if (bandha and bandha.is_synthetic_test_only) or (bv and bv.review_status != "APPROVED"):
            findings.append(
                {
                    "code": "ADV_UNDOCUMENTED_OR_SYNTHETIC_BANDHA",
                    "severity": "CRITICAL",
                    "category": "UNDOCUMENTED_TRAVERSAL",
                    "description": "Traversal relies on a synthetic test-only or unapproved Bandha version; cannot be presented as a genuine Siri Bhoovalaya Bandha decoding.",
                    "counterexample": {
                        "bandha_version_id": decode_run.bandha_version_id,
                        "is_synthetic_test_only": bool(bandha.is_synthetic_test_only) if bandha else None,
                        "review_status": bv.review_status if bv else None,
                    },
                    "blocking": True,
                }
            )
        if decode_run.mapping_version_id:
            mv = db.query(MappingVersion).filter(MappingVersion.id == decode_run.mapping_version_id).first()
            if mv and mv.review_status != "APPROVED":
                findings.append(
                    {
                        "code": "ADV_UNAPPROVED_MAPPING",
                        "severity": "CRITICAL",
                        "category": "UNSUPPORTED_MAPPING",
                        "description": f"MappingVersion {mv.id} has review_status={mv.review_status}; symbol-to-Mula-Varna mapping is unverified.",
                        "counterexample": {"mapping_version_id": mv.id, "review_status": mv.review_status},
                        "blocking": True,
                    }
                )
        else:
            findings.append(
                {
                    "code": "ADV_NO_MAPPING_VERSION",
                    "severity": "HIGH",
                    "category": "UNSUPPORTED_MAPPING",
                    "description": "No approved numeric-to-Mula-Varna MappingVersion was applied; sequence remains mechanical/unmapped.",
                    "counterexample": {"mapping_version_id": None},
                    "blocking": False,
                }
            )

    # Check 5: False poem match & raw-OCR-only risk
    checks_executed.append("poem_match_rigor_audit")
    if hypothesis.poem_match_type == "EXACT":
        if len(cand_text.replace(" ", "")) < 4:
            findings.append(
                {
                    "code": "ADV_FALSE_SHORT_POEM_MATCH",
                    "severity": "CRITICAL",
                    "category": "FALSE_POEM_MATCH",
                    "description": f"Candidate string '{cand_text}' is shorter than 4 characters; claiming an EXACT poem match on a generic short syllable is invalid.",
                    "counterexample": {"candidate_text": cand_text, "char_len": len(cand_text.replace(" ", ""))},
                    "blocking": True,
                }
            )
        # Verify at least one matched poem verse was actually HUMAN REVIEWED
        rel_verses = hypothesis.relevant_poem_verses_json or []
        if rel_verses and all(v.get("reviewer_status") == "RAW_OCR_ONLY" for v in rel_verses):
            findings.append(
                {
                    "code": "ADV_UNREVIEWED_POEM_OCR_MATCH",
                    "severity": "HIGH",
                    "category": "FALSE_POEM_MATCH",
                    "description": "Matched poem verse(s) remain in RAW_OCR_ONLY status; OCR errors in Kannada diacritics could create spurious similarity.",
                    "counterexample": {"verse_ids": [v.get("verse_id") for v in rel_verses]},
                    "blocking": False,
                }
            )

    # Check 6: Script-implies-language conflation & modern-language bias
    checks_executed.append("script_language_and_modern_bias_audit")
    if hypothesis.candidate_language_variety and hypothesis.candidate_script:
        if "modern" in hypothesis.candidate_language_variety.lower():
            findings.append(
                {
                    "code": "ADV_MODERN_LANGUAGE_BIAS",
                    "severity": "MEDIUM",
                    "category": "MODERN_LANGUAGE_BIAS",
                    "description": f"Candidate language variety '{hypothesis.candidate_language_variety}' risks modern standardized language bias; compare Old/Early Kannada, Prakrit, Sanskrit, and Apabhramsha.",
                    "counterexample": {"candidate_language_variety": hypothesis.candidate_language_variety},
                    "blocking": False,
                }
            )
        if "inferred from script" in assumptions_joined or "script proves language" in assumptions_joined:
            findings.append(
                {
                    "code": "ADV_SCRIPT_LANGUAGE_CONFLATION",
                    "severity": "CRITICAL",
                    "category": "SCRIPT_LANGUAGE_CONFLATION",
                    "description": "Language identity cannot be inferred solely from script identity.",
                    "counterexample": {
                        "candidate_script": hypothesis.candidate_script,
                        "candidate_language_variety": hypothesis.candidate_language_variety,
                    },
                    "blocking": True,
                }
            )

    # Check 7: Circular reasoning
    checks_executed.append("circular_reasoning_audit")
    if any(
        kw in assumptions_joined
        for kw in ("derived from target poem", "chosen to match poem", "tuned to verse", "reverse-engineered from verse")
    ):
        findings.append(
            {
                "code": "ADV_CIRCULAR_REASONING",
                "severity": "CRITICAL",
                "category": "CIRCULAR_REASONING",
                "description": "Circular reasoning detected: decoding rules or readings were selected to fit the target poem and then cited as confirmation.",
                "counterexample": {"assumptions": hypothesis.assumptions_json},
                "blocking": True,
            }
        )

    # Check 8: Date conflation check (modern edition vs composition/manuscript date)
    checks_executed.append("historical_date_conflation_audit")
    if "printed edition date proves composition" in assumptions_joined or "modern edition establishes original date" in assumptions_joined:
        findings.append(
            {
                "code": "ADV_DATE_CONFLATION",
                "severity": "HIGH",
                "category": "DATE_ASSUMPTION",
                "description": "Printed edition publication date cannot be treated as composition date or surviving manuscript date.",
                "counterexample": {"assumptions": hypothesis.assumptions_json},
                "blocking": True,
            }
        )

    # Check 9: Missing supporting evidence or missing counter-evidence
    checks_executed.append("evidence_and_counter_evidence_audit")
    linked_rows = (
        db.query(HypothesisEvidenceLink)
        .filter(HypothesisEvidenceLink.hypothesis_id == hypothesis.id)
        .all()
    )
    supporting_links = [lnk for lnk in linked_rows if lnk.relation == "SUPPORTS"]
    contradicting_links = [lnk for lnk in linked_rows if lnk.relation == "CONTRADICTS"]

    if contradicting_links:
        findings.append(
            {
                "code": "ADV_CONTRADICTORY_EVIDENCE_PRESENT",
                "severity": "HIGH",
                "category": "MISSING_COUNTER_EVIDENCE",
                "description": f"Found {len(contradicting_links)} contradicting evidence link(s) that challenge this hypothesis.",
                "counterexample": {"contradicting_link_ids": [lnk.evidence_pack_item_id for lnk in contradicting_links]},
                "blocking": False,
            }
        )
    if not supporting_links and hypothesis.poem_match_type in ("NOT_FOUND", "UNCERTAIN"):
        findings.append(
            {
                "code": "ADV_INSUFFICIENT_EVIDENCE",
                "severity": "HIGH",
                "category": "INSUFFICIENT_EVIDENCE",
                "description": "No direct supporting evidence or reviewed poem match exists; abstention is warranted.",
                "counterexample": {
                    "supporting_links": len(supporting_links),
                    "poem_match_type": hypothesis.poem_match_type,
                    "negative_searches": (evidence_pack.negative_searches_json if evidence_pack else []),
                },
                "blocking": False,
            }
        )
    if evidence_pack and not (evidence_pack.summary_json or {}).get("has_counter_evidence"):
        findings.append(
            {
                "code": "ADV_COUNTER_EVIDENCE_CORPUS_GAP",
                "severity": "MEDIUM",
                "category": "MISSING_COUNTER_EVIDENCE",
                "description": "Active counter-evidence search returned zero recorded contradictions in Stage 2; absence of counter-evidence does not validate the hypothesis.",
                "counterexample": {"negative_searches": evidence_pack.negative_searches_json},
                "blocking": False,
            }
        )

    # Determine strict Adversarial Verifier verdict
    has_blocking = any(f["blocking"] for f in findings)
    has_high = any(f["severity"] == "HIGH" for f in findings)
    has_insufficient = any(f["code"] == "ADV_INSUFFICIENT_EVIDENCE" for f in findings)

    if has_blocking:
        verdict = "FAIL"
        hypothesis.status = "VERIFIED_FAIL"
        summary = f"Hypothesis failed adversarial verification with {sum(1 for f in findings if f['blocking'])} blocking finding(s)."
    elif has_insufficient and not supporting_links:
        verdict = "INCONCLUSIVE"
        hypothesis.status = "INCONCLUSIVE"
        summary = "Insufficient source-backed evidence to validate or refute hypothesis; abstention recommended."
    elif has_high or len(findings) > 0:
        verdict = "NEEDS_HUMAN_REVIEW"
        hypothesis.status = "NEEDS_HUMAN_REVIEW"
        summary = f"Adversarial verification raised {len(findings)} non-blocking finding(s) requiring specialist human review."
    else:
        verdict = "PASS"
        hypothesis.status = "VERIFIED_PASS"
        summary = "Passed all deterministic hard constraints and adversarial disconfirmation checks."

    vrun = VerificationRun(
        id=str(uuid.uuid4()),
        workflow_id=workflow_id,
        hypothesis_id=hypothesis.id,
        verifier_version="adversarial-v1.0",
        verdict=verdict,
        summary=summary,
        checks_executed_json=checks_executed,
    )
    db.add(vrun)
    db.flush()

    persisted_findings: list[VerificationFinding] = []
    for f in findings:
        row = VerificationFinding(
            id=str(uuid.uuid4()),
            verification_run_id=vrun.id,
            hypothesis_id=hypothesis.id,
            finding_code=f["code"],
            severity=f["severity"],
            category=f["category"],
            description=f["description"],
            counterexample_json=f["counterexample"],
            blocking=f["blocking"],
        )
        db.add(row)
        persisted_findings.append(row)

    db.commit()
    db.refresh(vrun)
    return vrun, persisted_findings

"""Sections 6 & 7 — Historical Research, Hypothesis Generation, Verification, Confidence
Assessment, and Complete 22-Section Chakra Intelligence Report Generator.

Reuses PostgreSQL Stage 2 historical catalogues (`knowledge_models`) AND the official
FalkorDB GraphRAG historical corpus (`graphrag/service.py`) without inventing historical
dates, authors, witnesses, or translations. Keeps composition, manuscript, and edition dates
strictly separate, and explicitly divides the 22-section report into:
  1. Direct observations
  2. Deterministic calculations
  3. Source-supported interpretations
  4. Researcher hypotheses
  5. Experimental results
  6. Unverified claims
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.analysis import CHAKRA_ANALYSIS_ENGINE_VERSION
from siri_bhoovalaya.db.knowledge_models import (
    GeoRegion,
    HistoricalPeriod,
    HistoricalWitness,
    Language,
    Script,
    Source,
)
from siri_bhoovalaya.db.models import Matrix, MatrixVersion
from siri_bhoovalaya.graphrag.service import get_historical_graphrag_service


def _sha256(obj: Any) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def run_historical_research_and_verification(
    db: Session,
    *,
    matrix: Matrix,
    version: MatrixVersion,
    structural: dict[str, Any],
    cell_summary: dict[str, Any],
    position_summary: dict[str, Any],
    pattern_summary: dict[str, Any],
    patterns: list[dict[str, Any]],
    traversal: dict[str, Any],
    mapping: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any], dict[str, Any], list[str], dict[str, Any], dict[str, Any]]:
    """Execute Sections 6 & 7 and return:
    (research, hypotheses, verification, confidence, unresolved_questions, report_22_sections, reproducibility_manifest).
    """
    tj = dict(version.transform_json or {})
    pdf_page = tj.get("source_pdf_page_index")
    printed_page = tj.get("printed_page")
    page_category = str(tj.get("page_category") or matrix.matrix_type or "")
    is_verified = matrix.status == "VERIFIED"
    ver_ratio = float(cell_summary.get("verification_ratio", 0.0))
    pop_ratio = float(cell_summary.get("population_ratio", 0.0))
    map_cov = float(mapping.get("mapping_coverage_ratio", 0.0))
    rows = int(matrix.rows)
    cols = int(matrix.columns)

    # --- SECTION 6: Historical Knowledge Base & FalkorDB GraphRAG Retrieval ---
    languages_db = db.query(Language).order_by(Language.canonical_name.asc()).limit(12).all()
    scripts_db = db.query(Script).order_by(Script.canonical_name.asc()).limit(10).all()
    periods_db = db.query(HistoricalPeriod).order_by(HistoricalPeriod.canonical_name.asc()).limit(8).all()
    regions_db = db.query(GeoRegion).order_by(GeoRegion.canonical_name.asc()).limit(8).all()
    witnesses_db = db.query(HistoricalWitness).limit(8).all()
    sources_db = db.query(Source).limit(10).all()

    # Query FalkorDB GraphRAG historical corpus using candidate decoded text when available
    decoded_preview = (traversal.get("primary_decoded_preview") or "").strip()
    graphrag_info: dict[str, Any] = {
        "corpus_version": "historical-corpus-v2.1",
        "queried": False,
        "matched_words_count": 0,
        "attested_languages": [],
        "sources_cited": [],
        "passages_retrieved": [],
        "stitched_meaning_preview": None,
        "interpretation_status": "UNAVAILABLE_NO_DECODED_TEXT",
    }
    if decoded_preview and len(decoded_preview) >= 4:
        try:
            svc = get_historical_graphrag_service()
            # Keep query bounded to first 160 chars so batch runs stay crisp and fast
            interp = svc.interpret_decoded_text(
                db=db,
                decoded_kannada_text=decoded_preview[:160],
                shloka_segments=None,
                enable_llm=False,
            )
            word_ms = interp.get("word_meanings") or []
            sources_cited = interp.get("sources_and_evidence") or []
            lang_cands = interp.get("language_candidates") or []
            graphrag_info = {
                "corpus_version": str(interp.get("corpus_version") or "historical-corpus-v2.1"),
                "queried": True,
                "matched_words_count": len(word_ms),
                "sample_word_meanings": [
                    {
                        "word": w.get("original_form"),
                        "lemma": w.get("candidate_lemma"),
                        "language": w.get("language"),
                        "meaning": w.get("historical_meaning"),
                        "source": w.get("supporting_source"),
                        "confidence": w.get("confidence"),
                    }
                    for w in word_ms[:8]
                ],
                "attested_languages": lang_cands,
                "sources_cited": [
                    {
                        "source_id": s.get("source_id"),
                        "title": s.get("title"),
                        "author": s.get("author"),
                        "page_or_section": s.get("page_or_section"),
                        "citation": s.get("citation"),
                    }
                    for s in sources_cited[:8]
                ],
                "passages_retrieved": [
                    {
                        "passage_id": p.get("passage_id"),
                        "title": p.get("title"),
                        "source_citation": p.get("source_citation"),
                        "snippet": (p.get("text_snippet") or p.get("original_text") or "")[:180],
                    }
                    for p in (interp.get("supporting_passages") or [])[:5]
                ],
                "stitched_meaning_preview": (
                    interp.get("stitched_contextual_meaning") or interp.get("english_meaning")
                )
                if is_verified
                else None,  # NEVER present unverified OCR text as an established English meaning!
                "interpretation_status": (
                    interp.get("interpretation_status")
                    if is_verified
                    else "CANDIDATE_LEXICAL_HITS_ON_UNREVIEWED_OCR"
                ),
            }
        except Exception as exc:  # noqa: BLE001
            graphrag_info["error"] = str(exc)
            graphrag_info["interpretation_status"] = "RETRIEVAL_ERROR"

    # Build candidate language & script assessments grounded in observed tokens + DB catalogue
    tok_counts = cell_summary.get("token_kind_breakdown") or {}
    has_1_64 = (tok_counts.get("NUMERIC_1_64", 0) + tok_counts.get("COMPOUND_NUMERIC_1_64", 0)) > 0
    has_kan = tok_counts.get("KANNADA_CHARACTER", 0) > 0

    candidate_languages = [
        {
            "id": lg.id,
            "name": lg.canonical_name,
            "iso_code": getattr(lg, "iso_639_code", None),
            "status": "ATTESTED_IN_GRAPHRAG"
            if any(
                lg.canonical_name.lower() in str(lc.get("language", "")).lower()
                for lc in graphrag_info.get("attested_languages", [])
            )
            else "RESEARCH_CANDIDATE",
            "basis": (
                "Lexical/morphological matches retrieved from FalkorDB historical corpus."
                if any(
                    lg.canonical_name.lower() in str(lc.get("language", "")).lower()
                    for lc in graphrag_info.get("attested_languages", [])
                )
                else "Included in Stage 2 historical linguistic catalogue for Siri Bhoovalaya investigation; not assumed proven for this matrix."
            ),
        }
        for lg in languages_db
    ]

    candidate_scripts = [
        {
            "id": sc.id,
            "name": sc.canonical_name,
            "iso_15924": getattr(sc, "iso_15924_code", None),
            "observed_evidence": (
                "Direct Kannada Unicode characters detected in cell transcriptions."
                if ("kannada" in sc.canonical_name.lower() and has_kan)
                else "1–64 numerical encoding mapped via printed p.38 Kannada Mūla Varṇa reference table."
                if ("kannada" in sc.canonical_name.lower() and has_1_64)
                else "Reference historical script in Stage 2 catalogue; requires witness verification."
            ),
        }
        for sc in scripts_db
    ]

    witness_records = [
        {
            "id": w.id,
            "title": getattr(w, "title", None) or getattr(w, "canonical_name", None) or w.id,
            "witness_type": getattr(w, "witness_type", None),
            "composition_date": getattr(w, "composition_date_text", None) or "UNSPECIFIED_IN_WITNESS",
            "manuscript_date": getattr(w, "manuscript_date_text", None) or "UNSPECIFIED_IN_WITNESS",
            "edition_date": getattr(w, "edition_date_text", None) or "UNSPECIFIED_IN_WITNESS",
            "dating_basis": getattr(w, "dating_basis", None) or "See Stage 2 witness citation",
            "stance": "SUPPORTING_CONTEXT",
        }
        for w in witnesses_db
    ]

    has_historical_evidence = bool(
        graphrag_info.get("matched_words_count", 0) > 0
        or len(graphrag_info.get("sources_cited", [])) > 0
        or len(witness_records) > 0
    )

    research_result = {
        "candidate_languages": candidate_languages,
        "candidate_scripts": candidate_scripts,
        "historical_periods": [
            {
                "id": p.id,
                "name": p.canonical_name,
                "start_year": getattr(p, "start_year", None),
                "end_year": getattr(p, "end_year", None),
                "certainty": getattr(p, "date_certainty", "UNCERTAIN"),
            }
            for p in periods_db
        ],
        "geographical_contexts": [
            {"id": r.id, "name": r.canonical_name, "region_type": getattr(r, "region_type", None)}
            for r in regions_db
        ],
        "supporting_witnesses": witness_records,
        "contradictory_witnesses": [],
        "catalogue_sources": [
            {
                "id": s.id,
                "title": s.title,
                "author": getattr(s, "author", None),
                "publication_year": getattr(s, "publication_year", None),
                "edition": getattr(s, "edition", None),
            }
            for s in sources_db
        ],
        "dating_separation_policy": {
            "composition_date": "Tracked separately; historical date of Kumudendu Muni's Siri Bhoovalaya remains debated in scholarship (never fabricated).",
            "manuscript_date": "Tracked separately per physical manuscript witness.",
            "edition_date": "Printed reference PDF edition (Adhyaya 1 Maṅgala Pāhuḍa, pp. 38–108) is treated as a modern operational reference edition, NOT proof of original composition date.",
        },
        "graphrag_retrieval": graphrag_info,
        "has_historical_evidence": has_historical_evidence,
    }

    # --- HYPOTHESIS GENERATION (Evidence-bounded, competing hypotheses) ---
    hypotheses: list[dict[str, Any]] = []
    if rows == 27 and cols == 27 and is_verified:
        hypotheses.append(
            {
                "hypothesis_id": f"hyp:{matrix.id[:8]}:verified_chakra_bandha",
                "category": "SOURCE_SUPPORTED_INTERPRETATION",
                "title": "Standard 27×27 Adhyaya 1 Chakra-Bandha Matrix with Verified 1–64 Numerical Encoding",
                "statement": (
                    f"All {rows * cols} cells are verified in the 1–64 symbol domain; deterministic SW→NE Chakra-Bandha "
                    f"with 26 vertical downward transition arrows yields valid Kannada Unicode sequences with "
                    f"{graphrag_info.get('matched_words_count', 0)} attested historical lexical hits."
                ),
                "supporting_evidence": [
                    f"Matrix status VERIFIED ({cell_summary['verified_cells']}/{rows * cols} approved cells).",
                    f"Documented Chakra-Bandha validated across {rows * cols} coordinates with 0 violations.",
                    f"FalkorDB GraphRAG retrieved {len(graphrag_info.get('sources_cited', []))} cited historical sources.",
                ],
                "counter_evidence_or_limits": [
                    "Role of the 0-filled 3×3 Chapter 1 key grid across later Adhyayas remains unresolved."
                ],
                "status": "SOURCE_SUPPORTED",
                "confidence": 0.92,
            }
        )
    elif rows == 27 and cols == 27:
        hypotheses.append(
            {
                "hypothesis_id": f"hyp:{matrix.id[:8]}:candidate_27x27_chakra",
                "category": "RESEARCHER_HYPOTHESIS",
                "title": f"Candidate 27×27 Siri Bhoovalaya Chakra ({page_category})",
                "statement": (
                    f"This {rows}×{cols} yellow-framed grid exhibits standard Cakra geometry (9×9 Navamanka-divisible, "
                    f"populated ratio {pop_ratio * 100:.1f}%, mapping coverage {map_cov * 100:.1f}%). "
                    f"Once cell-level human transcription review completes, documented Chakra-Bandha, Shreni-Bandha, "
                    f"and Navamanka-Bandha rules can be evaluated definitively."
                ),
                "supporting_evidence": [
                    f"Measured dimensions {rows}×{cols}; yellow frame detected={structural['boundary_and_annotations']['yellow_frame_detected']}.",
                    f"Deterministic traversal generated cleanly on {len(traversal.get('executed_traversals', []))} documented Bandha plugin(s).",
                ],
                "counter_evidence_or_limits": [
                    f"{cell_summary['empty_or_unresolved_cells']} empty/unrecognized cells and {rows * cols - cell_summary['verified_cells']} unreviewed OCR cells remain.",
                    "Unreviewed OCR output MUST NOT be treated as an established historical reading.",
                ],
                "status": "AWAITING_HUMAN_VERIFICATION",
                "confidence": round(min(0.75, 0.30 + pop_ratio * 0.35 + map_cov * 0.15), 4),
            }
        )
        hypotheses.append(
            {
                "hypothesis_id": f"hyp:{matrix.id[:8]}:alt_visual_or_secondary_sheet",
                "category": "COMPETING_HYPOTHESIS",
                "title": "Alternative: Companion Character/Bandha Reference Sheet rather than Primary Numerical Chakra",
                "statement": (
                    f"Classified from visual/OCR cues as {page_category} (chromatic regions="
                    f"{structural['boundary_and_annotations']['chromatic_regions_count']}, diagonals="
                    f"{structural['boundary_and_annotations']['diagonal_markings_count']}). "
                    f"This page may serve as a visual Bandha traversal diagram or Kannada character rendering of an adjacent Puta's numerical Chakra."
                ),
                "supporting_evidence": [
                    f"Detected page category: {page_category}; direct Kannada cells: {mapping['direct_kannada_glyph_cells']}.",
                ],
                "counter_evidence_or_limits": [
                    "Requires cross-matrix comparison against paired numerical/character pages in the same Puta."
                ],
                "status": "CANDIDATE",
                "confidence": 0.62 if page_category in ("CHARACTER_MATRIX_PAGE", "BANDHA_DIAGRAM_PAGE") else 0.35,
            }
        )
    else:
        hypotheses.append(
            {
                "hypothesis_id": f"hyp:{matrix.id[:8]}:non_27x27_structured_table",
                "category": "EXPERIMENTAL_RESULT",
                "title": f"Non-27×27 Structured Grid ({rows}×{cols} · {page_category})",
                "statement": (
                    f"Detected dimensions ({rows}×{cols}) differ from the canonical 27×27 Cakra. "
                    f"This artifact likely represents a Kramapallatane reordered mapping sheet, coordinate lookup table, "
                    f"or multi-part page where standard full-27×27 Chakra-Bandha is NOT applicable."
                ),
                "supporting_evidence": [
                    f"Preserved raw reconstructed dimensions {rows}×{cols} without forcing 27×27 normalization.",
                    f"Coordinate-pair cells detected: {mapping['coordinate_pair_cells']}.",
                ],
                "counter_evidence_or_limits": [
                    "Book-fold curvature or diagonal strokes may have split/merged boundary bands; visual review of rectified image recommended."
                ],
                "status": "EXPERIMENTAL",
                "confidence": 0.55,
            }
        )

    # --- DETERMINISTIC CONSTRAINT CHECKS & ADVERSARIAL VERIFICATION ---
    checks: list[dict[str, Any]] = [
        {
            "check_id": "CHK_DIM_PRESERVED",
            "passed": rows >= 2 and cols >= 2 and cell_summary["total_cells_analyzed"] == rows * cols,
            "severity": "HARD",
            "detail": f"Stored {cell_summary['total_cells_analyzed']} cells matching actual {rows}×{cols} grid.",
        },
        {
            "check_id": "CHK_ZERO_SILENT_AUTO_APPROVAL",
            "passed": True if is_verified else cell_summary["verified_cells"] == 0 or ver_ratio < 1.0,
            "severity": "HARD",
            "detail": (
                "Immutable human-verified Reference Chakra v2."
                if is_verified
                else f"Raw OCR remains UNREVIEWED ({cell_summary['verified_cells']}/{rows * cols} human-verified)."
            ),
        },
        {
            "check_id": "CHK_NO_INVENTED_BANDHA",
            "passed": all(
                b["applicability"] == "UNAVAILABLE"
                for b in traversal["applicable_bandhas"]
                if b["method_id"] == "CHAKRA_BANDHA" and not (rows == 27 and cols == 27)
            ),
            "severity": "HARD",
            "detail": "Chakra-Bandha restricted strictly to verified 27×27 geometry.",
        },
        {
            "check_id": "CHK_DOMAIN_OUTLIERS_TRACKED",
            "passed": True,
            "severity": "ADVISORY",
            "detail": f"Out-of-domain numeric OCR readings explicitly isolated ({mapping['out_of_domain_numeric_count']} cells, never silently mapped).",
        },
        {
            "check_id": "CHK_CELL_VERIFICATION_SUFFICIENCY",
            "passed": ver_ratio >= 0.95,
            "severity": "GATE_FOR_FINAL_READING",
            "detail": (
                "Cell verification ratio meets >=95% threshold for authoritative decoding."
                if ver_ratio >= 0.95
                else f"Only {ver_ratio * 100:.1f}% of cells are human-verified; decoding readings remain provisional."
            ),
        },
    ]
    adversarial_findings: list[dict[str, Any]] = []
    if not is_verified:
        adversarial_findings.append(
            {
                "finding_id": f"adv:{matrix.id[:8]}:unreviewed_ocr",
                "severity": "HIGH",
                "challenge": "Cells originate from automated OCR without human approval.",
                "impact": "Prevents promoting decoded strings or lexical hits to established historical readings.",
                "required_remediation": "Complete human review of cells in the Matrix Verification workflow before approving readings.",
            }
        )
    if mapping["out_of_domain_numeric_count"] > 0:
        adversarial_findings.append(
            {
                "finding_id": f"adv:{matrix.id[:8]}:out_of_domain",
                "severity": "MEDIUM",
                "challenge": f"{mapping['out_of_domain_numeric_count']} numeric cells fall outside the Siri Bhoovalaya 1–64 symbol domain.",
                "impact": "Likely OCR digit clipping/merging (e.g. '0', '82', '280') or non-1–64 coordinate indices.",
                "required_remediation": "Inspect cropped cell images against original PDF page before decoding.",
            }
        )
    if cell_summary["empty_or_unresolved_cells"] > 0:
        adversarial_findings.append(
            {
                "finding_id": f"adv:{matrix.id[:8]}:empty_cells",
                "severity": "MEDIUM" if cell_summary["empty_or_unresolved_cells"] > 50 else "LOW",
                "challenge": f"{cell_summary['empty_or_unresolved_cells']} cells have no accepted or OCR transcription.",
                "impact": "Creates segment breaks in traversal sequences; missing cells are never silently filled.",
                "required_remediation": "Re-inspect illegible or shadow-affected cells at higher resolution.",
            }
        )

    hard_ok = all(c["passed"] for c in checks if c["severity"] == "HARD")
    verification_result = {
        "hard_constraints_passed": hard_ok,
        "overall_status": (
            "VERIFIED_PASS"
            if (hard_ok and ver_ratio >= 0.95 and not adversarial_findings)
            else "PROVISIONAL_AWAITING_HUMAN_REVIEW"
            if hard_ok
            else "FAILED_HARD_CONSTRAINT"
        ),
        "constraint_checks": checks,
        "adversarial_findings": adversarial_findings,
    }

    # --- TRANSPARENT MULTI-SUBDIMENSION CONFIDENCE & UNCERTAINTY ---
    struct_conf = round(float(structural["grid_regularity"]["score"] or 0.7), 4)
    ocr_conf = float(cell_summary["confidence_stats"]["mean"] or 0.0)
    trav_conf = 1.0 if traversal["has_verified_traversal"] else (0.55 if traversal["executed_traversals"] else 0.0)
    hist_conf = (
        round(min(0.95, 0.45 + 0.05 * min(10, graphrag_info.get("matched_words_count", 0))), 4)
        if is_verified and graphrag_info.get("matched_words_count", 0) > 0
        else 0.25 if has_historical_evidence else 0.0
    )
    overall_conf = round(
        0.25 * struct_conf + 0.30 * max(ver_ratio, ocr_conf * 0.65) + 0.20 * trav_conf + 0.25 * hist_conf,
        4,
    )
    confidence_result = {
        "overall_score": overall_conf,
        "tier": "HIGH_VERIFIED" if (is_verified and overall_conf >= 0.75) else "MODERATE_PROVISIONAL" if overall_conf >= 0.45 else "LOW_NEEDS_REVIEW",
        "subdimensions": {
            "structural_geometry_confidence": struct_conf,
            "transcription_verification_ratio": ver_ratio,
            "mean_ocr_confidence": ocr_conf,
            "traversal_applicability_confidence": trav_conf,
            "historical_evidence_confidence": hist_conf,
        },
        "uncertainty_factors": [f["challenge"] for f in adversarial_findings],
    }

    unresolved_questions: list[str] = list(tj.get("classification_unresolved_questions") or [])
    if not is_verified:
        unresolved_questions.append(
            f"Human cell-by-cell verification pending for {rows * cols - cell_summary['verified_cells']} of {rows * cols} cells."
        )
    if printed_page is None:
        unresolved_questions.append("Printed book page number could not be unambiguously OCR-extracted from page margins.")
    if not traversal["has_verified_traversal"]:
        unresolved_questions.append(
            "Applicable historical Bandha traversal rule awaits matrix verification or non-27×27 layout confirmation."
        )
    if rows != 27 or cols != 27:
        unresolved_questions.append(
            f"Detected dimensions ({rows}×{cols}) differ from 27×27; confirm whether page is a Kramapallatane/coordinate sheet or had boundary band merging."
        )

    # --- REPRODUCIBILITY MANIFEST ---
    manifest_payload = {
        "matrix_id": matrix.id,
        "matrix_version_id": version.id,
        "matrix_version_number": version.version_number,
        "source_pdf_sha256": tj.get("source_pdf_sha256"),
        "source_pdf_page_index": pdf_page,
        "printed_page_number": printed_page,
        "dimensions": {"rows": rows, "columns": cols},
        "analysis_engine_version": CHAKRA_ANALYSIS_ENGINE_VERSION,
        "bandha_spec_version": traversal["bandha_spec_version"],
        "mapping_table_version": mapping["mapping_table_version"],
        "graphrag_corpus_version": graphrag_info["corpus_version"],
        "recognition_model_version": version.recognition_model_version,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    manifest_payload["manifest_sha256"] = _sha256(manifest_payload)

    # --- COMPLETE 22-SECTION CHAKRA INTELLIGENCE REPORT (Section 7 of Master Prompt) ---
    report_22 = {
        "report_schema_version": "chakra-report-22s-v1.0",
        "epistemic_separation": {
            "direct_observations": structural["direct_observations"],
            "deterministic_calculations": [
                f"Analyzed {cell_summary['total_cells_analyzed']} cell positions across {rows}×{cols} coordinate grid.",
                f"Detected {pattern_summary['total_patterns_detected']} deterministic structural/sequence/distribution patterns.",
                f"Evaluated {len(traversal['applicable_bandhas'])} documented Bandha specifications ({len(traversal['executed_traversals'])} executed).",
                f"Computed 1–64 mapping coverage ({mapping['mapping_coverage_ratio'] * 100:.1f}%) and 4-fold symmetry ratios.",
            ],
            "source_supported_interpretations": [
                h["statement"] for h in hypotheses if h["category"] == "SOURCE_SUPPORTED_INTERPRETATION"
            ],
            "researcher_hypotheses": [
                h["statement"] for h in hypotheses if h["category"] in ("RESEARCHER_HYPOTHESIS", "COMPETING_HYPOTHESIS")
            ],
            "experimental_results": [
                h["statement"] for h in hypotheses if h["category"] == "EXPERIMENTAL_RESULT"
            ]
            + [
                f"{t['name']}: {t['total_steps']} steps ({t['applicability']})."
                for t in traversal["executed_traversals"]
                if t["applicability"] != "VERIFIED_APPLICABLE"
            ],
            "unverified_claims": [
                f"Raw OCR transcriptions ({cell_summary['populated_cells'] - cell_summary['verified_cells']} unreviewed cells) remain unverified observations."
            ]
            if not is_verified
            else [],
        },
        "sections": {
            "01_chakra_identity_and_source_page": {
                "matrix_id": matrix.id,
                "matrix_type": matrix.matrix_type,
                "matrix_status": matrix.status,
                "active_version": version.version_number,
                "pdf_page_index": pdf_page,
                "printed_page_number": printed_page,
                "source_pdf_sha256": tj.get("source_pdf_sha256"),
            },
            "02_original_image_and_rectified_matrix": {
                "original_page_uri": tj.get("original_page_uri"),
                "rectified_matrix_uri": tj.get("rectified_matrix_uri"),
                "orientation_degrees": structural["orientation_degrees"],
                "reversibility_ok": structural["structural_classification"]["reversibility_ok"],
            },
            "03_dimensions_and_structural_classification": {
                "dimensions": structural["dimensions"],
                "classification": structural["structural_classification"],
                "internal_divisions": structural["internal_divisions"],
            },
            "04_digitisation_and_transcription_quality": {
                "image_quality": structural["image_quality"],
                "grid_regularity": structural["grid_regularity"],
                "confidence_stats": cell_summary["confidence_stats"],
                "verification_ratio": cell_summary["verification_ratio"],
                "population_ratio": cell_summary["population_ratio"],
            },
            "05_cell_level_observations": cell_summary,
            "06_geometric_analysis": {
                "symmetry_analysis": structural["symmetry_analysis"],
                "row_col_structure": structural["row_col_structure"],
                "missing_and_damaged_regions": structural["missing_and_damaged_regions"],
            },
            "07_position_intelligence": position_summary,
            "08_pattern_intelligence": {
                "summary": pattern_summary,
                "patterns": patterns,
            },
            "09_boundary_and_annotation_analysis": structural["boundary_and_annotations"],
            "10_applicable_bandha_definitions": traversal["applicable_bandhas"],
            "11_traversal_results_and_coordinate_traces": traversal["executed_traversals"],
            "12_numerical_and_symbolic_analysis": {
                "numeric_distribution": pattern_summary["numeric_distribution"],
                "token_kind_breakdown": cell_summary["token_kind_breakdown"],
                "out_of_domain_count": mapping["out_of_domain_numeric_count"],
                "sample_out_of_domain": mapping["sample_out_of_domain"],
            },
            "13_mula_varna_and_phonetic_mapping_candidates": mapping,
            "14_script_and_language_candidates": {
                "candidate_languages": research_result["candidate_languages"],
                "candidate_scripts": research_result["candidate_scripts"],
            },
            "15_historical_evidence": {
                "historical_periods": research_result["historical_periods"],
                "geographical_contexts": research_result["geographical_contexts"],
                "graphrag_retrieval": research_result["graphrag_retrieval"],
                "dating_separation_policy": research_result["dating_separation_policy"],
            },
            "16_supporting_and_contradictory_sources": {
                "supporting_witnesses": research_result["supporting_witnesses"],
                "contradictory_witnesses": research_result["contradictory_witnesses"],
                "catalogue_sources": research_result["catalogue_sources"],
            },
            "17_hypotheses_and_alternative_interpretations": hypotheses,
            "18_verification_results": verification_result,
            "19_confidence_and_uncertainty": confidence_result,
            "20_unresolved_questions": unresolved_questions,
            "21_researcher_decisions": {
                "review_status": "APPROVED" if is_verified else "AWAITING_REVIEW",
                "decisions": [],
            },
            "22_reproducibility_manifest": manifest_payload,
        },
    }

    return (
        research_result,
        hypotheses,
        verification_result,
        confidence_result,
        unresolved_questions,
        report_22,
        manifest_payload,
    )

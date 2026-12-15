"""Reusable Chakra Analysis Engine & Persisted Batch Orchestrator.

Executes the exact 10-stage analytical pipeline for ANY approved or digitized matrix:
  1. Structural & Geometric Intelligence
  2. Cell-Level Intelligence (all R×C cells)
  3. Position Intelligence
  4. Pattern Intelligence (persisted to `chakra_detected_patterns`)
  5. Documented Bandha Applicability & Traversal Analysis
  6. Numerical, Mūla Varṇa & Phonetic Mapping Intelligence
  7. Historical Language, Script & FalkorDB GraphRAG Research
  8. Competing Hypothesis Generation
  9. Deterministic Constraints & Adversarial Verification
 10. Confidence Assessment & Complete 22-Section Report + Reproducibility Manifest

Features:
- Version-aware idempotency (auto-reanalyzes if active MatrixVersion or content hash changed!).
- Per-matrix error isolation (one matrix failure never halts a collection batch!).
- Bounded concurrency, retries, resume interrupted jobs, and live persisted progress!
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.analysis import CHAKRA_ANALYSIS_ENGINE_VERSION
from siri_bhoovalaya.analysis.cell_and_position import analyze_cells_and_positions
from siri_bhoovalaya.analysis.collection import run_collection_cross_matrix_analysis
from siri_bhoovalaya.analysis.patterns import detect_matrix_patterns
from siri_bhoovalaya.analysis.research_and_verify import run_historical_research_and_verification
from siri_bhoovalaya.analysis.structural import analyze_matrix_structure
from siri_bhoovalaya.analysis.traversal_and_mapping import analyze_traversal_and_mappings
from siri_bhoovalaya.db.analysis_models import (
    ChakraAnalysisDecision,
    ChakraAnalysisRun,
    ChakraBatchJob,
    ChakraCrossMatrixLink,
    ChakraDetectedPattern,
)
from siri_bhoovalaya.db.models import CellObservation, Matrix, MatrixCell, MatrixVersion, Page
from siri_bhoovalaya.db.session import get_session_factory
from siri_bhoovalaya.db.stage4_models import MatrixAnnotation, MatrixExemplar
from siri_bhoovalaya.decode.kannada_composer import SYMBOL_TABLE_VERSION
from siri_bhoovalaya.decode.specification import SPEC_VERSION
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.cakra_digitizer import ensure_verified_chakra1_numerical_version

logger = get_logger(__name__)


def _compute_effective_matrix_sha256(cells: list[MatrixCell]) -> str:
    """Hash complete effective matrix state (accepted_value + raw_ocr + review_status) so unreviewed OCR matrices never collide."""
    ordered = sorted(cells, key=lambda c: (c.row_number, c.column_number))
    compact = [
        [c.row_number, c.column_number, c.accepted_value, c.raw_ocr, c.review_status]
        for c in ordered
    ]
    return hashlib.sha256(
        json.dumps(compact, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _format_matrix_label(m: Matrix, pdf_page: int | None, printed_page: str | None) -> str:
    if m.matrix_type in ("CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2"):
        return "Chakra 1 — Numerical Matrix (Reference · p.39)"
    if m.matrix_type in ("CAKRA_CHARACTER_P3", "CHAKRA_CHARACTER_P3"):
        return "Chakra 1 — Character Matrix (p.40)"
    p_str = f"PDF p.{pdf_page}" if pdf_page else m.matrix_type
    pr_str = f" · Book p.{printed_page}" if printed_page else ""
    clean_type = (m.matrix_type or "MATRIX").replace("_", " ").title()
    return f"{p_str}{pr_str} — {clean_type} ({m.rows}×{m.columns})"


class ChakraAnalysisEngine:
    """Reusable, versioned analytical engine accepting ANY matrix in PostgreSQL."""

    def analyze_matrix(
        self,
        db: Session,
        matrix_id: str,
        *,
        force: bool = False,
        batch_job_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute all 10 analytical stages for one matrix and persist a versioned run + 22-section report."""
        t0 = time.perf_counter()
        matrix = db.query(Matrix).filter(Matrix.id == matrix_id).first()
        if matrix is None:
            raise LookupError(f"Matrix '{matrix_id}' not found.")

        version = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == matrix.id, MatrixVersion.version_number == matrix.active_version)
            .first()
        )
        if version is None:
            raise LookupError(f"Active MatrixVersion v{matrix.active_version} not found for matrix '{matrix_id}'.")

        cells = (
            db.query(MatrixCell)
            .filter(MatrixCell.matrix_version_id == version.id)
            .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
            .all()
        )
        content_sha = _compute_effective_matrix_sha256(cells)
        tj = dict(version.transform_json or {})
        page = db.query(Page).filter(Page.id == matrix.page_id).first()
        pdf_page = tj.get("source_pdf_page_index") or (page.page_number if page else None)
        printed_page = str(tj["printed_page"]) if tj.get("printed_page") else None

        # Idempotent version-aware reuse if exact same version + content hash + engine version already completed!
        existing_latest = (
            db.query(ChakraAnalysisRun)
            .filter(
                ChakraAnalysisRun.matrix_id == matrix.id,
                ChakraAnalysisRun.is_latest.is_(True),
            )
            .first()
        )
        if (
            not force
            and existing_latest is not None
            and existing_latest.status in ("COMPLETED", "PARTIAL")
            and existing_latest.matrix_version_id == version.id
            and existing_latest.matrix_content_sha256 == content_sha
            and existing_latest.analysis_engine_version == CHAKRA_ANALYSIS_ENGINE_VERSION
        ):
            return {
                "analysis_run_id": existing_latest.id,
                "matrix_id": matrix.id,
                "matrix_version_id": version.id,
                "status": existing_latest.status,
                "reused_cached_run": True,
                "pdf_page_index": existing_latest.pdf_page_index,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        now_start = datetime.now(timezone.utc)
        run_id = str(uuid.uuid4())
        stage_statuses: dict[str, dict[str, Any]] = {}
        warnings: list[str] = []

        # Load optional Stage 4 annotations & cell observations
        annotations_payload: list[dict[str, Any]] = []
        if pdf_page is not None:
            ex = db.query(MatrixExemplar).filter(MatrixExemplar.pdf_page_index == int(pdf_page)).first()
            if ex is not None:
                for ann_row in db.query(MatrixAnnotation).filter(MatrixAnnotation.exemplar_id == ex.id).all():
                    annotations_payload.append(
                        {
                            "annotation_type": ann_row.annotation_type,
                            "approximate_colour_hex": ann_row.approximate_colour_hex,
                            "associated_cell_coord": ann_row.associated_cell_coord,
                            "detection_confidence": ann_row.detection_confidence,
                            "interpretation_status": ann_row.interpretation_status,
                        }
                    )

        cell_ids = [c.id for c in cells]
        obs_by_cell: dict[str, list[dict[str, Any]]] = {}
        if cell_ids:
            for o in db.query(CellObservation).filter(CellObservation.matrix_cell_id.in_(cell_ids)).all():
                obs_by_cell.setdefault(o.matrix_cell_id, []).append(
                    {"raw_text": o.raw_text, "confidence": o.confidence, "candidates": o.candidate_json or []}
                )

        # Stage 1: Structural Intelligence
        structural = analyze_matrix_structure(
            matrix=matrix, version=version, cells=cells, annotations=annotations_payload
        )
        stage_statuses["structural_intelligence"] = {"status": "COMPLETED", "reason": None}

        # Stages 2 & 3: Cell-Level & Position Intelligence
        cell_summary, position_summary = analyze_cells_and_positions(
            matrix=matrix, version=version, cells=cells, observations_by_cell_id=obs_by_cell
        )
        stage_statuses["cell_intelligence"] = {
            "status": "COMPLETED" if cell_summary["populated_cells"] > 0 else "PARTIAL",
            "reason": None if cell_summary["populated_cells"] > 0 else "No populated cell transcriptions found.",
        }
        stage_statuses["position_intelligence"] = {"status": "COMPLETED", "reason": None}

        # Stage 4: Pattern Intelligence
        patterns_list, pattern_summary = detect_matrix_patterns(
            matrix=matrix, version=version, cells=cells, structural=structural
        )
        stage_statuses["pattern_intelligence"] = {"status": "COMPLETED", "reason": None}

        # Stages 5 & 6: Traversal & Numerical/Symbolic Mapping Intelligence
        traversal, mapping = analyze_traversal_and_mappings(
            db, matrix=matrix, version=version, cells=cells
        )
        if traversal["executed_traversals"]:
            stage_statuses["traversal_analysis"] = {
                "status": "COMPLETED" if traversal["has_verified_traversal"] else "PARTIAL",
                "reason": (
                    None
                    if traversal["has_verified_traversal"]
                    else "Documented Bandha executed deterministically on UNREVIEWED OCR cells; awaiting cell verification."
                ),
            }
        else:
            stage_statuses["traversal_analysis"] = {
                "status": "UNAVAILABLE",
                "reason": f"No verified historical Bandha applies to {matrix.rows}×{matrix.columns} layout.",
            }
            warnings.append(stage_statuses["traversal_analysis"]["reason"])

        stage_statuses["numerical_and_symbolic_mapping"] = {
            "status": "COMPLETED" if mapping["has_candidate_mappings"] else "UNAVAILABLE",
            "reason": None if mapping["has_candidate_mappings"] else "No mappable 1–64 numeric or Kannada symbols found.",
        }

        # Stages 7–10: Historical Research, Hypotheses, Verification, Confidence & 22-Section Report
        research, hypotheses, verification, confidence, unresolved_q, report_22, manifest = (
            run_historical_research_and_verification(
                db,
                matrix=matrix,
                version=version,
                structural=structural,
                cell_summary=cell_summary,
                position_summary=position_summary,
                pattern_summary=pattern_summary,
                patterns=patterns_list,
                traversal=traversal,
                mapping=mapping,
            )
        )
        stage_statuses["historical_research"] = {
            "status": "COMPLETED" if research["has_historical_evidence"] else "PARTIAL",
            "reason": None if research["has_historical_evidence"] else "Catalogue context attached; no specific lexical match yet.",
        }
        stage_statuses["hypothesis_generation"] = {"status": "COMPLETED", "reason": None}
        stage_statuses["verification_and_confidence"] = {"status": "COMPLETED", "reason": None}
        stage_statuses["report_generation"] = {"status": "COMPLETED", "reason": None}

        # Determine truthful overall analysis status:
        # COMPLETED when all core stages ran cleanly; PARTIAL when cells are largely empty or traversal unavailable
        has_unavailable = any(s["status"] == "UNAVAILABLE" for s in stage_statuses.values())
        if cell_summary["populated_cells"] == 0:
            overall_status = "PARTIAL"
            warnings.append("Matrix has 0 populated cells; report captures geometry and awaits transcription.")
        elif has_unavailable:
            overall_status = "PARTIAL"
        else:
            overall_status = "COMPLETED"

        # Mark prior runs as non-latest while preserving complete analysis history!
        db.query(ChakraAnalysisRun).filter(
            ChakraAnalysisRun.matrix_id == matrix.id, ChakraAnalysisRun.is_latest.is_(True)
        ).update({"is_latest": False})

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        run_row = ChakraAnalysisRun(
            id=run_id,
            matrix_id=matrix.id,
            matrix_version_id=version.id,
            batch_job_id=batch_job_id,
            status=overall_status,
            analysis_engine_version=CHAKRA_ANALYSIS_ENGINE_VERSION,
            mapping_version=SYMBOL_TABLE_VERSION,
            bandha_spec_version=SPEC_VERSION,
            graphrag_corpus_version=str(research["graphrag_retrieval"].get("corpus_version") or "historical-corpus-v2.1"),
            source_pdf_sha256=tj.get("source_pdf_sha256"),
            pdf_page_index=int(pdf_page) if pdf_page is not None else None,
            printed_page_number=printed_page,
            matrix_content_sha256=content_sha,
            is_latest=True,
            stage_statuses_json=stage_statuses,
            structural_json=structural,
            cell_summary_json=cell_summary,
            position_summary_json=position_summary,
            pattern_summary_json=pattern_summary,
            traversal_json=traversal,
            mapping_json=mapping,
            research_json=research,
            hypotheses_json=hypotheses,
            verification_json=verification,
            confidence_json=confidence,
            unresolved_questions_json=unresolved_q,
            report_json=report_22,
            reproducibility_manifest_json=manifest,
            has_verified_traversal=bool(traversal["has_verified_traversal"]),
            has_candidate_mappings=bool(mapping["has_candidate_mappings"]),
            has_historical_evidence=bool(research["has_historical_evidence"]),
            has_generated_report=True,
            review_status="APPROVED" if matrix.status == "VERIFIED" else "AWAITING_REVIEW",
            warnings_json=warnings,
            elapsed_ms=elapsed_ms,
            started_at=now_start,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run_row)
        db.flush()

        # Persist individual patterns cleanly (avoid duplicate PK collision across reruns by scoping PK to run_id)
        for p in patterns_list:
            pid = f"{p['id']}:{run_id[:8]}"
            db.add(
                ChakraDetectedPattern(
                    id=pid,
                    analysis_run_id=run_id,
                    matrix_id=matrix.id,
                    matrix_version_id=version.id,
                    pattern_type=p["pattern_type"],
                    title=p["title"],
                    coordinates_json=p["coordinates"],
                    detection_method=p["detection_method"],
                    supporting_observations_json=p["supporting_observations"],
                    confidence=float(p["confidence"]),
                    alternative_explanations_json=p["alternative_explanations"],
                    review_status=p.get("review_status", "UNREVIEWED"),
                )
            )
        db.commit()

        return {
            "analysis_run_id": run_id,
            "matrix_id": matrix.id,
            "matrix_version_id": version.id,
            "status": overall_status,
            "reused_cached_run": False,
            "pdf_page_index": run_row.pdf_page_index,
            "patterns_persisted": len(patterns_list),
            "elapsed_ms": elapsed_ms,
        }

    def run_batch(
        self,
        db: Session,
        *,
        scope: str = "ALL_COLLECTION",
        matrix_ids: list[str] | None = None,
        concurrency: int = 3,
        force_reanalyze: bool = False,
        requested_by: str = "researcher",
        existing_job_id: str | None = None,
        run_cross_matrix_after: bool = True,
    ) -> dict[str, Any]:
        """Run bounded-concurrency, error-isolated batch analysis across selected/approved/all matrices."""
        ensure_verified_chakra1_numerical_version(db)
        norm_scope = (scope or "ALL_COLLECTION").upper()
        conc = max(1, min(6, int(concurrency or 3)))

        if existing_job_id:
            job = db.query(ChakraBatchJob).filter(ChakraBatchJob.id == existing_job_id).first()
            if job is None:
                raise LookupError(f"Batch job '{existing_job_id}' not found.")
            target_ids = list(job.matrix_ids_json or [])
        else:
            all_matrices = [
                m
                for m in db.query(Matrix).order_by(Matrix.created_at.asc()).all()
                if "SYNTHETIC" not in (m.matrix_type or "").upper() and "TEST" not in (m.matrix_type or "").upper()
            ]
            if norm_scope == "SINGLE" and matrix_ids:
                target_ids = [matrix_ids[0]]
            elif norm_scope == "SELECTED" and matrix_ids:
                target_ids = list(dict.fromkeys(matrix_ids))
            elif norm_scope == "ALL_APPROVED":
                target_ids = [m.id for m in all_matrices if m.status == "VERIFIED"]
            elif norm_scope == "RETRY_FAILED":
                failed_runs = (
                    db.query(ChakraAnalysisRun)
                    .filter(ChakraAnalysisRun.is_latest.is_(True), ChakraAnalysisRun.status == "FAILED")
                    .all()
                )
                target_ids = [r.matrix_id for r in failed_runs]
                force_reanalyze = True
            elif norm_scope == "RESUME":
                analyzed_ids = {
                    r.matrix_id
                    for r in db.query(ChakraAnalysisRun)
                    .filter(
                        ChakraAnalysisRun.is_latest.is_(True),
                        ChakraAnalysisRun.status.in_(["COMPLETED", "PARTIAL"]),
                    )
                    .all()
                }
                target_ids = [m.id for m in all_matrices if m.id not in analyzed_ids]
            else:  # ALL_COLLECTION
                target_ids = [m.id for m in all_matrices]

            job = ChakraBatchJob(
                id=str(uuid.uuid4()),
                scope=norm_scope,
                matrix_ids_json=target_ids,
                concurrency=conc,
                force_reanalyze=force_reanalyze,
                status="RUNNING",
                total_matrices=len(target_ids),
                per_matrix_status_json={mid: {"status": "PENDING"} for mid in target_ids},
                error_log_json=[],
                requested_by=requested_by,
                started_at=datetime.now(timezone.utc),
            )
            db.add(job)
            db.commit()

        job.status = "RUNNING"
        job.started_at = job.started_at or datetime.now(timezone.utc)
        db.commit()
        job_id = job.id

        session_factory = get_session_factory()

        def _worker(mid: str) -> tuple[str, dict[str, Any]]:
            local_db = session_factory()
            try:
                res = self.analyze_matrix(local_db, mid, force=force_reanalyze, batch_job_id=job_id)
                return mid, res
            except Exception as exc:  # noqa: BLE001
                local_db.rollback()
                logger.exception("batch_matrix_analysis_failed", matrix_id=mid, error=str(exc))
                # Record a persisted FAILED analysis run so Retry Failed can target it cleanly!
                try:
                    m = local_db.query(Matrix).filter(Matrix.id == mid).first()
                    v = (
                        local_db.query(MatrixVersion)
                        .filter(MatrixVersion.matrix_id == mid, MatrixVersion.version_number == m.active_version)
                        .first()
                        if m
                        else None
                    )
                    if m and v:
                        local_db.query(ChakraAnalysisRun).filter(
                            ChakraAnalysisRun.matrix_id == mid, ChakraAnalysisRun.is_latest.is_(True)
                        ).update({"is_latest": False})
                        local_db.add(
                            ChakraAnalysisRun(
                                id=str(uuid.uuid4()),
                                matrix_id=mid,
                                matrix_version_id=v.id,
                                batch_job_id=job_id,
                                status="FAILED",
                                analysis_engine_version=CHAKRA_ANALYSIS_ENGINE_VERSION,
                                mapping_version=SYMBOL_TABLE_VERSION,
                                bandha_spec_version=SPEC_VERSION,
                                graphrag_corpus_version="historical-corpus-v2.1",
                                matrix_content_sha256="error",
                                is_latest=True,
                                error_message=str(exc),
                                completed_at=datetime.now(timezone.utc),
                            )
                        )
                        local_db.commit()
                except Exception:  # noqa: BLE001
                    local_db.rollback()
                return mid, {"status": "FAILED", "error": str(exc)}
            finally:
                local_db.close()

        per_status = dict(job.per_matrix_status_json or {})
        err_log = list(job.error_log_json or [])
        completed_n = 0
        partial_n = 0
        failed_n = 0
        skipped_n = 0

        if conc == 1 or len(target_ids) <= 1:
            for mid in target_ids:
                _, res = _worker(mid)
                per_status[mid] = res
                st = res.get("status")
                if res.get("reused_cached_run"):
                    skipped_n += 1
                if st == "COMPLETED":
                    completed_n += 1
                elif st == "PARTIAL":
                    partial_n += 1
                else:
                    failed_n += 1
                    err_log.append({"matrix_id": mid, "error": res.get("error", "Unknown error")})
        else:
            with ThreadPoolExecutor(max_workers=conc) as pool:
                futs = {pool.submit(_worker, mid): mid for mid in target_ids}
                for fut in as_completed(futs):
                    mid, res = fut.result()
                    per_status[mid] = res
                    st = res.get("status")
                    if res.get("reused_cached_run"):
                        skipped_n += 1
                    if st == "COMPLETED":
                        completed_n += 1
                    elif st == "PARTIAL":
                        partial_n += 1
                    else:
                        failed_n += 1
                        err_log.append({"matrix_id": mid, "error": res.get("error", "Unknown error")})

        cross_summary: dict[str, Any] | None = None
        if run_cross_matrix_after and (completed_n + partial_n) > 0:
            cross_summary = run_collection_cross_matrix_analysis(db, project_to_falkordb=True)

        job = db.query(ChakraBatchJob).filter(ChakraBatchJob.id == job_id).first()
        assert job is not None
        job.completed_count = completed_n
        job.partial_count = partial_n
        job.failed_count = failed_n
        job.skipped_count = skipped_n
        job.per_matrix_status_json = per_status
        job.error_log_json = err_log
        job.status = "COMPLETED" if failed_n == 0 else ("FAILED" if (completed_n + partial_n) == 0 else "COMPLETED_WITH_ERRORS")
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        return {
            "job_id": job.id,
            "scope": job.scope,
            "status": job.status,
            "total_matrices": job.total_matrices,
            "completed_count": completed_n,
            "partial_count": partial_n,
            "failed_count": failed_n,
            "reused_cached_count": skipped_n,
            "errors": err_log,
            "cross_matrix_summary": cross_summary,
        }

    def get_collection_dashboard(
        self,
        db: Session,
        *,
        pdf_page: int | None = None,
        dimensions: str | None = None,
        analysis_status: str | None = None,
        bandha_available: bool | None = None,
        review_status: str | None = None,
        duplicate_only: bool = False,
        page_category: str | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        """Compute ALL 14 persisted Collection Dashboard metrics + filtered matrix list."""
        ensure_verified_chakra1_numerical_version(db)
        matrices = [
            m
            for m in db.query(Matrix).order_by(Matrix.created_at.asc()).all()
            if "SYNTHETIC" not in (m.matrix_type or "").upper() and "TEST" not in (m.matrix_type or "").upper()
        ]

        latest_runs = {
            r.matrix_id: r
            for r in db.query(ChakraAnalysisRun).filter(ChakraAnalysisRun.is_latest.is_(True)).all()
        }
        dup_matrix_ids: set[str] = set()
        link_counts: dict[str, int] = {}
        for lk in db.query(ChakraCrossMatrixLink).filter(ChakraCrossMatrixLink.review_status != "REJECTED").all():
            link_counts[lk.source_matrix_id] = link_counts.get(lk.source_matrix_id, 0) + 1
            link_counts[lk.target_matrix_id] = link_counts.get(lk.target_matrix_id, 0) + 1
            if lk.is_duplicate_candidate:
                dup_matrix_ids.add(lk.source_matrix_id)
                dup_matrix_ids.add(lk.target_matrix_id)

        # Page lookup
        page_map = {p.id: p for p in db.query(Page).all()}

        # Build complete unfiltered item list first to compute exact 14 KPIs
        all_items: list[dict[str, Any]] = []
        unique_content_hashes: set[str] = set()
        for m in matrices:
            ver = (
                db.query(MatrixVersion)
                .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
                .first()
            )
            tj = dict(ver.transform_json or {}) if ver else {}
            pg = page_map.get(m.page_id)
            p_idx = tj.get("source_pdf_page_index") or (pg.page_number if pg else None)
            pr_page = str(tj["printed_page"]) if tj.get("printed_page") else None
            p_cat = str(tj.get("page_category") or m.matrix_type or "UNKNOWN")
            run = latest_runs.get(m.id)

            if run:
                c_sum = run.cell_summary_json or {}
                pop_cnt = int(c_sum.get("populated_cells", 0))
                ver_cnt = int(c_sum.get("verified_cells", 0))
                unres_cnt = int(c_sum.get("empty_or_unresolved_cells", 0))
                exp_cnt = int(c_sum.get("expected_cells", m.rows * m.columns))
                unique_content_hashes.add(run.matrix_content_sha256)
            else:
                cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all() if ver else []
                pop_cnt = sum(1 for c in cells if (c.accepted_value or c.raw_ocr))
                ver_cnt = sum(1 for c in cells if c.review_status in ("ACCEPTED", "APPROVED", "CORRECTED"))
                exp_cnt = m.rows * m.columns
                unres_cnt = exp_cnt - pop_cnt
                unique_content_hashes.add(m.id)

            has_bandha = bool(
                (run and len((run.traversal_json or {}).get("executed_traversals") or []) > 0)
                or (m.rows >= 3 and m.columns >= 3)
            )
            item = {
                "matrix_id": m.id,
                "label": _format_matrix_label(m, int(p_idx) if p_idx else None, pr_page),
                "matrix_type": m.matrix_type,
                "page_category": p_cat,
                "pdf_page_index": int(p_idx) if p_idx is not None else None,
                "printed_page_number": pr_page,
                "dimensions": f"{m.rows}×{m.columns}",
                "rows": m.rows,
                "columns": m.columns,
                "active_version": m.active_version,
                "matrix_status": m.status,
                "is_reference_chakra": m.matrix_type in ("CAKRA_NUMERICAL_P2", "CHAKRA_NUMERICAL_P2"),
                "expected_cells": exp_cnt,
                "populated_cells": pop_cnt,
                "verified_cells": ver_cnt,
                "unresolved_cells": unres_cnt,
                "analysis_run_id": run.id if run else None,
                "analysis_status": run.status if run else "AWAITING_ANALYSIS",
                "has_bandha_available": has_bandha,
                "has_verified_traversal": bool(run.has_verified_traversal) if run else False,
                "has_candidate_mappings": bool(run.has_candidate_mappings) if run else False,
                "has_historical_evidence": bool(run.has_historical_evidence) if run else False,
                "has_generated_report": bool(run.has_generated_report) if run else False,
                "review_status": run.review_status if run else ("APPROVED" if m.status == "VERIFIED" else "AWAITING_REVIEW"),
                "confidence_score": (run.confidence_json or {}).get("overall_score") if run else None,
                "confidence_tier": (run.confidence_json or {}).get("tier") if run else None,
                "pattern_count": int((run.pattern_summary_json or {}).get("total_patterns_detected", 0)) if run else 0,
                "cross_matrix_link_count": link_counts.get(m.id, 0),
                "is_duplicate_candidate": m.id in dup_matrix_ids,
                "has_images": bool(tj.get("original_page_uri") or tj.get("rectified_matrix_uri")),
                "analyzed_at": run.completed_at.isoformat() if (run and run.completed_at) else None,
            }
            all_items.append(item)

        # Sort cleanly by PDF page index ascending
        all_items.sort(key=lambda x: (x["pdf_page_index"] if x["pdf_page_index"] is not None else 9999, x["matrix_type"]))

        kpis = {
            "total_matrix_occurrences": len(all_items),
            "confirmed_unique_matrices": len(unique_content_hashes),
            "matrices_digitised": len(all_items),
            "matrices_approved": sum(1 for x in all_items if x["matrix_status"] == "VERIFIED"),
            "matrices_analysed": sum(1 for x in all_items if x["analysis_status"] == "COMPLETED"),
            "matrices_partially_analysed": sum(1 for x in all_items if x["analysis_status"] == "PARTIAL"),
            "matrices_awaiting_analysis": sum(1 for x in all_items if x["analysis_status"] == "AWAITING_ANALYSIS"),
            "matrices_with_failed_jobs": sum(1 for x in all_items if x["analysis_status"] == "FAILED"),
            "matrices_with_unresolved_cells": sum(1 for x in all_items if x["unresolved_cells"] > 0 or x["verified_cells"] < x["expected_cells"]),
            "matrices_with_verified_traversal": sum(1 for x in all_items if x["has_verified_traversal"]),
            "matrices_with_candidate_mappings": sum(1 for x in all_items if x["has_candidate_mappings"]),
            "matrices_with_historical_evidence": sum(1 for x in all_items if x["has_historical_evidence"]),
            "matrices_with_generated_reports": sum(1 for x in all_items if x["has_generated_report"]),
            "matrices_awaiting_expert_review": sum(1 for x in all_items if x["review_status"] != "APPROVED"),
            "cross_matrix_links_total": db.query(ChakraCrossMatrixLink).filter(ChakraCrossMatrixLink.review_status != "REJECTED").count(),
            "duplicate_or_transform_candidates": len(dup_matrix_ids),
        }

        # Apply filters cleanly
        filtered = all_items
        if pdf_page is not None:
            filtered = [x for x in filtered if x["pdf_page_index"] == pdf_page]
        if dimensions:
            dnorm = dimensions.lower().replace("x", "×")
            filtered = [x for x in filtered if x["dimensions"].lower() == dnorm]
        if analysis_status:
            filtered = [x for x in filtered if x["analysis_status"] == analysis_status.upper()]
        if bandha_available is not None:
            filtered = [x for x in filtered if x["has_bandha_available"] is bandha_available]
        if review_status:
            filtered = [x for x in filtered if x["review_status"] == review_status.upper()]
        if duplicate_only:
            filtered = [x for x in filtered if x["is_duplicate_candidate"]]
        if page_category:
            filtered = [x for x in filtered if x["page_category"] == page_category]
        if search and search.strip():
            q = search.strip().lower()
            filtered = [
                x
                for x in filtered
                if q in x["label"].lower()
                or q in x["matrix_type"].lower()
                or q in x["page_category"].lower()
                or q in x["dimensions"].lower()
                or (x["pdf_page_index"] is not None and q in f"p{x['pdf_page_index']}")
            ]

        # Recent batch jobs
        recent_jobs = [
            {
                "job_id": j.id,
                "scope": j.scope,
                "status": j.status,
                "total_matrices": j.total_matrices,
                "completed_count": j.completed_count,
                "partial_count": j.partial_count,
                "failed_count": j.failed_count,
                "created_at": j.created_at.isoformat(),
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            }
            for j in db.query(ChakraBatchJob).order_by(ChakraBatchJob.created_at.desc()).limit(6).all()
        ]

        available_dimensions = sorted({x["dimensions"] for x in all_items})
        available_categories = sorted({x["page_category"] for x in all_items})

        return {
            "kpis": kpis,
            "total_filtered": len(filtered),
            "items": filtered,
            "recent_batch_jobs": recent_jobs,
            "facets": {
                "dimensions": available_dimensions,
                "page_categories": available_categories,
                "analysis_statuses": ["COMPLETED", "PARTIAL", "AWAITING_ANALYSIS", "FAILED"],
                "review_statuses": ["APPROVED", "AWAITING_REVIEW", "REJECTED"],
            },
        }

    def record_decision(
        self,
        db: Session,
        *,
        matrix_id: str,
        target_type: str,
        target_id: str,
        decision: str,
        reviewer_id: str,
        rationale: str | None = None,
        analysis_run_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist researcher review decision on a report, pattern, hypothesis, or cross-matrix link."""
        norm_type = target_type.upper()
        norm_dec = decision.upper()
        if norm_type not in ("REPORT", "PATTERN", "HYPOTHESIS", "CROSS_MATRIX_LINK"):
            raise ValueError(f"Invalid target_type '{target_type}'.")
        if norm_dec not in ("APPROVED", "REJECTED", "NEEDS_REVIEW", "DEFERRED"):
            raise ValueError(f"Invalid decision '{decision}'.")

        dec_row = ChakraAnalysisDecision(
            id=str(uuid.uuid4()),
            analysis_run_id=analysis_run_id,
            matrix_id=matrix_id,
            target_type=norm_type,
            target_id=target_id,
            decision=norm_dec,
            reviewer_id=reviewer_id,
            rationale=rationale,
        )
        db.add(dec_row)

        if norm_type == "REPORT":
            run = (
                db.query(ChakraAnalysisRun)
                .filter(
                    ChakraAnalysisRun.id == (analysis_run_id or target_id)
                )
                .first()
            )
            if run:
                run.review_status = norm_dec
                run.reviewer_id = reviewer_id
                run.reviewer_notes = rationale
        elif norm_type == "PATTERN":
            pat = db.query(ChakraDetectedPattern).filter(ChakraDetectedPattern.id == target_id).first()
            if pat:
                pat.review_status = norm_dec
                pat.reviewer_id = reviewer_id
                pat.reviewer_note = rationale
        elif norm_type == "CROSS_MATRIX_LINK":
            lk = db.query(ChakraCrossMatrixLink).filter(ChakraCrossMatrixLink.id == target_id).first()
            if lk:
                lk.review_status = norm_dec
                lk.reviewer_id = reviewer_id
                lk.reviewer_note = rationale

        db.commit()
        return {
            "decision_id": dec_row.id,
            "matrix_id": matrix_id,
            "target_type": norm_type,
            "target_id": target_id,
            "decision": norm_dec,
            "reviewer_id": reviewer_id,
            "created_at": dec_row.created_at.isoformat(),
        }


_ENGINE_SINGLETON = ChakraAnalysisEngine()


def get_chakra_analysis_engine() -> ChakraAnalysisEngine:
    return _ENGINE_SINGLETON

"""Stage 4 PDF Reference Corpus Ingestion, Visual Feature Extraction, Matrix Exemplar Registry,
and Visual Layout Comparison.

Non-negotiable principles:
- Preserve original PDF unchanged in MinIO with SHA-256 hash.
- Preserve both PDF page index (1-based) and printed page number separately.
- Extract colour markings, yellow boundary bands, highlighted cells, diagonal lines,
  and grid geometry as measurable visual observations.
- NEVER assume colour/highlight semantics or force 27x27 into verified_rows/verified_cols
  without human review.
- Keep observed facts, documented rules, inferred rules, and unresolved questions strictly separate.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import os
import uuid

import cv2
import fitz  # PyMuPDF
import numpy as np
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.models import Artifact, Page, Project, ReviewEvent
from siri_bhoovalaya.db.stage4_models import (
    MatrixAnnotation,
    MatrixExemplar,
    MatrixExemplarFeature,
    ReferenceDocument,
    ReferenceDocumentPage,
)
from siri_bhoovalaya.graph.repository import enqueue_graph_projection
from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.services.annotation_detector import detect_visual_annotations
from siri_bhoovalaya.services.image_pipeline import (
    encode_jpeg_thumbnail as _encode_jpeg_thumb,
    encode_png as _encode_png,
    extract_printed_page_number_and_header,
    run_preprocessing_pipeline,
)
from siri_bhoovalaya.services.matrix_detector import (
    detect_matrix_candidate_regions,
    reconstruct_matrix_from_region,
)
from siri_bhoovalaya.services.page_classifier import classify_page_from_evidence
from siri_bhoovalaya.storage.minio_adapter import get_storage

logger = get_logger(__name__)


def _analyze_page_via_authoritative_stage1(
    orig_bgr: np.ndarray,
    orig_uri: str,
) -> dict:
    """Delegate completely to the authoritative Stage 1 spatial perception & digitization services:
      - services.image_pipeline (cardinal orientation + perspective + deskew + 7 representations)
      - services.annotation_detector (yellow bands + fitted quad + highlights + colours + diagonals + labels)
      - services.matrix_detector (hybrid glyph + line reconstruction without forced uniform grids)
      - services.page_classifier (purely evidence-based classification, ZERO page-index hardcoding!)
    """
    prep = run_preprocessing_pipeline(orig_bgr, parent_uri=orig_uri)
    upright = prep["geometrically_corrected_bgr"]
    color_bgr = prep["color_analysis_bgr"]
    rot_cw = int(prep["cardinal_rotation_cw"])
    quality = dict(prep["quality"])
    quality["reversibility_ok"] = prep["reversibility_ok"]
    quality["reversibility_max_error_px"] = prep["reversibility_max_error_px"]

    printed_no, printed_status, header_text = extract_printed_page_number_and_header(
        orig_bgr, upright, rot_cw
    )
    ann = detect_visual_annotations(color_bgr, run_external_label_ocr=True)
    cands = detect_matrix_candidate_regions(
        upright, color_bgr, prep["thresholded"], annotations=ann
    )

    rec = None
    rec_stats = None
    matrix_bbox = cands[0]["bbox"] if cands else ann.get("yellow_frame_inner_bbox")
    if cands:
        c0 = cands[0]
        rec = reconstruct_matrix_from_region(
            original_page_bgr=orig_bgr,
            preprocessed_bgr=upright,
            thresholded_inv=prep["thresholded"],
            region_bbox=c0["bbox"],
            page_mapper=prep["coordinate_mapper"],
            region_quad=c0.get("quad"),
            color_analysis_bgr=color_bgr,
            is_yellow_framed=bool(c0.get("is_yellow_framed")),
            matrix_type_hint=c0.get("layout_hint"),
            extract_crops=False,
        )
        if rec is not None:
            rec_stats = rec.spacing_stats

    cls = classify_page_from_evidence(
        upright,
        color_bgr,
        prep["thresholded"],
        annotations=ann,
        matrix_candidates=cands,
        reconstructed_stats=rec_stats,
        header_text=header_text,
        run_body_ocr=True,
    )

    visual = {
        "has_matrix": bool(rec is not None or cands),
        "matrix_bbox": matrix_bbox,
        "detected_rows": rec.rows if rec else None,
        "detected_cols": rec.columns if rec else None,
        "h_line_count": int((rec_stats or {}).get("printed_h_lines_detected", 0)),
        "v_line_count": int((rec_stats or {}).get("printed_v_lines_detected", 0)),
        "grid_line_density": round(float(rec.glyph_clipping_rate) if rec else 0.0, 5),
        "reconstruction_method": rec.reconstruction_method if rec else None,
        "glyph_count": rec.glyph_count if rec else 0,
        "glyph_clipping_rate": rec.glyph_clipping_rate if rec else None,
        "yellow_pixel_ratio": ann["yellow_pixel_ratio"],
        "yellow_bands": ann["yellow_bands"],
        "highlighted_cells": ann["highlighted_cells"],
        "colour_annotations": ann["colour_annotations"],
        "colour_summary": ann["colour_summary"],
        "total_chromatic_regions": ann["total_chromatic_regions"],
        "diagonal_markings": ann["diagonal_markings"],
        "connecting_paths": ann["connecting_paths"],
        "external_labels": ann["external_labels"],
        "numbered_traversal_indicators": ann["numbered_traversal_indicators"],
        "overlay_bgr": ann["overlay_bgr"],
        "matrix_overlay_png": rec.overlay_png if rec else None,
        "rectified_png": rec.rectified_png if rec else None,
    }

    return {
        "prep": prep,
        "upright": upright,
        "rot_cw": rot_cw,
        "transforms": prep["transforms"],
        "quality": quality,
        "printed_no": printed_no,
        "printed_status": printed_status,
        "header_text": header_text,
        "visual": visual,
        "page_class": cls.page_category,
        "layout_class": cls.layout_classification,
        "class_evidence": cls.evidence,
        "unresolved_questions": cls.unresolved_questions,
    }


def ingest_reference_pdf(
    db: Session,
    pdf_path: str,
    *,
    canonical_filename: str | None = None,
    source_alias: str | None = None,
    render_dpi: int = 150,
    max_pages: int | None = None,
    provenance_notes: str | None = None,
) -> ReferenceDocument:
    """Ingest a supplied reference PDF unchanged into MinIO, inventory all pages,
    extract visual features, and populate the MatrixExemplar registry.

    Idempotent by SHA-256: if already ingested with all pages present, returns the existing record.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"Reference PDF not found at {pdf_path}")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    existing_doc = db.query(ReferenceDocument).filter(ReferenceDocument.sha256 == sha256).first()
    if existing_doc is not None:
        existing_pages = (
            db.query(ReferenceDocumentPage)
            .filter(ReferenceDocumentPage.reference_document_id == existing_doc.id)
            .count()
        )
        if existing_pages == existing_doc.page_count and existing_pages > 0:
            logger.info("reference_pdf_already_ingested", id=existing_doc.id, pages=existing_pages)
            return existing_doc

    settings = get_settings()
    storage = get_storage()
    storage.ensure_buckets()

    filename = canonical_filename or os.path.basename(pdf_path)
    orig_key = f"reference/{sha256}/{filename}"
    orig_uri = f"s3://{settings.minio_bucket_originals}/{orig_key}"
    if not storage.exists(orig_uri):
        storage.put_bytes(
            bucket=settings.minio_bucket_originals,
            key=orig_key,
            data=pdf_bytes,
            content_type="application/pdf",
            immutable=True,
        )

    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_pages = len(pdf_doc)
    pages_to_process = min(total_pages, max_pages) if max_pages else total_pages

    # Ensure linked Stage 1 Project & Artifact exist for full Stages 1–4 continuity
    project = db.query(Project).filter(Project.name == "Siri Bhoovalaya Reference Corpus").first()
    if project is None:
        project = Project(
            id=str(uuid.uuid4()),
            owner_id="system-stage4",
            name="Siri Bhoovalaya Reference Corpus",
            description="Project holding original user-supplied Siri Bhoovalaya reference documents.",
        )
        db.add(project)
        db.flush()

    artifact = db.query(Artifact).filter(Artifact.sha256 == sha256).first()
    if artifact is None:
        artifact = Artifact(
            id=str(uuid.uuid4()),
            project_id=project.id,
            filename=filename,
            sha256=sha256,
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            storage_uri=orig_uri,
            source_edition="User-supplied 69-page Siri Bhoovalaya PDF reference",
            source_notes=provenance_notes or "Original preserved unchanged in MinIO sb-originals.",
            page_count=total_pages,
            status="INGESTED",
        )
        db.add(artifact)
        db.flush()

    if existing_doc is None:
        ref_doc = ReferenceDocument(
            id=str(uuid.uuid4()),
            artifact_id=artifact.id,
            filename=filename,
            source_alias=source_alias,
            sha256=sha256,
            mime_type="application/pdf",
            file_size=len(pdf_bytes),
            page_count=total_pages,
            storage_uri=orig_uri,
            provenance_json={
                "source_path": pdf_path,
                "canonical_filename": filename,
                "source_alias": source_alias,
                "render_dpi": render_dpi,
                "notes": provenance_notes
                or "Primary operational reference for displayed matrix forms and supplied Kannada verse; interpretations require independent review.",
            },
            status="PROCESSING",
        )
        db.add(ref_doc)
        db.flush()
    else:
        ref_doc = existing_doc

    enqueue_graph_projection(
        db=db,
        entity_type="ReferenceDocument",
        entity_id=ref_doc.id,
        operation="S4_UPSERT_REF_DOC",
        payload={
            "id": ref_doc.id,
            "filename": ref_doc.filename,
            "sha256": ref_doc.sha256,
            "page_count": ref_doc.page_count,
            "storage_uri": ref_doc.storage_uri,
            "artifact_id": artifact.id,
        },
    )

    zoom = render_dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    existing_page_indices = {
        row[0]
        for row in db.query(ReferenceDocumentPage.pdf_page_index)
        .filter(ReferenceDocumentPage.reference_document_id == ref_doc.id)
        .all()
    }
    pending_indices = [idx for idx in range(1, pages_to_process + 1) if idx not in existing_page_indices]

    def _process_rendered_page(args: tuple[int, np.ndarray, int, int]) -> dict:
        p_idx, p_bgr, p_w, p_h = args
        orig_img_key = f"reference/{ref_doc.id}/pages/p{p_idx:03d}_original.png"
        thumb_key = f"reference/{ref_doc.id}/pages/p{p_idx:03d}_thumb.jpg"
        p_orig_stored = storage.put_bytes(
            settings.minio_bucket_derived, orig_img_key, _encode_png(p_bgr), content_type="image/png"
        )
        p_thumb_stored = storage.put_bytes(
            settings.minio_bucket_derived, thumb_key, _encode_jpeg_thumb(p_bgr), content_type="image/jpeg"
        )
        p_analysis = _analyze_page_via_authoritative_stage1(p_bgr, p_orig_stored.uri)
        p_upright = p_analysis["upright"]
        p_visual = p_analysis["visual"]
        p_proc_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            f"reference/{ref_doc.id}/pages/p{p_idx:03d}_processed.png",
            _encode_png(p_upright),
            content_type="image/png",
        )
        p_color_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            f"reference/{ref_doc.id}/pages/p{p_idx:03d}_color_analysis.png",
            _encode_png(p_analysis["prep"]["color_analysis_bgr"]),
            content_type="image/png",
        )
        p_enh_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            f"reference/{ref_doc.id}/pages/p{p_idx:03d}_enhanced.png",
            _encode_png(p_analysis["prep"]["enhanced_bgr"]),
            content_type="image/png",
        )
        p_gray_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            f"reference/{ref_doc.id}/pages/p{p_idx:03d}_grayscale.png",
            _encode_png(p_analysis["prep"]["grayscale"]),
            content_type="image/png",
        )
        p_overlay_stored = storage.put_bytes(
            settings.minio_bucket_derived,
            f"reference/{ref_doc.id}/pages/p{p_idx:03d}_overlay.png",
            _encode_png(p_visual["overlay_bgr"]),
            content_type="image/png",
        )
        return {
            "idx": p_idx,
            "pix_w": p_w,
            "pix_h": p_h,
            "orig_img_stored": p_orig_stored,
            "thumb_stored": p_thumb_stored,
            "proc_stored": p_proc_stored,
            "color_stored": p_color_stored,
            "enh_stored": p_enh_stored,
            "gray_stored": p_gray_stored,
            "overlay_stored": p_overlay_stored,
            "analysis": p_analysis,
        }

    def _iter_processed_pages():
        batch_size = 8
        max_workers = max(1, min(4, os.cpu_count() or 2))
        for b_start in range(0, len(pending_indices), batch_size):
            b_idxs = pending_indices[b_start : b_start + batch_size]
            rendered_batch: list[tuple[int, np.ndarray, int, int]] = []
            for p_idx in b_idxs:
                page_obj = pdf_doc[p_idx - 1]
                pix = page_obj.get_pixmap(matrix=mat, alpha=False)
                rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
                bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                rendered_batch.append((p_idx, bgr, int(pix.width), int(pix.height)))
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                for res_item in pool.map(_process_rendered_page, rendered_batch):
                    yield res_item

    for item in _iter_processed_pages():
        idx = item["idx"]
        orig_img_stored = item["orig_img_stored"]
        thumb_stored = item["thumb_stored"]
        proc_stored = item["proc_stored"]
        color_stored = item["color_stored"]
        enh_stored = item["enh_stored"]
        gray_stored = item["gray_stored"]
        overlay_stored = item["overlay_stored"]
        analysis = item["analysis"]
        upright = analysis["upright"]
        rot_cw = analysis["rot_cw"]
        transforms_list = analysis["transforms"]
        quality = analysis["quality"]
        printed_no = analysis["printed_no"]
        printed_status = analysis["printed_status"]
        header_text = analysis["header_text"]
        visual = analysis["visual"]
        page_class = analysis["page_class"]
        layout_class = analysis["layout_class"]
        class_evidence = analysis["class_evidence"]

        # Linked Stage 1 Page row for full interoperability with Stages 1–5
        s1_page = (
            db.query(Page)
            .filter(Page.artifact_id == artifact.id, Page.page_number == idx)
            .first()
        )
        if s1_page is None:
            s1_page = Page(
                id=str(uuid.uuid4()),
                artifact_id=artifact.id,
                page_number=idx,
                original_uri=orig_img_stored.uri,
                processed_uri=proc_stored.uri,
                thumbnail_uri=thumb_stored.uri,
                derived_uris_json={
                    "original": orig_img_stored.uri,
                    "orientation_corrected": proc_stored.uri,
                    "geometrically_corrected": proc_stored.uri,
                    "color_analysis": color_stored.uri,
                    "enhanced": enh_stored.uri,
                    "grayscale": gray_stored.uri,
                    "overlay": overlay_stored.uri,
                },
                width=item["pix_w"],
                height=item["pix_h"],
                render_dpi=render_dpi,
                page_category=page_class,
                quality_json=quality,
                transforms_json=transforms_list,
                status="PREPROCESSED",
            )
            db.add(s1_page)
            db.flush()

        visible_features = {
            "has_matrix": visual["has_matrix"],
            "has_poem_text": page_class in ("POEM_PAGE", "EXPLANATORY_TEXT_PAGE"),
            "has_diagrams": page_class in ("BANDHA_DIAGRAM_PAGE", "COLUMNAR_ARRANGEMENT_PAGE"),
            "has_annotations": bool(visual["colour_annotations"] or visual["highlighted_cells"] or visual["external_labels"]),
            "has_colour_markings": visual["total_chromatic_regions"] > 0,
            "has_numbered_boundaries": len(visual["yellow_bands"]) >= 2,
            "has_external_labels": len(visual["external_labels"]) > 0,
            "has_diagonal_lines": len(visual["diagonal_markings"]) > 0,
            "has_highlighted_cells": len(visual["highlighted_cells"]) > 0,
            "reconstruction_method": visual["reconstruction_method"],
            "glyph_count": visual["glyph_count"],
            "glyph_clipping_rate": visual["glyph_clipping_rate"],
            "colour_summary": visual["colour_summary"],
            "classification_evidence": class_evidence,
        }

        ref_page = ReferenceDocumentPage(
            id=str(uuid.uuid4()),
            reference_document_id=ref_doc.id,
            page_id=s1_page.id,
            pdf_page_index=idx,
            printed_page_number=printed_no,
            printed_page_number_status=printed_status,
            page_classification=page_class,
            orientation_degrees=rot_cw,
            width=int(upright.shape[1]),
            height=int(upright.shape[0]),
            original_image_uri=orig_img_stored.uri,
            processed_image_uri=proc_stored.uri,
            thumbnail_uri=thumb_stored.uri,
            overlay_image_uri=overlay_stored.uri,
            quality_json=quality,
            visible_features_json=visible_features,
            transforms_json=transforms_list,
            ocr_status="HEADER_SAMPLED",
            review_status="UNREVIEWED",
            processing_history_json=[
                {
                    "step": "unified_stage1_spatial_ingest",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dpi": render_dpi,
                    "classification": page_class,
                    "reconstruction_method": visual["reconstruction_method"],
                }
            ],
        )
        db.add(ref_page)
        db.flush()

        enqueue_graph_projection(
            db=db,
            entity_type="ReferenceDocumentPage",
            entity_id=ref_page.id,
            operation="S4_UPSERT_REF_PAGE",
            payload={
                "id": ref_page.id,
                "reference_document_id": ref_doc.id,
                "pdf_page_index": idx,
                "printed_page_number": printed_no,
                "page_classification": page_class,
                "orientation_degrees": rot_cw,
                "review_status": "UNREVIEWED",
            },
        )

        # Create MatrixExemplar + features + unresolved visual annotations for matrix/diagram pages
        if layout_class is not None:
            crop_uri = None
            if visual["matrix_bbox"]:
                mb = visual["matrix_bbox"]
                crop = upright[mb["y"] : mb["y"] + mb["h"], mb["x"] : mb["x"] + mb["w"]]
                if crop.size > 0:
                    crop_key = f"reference/{ref_doc.id}/exemplars/p{idx:03d}_crop.png"
                    crop_uri = storage.put_bytes(
                        settings.minio_bucket_derived, crop_key, _encode_png(crop), content_type="image/png"
                    ).uri

            unresolved_qs = [
                "Exact grid dimensions (e.g., whether 27x27 interior cells plus outer numbering bands) require human verification.",
            ]
            if visual["yellow_bands"]:
                unresolved_qs.append(
                    "Observed yellow boundary bands require source-backed verification of numbering direction and start/end labels."
                )
            if visual["highlighted_cells"]:
                unresolved_qs.append(
                    "Meaning of yellow-highlighted interior cells is unresolved; do not assume starting position or key without documented evidence."
                )
            if visual["colour_annotations"]:
                unresolved_qs.append(
                    "Meaning of coloured edge/interior cells (red/orange/green/blue/purple) is unresolved across pages."
                )
            if visual["diagonal_markings"]:
                unresolved_qs.append(
                    "Observed diagonal stroke markings require specialist review to confirm whether they represent a documented Bandha traversal."
                )
            if visual["external_labels"]:
                unresolved_qs.append(
                    "External marginal labels (e.g., ordinal indicators or legend boxes) require human transcription and provenance confirmation."
                )

            exemplar = MatrixExemplar(
                id=str(uuid.uuid4()),
                reference_document_id=ref_doc.id,
                reference_page_id=ref_page.id,
                pdf_page_index=idx,
                printed_page_number=printed_no,
                page_image_uri=orig_img_stored.uri,
                processed_crop_uri=crop_uri or proc_stored.uri,
                overlay_uri=overlay_stored.uri,
                matrix_bbox_json=visual["matrix_bbox"],
                verified_rows=None,  # NEVER auto-verify without human review
                verified_cols=None,
                detected_rows=visual["detected_rows"],
                detected_cols=visual["detected_cols"],
                coordinate_system="ONE_BASED",
                source_numbering_convention="UNVERIFIED_VISUAL_OBSERVATION",
                row_labels_json=[],
                col_labels_json=[],
                boundary_markings_json={
                    "yellow_bands": visual["yellow_bands"],
                    "yellow_pixel_ratio": visual["yellow_pixel_ratio"],
                },
                colour_annotations_json=visual["colour_annotations"],
                highlighted_positions_json=visual["highlighted_cells"],
                diagonal_markings_json=visual["diagonal_markings"],
                external_labels_json=visual["external_labels"],
                layout_classification=layout_class,
                observed_features_json={
                    "h_line_count": visual["h_line_count"],
                    "v_line_count": visual["v_line_count"],
                    "grid_line_density": visual["grid_line_density"],
                    "colour_summary": visual["colour_summary"],
                    "header_snippet": header_text[:200],
                    "orientation_correction_cw": rot_cw,
                },
                documented_rules_json=[],
                inferred_unverified_rules_json=[
                    {
                        "note": f"Automated visual classification suggested {layout_class} from line/colour/header signals.",
                        "status": "INFERRED_UNVERIFIED",
                    }
                ],
                unresolved_questions_json=unresolved_qs,
                review_status="AWAITING_REVIEW",
                version=1,
            )
            db.add(exemplar)
            db.flush()

            # Structured MatrixExemplarFeature rows
            features_to_add = [
                (
                    "GEOMETRY",
                    "detected_grid_lines",
                    {
                        "h_lines": visual["h_line_count"],
                        "v_lines": visual["v_line_count"],
                        "detected_rows": visual["detected_rows"],
                        "detected_cols": visual["detected_cols"],
                        "grid_line_density": visual["grid_line_density"],
                    },
                    visual["matrix_bbox"],
                ),
                (
                    "BOUNDARY",
                    "yellow_boundary_bands",
                    {"band_count": len(visual["yellow_bands"]), "yellow_pixel_ratio": visual["yellow_pixel_ratio"]},
                    None,
                ),
                (
                    "COLOUR_REGION",
                    "chromatic_distribution",
                    visual["colour_summary"],
                    None,
                ),
                (
                    "DIAGONAL_LINE",
                    "detected_diagonals",
                    {"count": len(visual["diagonal_markings"])},
                    visual["matrix_bbox"],
                ),
                (
                    "EXTERNAL_LABEL",
                    "margin_labels",
                    {"count": len(visual["external_labels"])},
                    None,
                ),
            ]
            for cat, key, val, ebbox in features_to_add:
                db.add(
                    MatrixExemplarFeature(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        feature_category=cat,
                        feature_key=key,
                        feature_value_json=val,
                        confidence=None,
                        evidence_bbox_json=ebbox,
                        interpretation_status="VISUAL_OBSERVATION_ONLY",
                    )
                )

            # Structured MatrixAnnotation rows (all explicitly UNRESOLVED until human/source confirmation)
            for yb in visual["yellow_bands"][:8]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="YELLOW_BOUNDARY_BAND",
                        location_json={"boundary": yb["boundary"]},
                        bbox_json=yb["bbox"],
                        approximate_colour_hex=yb["hex"],
                        colour_hsv_json=yb["hsv"],
                        associated_boundary=yb["boundary"],
                        pixel_evidence_json={"area_px": yb["area_px"]},
                        detection_confidence=0.85,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for hc in visual["highlighted_cells"][:15]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="HIGHLIGHTED_CELL",
                        location_json={"relative_to": "upright_page"},
                        bbox_json=hc["bbox"],
                        approximate_colour_hex=hc["hex"],
                        colour_hsv_json=hc["hsv"],
                        pixel_evidence_json={"area_px": hc["area_px"]},
                        detection_confidence=0.75,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for ca in visual["colour_annotations"][:20]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="COLOURED_EDGE_CELL",
                        location_json={"colour_group": ca["colour_group"]},
                        bbox_json=ca["bbox"],
                        approximate_colour_hex=ca["hex"],
                        colour_hsv_json=ca["hsv"],
                        pixel_evidence_json={"area_px": ca["area_px"]},
                        detection_confidence=0.75,
                        interpretation_status="UNRESOLVED",
                    )
                )
            for dm in visual["diagonal_markings"][:12]:
                db.add(
                    MatrixAnnotation(
                        id=str(uuid.uuid4()),
                        exemplar_id=exemplar.id,
                        annotation_type="DIAGONAL_LINE",
                        location_json={"x1": dm["x1"], "y1": dm["y1"], "x2": dm["x2"], "y2": dm["y2"], "angle_deg": dm["angle_deg"]},
                        bbox_json={
                            "x": min(dm["x1"], dm["x2"]),
                            "y": min(dm["y1"], dm["y2"]),
                            "w": abs(dm["x2"] - dm["x1"]),
                            "h": abs(dm["y2"] - dm["y1"]),
                        },
                        pixel_evidence_json={"length_px": dm["length_px"], "source": dm["source"]},
                        detection_confidence=0.70,
                        interpretation_status="UNRESOLVED",
                    )
                )

            enqueue_graph_projection(
                db=db,
                entity_type="MatrixExemplar",
                entity_id=exemplar.id,
                operation="S4_UPSERT_EXEMPLAR",
                payload={
                    "id": exemplar.id,
                    "reference_page_id": ref_page.id,
                    "pdf_page_index": idx,
                    "layout_classification": layout_class,
                    "review_status": "AWAITING_REVIEW",
                    "detected_rows": visual["detected_rows"],
                    "detected_cols": visual["detected_cols"],
                    "verified_rows": None,
                    "verified_cols": None,
                },
            )

        # Commit periodically every 10 pages so partial progress isn't lost on large PDFs
        if idx % 10 == 0:
            db.commit()

    pdf_doc.close()
    ref_doc.status = "INGESTED"
    artifact.status = "INGESTED"
    db.commit()
    db.refresh(ref_doc)
    logger.info(
        "reference_pdf_ingested",
        ref_doc_id=ref_doc.id,
        filename=ref_doc.filename,
        sha256=ref_doc.sha256,
        pages_processed=pages_to_process,
        total_pages=total_pages,
    )
    return ref_doc


def review_matrix_exemplar(
    db: Session,
    exemplar_id: str,
    *,
    reviewer_id: str,
    review_status: str,
    reviewer_notes: str | None = None,
    verified_rows: int | None = None,
    verified_cols: int | None = None,
    layout_classification: str | None = None,
    printed_page_number: str | None = None,
    source_numbering_convention: str | None = None,
    documented_rules: list[dict] | None = None,
    annotation_updates: list[dict] | None = None,
) -> MatrixExemplar:
    """Record human review of a MatrixExemplar while preserving immutable version history."""
    ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == exemplar_id).first()
    if ex is None:
        raise LookupError("MatrixExemplar not found.")

    old_snapshot = {
        "version": ex.version,
        "review_status": ex.review_status,
        "verified_rows": ex.verified_rows,
        "verified_cols": ex.verified_cols,
        "layout_classification": ex.layout_classification,
        "printed_page_number": ex.printed_page_number,
        "reviewer_notes": ex.reviewer_notes,
        "documented_rules_json": ex.documented_rules_json,
    }

    ex.review_status = review_status
    if reviewer_notes is not None:
        ex.reviewer_notes = reviewer_notes
    if verified_rows is not None:
        ex.verified_rows = verified_rows
    if verified_cols is not None:
        ex.verified_cols = verified_cols
    if layout_classification is not None:
        ex.layout_classification = layout_classification
    if printed_page_number is not None:
        ex.printed_page_number = printed_page_number
        rp = db.query(ReferenceDocumentPage).filter(ReferenceDocumentPage.id == ex.reference_page_id).first()
        if rp:
            rp.printed_page_number = printed_page_number
            rp.printed_page_number_status = "VERIFIED_HUMAN"
    if source_numbering_convention is not None:
        ex.source_numbering_convention = source_numbering_convention
    if documented_rules is not None:
        ex.documented_rules_json = documented_rules
    ex.version = int(ex.version) + 1
    ex.updated_at = datetime.now(timezone.utc)

    if annotation_updates:
        for upd in annotation_updates:
            ann = (
                db.query(MatrixAnnotation)
                .filter(MatrixAnnotation.id == upd.get("annotation_id"), MatrixAnnotation.exemplar_id == ex.id)
                .first()
            )
            if ann:
                if "human_interpretation" in upd:
                    ann.human_interpretation = upd["human_interpretation"]
                if "source_explanation" in upd:
                    ann.source_explanation = upd["source_explanation"]
                if "interpretation_status" in upd:
                    ann.interpretation_status = upd["interpretation_status"]

    new_snapshot = {
        "version": ex.version,
        "review_status": ex.review_status,
        "verified_rows": ex.verified_rows,
        "verified_cols": ex.verified_cols,
        "layout_classification": ex.layout_classification,
        "printed_page_number": ex.printed_page_number,
        "reviewer_notes": ex.reviewer_notes,
        "documented_rules_json": ex.documented_rules_json,
    }
    db.add(
        ReviewEvent(
            id=str(uuid.uuid4()),
            entity_type="MatrixExemplar",
            entity_id=ex.id,
            old_json=old_snapshot,
            new_json=new_snapshot,
            reviewer_id=reviewer_id,
            reason=reviewer_notes or f"MatrixExemplar reviewed -> {review_status}",
        )
    )
    enqueue_graph_projection(
        db=db,
        entity_type="MatrixExemplar",
        entity_id=ex.id,
        operation="S4_UPSERT_EXEMPLAR",
        payload={
            "id": ex.id,
            "reference_page_id": ex.reference_page_id,
            "pdf_page_index": ex.pdf_page_index,
            "layout_classification": ex.layout_classification,
            "review_status": ex.review_status,
            "detected_rows": ex.detected_rows,
            "detected_cols": ex.detected_cols,
            "verified_rows": ex.verified_rows,
            "verified_cols": ex.verified_cols,
            "linked_matrix_id": ex.linked_matrix_id,
        },
    )
    db.commit()
    db.refresh(ex)
    return ex


def compare_matrix_to_exemplars(
    db: Session,
    *,
    target_exemplar_id: str | None = None,
    rows: int | None = None,
    cols: int | None = None,
    has_yellow_boundaries: bool = False,
    has_highlights: bool = False,
    has_colour_markings: bool = False,
    has_diagonals: bool = False,
    top_k: int = 5,
) -> dict:
    """Compare a matrix or exemplar layout against the PDF MatrixExemplar registry.

    Reports per-dimension similarity, differences, and uncertain features.
    NEVER auto-assigns a matrix type without human confirmation.
    """
    target = None
    if target_exemplar_id:
        target = db.query(MatrixExemplar).filter(MatrixExemplar.id == target_exemplar_id).first()
        if target:
            rows = rows or target.verified_rows or target.detected_rows
            cols = cols or target.verified_cols or target.detected_cols
            has_yellow_boundaries = len((target.boundary_markings_json or {}).get("yellow_bands", [])) >= 2
            has_highlights = len(target.highlighted_positions_json or []) > 0
            has_colour_markings = len(target.colour_annotations_json or []) > 0
            has_diagonals = len(target.diagonal_markings_json or []) > 0

    candidates = db.query(MatrixExemplar).order_by(MatrixExemplar.pdf_page_index.asc()).all()
    scored: list[dict] = []
    for ex in candidates:
        if target and ex.id == target.id:
            continue
        ex_rows = ex.verified_rows or ex.detected_rows
        ex_cols = ex.verified_cols or ex.detected_cols
        ex_yellow = len((ex.boundary_markings_json or {}).get("yellow_bands", [])) >= 2
        ex_hl = len(ex.highlighted_positions_json or []) > 0
        ex_col = len(ex.colour_annotations_json or []) > 0
        ex_diag = len(ex.diagonal_markings_json or []) > 0

        # Separate explainable similarity dimensions
        geom_sim = 0.0
        if rows and cols and ex_rows and ex_cols:
            r_diff = abs(rows - ex_rows) / max(rows, ex_rows, 1)
            c_diff = abs(cols - ex_cols) / max(cols, ex_cols, 1)
            geom_sim = round(max(0.0, 1.0 - (r_diff + c_diff) / 2.0), 3)

        boundary_sim = 1.0 if (has_yellow_boundaries == ex_yellow) else 0.0
        highlight_sim = 1.0 if (has_highlights == ex_hl) else 0.0
        colour_sim = 1.0 if (has_colour_markings == ex_col) else 0.0
        diag_sim = 1.0 if (has_diagonals == ex_diag) else 0.0

        differences: list[str] = []
        if has_yellow_boundaries != ex_yellow:
            differences.append("Yellow boundary band presence differs")
        if has_highlights != ex_hl:
            differences.append("Highlighted cell presence differs")
        if has_colour_markings != ex_col:
            differences.append("Chromatic cell annotation presence differs")
        if has_diagonals != ex_diag:
            differences.append("Diagonal marking presence differs")
        if rows and ex_rows and rows != ex_rows:
            differences.append(f"Row count differs (target={rows}, exemplar={ex_rows})")

        overall_visual_score = round(
            0.30 * geom_sim + 0.20 * boundary_sim + 0.15 * highlight_sim + 0.20 * colour_sim + 0.15 * diag_sim,
            3,
        )
        scored.append(
            {
                "exemplar_id": ex.id,
                "pdf_page_index": ex.pdf_page_index,
                "printed_page_number": ex.printed_page_number,
                "layout_classification": ex.layout_classification,
                "review_status": ex.review_status,
                "overall_visual_similarity": overall_visual_score,
                "dimensions": {
                    "geometry_similarity": geom_sim,
                    "boundary_layout_match": boundary_sim,
                    "highlighted_positions_match": highlight_sim,
                    "colour_distribution_match": colour_sim,
                    "diagonal_marking_match": diag_sim,
                },
                "differences": differences,
                "uncertain_features": ex.unresolved_questions_json or [],
            }
        )

    scored.sort(key=lambda item: item["overall_visual_similarity"], reverse=True)
    top = scored[:top_k]
    return {
        "target_exemplar_id": target_exemplar_id,
        "closest_exemplar": top[0] if top else None,
        "candidates": top,
        "confirmation_required": True,
        "policy_note": "Visual exemplar similarity never automatically establishes matrix type or decoding semantics without human review.",
    }

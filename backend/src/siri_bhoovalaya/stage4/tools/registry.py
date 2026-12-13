"""Validated, bounded, permission-controlled Tool Registry for Stage 4 Specialist Agents.

Every tool strictly operates through repository/database abstractions:
- Never modifies approved human source data automatically
- Never constructs arbitrary/unbounded Cypher queries
- Never fabricates missing Bandhas, mappings, or historical passages
- Neutralizes untrusted text fields to prevent prompt injection
"""

from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.db.decode_models import Bandha, BandhaVersion, DecodeRun, Position
from siri_bhoovalaya.db.knowledge_models import (
    EvidenceRelationship,
    HistoricalClaim,
    Language,
    LanguageVariety,
    NumericPhoneticMapping,
    Passage,
    PhoneticUnit,
    Script,
    ScriptCharacter,
    Source,
    SymbolReferenceEntry,
)
from siri_bhoovalaya.db.models import (
    CellObservation,
    Matrix,
    MatrixCell,
    MatrixVersion,
    Page,
    Region,
)
from siri_bhoovalaya.db.stage4_models import (
    KnowledgeMemoryItem,
    MatrixAnnotation,
    MatrixExemplar,
    MatrixExemplarFeature,
    MatrixPoemLink,
    PoemVerse,
    ReferenceDocument,
    ReferenceDocumentPage,
)
from siri_bhoovalaya.decode.bandhas.registry import get_bandha_registry
from siri_bhoovalaya.decode.keys import validate_decoding_keys
from siri_bhoovalaya.decode.orchestrator import (
    execute_deterministic_decode_run,
    preview_bandha_path,
    reproduce_decode_run,
)
from siri_bhoovalaya.decode.positions import compute_position_insights
from siri_bhoovalaya.stage4.agents.contracts import sanitize_untrusted_text
from siri_bhoovalaya.stage4.graph import Stage4GraphRepository
from siri_bhoovalaya.stage4.poem_corpus import search_poems
from siri_bhoovalaya.stage4.retrieval import build_evidence_pack


def _safe_str(raw: str | None, max_len: int = 200) -> str:
    return sanitize_untrusted_text(raw, max_len=max_len)[0]


TOOL_DEFINITIONS: dict[str, dict[str, Any]] = {
    # --- SOURCE & VISION TOOLS ---
    "inspect_reference_document": {
        "category": "SOURCE",
        "description": "Inspect reference PDF metadata, SHA-256, page count, and classified page summary.",
        "parameters": {
            "type": "object",
            "properties": {"reference_document_id": {"type": "string"}},
            "required": ["reference_document_id"],
        },
    },
    "inspect_page_image_regions": {
        "category": "SOURCE",
        "description": "Inspect page classification, quality metrics, detected regions, and transforms for a PDF or Stage 1 page.",
        "parameters": {
            "type": "object",
            "properties": {
                "page_id": {"type": "string"},
                "reference_document_id": {"type": "string"},
                "pdf_page_index": {"type": "integer"},
            },
        },
    },
    "inspect_matrix_cells": {
        "category": "SOURCE",
        "description": "Inspect matrix dimensions, review coverage, unreviewed/uncertain cells, and sample cell values.",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_version_id": {"type": "string"},
                "limit": {"type": "integer", "default": 60},
                "only_uncertain": {"type": "boolean", "default": False},
            },
            "required": ["matrix_version_id"],
        },
    },
    "list_cell_observations": {
        "category": "SOURCE",
        "description": "Inspect OCR candidates, confidence scores, and model versions for a cell or coordinate.",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_version_id": {"type": "string"},
                "row_no": {"type": "integer"},
                "col_no": {"type": "integer"},
            },
            "required": ["matrix_version_id", "row_no", "col_no"],
        },
    },
    "inspect_matrix_exemplar": {
        "category": "SOURCE",
        "description": "Inspect a catalogued matrix exemplar, visual features, and review status.",
        "parameters": {
            "type": "object",
            "properties": {"exemplar_id": {"type": "string"}},
            "required": ["exemplar_id"],
        },
    },
    "compare_matrix_exemplars": {
        "category": "SOURCE",
        "description": "Compare visually similar matrix exemplars by layout classification.",
        "parameters": {
            "type": "object",
            "properties": {"exemplar_id": {"type": "string"}, "limit": {"type": "integer", "default": 5}},
        },
    },
    "list_matrix_annotations": {
        "category": "SOURCE",
        "description": "List coloured markings, paths, boundaries, and unresolved annotations on a matrix exemplar.",
        "parameters": {
            "type": "object",
            "properties": {"exemplar_id": {"type": "string"}},
            "required": ["exemplar_id"],
        },
    },
    "list_matrix_poem_links": {
        "category": "SOURCE",
        "description": "List confirmed and proposed cross-references between a matrix exemplar and poem verses.",
        "parameters": {
            "type": "object",
            "properties": {"exemplar_id": {"type": "string"}},
            "required": ["exemplar_id"],
        },
    },
    # --- SPATIAL TOOLS ---
    "analyze_position": {
        "category": "SPATIAL",
        "description": "Compute descriptive spatial geometry, neighborhood statistics, symmetry, and Stage 2 links for a position.",
        "parameters": {
            "type": "object",
            "properties": {
                "position_id": {"type": "string"},
                "neighborhood_radius": {"type": "integer", "default": 2},
            },
            "required": ["position_id"],
        },
    },
    "inspect_matrix_neighborhood": {
        "category": "SPATIAL",
        "description": "Inspect horizontal, vertical, diagonal, and windowed neighbor values around 1-based (row, col).",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_version_id": {"type": "string"},
                "row_no": {"type": "integer"},
                "col_no": {"type": "integer"},
                "radius": {"type": "integer", "default": 1},
            },
            "required": ["matrix_version_id", "row_no", "col_no"],
        },
    },
    "compare_position_to_bandhas": {
        "category": "SPATIAL",
        "description": "Evaluate whether a matrix & starting position satisfies each registered Bandha plugin's coordinate/dimension constraints.",
        "parameters": {
            "type": "object",
            "properties": {
                "rows": {"type": "integer"},
                "cols": {"type": "integer"},
                "row_no": {"type": "integer"},
                "col_no": {"type": "integer"},
            },
            "required": ["rows", "cols", "row_no", "col_no"],
        },
    },
    # --- DECODING TOOLS ---
    "list_bandha_plugins": {
        "category": "DECODING",
        "description": "List registered Bandha plugins and DB BandhaVersions, clearly separating HISTORICAL_DOCUMENTED vs RESEARCH_DRAFT vs SYNTHETIC_TEST.",
        "parameters": {
            "type": "object",
            "properties": {"include_synthetic": {"type": "boolean", "default": False}},
        },
    },
    "validate_bandha_keys": {
        "category": "DECODING",
        "description": "Check whether required Chapter/Submatrix decoding keys are satisfied for a BandhaVersion and Matrix.",
        "parameters": {
            "type": "object",
            "properties": {
                "bandha_version_id": {"type": "string"},
                "matrix_id": {"type": "string"},
                "chapter_key_id": {"type": "string"},
                "submatrix_key_id": {"type": "string"},
            },
            "required": ["bandha_version_id", "matrix_id"],
        },
    },
    "preview_bandha_path": {
        "category": "DECODING",
        "description": "Deterministically preview and validate a Bandha traversal without persisting a DecodeRun.",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_version_id": {"type": "string"},
                "start_row": {"type": "integer"},
                "start_col": {"type": "integer"},
                "bandha_version_id": {"type": "string"},
                "params": {"type": "object"},
                "chapter_key_id": {"type": "string"},
                "submatrix_key_id": {"type": "string"},
            },
            "required": ["matrix_version_id", "start_row", "start_col", "bandha_version_id"],
        },
    },
    "execute_deterministic_decode": {
        "category": "DECODING",
        "description": "Execute Stage 3 deterministic decoder and persist an immutable DecodeRun.",
        "parameters": {
            "type": "object",
            "properties": {
                "position_id": {"type": "string"},
                "bandha_version_id": {"type": "string"},
                "mapping_version_id": {"type": "string"},
                "use_stage2_mappings": {"type": "boolean", "default": False},
                "composition_rule_version_id": {"type": "string"},
                "chapter_key_id": {"type": "string"},
                "submatrix_key_id": {"type": "string"},
                "params": {"type": "object"},
                "allow_synthetic_or_draft": {"type": "boolean", "default": False},
            },
            "required": ["position_id", "bandha_version_id"],
        },
    },
    "inspect_decode_run": {
        "category": "DECODING",
        "description": "Inspect stored DecodeRun sequence, output_text, output_status, unresolved symbols, and manifest hashes.",
        "parameters": {
            "type": "object",
            "properties": {"decode_run_id": {"type": "string"}},
            "required": ["decode_run_id"],
        },
    },
    "reproduce_decode_run": {
        "category": "DECODING",
        "description": "Deterministically re-execute a stored DecodeRun and compare hashes.",
        "parameters": {
            "type": "object",
            "properties": {"decode_run_id": {"type": "string"}},
            "required": ["decode_run_id"],
        },
    },
    # --- KNOWLEDGE TOOLS ---
    "query_languages": {
        "category": "KNOWLEDGE",
        "description": "Query historical languages and language varieties from Stage 2 catalogue.",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}},
    },
    "query_scripts": {
        "category": "KNOWLEDGE",
        "description": "Query historical scripts and sample ScriptCharacters from Stage 2 catalogue.",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}},
    },
    "lookup_1_64_symbol": {
        "category": "KNOWLEDGE",
        "description": "Lookup 1–64 symbol reference table entries and review statuses.",
        "parameters": {
            "type": "object",
            "properties": {"numeric_values": {"type": "array", "items": {"type": "integer"}}},
        },
    },
    "query_numeric_phonetic_mappings": {
        "category": "KNOWLEDGE",
        "description": "Query versioned Stage 2 NumericPhoneticMapping records distinguishing numeric, Mula-Varna, phoneme, grapheme, script, and language realization.",
        "parameters": {
            "type": "object",
            "properties": {
                "numeric_values": {"type": "array", "items": {"type": "integer"}},
                "approved_only": {"type": "boolean", "default": False},
            },
        },
    },
    "query_passages": {
        "category": "KNOWLEDGE",
        "description": "Search Stage 2 historical passages with witness, source, period, and reviewer status.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 15}},
        },
    },
    "query_historical_claims": {
        "category": "KNOWLEDGE",
        "description": "Query historical claims and supporting/contradicting EvidenceRelationships.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 15}},
        },
    },
    "query_knowledge_graph": {
        "category": "KNOWLEDGE",
        "description": "Run bounded Stage 4 FalkorDB provenance exploration query.",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_exemplar_id": {"type": "string"},
                "workflow_id": {"type": "string"},
                "max_hops": {"type": "integer", "default": 2},
            },
        },
    },
    "search_verified_memory": {
        "category": "KNOWLEDGE",
        "description": "Search Intelligence Fabric KnowledgeMemoryItem records (only verified/rejected findings, never speculative drafts).",
        "parameters": {
            "type": "object",
            "properties": {
                "matrix_version_id": {"type": "string"},
                "position_id": {"type": "string"},
                "bandha_version_id": {"type": "string"},
                "limit": {"type": "integer", "default": 10},
            },
        },
    },
    # --- RESEARCH / POEM TOOLS ---
    "search_poem_corpus": {
        "category": "RESEARCH",
        "description": "Search supplied PDF Kannada poem verses separately across reviewed, OCR, normalized, and transliteration layers.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "poem_document_id": {"type": "string"},
                "include_synthetic": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 12},
            },
            "required": ["query"],
        },
    },
    "lookup_poem_verse": {
        "category": "RESEARCH",
        "description": "Inspect full details of a specific PoemVerse.",
        "parameters": {
            "type": "object",
            "properties": {"verse_id": {"type": "string"}},
            "required": ["verse_id"],
        },
    },
    "build_evidence_pack": {
        "category": "RESEARCH",
        "description": "Build an immutable, source-ranked EvidencePack combining poem corpus, Stage 2 passages, claims, and negative searches.",
        "parameters": {
            "type": "object",
            "properties": {
                "workflow_id": {"type": "string"},
                "query_text": {"type": "string"},
                "matrix_exemplar_id": {"type": "string"},
                "poem_document_id": {"type": "string"},
                "max_items": {"type": "integer", "default": 30},
            },
            "required": ["workflow_id", "query_text"],
        },
    },
    "search_counter_evidence": {
        "category": "RESEARCH",
        "description": "Search Stage 2 EvidenceRelationships and HistoricalClaims specifically for CONTRADICTS / QUALIFIES counter-evidence.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 15}},
        },
    },
}


def get_openai_tool_specs(allowed_tool_names: set[str]) -> list[dict[str, Any]]:
    """Return OpenAI-format tool definitions filtered strictly by agent permission set."""
    specs: list[dict[str, Any]] = []
    for name in sorted(allowed_tool_names):
        defn = TOOL_DEFINITIONS.get(name)
        if not defn:
            continue
        specs.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": defn["description"],
                    "parameters": defn["parameters"],
                },
            }
        )
    return specs


def dispatch_tool(db: Session, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute a registered read/deterministic tool with strict SQLAlchemy queries and sanitization."""
    if tool_name == "inspect_reference_document":
        doc_id = args.get("reference_document_id")
        doc = db.query(ReferenceDocument).filter(ReferenceDocument.id == doc_id).first()
        if not doc:
            return {"found": False}
        pages = (
            db.query(ReferenceDocumentPage)
            .filter(ReferenceDocumentPage.reference_document_id == doc.id)
            .order_by(ReferenceDocumentPage.pdf_page_index.asc())
            .all()
        )
        cls_counts: dict[str, int] = {}
        for p in pages:
            cls_counts[p.page_classification] = cls_counts.get(p.page_classification, 0) + 1
        return {
            "found": True,
            "id": doc.id,
            "filename": doc.filename,
            "sha256": doc.sha256,
            "page_count": doc.page_count,
            "status": doc.status,
            "page_classifications": cls_counts,
        }

    if tool_name == "inspect_page_image_regions":
        page_id = args.get("page_id")
        ref_doc_id = args.get("reference_document_id")
        pdf_idx = args.get("pdf_page_index")
        ref_page = None
        if ref_doc_id is not None and pdf_idx is not None:
            ref_page = (
                db.query(ReferenceDocumentPage)
                .filter(
                    ReferenceDocumentPage.reference_document_id == ref_doc_id,
                    ReferenceDocumentPage.pdf_page_index == int(pdf_idx),
                )
                .first()
            )
            if ref_page and not page_id:
                page_id = ref_page.page_id
        page = db.query(Page).filter(Page.id == page_id).first() if page_id else None
        regions = (
            db.query(Region).filter(Region.page_id == page.id).all() if page else []
        )
        return {
            "reference_page": (
                {
                    "id": ref_page.id,
                    "pdf_page_index": ref_page.pdf_page_index,
                    "printed_page_number": ref_page.printed_page_number,
                    "page_classification": ref_page.page_classification,
                    "orientation_degrees": ref_page.orientation_degrees,
                    "width": ref_page.width,
                    "height": ref_page.height,
                }
                if ref_page
                else None
            ),
            "page": (
                {
                    "id": page.id,
                    "page_number": page.page_number,
                    "page_type": page.page_category,
                    "classification_confidence": page.category_confidence,
                    "quality_metrics": page.quality_json,
                    "transformation_history": page.transforms_json,
                }
                if page
                else None
            ),
            "regions": [
                {
                    "id": r.id,
                    "region_type": r.region_type,
                    "bbox": r.bbox_json,
                    "confidence": r.confidence,
                }
                for r in regions[:20]
            ],
        }

    if tool_name == "inspect_matrix_cells":
        mv_id = args.get("matrix_version_id")
        only_uncertain = bool(args.get("only_uncertain", False))
        limit = max(1, min(int(args.get("limit", 60)), 120))
        mv = db.query(MatrixVersion).filter(MatrixVersion.id == mv_id).first()
        if not mv:
            return {"found": False}
        matrix = db.query(Matrix).filter(Matrix.id == mv.matrix_id).first()
        cells = (
            db.query(MatrixCell)
            .filter(MatrixCell.matrix_version_id == mv.id)
            .order_by(MatrixCell.row_number.asc(), MatrixCell.column_number.asc())
            .all()
        )
        status_counts: dict[str, int] = {}
        missing_coords: list[list[int]] = []
        uncertain_cells: list[dict] = []
        for c in cells:
            status_counts[c.review_status] = status_counts.get(c.review_status, 0) + 1
            if not c.accepted_value and not c.raw_ocr:
                missing_coords.append([c.row_number, c.column_number])
            if c.review_status != "APPROVED" or (c.confidence is not None and c.confidence < 0.7):
                uncertain_cells.append(
                    {
                        "row": c.row_number,
                        "col": c.column_number,
                        "accepted_value": _safe_str(c.accepted_value, 40) or None,
                        "raw_ocr": _safe_str(c.raw_ocr, 40) or None,
                        "confidence": c.confidence,
                        "review_status": c.review_status,
                    }
                )
        selected = uncertain_cells[:limit] if only_uncertain else [
            {
                "row": c.row_number,
                "col": c.column_number,
                "accepted_value": _safe_str(c.accepted_value, 40) or None,
                "raw_ocr": _safe_str(c.raw_ocr, 40) or None,
                "confidence": c.confidence,
                "review_status": c.review_status,
            }
            for c in cells[:limit]
        ]
        return {
            "found": True,
            "matrix_id": matrix.id if matrix else None,
            "matrix_version_id": mv.id,
            "version_number": mv.version_number,
            "dimensions": {"rows": matrix.rows, "columns": matrix.columns} if matrix else None,
            "total_cells": len(cells),
            "review_status_counts": status_counts,
            "missing_value_count": len(missing_coords),
            "uncertain_cell_count": len(uncertain_cells),
            "cells_sample": selected,
        }

    if tool_name == "list_cell_observations":
        mv_id = args.get("matrix_version_id")
        row_no = int(args.get("row_no", 1))
        col_no = int(args.get("col_no", 1))
        cell = (
            db.query(MatrixCell)
            .filter(
                MatrixCell.matrix_version_id == mv_id,
                MatrixCell.row_number == row_no,
                MatrixCell.column_number == col_no,
            )
            .first()
        )
        if not cell:
            return {"found": False}
        obs = (
            db.query(CellObservation)
            .filter(CellObservation.matrix_cell_id == cell.id)
            .order_by(CellObservation.created_at.desc())
            .all()
        )
        return {
            "found": True,
            "cell_id": cell.id,
            "row": cell.row_number,
            "col": cell.column_number,
            "accepted_value": _safe_str(cell.accepted_value, 64) or None,
            "raw_ocr": _safe_str(cell.raw_ocr, 64) or None,
            "review_status": cell.review_status,
            "observations": [
                {
                    "id": o.id,
                    "engine": o.model_name,
                    "model_version": o.model_version,
                    "text": _safe_str(o.raw_text, 64),
                    "confidence": o.confidence,
                    "candidates": o.candidate_json,
                }
                for o in obs[:10]
            ],
        }

    if tool_name == "inspect_matrix_exemplar":
        ex = db.query(MatrixExemplar).filter(MatrixExemplar.id == args.get("exemplar_id")).first()
        if not ex:
            return {"found": False}
        feats = db.query(MatrixExemplarFeature).filter(MatrixExemplarFeature.exemplar_id == ex.id).all()
        return {
            "found": True,
            "id": ex.id,
            "pdf_page_index": ex.pdf_page_index,
            "printed_page_number": ex.printed_page_number,
            "layout_classification": ex.layout_classification,
            "grid_dimensions": {"detected_rows": ex.detected_rows, "detected_cols": ex.detected_cols, "verified_rows": ex.verified_rows, "verified_cols": ex.verified_cols},
            "review_status": ex.review_status,
            "features": [{"category": f.feature_category, "key": f.feature_key, "value": f.feature_value_json} for f in feats[:20]],
        }

    if tool_name == "compare_matrix_exemplars":
        ex_id = args.get("exemplar_id")
        limit = max(1, min(int(args.get("limit", 5)), 15))
        base = db.query(MatrixExemplar).filter(MatrixExemplar.id == ex_id).first() if ex_id else None
        q = db.query(MatrixExemplar)
        if base:
            q = q.filter(MatrixExemplar.layout_classification == base.layout_classification, MatrixExemplar.id != base.id)
        rows = q.limit(limit).all()
        return {
            "base_layout": base.layout_classification if base else None,
            "similar_exemplars": [
                {
                    "id": r.id,
                    "pdf_page_index": r.pdf_page_index,
                    "layout_classification": r.layout_classification,
                    "review_status": r.review_status,
                }
                for r in rows
            ],
        }

    if tool_name == "list_matrix_annotations":
        ex_id = args.get("exemplar_id")
        rows = db.query(MatrixAnnotation).filter(MatrixAnnotation.exemplar_id == ex_id).all()
        return {
            "count": len(rows),
            "annotations": [
                {
                    "id": a.id,
                    "annotation_type": a.annotation_type,
                    "colour": a.approximate_colour_hex,
                    "interpretation_status": a.interpretation_status,
                    "visible_description": _safe_str(a.source_explanation or a.human_interpretation, 200),
                }
                for a in rows[:30]
            ],
        }

    if tool_name == "list_matrix_poem_links":
        ex_id = args.get("exemplar_id")
        rows = db.query(MatrixPoemLink).filter(MatrixPoemLink.exemplar_id == ex_id).all()
        return {
            "count": len(rows),
            "links": [
                {
                    "id": lnk.id,
                    "poem_verse_id": lnk.poem_verse_id,
                    "link_type": lnk.link_type,
                    "confirmation_status": lnk.confirmation_status,
                    "evidence_text": _safe_str(lnk.source_evidence_text, 200),
                }
                for lnk in rows[:20]
            ],
        }

    if tool_name == "analyze_position":
        pos = db.query(Position).filter(Position.id == args.get("position_id")).first()
        if not pos:
            return {"found": False}
        insights = compute_position_insights(db, pos, neighborhood_radius=int(args.get("neighborhood_radius", 2)))
        return {"found": True, **insights}

    if tool_name == "inspect_matrix_neighborhood":
        mv_id = args.get("matrix_version_id")
        row_no = int(args.get("row_no", 1))
        col_no = int(args.get("col_no", 1))
        rad = max(1, min(int(args.get("radius", 1)), 3))
        mv = db.query(MatrixVersion).filter(MatrixVersion.id == mv_id).first()
        if not mv:
            return {"found": False}
        matrix = db.query(Matrix).filter(Matrix.id == mv.matrix_id).first()
        rows_count = matrix.rows if matrix else 27
        cols_count = matrix.columns if matrix else 27
        cells = (
            db.query(MatrixCell)
            .filter(
                MatrixCell.matrix_version_id == mv.id,
                MatrixCell.row_number >= max(1, row_no - rad),
                MatrixCell.row_number <= min(rows_count, row_no + rad),
                MatrixCell.column_number >= max(1, col_no - rad),
                MatrixCell.column_number <= min(cols_count, col_no + rad),
            )
            .all()
        )
        return {
            "found": True,
            "center": {"row": row_no, "col": col_no},
            "radius": rad,
            "neighbors": [
                {
                    "row": c.row_number,
                    "col": c.column_number,
                    "accepted_value": _safe_str(c.accepted_value, 40) or None,
                    "raw_ocr": _safe_str(c.raw_ocr, 40) or None,
                    "review_status": c.review_status,
                    "confidence": c.confidence,
                }
                for c in cells
            ],
        }

    if tool_name == "compare_position_to_bandhas":
        rows_cnt = int(args.get("rows", 27))
        cols_cnt = int(args.get("cols", 27))
        row_no = int(args.get("row_no", 1))
        col_no = int(args.get("col_no", 1))
        reg = get_bandha_registry()
        compatibility = []
        for desc in reg.list_plugins(include_test=True):
            plugin = reg.get(desc["name"], desc["version"])
            if not plugin:
                continue
            dim_errs = reg.check_dimensions(plugin, rows_cnt, cols_cnt)
            start_errs = plugin.validate_start(rows=rows_cnt, cols=cols_cnt, start=(row_no, col_no), params={})
            compatibility.append(
                {
                    "name": desc["name"],
                    "version": desc["version"],
                    "category": desc["category"],
                    "compatible": len(dim_errs) == 0 and len(start_errs) == 0,
                    "issues": dim_errs + start_errs,
                    "source_reference": desc.get("source_reference"),
                }
            )
        return {"compatibility": compatibility}

    if tool_name == "list_bandha_plugins":
        inc_synth = bool(args.get("include_synthetic", False))
        reg = get_bandha_registry()
        plugins = reg.list_plugins(include_test=inc_synth)
        versions = (
            db.query(BandhaVersion, Bandha)
            .join(Bandha, BandhaVersion.bandha_id == Bandha.id)
            .all()
        )
        return {
            "registered_plugins": plugins,
            "database_bandha_versions": [
                {
                    "bandha_version_id": bv.id,
                    "bandha_id": b.id,
                    "name": b.name,
                    "plugin_name": bv.plugin_name,
                    "plugin_version": bv.plugin_version,
                    "category": getattr(bv, "category", "RESEARCH_DRAFT"),
                    "review_status": bv.review_status,
                    "requires_chapter_key": bv.requires_chapter_key,
                    "requires_submatrix_key": bv.requires_submatrix_key,
                }
                for bv, b in versions
                if inc_synth or getattr(bv, "category", "") != "SYNTHETIC_TEST"
            ],
        }

    if tool_name == "validate_bandha_keys":
        bv = db.query(BandhaVersion).filter(BandhaVersion.id == args.get("bandha_version_id")).first()
        matrix = db.query(Matrix).filter(Matrix.id == args.get("matrix_id")).first()
        if not bv or not matrix:
            return {"valid": False, "errors": ["BandhaVersion or Matrix not found."]}
        return validate_decoding_keys(
            db,
            bandha_version=bv,
            matrix_id=matrix.id,
            rows=matrix.rows,
            cols=matrix.columns,
            chapter_key_id=args.get("chapter_key_id"),
            submatrix_key_id=args.get("submatrix_key_id"),
            allow_draft_keys=True,
        )

    if tool_name == "preview_bandha_path":
        return preview_bandha_path(
            db,
            matrix_version_id=str(args["matrix_version_id"]),
            start_row=int(args["start_row"]),
            start_col=int(args["start_col"]),
            bandha_version_id=str(args["bandha_version_id"]),
            params=args.get("params") or {},
            chapter_key_id=args.get("chapter_key_id"),
            submatrix_key_id=args.get("submatrix_key_id"),
        )

    if tool_name == "execute_deterministic_decode":
        run = execute_deterministic_decode_run(
            db,
            position_id=str(args["position_id"]),
            bandha_version_id=str(args["bandha_version_id"]),
            params=args.get("params"),
            mapping_version_id=args.get("mapping_version_id"),
            use_stage2_mappings=bool(args.get("use_stage2_mappings", False)),
            composition_rule_version_id=args.get("composition_rule_version_id"),
            chapter_key_id=args.get("chapter_key_id"),
            submatrix_key_id=args.get("submatrix_key_id"),
            requested_by="bandha_decoding_agent",
            allow_synthetic_or_draft=bool(args.get("allow_synthetic_or_draft", False)),
        )
        return {
            "decode_run_id": run.id,
            "output_status": run.output_status,
            "output_text": _safe_str(run.output_text, 400),
            "validation_passed": bool((run.validation_json or {}).get("valid")),
            "run_integrity_hash": run.integrity_hash,
        }

    if tool_name == "inspect_decode_run":
        run = db.query(DecodeRun).filter(DecodeRun.id == args.get("decode_run_id")).first()
        if not run:
            return {"found": False}
        bv = db.query(BandhaVersion).filter(BandhaVersion.id == run.bandha_version_id).first()
        pos = db.query(Position).filter(Position.id == run.position_id).first()
        ext_vals = (run.extraction_json or {}).get("extracted_values") or (run.extraction_json or {}).get("values") or []
        unres_pos = (run.extraction_json or {}).get("unresolved_positions") or []
        return {
            "found": True,
            "id": run.id,
            "output_status": run.output_status,
            "output_text": _safe_str(run.output_text, 500),
            "validation_passed": bool((run.validation_json or {}).get("valid")),
            "validation_errors": (run.validation_json or {}).get("errors") or [],
            "numeric_sequence_sample": ext_vals[:40],
            "numeric_sequence_length": len(ext_vals),
            "unresolved_positions_count": len(unres_pos),
            "bandha": (
                {
                    "id": bv.id,
                    "plugin_name": bv.plugin_name,
                    "plugin_version": bv.plugin_version,
                    "category": getattr(bv, "category", "RESEARCH_DRAFT"),
                    "review_status": bv.review_status,
                }
                if bv
                else None
            ),
            "position": (
                {
                    "id": pos.id,
                    "row": pos.row_no,
                    "col": pos.col_no,
                    "selection_kind": pos.selection_kind,
                }
                if pos
                else None
            ),
            "mapping_version_id": run.mapping_version_id,
            "run_integrity_hash": run.integrity_hash,
        }

    if tool_name == "reproduce_decode_run":
        return reproduce_decode_run(db, str(args["decode_run_id"]))

    if tool_name == "query_languages":
        limit = max(1, min(int(args.get("limit", 20)), 50))
        langs = db.query(Language).limit(limit).all()
        vars_ = db.query(LanguageVariety).limit(limit).all()
        return {
            "languages": [{"id": x.id, "canonical_name": x.canonical_name, "historical_stage": x.historical_stage} for x in langs],
            "varieties": [{"id": v.id, "canonical_name": v.canonical_name, "parent_language_id": v.parent_language_id} for v in vars_],
        }

    if tool_name == "query_scripts":
        limit = max(1, min(int(args.get("limit", 20)), 50))
        scripts = db.query(Script).limit(limit).all()
        chars = db.query(ScriptCharacter).limit(limit).all()
        return {
            "scripts": [{"id": s.id, "canonical_name": s.canonical_name, "reviewer_status": s.reviewer_status} for s in scripts],
            "sample_characters": [
                {
                    "id": c.id,
                    "canonical_character": c.canonical_character,
                    "transliteration": c.transliteration,
                    "reviewer_status": c.reviewer_status,
                }
                for c in chars
            ],
        }

    if tool_name == "lookup_1_64_symbol":
        nums = args.get("numeric_values") or []
        q = db.query(SymbolReferenceEntry).filter(SymbolReferenceEntry.is_current.is_(True))
        if nums:
            q = q.filter(SymbolReferenceEntry.numeric_value.in_([int(n) for n in nums[:64]]))
        rows = q.order_by(SymbolReferenceEntry.numeric_value.asc()).limit(64).all()
        return {
            "count": len(rows),
            "entries": [
                {
                    "numeric_value": e.numeric_value,
                    "human_transcription": e.human_transcription,
                    "phonetic_interpretation": e.phonetic_interpretation,
                    "mapping_status": e.mapping_status,
                    "version": e.version,
                }
                for e in rows
            ],
        }

    if tool_name == "query_numeric_phonetic_mappings":
        nums = args.get("numeric_values") or []
        approved_only = bool(args.get("approved_only", False))
        q = db.query(NumericPhoneticMapping).filter(NumericPhoneticMapping.review_status != "SUPERSEDED")
        if approved_only:
            q = q.filter(NumericPhoneticMapping.review_status == "APPROVED")
        if nums:
            q = q.filter(NumericPhoneticMapping.numeric_value.in_([int(n) for n in nums[:64]]))
        rows = q.order_by(NumericPhoneticMapping.numeric_value.asc()).limit(64).all()
        pu_ids = [r.phonetic_unit_id for r in rows if r.phonetic_unit_id]
        pus = {p.id: p for p in db.query(PhoneticUnit).filter(PhoneticUnit.id.in_(pu_ids)).all()} if pu_ids else {}
        return {
            "count": len(rows),
            "mappings": [
                {
                    "id": r.id,
                    "numeric_value": r.numeric_value,
                    "mapping_type": r.mapping_type,
                    "review_status": r.review_status,
                    "transliteration": r.transliteration,
                    "orthographic_representation": r.orthographic_representation,
                    "phonetic_ipa": pus[r.phonetic_unit_id].ipa_symbol if r.phonetic_unit_id in pus else None,
                    "applicable_context": r.applicable_context,
                }
                for r in rows
            ],
        }

    if tool_name == "query_passages":
        q_str = (args.get("query") or "").strip()
        limit = max(1, min(int(args.get("limit", 15)), 40))
        q = db.query(Passage)
        if q_str:
            like = f"%{q_str}%"
            q = q.filter(
                Passage.original_text.ilike(like)
                | Passage.normalized_text.ilike(like)
                | Passage.transliteration.ilike(like)
            )
        rows = q.limit(limit).all()
        src_ids = [r.source_id for r in rows if r.source_id]
        sources = {s.id: s for s in db.query(Source).filter(Source.id.in_(src_ids)).all()} if src_ids else {}
        return {
            "count": len(rows),
            "passages": [
                {
                    "id": r.id,
                    "original_text": _safe_str(r.original_text, 240),
                    "transliteration": _safe_str(r.transliteration, 200) or None,
                    "page_or_folio_start": r.page_or_folio_start,
                    "reviewer_status": r.reviewer_status,
                    "source_title": sources[r.source_id].title if r.source_id in sources else None,
                }
                for r in rows
            ],
        }

    if tool_name == "query_historical_claims":
        q_str = (args.get("query") or "").strip()
        limit = max(1, min(int(args.get("limit", 15)), 40))
        q = db.query(HistoricalClaim)
        if q_str:
            q = q.filter(HistoricalClaim.claim_text.ilike(f"%{q_str}%"))
        claims = q.limit(limit).all()
        cids = [c.id for c in claims]
        rels = (
            db.query(EvidenceRelationship).filter(EvidenceRelationship.claim_id.in_(cids)).all() if cids else []
        )
        return {
            "claims": [
                {
                    "id": c.id,
                    "claim_text": _safe_str(c.claim_text, 240),
                    "epistemic_category": c.epistemic_category,
                    "reviewer_status": c.reviewer_status,
                    "date_min": c.date_min,
                    "date_max": c.date_max,
                }
                for c in claims
            ],
            "evidence_relationships": [
                {"id": er.id, "claim_id": er.claim_id, "relationship_type": er.relationship_type}
                for er in rels[:30]
            ],
        }

    if tool_name == "query_knowledge_graph":
        repo = Stage4GraphRepository()
        wf_id = args.get("workflow_id")
        ex_id = args.get("matrix_exemplar_id")
        res: dict[str, Any] = {"bounded": True, "max_hops": max(1, min(int(args.get("max_hops", 2)), 3))}
        try:
            if wf_id:
                res["workflow_graph"] = repo.get_workflow_evidence_graph(str(wf_id), limit=50)
            if ex_id:
                rows, ms = repo._read(
                    """
                    MATCH (e:MatrixExemplar {id: $ex_id})
                    OPTIONAL MATCH (e)<-[:CONTAINS_MATRIX]-(p:ReferencePage)
                    OPTIONAL MATCH (e)-[:HAS_ANNOTATION]->(a:MatrixAnnotation)
                    RETURN e.id, e.layout_classification, p.pdf_page_index, count(DISTINCT a)
                    LIMIT 25
                    """,
                    {"ex_id": str(ex_id)},
                )
                res["exemplar_graph"] = {
                    "latency_ms": ms,
                    "matches": [
                        {
                            "exemplar_id": r[0],
                            "layout": r[1],
                            "pdf_page_index": r[2],
                            "annotation_count": r[3],
                        }
                        for r in rows
                    ],
                }
        except Exception as exc:  # noqa: BLE001
            res["graph_error"] = str(exc)
        return res

    if tool_name == "search_verified_memory":
        limit = max(1, min(int(args.get("limit", 10)), 25))
        q = db.query(KnowledgeMemoryItem).filter(KnowledgeMemoryItem.invalidated_at.is_(None))
        if args.get("matrix_version_id"):
            q = q.filter(KnowledgeMemoryItem.matrix_version_id == args["matrix_version_id"])
        if args.get("position_id"):
            q = q.filter(KnowledgeMemoryItem.position_id == args["position_id"])
        if args.get("bandha_version_id"):
            q = q.filter(KnowledgeMemoryItem.bandha_version_id == args["bandha_version_id"])
        rows = q.order_by(KnowledgeMemoryItem.created_at.desc()).limit(limit).all()
        return {
            "count": len(rows),
            "items": [
                {
                    "id": m.id,
                    "memory_type": m.memory_type,
                    "verification_status": m.verification_status,
                    "summary": _safe_str(m.summary, 280),
                    "workflow_id": m.workflow_id,
                    "hypothesis_id": m.hypothesis_id,
                    "evidence_hash": m.evidence_hash,
                }
                for m in rows
            ],
        }

    if tool_name == "search_poem_corpus":
        return search_poems(
            db,
            query=str(args.get("query") or ""),
            poem_document_id=args.get("poem_document_id"),
            include_raw_ocr=True,
            include_transliteration=True,
            include_translation=True,
            include_synthetic=bool(args.get("include_synthetic", False)),
            limit=max(1, min(int(args.get("limit", 12)), 25)),
        )

    if tool_name == "lookup_poem_verse":
        v = db.query(PoemVerse).filter(PoemVerse.id == args.get("verse_id")).first()
        if not v:
            return {"found": False}
        return {
            "found": True,
            "id": v.id,
            "pdf_page_index": v.pdf_page_index,
            "printed_page_number": v.printed_page_number,
            "verse_number": v.verse_number,
            "reviewer_status": v.reviewer_status,
            "raw_ocr_text": _safe_str(v.raw_ocr_text, 400),
            "reviewed_kannada_text": _safe_str(v.reviewed_kannada_text, 400),
            "transliteration": _safe_str(v.transliteration, 400),
        }

    if tool_name == "build_evidence_pack":
        pack, items = build_evidence_pack(
            db,
            workflow_id=str(args["workflow_id"]),
            query_text=str(args.get("query_text") or ""),
            matrix_exemplar_id=args.get("matrix_exemplar_id"),
            poem_document_id=args.get("poem_document_id"),
            max_items=max(1, min(int(args.get("max_items", 30)), 50)),
        )
        return {
            "evidence_pack_id": pack.id,
            "version": pack.version,
            "corpus_snapshot_hash": pack.corpus_snapshot_hash,
            "item_count": len(items),
        }

    if tool_name == "search_counter_evidence":
        limit = max(1, min(int(args.get("limit", 15)), 30))
        rels = (
            db.query(EvidenceRelationship, HistoricalClaim)
            .join(HistoricalClaim, EvidenceRelationship.claim_id == HistoricalClaim.id)
            .filter(EvidenceRelationship.relationship_type.in_(["CONTRADICTS", "QUALIFIES"]))
            .limit(limit)
            .all()
        )
        return {
            "count": len(rels),
            "counter_evidence": [
                {
                    "relationship_id": er.id,
                    "relationship_type": er.relationship_type,
                    "claim_id": c.id,
                    "claim_text": _safe_str(c.claim_text, 240),
                    "source_id": er.source_id,
                    "reviewer_status": c.reviewer_status,
                }
                for er, c in rels
            ],
        }

    raise ValueError(f"Unknown tool_name '{tool_name}'.")

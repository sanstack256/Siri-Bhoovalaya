"""Section 8 — Collection-Level Cross-Matrix Intelligence, Duplicate/Transform Detection,
Side-by-Side Comparison, and FalkorDB Graph Projection.

Never assumes visually or structurally similar matrices carry the same historical meaning.
Always stores separated dimension scores, supporting evidence, and explicit epistemic status.
Uses the existing FalkorDB primary graph (`siri_bhoovalaya`) — ZERO Neo4j.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import math
from typing import Any

from sqlalchemy.orm import Session

from siri_bhoovalaya.analysis import CHAKRA_ANALYSIS_ENGINE_VERSION
from siri_bhoovalaya.db.analysis_models import ChakraAnalysisRun, ChakraCrossMatrixLink
from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion
from siri_bhoovalaya.intelligence.graph.repository import IntelligenceGraphRepository
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)


def _eff(cell: MatrixCell) -> str | None:
    if cell.accepted_value is not None and str(cell.accepted_value).strip():
        return str(cell.accepted_value).strip()
    if cell.raw_ocr is not None and str(cell.raw_ocr).strip():
        return str(cell.raw_ocr).strip()
    return None


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return round(dot / (na * nb), 4) if (na > 0 and nb > 0) else 0.0


def _jaccard_set(a: set[Any], b: set[Any]) -> float:
    if not a and not b:
        return 0.0
    u = a | b
    return round(len(a & b) / len(u), 4) if u else 0.0


def _build_matrix_signature(
    matrix: Matrix,
    version: MatrixVersion,
    cells: list[MatrixCell],
    run: ChakraAnalysisRun | None,
) -> dict[str, Any]:
    """Build lightweight deterministic signature for fast O(N^2) collection comparison."""
    rows, cols = int(matrix.rows), int(matrix.columns)
    grid: dict[tuple[int, int], str] = {}
    val_hist: Counter[str] = Counter()
    perim_hist: Counter[str] = Counter()
    for c in cells:
        v = _eff(c)
        if v is not None:
            grid[(c.row_number, c.column_number)] = v
            val_hist[v] += 1
            if c.row_number in (1, rows) or c.column_number in (1, cols):
                perim_hist[v] += 1

    # Row & anti-diagonal 3-grams for shared sequence discovery
    trigrams: set[tuple[str, str, str]] = set()
    for r in range(1, rows + 1):
        for c in range(1, cols - 1):
            a, b, d = grid.get((r, c)), grid.get((r, c + 1)), grid.get((r, c + 2))
            if a and b and d and not (a == b == d):
                trigrams.add((a, b, d))
    for s in range(4, rows + cols):
        diag = [(r, s - r) for r in range(rows, 0, -1) if 1 <= s - r <= cols]
        for i in range(0, len(diag) - 2):
            a, b, d = grid.get(diag[i]), grid.get(diag[i + 1]), grid.get(diag[i + 2])
            if a and b and d and not (a == b == d):
                trigrams.add((a, b, d))

    tj = dict(version.transform_json or {})
    struct = dict(run.structural_json or {}) if run else {}
    sym = struct.get("symmetry_analysis") or {}
    sym_vec = [
        float((sym.get("horizontal_mirror") or {}).get("symmetry_ratio", 0.0)),
        float((sym.get("vertical_mirror") or {}).get("symmetry_ratio", 0.0)),
        float((sym.get("rotational_180") or {}).get("symmetry_ratio", 0.0)),
    ]
    trav = dict(run.traversal_json or {}) if run else {}
    mapping = dict(run.mapping_json or {}) if run else {}
    exec_methods = {t.get("method_id") for t in (trav.get("executed_traversals") or []) if t.get("method_id")}

    return {
        "matrix_id": matrix.id,
        "version_id": version.id,
        "matrix_type": matrix.matrix_type,
        "page_category": str(tj.get("page_category") or matrix.matrix_type or ""),
        "pdf_page": tj.get("source_pdf_page_index"),
        "printed_page": tj.get("printed_page"),
        "rows": rows,
        "cols": cols,
        "yellow_frame": bool(tj.get("yellow_frame_detected")),
        "chromatic_count": int(tj.get("chromatic_regions_count", 0) or 0),
        "diagonal_count": int(tj.get("diagonal_markings_count", 0) or 0),
        "content_sha256": run.matrix_content_sha256 if run else None,
        "grid": grid,
        "val_hist": val_hist,
        "perim_hist": perim_hist,
        "trigrams": trigrams,
        "sym_vec": sym_vec,
        "exec_methods": exec_methods,
        "mapping_coverage": float(mapping.get("mapping_coverage_ratio", 0.0)),
    }


def _check_grid_transforms(sig_a: dict[str, Any], sig_b: dict[str, Any]) -> tuple[str | None, float]:
    """Check exact/near-duplicate or geometric transform match between two same-size grids."""
    ra, ca = sig_a["rows"], sig_a["cols"]
    rb, cb = sig_b["rows"], sig_b["cols"]
    ga: dict[tuple[int, int], str] = sig_a["grid"]
    gb: dict[tuple[int, int], str] = sig_b["grid"]
    if len(ga) < 12 or len(gb) < 12:
        return None, 0.0

    transforms: list[tuple[str, Any]] = []
    if ra == rb and ca == cb:
        transforms.extend(
            [
                ("IDENTITY", lambda r, c: (r, c)),
                ("ROT_180", lambda r, c: (ra + 1 - r, ca + 1 - c)),
                ("MIRROR_H", lambda r, c: (r, ca + 1 - c)),
                ("MIRROR_V", lambda r, c: (ra + 1 - r, c)),
            ]
        )
    if ra == cb and ca == rb:
        transforms.extend(
            [
                ("TRANSPOSE", lambda r, c: (c, r)),
                ("ROT_90", lambda r, c: (c, ra + 1 - r)),
                ("ROT_270", lambda r, c: (ca + 1 - c, r)),
            ]
        )
    if not transforms:
        return None, 0.0

    best_name: str | None = None
    best_ratio = 0.0
    for name, fn in transforms:
        compared = 0
        matched = 0
        for (r, c), va in ga.items():
            vb = gb.get(fn(r, c))
            if vb is not None:
                compared += 1
                if va == vb:
                    matched += 1
        if compared >= max(10, int(min(len(ga), len(gb)) * 0.25)):
            ratio = matched / compared
            if ratio > best_ratio:
                best_ratio = ratio
                best_name = name
    return best_name, round(best_ratio, 4)


def _link_id(a_id: str, b_id: str) -> str:
    lo, hi = sorted([a_id, b_id])
    h = hashlib.sha256(f"{lo}::{hi}".encode("utf-8")).hexdigest()[:20]
    return f"cmlink:{h}"


def run_collection_cross_matrix_analysis(
    db: Session,
    *,
    project_to_falkordb: bool = True,
) -> dict[str, Any]:
    """Compare EVERY matrix in the collection against every other matrix, persist links,
    and optionally project all analyzed Chakras + cross-matrix relationships into FalkorDB.
    """
    matrices = db.query(Matrix).order_by(Matrix.created_at.asc()).all()
    eligible: list[tuple[Matrix, MatrixVersion, ChakraAnalysisRun | None]] = []
    for m in matrices:
        if "SYNTHETIC" in (m.matrix_type or "").upper() or "TEST" in (m.matrix_type or "").upper():
            continue
        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        if ver is None:
            continue
        run = (
            db.query(ChakraAnalysisRun)
            .filter(ChakraAnalysisRun.matrix_id == m.id, ChakraAnalysisRun.is_latest.is_(True))
            .first()
        )
        eligible.append((m, ver, run))

    sigs: list[dict[str, Any]] = []
    for m, ver, run in eligible:
        cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all()
        sigs.append(_build_matrix_signature(m, ver, cells, run))

    # Preserve existing human decisions on links!
    existing_links = {
        lk.id: lk for lk in db.query(ChakraCrossMatrixLink).all()
    }

    created_or_updated = 0
    duplicates_found = 0
    transformed_matches = 0
    top_links_preview: list[dict[str, Any]] = []
    active_link_ids: set[str] = set()

    for i in range(len(sigs)):
        for j in range(i + 1, len(sigs)):
            sa = sigs[i]
            sb = sigs[j]

            # 1. Structural similarity
            dim_sim = (
                1.0
                if (sa["rows"] == sb["rows"] and sa["cols"] == sb["cols"])
                else round(
                    1.0
                    - (abs(sa["rows"] - sb["rows"]) / max(sa["rows"], sb["rows"], 1) + abs(sa["cols"] - sb["cols"]) / max(sa["cols"], sb["cols"], 1))
                    / 2.0,
                    4,
                )
            )
            cat_match = 1.0 if sa["page_category"] == sb["page_category"] else 0.0
            yf_match = 1.0 if sa["yellow_frame"] == sb["yellow_frame"] else 0.0
            structural_sim = round(0.55 * dim_sim + 0.30 * cat_match + 0.15 * yf_match, 4)

            # 2. Value distribution & boundary similarity
            dist_sim = _cosine_counter(sa["val_hist"], sb["val_hist"])
            boundary_sim = _cosine_counter(sa["perim_hist"], sb["perim_hist"])

            # 3. Shared sequence similarity (3-grams)
            shared_trigrams = sa["trigrams"] & sb["trigrams"]
            seq_sim = _jaccard_set(sa["trigrams"], sb["trigrams"])

            # 4. Geometric/symmetry & annotation similarity
            va, vb = sa["sym_vec"], sb["sym_vec"]
            sym_diff = sum(abs(x - y) for x, y in zip(va, vb, strict=True)) / 3.0
            geom_sim = round(max(0.0, 1.0 - sym_diff), 4)
            ann_sim = round(
                1.0
                - min(
                    1.0,
                    (abs(sa["chromatic_count"] - sb["chromatic_count"]) + abs(sa["diagonal_count"] - sb["diagonal_count"]))
                    / max(10.0, float(sa["chromatic_count"] + sb["chromatic_count"] + sa["diagonal_count"] + sb["diagonal_count"] + 1)),
                ),
                4,
            )

            # 5. Traversal & mapping profile similarity
            trav_sim = _jaccard_set(sa["exec_methods"], sb["exec_methods"])
            map_sim = round(max(0.0, 1.0 - abs(sa["mapping_coverage"] - sb["mapping_coverage"])), 4)

            # 6. Duplicate / geometric transform check
            exact_sha_dup = bool(
                sa["content_sha256"]
                and sb["content_sha256"]
                and sa["content_sha256"] == sb["content_sha256"]
                and len(sa["grid"]) >= 12
            )
            t_name, t_ratio = _check_grid_transforms(sa, sb)
            is_dup = exact_sha_dup or (t_name == "IDENTITY" and t_ratio >= 0.85)
            is_transformed = (not is_dup) and (t_name is not None and t_name != "IDENTITY" and t_ratio >= 0.72)

            composite = round(
                0.24 * structural_sim
                + 0.24 * dist_sim
                + 0.16 * seq_sim
                + 0.12 * boundary_sim
                + 0.10 * geom_sim
                + 0.08 * trav_sim
                + 0.06 * map_sim,
                4,
            )

            # Persist only genuinely informative links (avoid O(N^2) noise flood while capturing every real match!)
            is_notable = (
                is_dup
                or is_transformed
                or len(shared_trigrams) >= 3
                or (dist_sim >= 0.78 and structural_sim >= 0.80)
                or composite >= 0.68
            )
            if not is_notable:
                continue

            if is_dup:
                rel_type = "EXACT_DUPLICATE"
                duplicates_found += 1
            elif is_transformed:
                rel_type = "TRANSFORMED_MATCH"
                transformed_matches += 1
            elif len(shared_trigrams) >= 3 and seq_sim >= 0.04:
                rel_type = "SHARED_NUMERICAL_SEQUENCE"
            elif dist_sim >= 0.80:
                rel_type = "DISTRIBUTION_SIMILARITY"
            elif structural_sim >= 0.90 and ann_sim >= 0.75:
                rel_type = "STRUCTURAL_SIMILARITY"
            else:
                rel_type = "SHARED_TRAVERSAL_AND_MAPPING_PROFILE"

            dims = {
                "structural": structural_sim,
                "distribution": dist_sim,
                "shared_sequence": seq_sim,
                "boundary_pattern": boundary_sim,
                "geometric_symmetry": geom_sim,
                "annotation_profile": ann_sim,
                "traversal_behaviour": trav_sim,
                "mapping_profile": map_sim,
                "grid_transform_match_ratio": t_ratio,
            }
            evidence = {
                "source_pdf_page": sa["pdf_page"],
                "target_pdf_page": sb["pdf_page"],
                "source_dim": f"{sa['rows']}x{sa['cols']}",
                "target_dim": f"{sb['rows']}x{sb['cols']}",
                "source_category": sa["page_category"],
                "target_category": sb["page_category"],
                "shared_trigram_count": len(shared_trigrams),
                "sample_shared_trigrams": [list(t) for t in sorted(shared_trigrams)[:8]],
                "transform_detected": t_name,
                "transform_match_ratio": t_ratio,
                "exact_content_sha_match": exact_sha_dup,
            }
            explanation = (
                f"PDF p.{sa['pdf_page']} ({sa['matrix_type']}, {sa['rows']}×{sa['cols']}) ↔ "
                f"PDF p.{sb['pdf_page']} ({sb['matrix_type']}, {sb['rows']}×{sb['cols']}): "
                f"{rel_type.lower().replace('_', ' ')} — structural={structural_sim:.2f}, "
                f"distribution={dist_sim:.2f}, shared_trigrams={len(shared_trigrams)}, "
                f"transform={t_name or 'NONE'} ({t_ratio:.2f}). "
                f"Structural/distribution resemblance does NOT imply identical historical meaning."
            )

            lid = _link_id(sa["matrix_id"], sb["matrix_id"])
            active_link_ids.add(lid)
            lo_s, hi_s = (sa, sb) if sa["matrix_id"] <= sb["matrix_id"] else (sb, sa)
            existing = existing_links.get(lid)
            if existing is not None:
                # Preserve researcher APPROVED/REJECTED status!
                existing.source_version_id = lo_s["version_id"]
                existing.target_version_id = hi_s["version_id"]
                existing.relationship_type = rel_type
                existing.dimensions_json = dims
                existing.composite_score = composite
                existing.confidence = round(min(0.98, max(composite, t_ratio if is_dup else 0.0)), 4)
                existing.is_duplicate_candidate = is_dup or is_transformed
                existing.transform_label = t_name if (is_dup or is_transformed) else None
                existing.evidence_json = evidence
                existing.explanation = explanation
                existing.algorithm_version = CHAKRA_ANALYSIS_ENGINE_VERSION
            else:
                db.add(
                    ChakraCrossMatrixLink(
                        id=lid,
                        source_matrix_id=lo_s["matrix_id"],
                        source_version_id=lo_s["version_id"],
                        target_matrix_id=hi_s["matrix_id"],
                        target_version_id=hi_s["version_id"],
                        relationship_type=rel_type,
                        dimensions_json=dims,
                        composite_score=composite,
                        confidence=round(min(0.98, max(composite, t_ratio if is_dup else 0.0)), 4),
                        is_duplicate_candidate=is_dup or is_transformed,
                        transform_label=t_name if (is_dup or is_transformed) else None,
                        evidence_json=evidence,
                        explanation=explanation,
                        review_status="CANDIDATE",
                        algorithm_version=CHAKRA_ANALYSIS_ENGINE_VERSION,
                    )
                )
            created_or_updated += 1
            if len(top_links_preview) < 12:
                top_links_preview.append(
                    {
                        "id": lid,
                        "source_matrix_id": lo_s["matrix_id"],
                        "target_matrix_id": hi_s["matrix_id"],
                        "relationship_type": rel_type,
                        "composite_score": composite,
                        "is_duplicate_candidate": is_dup or is_transformed,
                    }
                )

    # Remove stale unreviewed candidate links that no longer qualify (preserving researcher APPROVED/REJECTED decisions!)
    for lid, lk in existing_links.items():
        if lid not in active_link_ids and lk.review_status == "CANDIDATE":
            db.delete(lk)
    db.commit()

    falkor_nodes = 0
    falkor_edges = 0
    if project_to_falkordb:
        try:
            repo = IntelligenceGraphRepository()
            for m, ver, run in eligible:
                tj = dict(ver.transform_json or {})
                p_idx = tj.get("source_pdf_page_index")
                c_node_id = f"chakra:{m.id}"
                repo.upsert_node(
                    label="Chakra",
                    node_id=c_node_id,
                    name=f"PDF p.{p_idx} · {m.matrix_type} ({m.rows}×{m.columns})" if p_idx else f"{m.matrix_type} ({m.rows}×{m.columns})",
                    cluster="chakra_collection",
                    chakra_id=c_node_id,
                    verification_status=m.status,
                    metadata={
                        "matrix_id": m.id,
                        "matrix_type": m.matrix_type,
                        "rows": m.rows,
                        "columns": m.columns,
                        "pdf_page_index": p_idx,
                        "printed_page": tj.get("printed_page"),
                        "analysis_status": run.status if run else "AWAITING_ANALYSIS",
                    },
                )
                falkor_nodes += 1

            # Project top cross-matrix links (excluding REJECTED) cleanly into FalkorDB
            all_links = (
                db.query(ChakraCrossMatrixLink)
                .filter(ChakraCrossMatrixLink.review_status != "REJECTED")
                .order_by(ChakraCrossMatrixLink.composite_score.desc())
                .limit(220)
                .all()
            )
            for lk in all_links:
                fg_rel = (
                    "NUMERICALLY_SIMILAR_TO"
                    if lk.relationship_type in ("EXACT_DUPLICATE", "TRANSFORMED_MATCH", "SHARED_NUMERICAL_SEQUENCE", "DISTRIBUTION_SIMILARITY")
                    else "SHARES_PATTERN_WITH"
                )
                repo.upsert_relationship(
                    edge_id=f"e:cmlink:{lk.id}",
                    source_id=f"chakra:{lk.source_matrix_id}",
                    target_id=f"chakra:{lk.target_matrix_id}",
                    rel_type=fg_rel,
                    edge_category="ACCEPTED" if lk.review_status == "APPROVED" else "CANDIDATE",
                    verification_status=lk.review_status,
                    score=lk.composite_score,
                    dimensions=lk.dimensions_json or {},
                    explanation=lk.explanation,
                    discovery_id=lk.id,
                    discovery_method=lk.relationship_type,
                    algorithm_version=lk.algorithm_version,
                )
                falkor_edges += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("collection_falkordb_projection_warning", error=str(exc))

    return {
        "matrices_compared": len(sigs),
        "pairs_evaluated": len(sigs) * (len(sigs) - 1) // 2,
        "links_persisted": created_or_updated,
        "exact_duplicates_detected": duplicates_found,
        "transformed_matches_detected": transformed_matches,
        "falkordb_chakras_projected": falkor_nodes,
        "falkordb_links_projected": falkor_edges,
    }


def compare_matrices_side_by_side(db: Session, matrix_ids: list[str]) -> dict[str, Any]:
    """Compare two or more matrices side-by-side with cell diff, shared sequences, and analysis delta."""
    clean_ids = list(dict.fromkeys([mid.strip() for mid in matrix_ids if mid and mid.strip()]))
    if len(clean_ids) < 2:
        raise ValueError("Provide at least 2 distinct matrix_ids for side-by-side comparison.")

    items: list[dict[str, Any]] = []
    sigs: list[dict[str, Any]] = []
    for mid in clean_ids[:4]:
        m = db.query(Matrix).filter(Matrix.id == mid).first()
        if m is None:
            raise LookupError(f"Matrix '{mid}' not found.")
        ver = (
            db.query(MatrixVersion)
            .filter(MatrixVersion.matrix_id == m.id, MatrixVersion.version_number == m.active_version)
            .first()
        )
        if ver is None:
            raise LookupError(f"Active version for matrix '{mid}' not found.")
        cells = db.query(MatrixCell).filter(MatrixCell.matrix_version_id == ver.id).all()
        run = (
            db.query(ChakraAnalysisRun)
            .filter(ChakraAnalysisRun.matrix_id == m.id, ChakraAnalysisRun.is_latest.is_(True))
            .first()
        )
        sig = _build_matrix_signature(m, ver, cells, run)
        sigs.append(sig)
        tj = dict(ver.transform_json or {})
        items.append(
            {
                "matrix_id": m.id,
                "matrix_type": m.matrix_type,
                "status": m.status,
                "rows": m.rows,
                "columns": m.columns,
                "active_version": m.active_version,
                "pdf_page_index": tj.get("source_pdf_page_index"),
                "printed_page": tj.get("printed_page"),
                "page_category": tj.get("page_category") or m.matrix_type,
                "populated_cells": len(sig["grid"]),
                "expected_cells": m.rows * m.columns,
                "top_values": [{"value": v, "count": cnt} for v, cnt in sig["val_hist"].most_common(8)],
                "analysis_status": run.status if run else "AWAITING_ANALYSIS",
                "mapping_coverage": sig["mapping_coverage"],
                "applicable_bandhas": sorted(sig["exec_methods"]),
                "confidence_score": (run.confidence_json or {}).get("overall_score") if run else None,
            }
        )

    # Pairwise comparisons
    pairwise: list[dict[str, Any]] = []
    for i in range(len(sigs)):
        for j in range(i + 1, len(sigs)):
            sa, sb = sigs[i], sigs[j]
            t_name, t_ratio = _check_grid_transforms(sa, sb)
            shared_tri = sorted(sa["trigrams"] & sb["trigrams"])
            same_dim = sa["rows"] == sb["rows"] and sa["cols"] == sb["cols"]
            matching_coords = 0
            differing_coords = 0
            sample_diffs: list[dict[str, Any]] = []
            if same_dim:
                for r in range(1, sa["rows"] + 1):
                    for c in range(1, sa["cols"] + 1):
                        va = sa["grid"].get((r, c))
                        vb = sb["grid"].get((r, c))
                        if va is None and vb is None:
                            continue
                        if va == vb:
                            matching_coords += 1
                        else:
                            differing_coords += 1
                            if len(sample_diffs) < 25:
                                sample_diffs.append({"row": r, "col": c, "value_a": va, "value_b": vb})
            pairwise.append(
                {
                    "matrix_a_id": sa["matrix_id"],
                    "matrix_b_id": sb["matrix_id"],
                    "same_dimensions": same_dim,
                    "distribution_cosine": _cosine_counter(sa["val_hist"], sb["val_hist"]),
                    "boundary_cosine": _cosine_counter(sa["perim_hist"], sb["perim_hist"]),
                    "shared_trigrams_count": len(shared_tri),
                    "sample_shared_trigrams": [list(t) for t in shared_tri[:12]],
                    "best_grid_transform": t_name,
                    "transform_match_ratio": t_ratio,
                    "direct_cell_matches": matching_coords,
                    "direct_cell_differences": differing_coords,
                    "sample_cell_diffs": sample_diffs,
                }
            )

    return {"matrices": items, "pairwise_comparisons": pairwise}

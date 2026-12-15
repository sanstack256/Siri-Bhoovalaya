"""Stage 3.4 — Deterministic Pattern Intelligence across ANY matrix.

Detects repeated values, repeated row/column/diagonal sequences, local clusters,
boundary patterns, symmetrical arrangements, and unusual cell concentrations.
Never labels a detected pattern as a decoding rule unless source evidence supports it.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from typing import Any

from siri_bhoovalaya.db.models import Matrix, MatrixCell, MatrixVersion


def _pat_id(matrix_id: str, ver_id: str, ptype: str, key_obj: Any) -> str:
    h = hashlib.sha256(
        json.dumps([matrix_id, ver_id, ptype, key_obj], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]
    return f"cpat:{ptype.lower()[:16]}:{h}"


def _eff(cell: MatrixCell) -> str | None:
    if cell.accepted_value is not None and str(cell.accepted_value).strip():
        return str(cell.accepted_value).strip()
    if cell.raw_ocr is not None and str(cell.raw_ocr).strip():
        return str(cell.raw_ocr).strip()
    return None


def detect_matrix_patterns(
    *,
    matrix: Matrix,
    version: MatrixVersion,
    cells: list[MatrixCell],
    structural: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run deterministic pattern mining over one matrix version.

    Returns (list of persistable pattern dicts, summary dict).
    """
    rows = int(matrix.rows)
    cols = int(matrix.columns)
    val_map: dict[tuple[int, int], str | None] = {(c.row_number, c.column_number): _eff(c) for c in cells}

    populated_items = [(pt, v) for pt, v in val_map.items() if v is not None]
    val_freq = Counter(v for _, v in populated_items)
    coords_by_val: dict[str, list[dict[str, int]]] = defaultdict(list)
    for (r, c), v in sorted(populated_items):
        coords_by_val[v].append({"row": r, "col": c})

    patterns: list[dict[str, Any]] = []

    # 1. Dominant repeated values / unusual concentrations (top 5 most frequent symbols)
    total_pop = max(1, len(populated_items))
    for val, cnt in val_freq.most_common(5):
        if cnt < 4:
            continue
        share = cnt / total_pop
        patterns.append(
            {
                "id": _pat_id(matrix.id, version.id, "REPEATED_VALUE", val),
                "pattern_type": "REPEATED_VALUE_CONCENTRATION",
                "title": f"High-frequency symbol '{val}' ({cnt} occurrences, {share * 100:.1f}%)",
                "coordinates": coords_by_val[val][:120],
                "detection_method": "deterministic_frequency_distribution",
                "supporting_observations": {
                    "value": val,
                    "count": cnt,
                    "share_of_populated": round(share, 4),
                    "total_populated_cells": len(populated_items),
                },
                "confidence": round(min(0.98, 0.55 + share * 2.5), 4),
                "alternative_explanations": [
                    "Natural phoneme/vowel frequency in Kannada/Sanskrit/Prakrit (e.g., #1 = ಅ occurs frequently).",
                    "OCR confusion collapsing visually similar glyphs if cells are still UNREVIEWED.",
                ],
                "review_status": "UNREVIEWED",
            }
        )

    # 2. Repeated contiguous sequences (length 3..5) across rows, columns, and SW->NE anti-diagonals
    def _mine_axis_ngrams(axis_name: str, lines: list[list[tuple[int, int]]], n_len: int = 3) -> None:
        occ: dict[tuple[str, ...], list[list[dict[str, int]]]] = defaultdict(list)
        for line in lines:
            for i in range(0, len(line) - n_len + 1):
                seg = line[i : i + n_len]
                vals = tuple(val_map.get(pt) for pt in seg)
                if any(v is None for v in vals):
                    continue
                # Skip trivial constant runs like ('1','1','1') here; they are caught in local cluster mining
                if len(set(vals)) == 1:
                    continue
                occ[vals].append([{"row": r, "col": c} for r, c in seg])  # type: ignore[arg-type]
        ranked = sorted(
            [(seq, spans) for seq, spans in occ.items() if len(spans) >= 2],
            key=lambda x: (-len(x[1]), x[0]),
        )[:4]
        for seq, spans in ranked:
            flat_coords = [pt for sp in spans[:15] for pt in sp]
            patterns.append(
                {
                    "id": _pat_id(matrix.id, version.id, f"{axis_name}_SEQ", list(seq)),
                    "pattern_type": f"REPEATED_{axis_name}_SEQUENCE",
                    "title": f"Repeated {n_len}-cell {axis_name.lower()} sequence [{' → '.join(seq)}] ({len(spans)}×)",
                    "coordinates": flat_coords,
                    "detection_method": f"deterministic_{axis_name.lower()}_ngram_{n_len}",
                    "supporting_observations": {
                        "sequence": list(seq),
                        "length": n_len,
                        "occurrence_count": len(spans),
                        "spans": spans[:10],
                    },
                    "confidence": round(min(0.95, 0.50 + 0.10 * min(len(spans), 4)), 4),
                    "alternative_explanations": [
                        "Recurring syllable/morpheme motif across adjacent verses or parallel lines.",
                        "Coincidental trigram overlap from high-frequency vowels/consonants (not automatically a traversal rule).",
                    ],
                    "review_status": "UNREVIEWED",
                }
            )

    row_lines = [[(r, c) for c in range(1, cols + 1)] for r in range(1, rows + 1)]
    col_lines = [[(r, c) for r in range(1, rows + 1)] for c in range(1, cols + 1)]
    anti_diag_lines: list[list[tuple[int, int]]] = []
    for s in range(2, rows + cols + 1):
        diag = [(r, s - r) for r in range(rows, 0, -1) if 1 <= s - r <= cols]
        if len(diag) >= 4:
            anti_diag_lines.append(diag)

    _mine_axis_ngrams("ROW", row_lines, n_len=3)
    _mine_axis_ngrams("COLUMN", col_lines, n_len=3)
    _mine_axis_ngrams("DIAGONAL", anti_diag_lines, n_len=3)

    # 3. Local identical-value clusters (2×2 blocks or adjacent 3+ runs)
    cluster_coords: list[dict[str, int]] = []
    cluster_samples: list[dict[str, Any]] = []
    for r in range(1, rows):
        for c in range(1, cols):
            v = val_map.get((r, c))
            if v is None:
                continue
            block = [(r, c), (r, c + 1), (r + 1, c), (r + 1, c + 1)]
            same = [pt for pt in block if val_map.get(pt) == v]
            if len(same) >= 3:
                for pt in same:
                    cluster_coords.append({"row": pt[0], "col": pt[1]})
                if len(cluster_samples) < 8:
                    cluster_samples.append({"value": v, "origin": {"row": r, "col": c}, "match_count_in_2x2": len(same)})
    if cluster_samples:
        # Deduplicate coords cleanly
        uniq = list({(p["row"], p["col"]): p for p in cluster_coords}.values())
        patterns.append(
            {
                "id": _pat_id(matrix.id, version.id, "LOCAL_CLUSTER", len(uniq)),
                "pattern_type": "LOCAL_VALUE_CLUSTERS",
                "title": f"Local 2×2 value clusters ({len(cluster_samples)} regions, {len(uniq)} cells)",
                "coordinates": uniq[:120],
                "detection_method": "deterministic_2x2_neighborhood_clustering",
                "supporting_observations": {"sample_clusters": cluster_samples, "total_clustered_cells": len(uniq)},
                "confidence": 0.72,
                "alternative_explanations": [
                    "Dense repetition of common vowel/consonant numbers (e.g. #1) across intersecting diagonal words.",
                    "Possible repeated OCR artifact on low-contrast patches.",
                ],
                "review_status": "UNREVIEWED",
            }
        )

    # 4. Boundary pattern analysis (perimeter dominant values & boundary-vs-interior skew)
    perimeter_pts = [(r, c) for r in range(1, rows + 1) for c in range(1, cols + 1) if r in (1, rows) or c in (1, cols)]
    perim_vals = [val_map[pt] for pt in perimeter_pts if val_map.get(pt) is not None]
    perim_freq = Counter(perim_vals)
    if perim_vals:
        top_p = perim_freq.most_common(5)
        patterns.append(
            {
                "id": _pat_id(matrix.id, version.id, "BOUNDARY_DIST", [x[0] for x in top_p]),
                "pattern_type": "BOUNDARY_PATTERN",
                "title": f"Perimeter distribution ({len(perim_vals)}/{len(perimeter_pts)} cells; top '{top_p[0][0]}' ×{top_p[0][1]})",
                "coordinates": [{"row": r, "col": c} for r, c in perimeter_pts if val_map.get((r, c)) == top_p[0][0]][:80],
                "detection_method": "deterministic_perimeter_ring_analysis",
                "supporting_observations": {
                    "perimeter_populated": len(perim_vals),
                    "perimeter_total": len(perimeter_pts),
                    "top_perimeter_values": [{"value": v, "count": cnt} for v, cnt in top_p],
                },
                "confidence": 0.80,
                "alternative_explanations": [
                    "Toroidal wrap-around boundaries in Siri Bhoovalaya carry ordinary verse symbols alongside external coloured boundary markers.",
                ],
                "review_status": "UNREVIEWED",
            }
        )

    # 5. Symmetry / Asymmetry observation pattern
    sym = structural.get("symmetry_analysis") or {}
    rot_ratio = float((sym.get("rotational_180") or {}).get("symmetry_ratio", 0.0))
    h_ratio = float((sym.get("horizontal_mirror") or {}).get("symmetry_ratio", 0.0))
    v_ratio = float((sym.get("vertical_mirror") or {}).get("symmetry_ratio", 0.0))
    best_sym = max(rot_ratio, h_ratio, v_ratio)
    sym_label = "SYMMETRICAL_TENDENCY" if best_sym >= 0.35 else "ASYMMETRICAL_TEXT_DISTRIBUTION"
    patterns.append(
        {
            "id": _pat_id(matrix.id, version.id, sym_label, [round(h_ratio, 3), round(v_ratio, 3), round(rot_ratio, 3)]),
            "pattern_type": sym_label,
            "title": (
                f"Notable geometric symmetry (max ratio {best_sym:.2f})"
                if best_sym >= 0.35
                else f"Asymmetrical symbol layout (H={h_ratio:.2f}, V={v_ratio:.2f}, R180={rot_ratio:.2f})"
            ),
            "coordinates": [],
            "detection_method": "deterministic_4fold_symmetry_audit",
            "supporting_observations": sym,
            "confidence": 0.90,
            "alternative_explanations": [
                "Natural textual encoding in Siri Bhoovalaya is typically asymmetrical; accidental pair matches come from high-frequency vowels (#1)."
            ],
            "review_status": "UNREVIEWED",
        }
    )

    # 6. Numeric 1–64 distribution stats
    num_vals = [int(v) for _, v in populated_items if v.isdigit()]
    in_domain = [n for n in num_vals if 1 <= n <= 64]
    out_domain = [n for n in num_vals if not (1 <= n <= 64)]

    summary = {
        "total_patterns_detected": len(patterns),
        "pattern_type_counts": dict(Counter(p["pattern_type"] for p in patterns)),
        "distinct_values_count": len(val_freq),
        "top_10_values": [{"value": v, "count": cnt} for v, cnt in val_freq.most_common(10)],
        "numeric_distribution": {
            "total_integer_cells": len(num_vals),
            "in_1_64_domain_count": len(in_domain),
            "out_of_domain_count": len(out_domain),
            "distinct_1_64_symbols_present": len(set(in_domain)),
            "min_value": min(num_vals) if num_vals else None,
            "max_value": max(num_vals) if num_vals else None,
        },
        "epistemic_note": "Detected patterns are statistical/structural observations only and are NOT promoted to decoding rules without documented source evidence.",
    }
    return patterns, summary

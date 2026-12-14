"""Cross-Bandha Intelligence Engine — deterministic geometric, directional, numerical & structural comparison.

Strictly separates mathematical traversal/path similarity from linguistic similarity.
Never assumes two Bandhas are equivalent merely because resulting text overlaps.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from siri_bhoovalaya.intelligence import INTELLIGENCE_ALGORITHM_VERSION
from siri_bhoovalaya.intelligence.provenance.tracker import make_discovery_id
from siri_bhoovalaya.intelligence.scoring.metrics import (
    compute_weighted_rank,
    jaccard_similarity,
    longest_common_contiguous_subsequences,
    ngram_dice_similarity,
    normalized_lcs_ratio,
    relative_delta_sequence,
)


@dataclass
class BandhaTraversalProfile:
    """Verified mathematical execution profile of a documented Bandha on a specific Chakra."""

    profile_id: str
    bandha_id: str
    bandha_name: str
    puta_id: str
    chakra_id: str
    matrix_version_id: str
    direction: str
    start_coord: tuple[int, int]
    end_coord: tuple[int, int]
    rows: int
    cols: int
    coords: list[tuple[int, int]]
    numeric_sequence: list[int]
    direction_transitions: list[str]
    edge_types: list[str]
    boundary_hits: int
    toroidal_wraps: int
    arrow_transitions: int
    submatrix_blocks: list[str]
    source_provenance: str


def _navamanka_block_id(row: int, col: int) -> str:
    br = (row - 1) // 9 + 1
    bc = (col - 1) // 9 + 1
    return f"B{br}_{bc}"


def build_bandha_profile(
    *,
    profile_id: str,
    bandha_id: str,
    bandha_name: str,
    puta_id: str,
    chakra_id: str,
    matrix_version_id: str,
    direction: str,
    directed_steps: list[dict[str, Any]],
    numeric_grid: dict[tuple[int, int], list[int]],
    rows: int,
    cols: int,
    source_provenance: str,
) -> BandhaTraversalProfile:
    coords = [(int(s["row"]), int(s["col"])) for s in directed_steps]
    nums: list[int] = []
    for pt in coords:
        nums.extend(numeric_grid.get(pt, []))

    deltas = relative_delta_sequence(coords, rows=rows, cols=cols)
    dir_tokens = [f"{dr:+d},{dc:+d}" for dr, dc in deltas]
    edge_types = [str(s.get("edge_type_from_prev") or "STEP") for s in directed_steps[1:]]
    boundary_hits = sum(1 for r, c in coords if r in (1, rows) or c in (1, cols))
    toroidal_wraps = sum(1 for s in directed_steps if s.get("is_toroidal_wrap"))
    arrow_transitions = sum(1 for s in directed_steps if s.get("is_arrow_transition"))
    blocks = sorted({_navamanka_block_id(r, c) for r, c in coords}) if rows == 27 and cols == 27 else []

    return BandhaTraversalProfile(
        profile_id=profile_id,
        bandha_id=bandha_id,
        bandha_name=bandha_name,
        puta_id=puta_id,
        chakra_id=chakra_id,
        matrix_version_id=matrix_version_id,
        direction=direction,
        start_coord=coords[0] if coords else (1, 1),
        end_coord=coords[-1] if coords else (1, 1),
        rows=rows,
        cols=cols,
        coords=coords,
        numeric_sequence=nums,
        direction_transitions=dir_tokens,
        edge_types=edge_types,
        boundary_hits=boundary_hits,
        toroidal_wraps=toroidal_wraps,
        arrow_transitions=arrow_transitions,
        submatrix_blocks=blocks,
        source_provenance=source_provenance,
    )


def summarize_bandha_geometry(profile: BandhaTraversalProfile) -> dict[str, Any]:
    """Summarize the 10 required Bandha structural properties for a profile."""
    dir_counts = dict(Counter(profile.direction_transitions).most_common(6))
    num_counts = Counter(profile.numeric_sequence)
    # Detect internal repeated 4-element numerical subsequences within the Bandha itself
    repeated_internal: list[dict[str, Any]] = []
    seen_ngrams: dict[tuple[int, ...], list[int]] = {}
    seq = profile.numeric_sequence
    for i in range(max(0, len(seq) - 3)):
        gram = tuple(seq[i : i + 4])
        seen_ngrams.setdefault(gram, []).append(i)
    for gram, positions in sorted(seen_ngrams.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(positions) >= 2:
            repeated_internal.append({"subsequence": list(gram), "occurrences": len(positions), "positions": positions[:8]})
            if len(repeated_internal) >= 6:
                break

    # Check horizontal / vertical / diagonal coordinate symmetry ratio
    coord_set = set(profile.coords)
    sym_center = sum(
        1 for (r, c) in coord_set if (profile.rows + 1 - r, profile.cols + 1 - c) in coord_set
    ) / max(1, len(coord_set))
    sym_transpose = sum(1 for (r, c) in coord_set if (c, r) in coord_set) / max(1, len(coord_set))

    return {
        "profile_id": profile.profile_id,
        "bandha_id": profile.bandha_id,
        "bandha_name": profile.bandha_name,
        "chakra_id": profile.chakra_id,
        "puta_id": profile.puta_id,
        "direction": profile.direction,
        "start_position": {"row": profile.start_coord[0], "col": profile.start_coord[1]},
        "end_position": {"row": profile.end_coord[0], "col": profile.end_coord[1]},
        "path_length": len(profile.coords),
        "unique_cells": len(coord_set),
        "boundary_interactions": profile.boundary_hits,
        "toroidal_wraps": profile.toroidal_wraps,
        "arrow_transitions": profile.arrow_transitions,
        "dominant_direction_deltas": dir_counts,
        "submatrix_blocks_touched": profile.submatrix_blocks,
        "symmetry": {
            "central_inversion_ratio": round(sym_center, 4),
            "diagonal_transpose_ratio": round(sym_transpose, 4),
        },
        "top_repeated_4grams": repeated_internal,
        "distinct_numeric_symbols": len(num_counts),
        "source_provenance": profile.source_provenance,
    }


def compare_bandha_profiles(
    a: BandhaTraversalProfile,
    b: BandhaTraversalProfile,
    *,
    source_content_hash: str,
) -> dict[str, Any]:
    """Compare two Bandha traversal profiles across path, direction, geometry, numerical & subsequence dimensions."""
    # A. Path similarity (shared coordinates + ordered coordinate bigram overlap)
    coord_jaccard = jaccard_similarity(a.coords, b.coords)
    coord_order_sim = ngram_dice_similarity(a.coords, b.coords, n=2)
    path_sim = round(0.5 * coord_jaccard + 0.5 * coord_order_sim, 4)

    # Check exact subpath containment (e.g. Shreni Bandha line inside Chakra Bandha!)
    shared_coord_subpaths = longest_common_contiguous_subsequences(a.coords, b.coords, min_len=3, max_results=6)
    max_shared_coord_len = shared_coord_subpaths[0]["length"] if shared_coord_subpaths else 0
    shorter_len = max(1, min(len(a.coords), len(b.coords)))
    containment_ratio = round(max_shared_coord_len / shorter_len, 4)

    # B. Direction similarity (step-vector n-gram overlap & transition distribution cosine-like Dice)
    dir_sim = ngram_dice_similarity(a.direction_transitions, b.direction_transitions, n=3)

    # E. Structural / translation-invariant geometric similarity (same delta motif even at different start coords!)
    delta_a = relative_delta_sequence(a.coords, rows=a.rows, cols=a.cols)
    delta_b = relative_delta_sequence(b.coords, rows=b.rows, cols=b.cols)
    delta_lcs = normalized_lcs_ratio(delta_a, delta_b, max_window=160)
    shared_regions = sorted(set(a.submatrix_blocks) & set(b.submatrix_blocks))
    region_sim = jaccard_similarity(a.submatrix_blocks, b.submatrix_blocks)
    geometric_sim = round(0.65 * delta_lcs + 0.35 * region_sim, 4)

    # C. Numerical sequence similarity (order-preserving 3-gram Dice + non-contiguous LCS)
    num_3gram = ngram_dice_similarity(a.numeric_sequence, b.numeric_sequence, n=3)
    num_lcs = normalized_lcs_ratio(a.numeric_sequence, b.numeric_sequence, max_window=160)
    numerical_sim = round(0.55 * num_3gram + 0.45 * num_lcs, 4)

    # D. Subsequence similarity (contiguous matching numerical patterns of len >= 3)
    matching_num_subseqs = longest_common_contiguous_subsequences(
        a.numeric_sequence, b.numeric_sequence, min_len=3, max_results=8
    )
    covered_num_len = sum(m["length"] for m in matching_num_subseqs[:3])
    subseq_sim = round(min(1.0, covered_num_len / max(1, min(len(a.numeric_sequence), len(b.numeric_sequence)))), 4)

    dimensions = {
        "path": path_sim,
        "direction": dir_sim,
        "geometric": geometric_sim,
        "numerical": numerical_sim,
        "subsequence": subseq_sim,
        "subpath_containment": containment_ratio,
    }
    composite = compute_weighted_rank(dimensions, "bandha_mathematical_v1")

    # Classify algorithmic relationship truthfully
    if a.coords == b.coords:
        algo_rel = "IDENTICAL_TRAVERSAL_PATH"
    elif containment_ratio >= 0.99 and len(a.coords) != len(b.coords):
        algo_rel = "EXACT_SUBPATH_CONTAINMENT"
    elif a.bandha_id == b.bandha_id and a.direction != b.direction and set(a.coords) == set(b.coords):
        algo_rel = "SAME_BANDHA_DIRECTIONAL_TRANSFORM"
    elif dir_sim >= 0.70 and coord_jaccard < 0.50:
        algo_rel = "SHARED_GEOMETRIC_MOTIF_DIFFERENT_REGION"
    elif max_shared_coord_len >= 5:
        algo_rel = "PARTIAL_SHARED_SUBPATH"
    else:
        algo_rel = "DISTINCT_ALGORITHMIC_STRUCTURE"

    explanation = (
        f"{a.bandha_name} [{a.direction} from R{a.start_coord[0]},C{a.start_coord[1]}, {len(a.coords)} cells] vs "
        f"{b.bandha_name} [{b.direction} from R{b.start_coord[0]},C{b.start_coord[1]}, {len(b.coords)} cells]: "
        f"{algo_rel.replace('_', ' ').lower()} — path={path_sim:.2f}, direction={dir_sim:.2f}, "
        f"geometric={geometric_sim:.2f}, numerical={numerical_sim:.2f}, subsequence={subseq_sim:.2f}"
        + (f", longest shared coordinate subpath={max_shared_coord_len} cells" if max_shared_coord_len >= 3 else "")
        + ". Mathematical similarity is reported strictly independently of linguistic meaning."
    )

    disc_id = make_discovery_id("BANDHA_SIMILARITY", a.profile_id, b.profile_id, "SHARES_PATTERN_WITH")
    return {
        "discovery_id": disc_id,
        "discovery_type": "BANDHA_SIMILARITY",
        "relationship_type": "SHARES_PATTERN_WITH",
        "algorithmic_relationship": algo_rel,
        "bandha_a": {
            "profile_id": a.profile_id,
            "bandha_id": a.bandha_id,
            "bandha_name": a.bandha_name,
            "puta_id": a.puta_id,
            "chakra_id": a.chakra_id,
            "direction": a.direction,
            "start_position": {"row": a.start_coord[0], "col": a.start_coord[1]},
            "end_position": {"row": a.end_coord[0], "col": a.end_coord[1]},
            "length": len(a.coords),
        },
        "bandha_b": {
            "profile_id": b.profile_id,
            "bandha_id": b.bandha_id,
            "bandha_name": b.bandha_name,
            "puta_id": b.puta_id,
            "chakra_id": b.chakra_id,
            "direction": b.direction,
            "start_position": {"row": b.start_coord[0], "col": b.start_coord[1]},
            "end_position": {"row": b.end_coord[0], "col": b.end_coord[1]},
            "length": len(b.coords),
        },
        "chakra_ids": sorted({a.chakra_id, b.chakra_id}),
        "puta_ids": sorted({a.puta_id, b.puta_id}),
        "bandha_ids": sorted({a.bandha_id, b.bandha_id}),
        "similarity": dimensions,
        "composite_rank_score": composite,
        "weighting_profile": "bandha_mathematical_v1",
        "matching_coordinate_subpaths": [
            {
                "length": m["length"],
                "start_index_a": m["start_index_a"],
                "start_index_b": m["start_index_b"],
                "sample_coords": [{"row": r, "col": c} for r, c in m["subsequence"][:10]],
            }
            for m in shared_coord_subpaths[:4]
        ],
        "matching_numerical_subsequences": matching_num_subseqs[:5],
        "shared_submatrix_regions": shared_regions,
        "explanation": explanation,
        "source_provenance": sorted({a.source_provenance, b.source_provenance}),
        "discovery_method": "DETERMINISTIC_CROSS_BANDHA_MATHEMATICAL_COMPARISON",
        "algorithm_version": INTELLIGENCE_ALGORITHM_VERSION,
        "source_content_hash": source_content_hash,
        "verification_status": "CANDIDATE",
    }

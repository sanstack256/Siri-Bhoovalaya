"""Deterministic similarity metrics and documented, configurable multi-dimensional weighting profiles.

Strict design rule:
  Every similarity dimension (traversal, geometric, numerical, phonetic, lexical, grammatical,
  semantic, historical) is computed independently on compatible representations and preserved
  separately. Composite ranking scores are ONLY produced using explicitly named, documented
  weighting profiles.
"""

from __future__ import annotations

from collections import Counter
import math
from typing import Any, Sequence

WEIGHTING_PROFILES: dict[str, dict[str, Any]] = {
    "shloka_balanced_v1": {
        "description": "Balanced cross-shloka research ranking across numerical, phonetic, lexical, grammatical, semantic, and historical dimensions.",
        "weights": {
            "numerical": 0.15,
            "phonetic": 0.15,
            "lexical": 0.25,
            "grammatical": 0.10,
            "semantic": 0.20,
            "historical": 0.15,
        },
    },
    "shloka_linguistic_v1": {
        "description": "Prioritizes lexical, semantic, and historical attestation similarity.",
        "weights": {
            "numerical": 0.05,
            "phonetic": 0.15,
            "lexical": 0.30,
            "grammatical": 0.10,
            "semantic": 0.25,
            "historical": 0.15,
        },
    },
    "bandha_mathematical_v1": {
        "description": "Mathematical cross-Bandha comparison across traversal path, direction, geometry, numerical sequence, and subsequence overlap.",
        "weights": {
            "path": 0.20,
            "direction": 0.25,
            "geometric": 0.20,
            "numerical": 0.20,
            "subsequence": 0.15,
        },
    },
}


def compute_weighted_rank(dimensions: dict[str, float], profile_name: str) -> float:
    """Compute transparent weighted ranking score using an explicitly documented weighting profile."""
    profile = WEIGHTING_PROFILES.get(profile_name)
    if not profile:
        vals = [float(v) for v in dimensions.values() if isinstance(v, (int, float))]
        return round(sum(vals) / max(1, len(vals)), 4) if vals else 0.0
    weights: dict[str, float] = profile["weights"]
    total_w = 0.0
    acc = 0.0
    for dim, w in weights.items():
        if dim in dimensions and dimensions[dim] is not None:
            acc += float(dimensions[dim]) * w
            total_w += w
    return round(acc / total_w, 4) if total_w > 0 else 0.0


def jaccard_similarity(a: Sequence[Any] | set[Any], b: Sequence[Any] | set[Any]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return round(len(sa & sb) / len(sa | sb), 4)


def dice_coefficient(a: Sequence[Any], b: Sequence[Any]) -> float:
    ca, cb = Counter(a), Counter(b)
    total = sum(ca.values()) + sum(cb.values())
    if total == 0:
        return 0.0
    inter = sum((ca & cb).values())
    return round((2.0 * inter) / total, 4)


def cosine_vector_similarity(va: Sequence[float], vb: Sequence[float]) -> float:
    if not va or not vb or len(va) != len(vb):
        return 0.0
    dot = sum(float(x) * float(y) for x, y in zip(va, vb))
    na = math.sqrt(sum(float(x) * float(x) for x in va))
    nb = math.sqrt(sum(float(y) * float(y) for y in vb))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return round(max(0.0, min(1.0, dot / (na * nb))), 4)


def ngram_sequence(seq: Sequence[Any], n: int) -> list[tuple[Any, ...]]:
    if len(seq) < n or n <= 0:
        return []
    return [tuple(seq[i : i + n]) for i in range(len(seq) - n + 1)]


def ngram_dice_similarity(seq_a: Sequence[Any], seq_b: Sequence[Any], n: int = 3) -> float:
    """Order-preserving n-gram Dice similarity for numerical, directional, or phonetic sequences."""
    if not seq_a or not seq_b:
        return 0.0
    if tuple(seq_a) == tuple(seq_b):
        return 1.0
    eff_n = min(n, len(seq_a), len(seq_b))
    ga = ngram_sequence(seq_a, eff_n)
    gb = ngram_sequence(seq_b, eff_n)
    return dice_coefficient(ga, gb)


def longest_common_contiguous_subsequences(
    seq_a: Sequence[Any],
    seq_b: Sequence[Any],
    *,
    min_len: int = 3,
    max_results: int = 10,
) -> list[dict[str, Any]]:
    """Deterministic DP extraction of matching contiguous subsequences between two compatible sequences."""
    na, nb = len(seq_a), len(seq_b)
    if na < min_len or nb < min_len:
        return []
    # Build index of value -> positions in seq_b for fast exact match expansion
    pos_b: dict[Any, list[int]] = {}
    for j, val in enumerate(seq_b):
        pos_b.setdefault(val, []).append(j)

    seen_spans: set[tuple[Any, ...]] = set()
    matches: list[dict[str, Any]] = []

    i = 0
    while i <= na - min_len:
        best_len = 0
        best_j = -1
        for j in pos_b.get(seq_a[i], ()):
            # Skip interior extensions of already-maximal matches
            if i > 0 and j > 0 and seq_a[i - 1] == seq_b[j - 1]:
                continue
            k = 0
            while i + k < na and j + k < nb and seq_a[i + k] == seq_b[j + k]:
                k += 1
            if k >= min_len and k > best_len:
                best_len = k
                best_j = j
        if best_len >= min_len:
            sub = tuple(seq_a[i : i + best_len])
            if sub not in seen_spans:
                seen_spans.add(sub)
                matches.append(
                    {
                        "subsequence": list(sub),
                        "length": best_len,
                        "start_index_a": i,
                        "start_index_b": best_j,
                    }
                )
            i += best_len
        else:
            i += 1

    matches.sort(key=lambda m: (-m["length"], m["start_index_a"]))
    return matches[:max_results]


def normalized_lcs_ratio(seq_a: Sequence[Any], seq_b: Sequence[Any], max_window: int = 180) -> float:
    """Normalized Longest Common Subsequence (non-contiguous order-preserving similarity) in [0, 1]."""
    a = list(seq_a[:max_window])
    b = list(seq_b[:max_window])
    na, nb = len(a), len(b)
    if na == 0 or nb == 0:
        return 0.0
    if a == b:
        return 1.0
    prev = [0] * (nb + 1)
    for x in a:
        curr = [0] * (nb + 1)
        for j, y in enumerate(b, start=1):
            if x == y:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = prev[j] if prev[j] >= curr[j - 1] else curr[j - 1]
        prev = curr
    return round((2.0 * prev[nb]) / (na + nb), 4)


def relative_delta_sequence(coords: Sequence[tuple[int, int]], rows: int = 27, cols: int = 27) -> list[tuple[int, int]]:
    """Compute translation-invariant step deltas (dr, dc) normalized modulo torus dimensions."""
    deltas: list[tuple[int, int]] = []
    for i in range(1, len(coords)):
        r1, c1 = coords[i - 1]
        r2, c2 = coords[i]
        dr = r2 - r1
        dc = c2 - c1
        # Normalize toroidal wraps to shortest modular step in [-1, 1] when single-step wrap occurs
        if abs(dr) == rows - 1:
            dr = -1 if dr > 0 else 1
        if abs(dc) == cols - 1:
            dc = -1 if dc > 0 else 1
        deltas.append((dr, dc))
    return deltas

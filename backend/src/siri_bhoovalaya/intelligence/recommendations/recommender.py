"""Evidence-grounded research recommendations for Siri Bhoovalaya scholars."""

from __future__ import annotations

from typing import Any


def generate_research_recommendations(
    *,
    bandha_comparisons: list[dict[str, Any]],
    shloka_comparisons: list[dict[str, Any]],
    numerical_patterns: list[dict[str, Any]],
    vocabulary_hubs: list[dict[str, Any]],
    concept_hubs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Surface prioritized, evidence-grounded investigation leads for scholars."""
    recs: list[dict[str, Any]] = []

    top_bandha = [b for b in bandha_comparisons if b["composite_rank_score"] >= 0.45][:2]
    for b in top_bandha:
        recs.append(
            {
                "recommendation_type": "BANDHA_STRUCTURAL_REVIEW",
                "title": f"Inspect {b['bandha_a']['bandha_name']} ↔ {b['bandha_b']['bandha_name']} ({b['algorithmic_relationship'].replace('_', ' ').title()})",
                "summary": b["explanation"],
                "target_discovery_id": b["discovery_id"],
                "priority_score": b["composite_rank_score"],
            }
        )

    top_shloka = [s for s in shloka_comparisons if s["verification_status"] == "CANDIDATE" and s["composite_rank_score"] >= 0.25][:3]
    for s in top_shloka:
        recs.append(
            {
                "recommendation_type": "SHLOKA_CONNECTION_REVIEW",
                "title": f"Review candidate link: {s['shloka_a_title']} ↔ {s['shloka_b_title']}",
                "summary": s["explanation"],
                "target_discovery_id": s["discovery_id"],
                "priority_score": s["composite_rank_score"],
            }
        )

    if numerical_patterns:
        np0 = numerical_patterns[0]
        recs.append(
            {
                "recommendation_type": "REPEATED_NUMERICAL_MOTIF",
                "title": f"Recurring numerical motif {np0['numeric_subsequence']} across {np0['shloka_count']} ślokas",
                "summary": np0["explanation"],
                "target_discovery_id": np0["pattern_id"],
                "priority_score": round(min(1.0, np0["length"] * 0.1 + np0["shloka_count"] * 0.1), 4),
            }
        )

    if vocabulary_hubs:
        vh0 = vocabulary_hubs[0]
        recs.append(
            {
                "recommendation_type": "LEXICAL_HUB_EXPLORATION",
                "title": f"Anchor lemma '{vh0['lemma']}' ({vh0['transliteration'] or vh0['language']}) connects {vh0['shloka_count']} ślokas",
                "summary": f"Shared across {', '.join(vh0['shloka_labels'])} — {vh0.get('historical_meaning') or ''}",
                "target_discovery_id": f"lemma:{vh0['lemma']}",
                "priority_score": round(min(1.0, vh0["shloka_count"] / 8.0), 4),
            }
        )

    if concept_hubs:
        ch0 = concept_hubs[0]
        recs.append(
            {
                "recommendation_type": "THEMATIC_CONCEPT_CLUSTER",
                "title": f"Philosophical theme '{ch0['name']}' spans {ch0['shloka_count']} ślokas",
                "summary": ch0.get("description") or "",
                "target_discovery_id": ch0["concept_id"],
                "priority_score": round(min(1.0, ch0["shloka_count"] / 8.0), 4),
            }
        )

    recs.sort(key=lambda r: -r["priority_score"])
    return recs[:10]

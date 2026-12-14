"""Typed FalkorDB Intelligence Layer Schema (18 Node Types, 19 Relationship Types & Visual Category Metadata).

Extends the existing FalkorDB `siri_bhoovalaya` graph without introducing any second graph database.
Every intelligence-layer node carries `intelligence_layer = true` and a canonical deterministic `id`
so existing Stage 1–5 records remain untouched and entities are never duplicated.
"""

from __future__ import annotations

from typing import Any

from siri_bhoovalaya.graph.client import get_graph

INTELLIGENCE_SCHEMA_VERSION = "intel-graph-1.0.0"

NODE_TYPES: tuple[str, ...] = (
    "Puta",
    "Chakra",
    "Bandha",
    "TraversalPath",
    "MatrixCell",
    "NumericalValue",
    "MulaVarna",
    "PhoneticSequence",
    "Shloka",
    "Word",
    "Lemma",
    "Language",
    "Script",
    "Concept",
    "HistoricalSource",
    "HistoricalPassage",
    "SemanticInterpretation",
    "ResearchFinding",
)

RELATIONSHIP_TYPES: tuple[str, ...] = (
    "CONTAINS_CHAKRA",
    "USES_BANDHA",
    "HAS_TRAVERSAL_PATH",
    "TRAVERSES_CELL",
    "PRODUCES_SEQUENCE",
    "MAPS_TO_MULA_VARNA",
    "FORMS_SHLOKA",
    "CONTAINS_WORD",
    "HAS_LEMMA",
    "BELONGS_TO_LANGUAGE",
    "EXPRESSES_CONCEPT",
    "SEMANTICALLY_RELATED_TO",
    "PHONETICALLY_SIMILAR_TO",
    "NUMERICALLY_SIMILAR_TO",
    "SHARES_WORD_WITH",
    "SHARES_PATTERN_WITH",
    "DERIVED_FROM",
    "SUPPORTED_BY",
    "CONTRADICTED_BY",
)

# Obsidian-style visual palette strictly by entity category (visualization aid, not semantic claim)
NODE_VISUAL_PALETTE: dict[str, dict[str, Any]] = {
    "Puta": {"color": "#3B82F6", "group": "structure", "default_radius": 14, "global_default": True},
    "Chakra": {"color": "#2563EB", "group": "structure", "default_radius": 15, "global_default": True},
    "Bandha": {"color": "#9333EA", "group": "algorithm", "default_radius": 13, "global_default": True},
    "TraversalPath": {"color": "#DC2626", "group": "traversal", "default_radius": 10, "global_default": True},
    "MatrixCell": {"color": "#64748B", "group": "cell", "default_radius": 6, "global_default": False},
    "NumericalValue": {"color": "#94A3B8", "group": "symbol", "default_radius": 6, "global_default": False},
    "MulaVarna": {"color": "#A1A1AA", "group": "symbol", "default_radius": 7, "global_default": False},
    "PhoneticSequence": {"color": "#9CA3AF", "group": "phonetic", "default_radius": 8, "global_default": True},
    "Shloka": {"color": "#10B981", "group": "text", "default_radius": 13, "global_default": True},
    "Word": {"color": "#F59E0B", "group": "lexical", "default_radius": 8, "global_default": True},
    "Lemma": {"color": "#D97706", "group": "lexical", "default_radius": 9, "global_default": True},
    "Language": {"color": "#0EA5E9", "group": "linguistic", "default_radius": 11, "global_default": True},
    "Script": {"color": "#0284C7", "group": "linguistic", "default_radius": 10, "global_default": True},
    "Concept": {"color": "#14B8A6", "group": "semantic", "default_radius": 11, "global_default": True},
    "HistoricalSource": {"color": "#6B7280", "group": "evidence", "default_radius": 11, "global_default": True},
    "HistoricalPassage": {"color": "#71717A", "group": "evidence", "default_radius": 8, "global_default": True},
    "SemanticInterpretation": {"color": "#06B6D4", "group": "semantic", "default_radius": 9, "global_default": True},
    "ResearchFinding": {"color": "#EC4899", "group": "discovery", "default_radius": 10, "global_default": True},
}

EDGE_STYLE_LEGEND: dict[str, dict[str, Any]] = {
    "VERIFIED": {"label": "Verified Structural / Source Link", "dash": [], "color": "#64748B", "width": 1.6},
    "HISTORICAL_EVIDENCE": {"label": "Historical Dictionary / Witness Evidence", "dash": [8, 3], "color": "#0EA5E9", "width": 1.8},
    "COMPUTED_SIMILARITY": {"label": "Accepted / Confirmed Similarity", "dash": [5, 4], "color": "#10B981", "width": 2.0},
    "CANDIDATE": {"label": "Unverified Candidate Discovery", "dash": [2, 4], "color": "#F59E0B", "width": 1.4},
    "CONTRADICTED": {"label": "Rejected / Contradicted Link", "dash": [3, 3], "color": "#EF4444", "width": 1.4},
}


def initialize_intelligence_graph_schema(graph_name: str | None = None) -> dict[str, Any]:
    """Idempotently create FalkorDB indexes for all 18 Intelligence Layer node labels."""
    g = get_graph(graph_name)
    created: list[str] = []
    for label in NODE_TYPES:
        try:
            g.query(f"CREATE INDEX FOR (n:{label}) ON (n.id)")
            created.append(label)
        except Exception:  # noqa: BLE001
            # Index already exists in FalkorDB
            pass
    g.query(
        "MERGE (m:IntelligenceSchemaMeta {id: 'intel_schema_v1'}) "
        "SET m.version = $ver, m.node_types_count = $nc, m.rel_types_count = $rc",
        {"ver": INTELLIGENCE_SCHEMA_VERSION, "nc": len(NODE_TYPES), "rc": len(RELATIONSHIP_TYPES)},
    )
    return {
        "schema_version": INTELLIGENCE_SCHEMA_VERSION,
        "node_types": list(NODE_TYPES),
        "relationship_types": list(RELATIONSHIP_TYPES),
        "indexes_created_now": created,
    }

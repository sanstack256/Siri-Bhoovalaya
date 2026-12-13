"""Stage 2 FalkorDB graph schema initialization (Schema Version 2).

Extends Stage 1 indexes with all Stage 2 historical knowledge labels using
Cypher DDL verified against FalkorDB v4.24.0.
"""

from datetime import datetime, timezone

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.graph.schema import STAGE1_INDEX_SPECS, _existing_indexes
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

STAGE2_GRAPH_SCHEMA_VERSION = 2

STAGE2_INDEX_SPECS: list[tuple[str, str]] = [
    ("LanguageFamily", "id"),
    ("Language", "id"),
    ("Language", "canonical_name"),
    ("LanguageVariety", "id"),
    ("LanguageVariety", "parent_language_id"),
    ("ScriptFamily", "id"),
    ("Script", "id"),
    ("Script", "canonical_name"),
    ("ScriptCharacter", "id"),
    ("ScriptCharacter", "script_id"),
    ("GlyphVariant", "id"),
    ("GlyphVariant", "script_character_id"),
    ("Phoneme", "id"),
    ("PhoneticUnit", "id"),
    ("MulaVarna", "id"),
    ("HistoricalPeriod", "id"),
    ("Region", "id"),
    ("Genre", "id"),
    ("HistoricalWitness", "id"),
    ("Source", "id"),
    ("Passage", "id"),
    ("HistoricalClaim", "id"),
    ("Evidence", "id"),
    ("NumericValue", "id"),
    ("NumericValue", "numeric_value"),
    ("SymbolReferenceEntry", "id"),
    ("SymbolReferenceEntry", "numeric_value"),
    ("Grapheme", "id"),
    ("Grapheme", "canonical_symbol"),
    ("NumericPhoneticMapping", "id"),
    ("NumericPhoneticMapping", "numeric_value"),
    ("GlyphExemplar", "id"),
    ("ReviewRecord", "id"),
]

RESERVED_STAGE3_TO_5_LABELS: tuple[str, ...] = (
    "Bandha",
    "Position",
    "Mapping",
    "Hypothesis",
    "Verification",
)


def initialize_stage2_graph_schema(graph_name: str | None = None) -> dict:
    """Idempotently initialize Stage 1 + Stage 2 FalkorDB indexes and SchemaMeta v2."""
    settings = get_settings()
    graph = get_graph(graph_name)
    timeout = settings.falkordb_query_timeout_ms

    existing = _existing_indexes(graph)
    created_indexes: list[str] = []

    for label, prop in STAGE1_INDEX_SPECS + STAGE2_INDEX_SPECS:
        if (label, prop) in existing:
            continue
        cypher = f"CREATE INDEX FOR (n:{label}) ON (n.{prop})"
        try:
            graph.query(cypher, timeout=timeout)
            created_indexes.append(f"{label}.{prop}")
        except Exception as exc:  # noqa: BLE001
            if "already indexed" in str(exc).lower():
                continue
            raise

    now_iso = datetime.now(timezone.utc).isoformat()
    graph.query(
        """
        MERGE (m:SchemaMeta {id: 'siri_bhoovalaya_schema'})
        SET m.version = CASE WHEN m.version IS NOT NULL AND m.version > $version THEN m.version ELSE $version END,
            m.stage = CASE WHEN m.stage IS NOT NULL AND m.stage > 2 THEN m.stage ELSE 2 END,
            m.updated_at = $updated_at
        RETURN m.version
        """,
        params={"version": STAGE2_GRAPH_SCHEMA_VERSION, "updated_at": now_iso},
        timeout=timeout,
    )

    logger.info(
        "falkordb_stage2_schema_initialized",
        graph=graph_name or settings.falkordb_graph_name,
        version=STAGE2_GRAPH_SCHEMA_VERSION,
        created_indexes=created_indexes,
    )
    return {
        "schema_version": STAGE2_GRAPH_SCHEMA_VERSION,
        "created_indexes": created_indexes,
        "reserved_future_labels": list(RESERVED_STAGE3_TO_5_LABELS),
    }

"""Versioned FalkorDB graph schema initialization and index management.

Uses only Cypher syntax verified against FalkorDB v4.x.
"""

from datetime import datetime, timezone

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.graph.client import get_graph
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

GRAPH_SCHEMA_VERSION = 1

# Stage 1 active entity labels and their indexed properties
STAGE1_INDEX_SPECS: list[tuple[str, str]] = [
    ("Artifact", "id"),
    ("Artifact", "sha256"),
    ("Page", "id"),
    ("Page", "artifact_id"),
    ("Region", "id"),
    ("Region", "page_id"),
    ("Matrix", "id"),
    ("Matrix", "page_id"),
    ("Cell", "id"),
    ("Cell", "matrix_id"),
    ("GlyphCandidate", "id"),
]

# Reserved labels for Stages 2–5 (schema contract; no records inserted in Stage 1)
RESERVED_FUTURE_LABELS: tuple[str, ...] = (
    "MulaVarna",
    "Phoneme",
    "ScriptCharacter",
    "Script",
    "Language",
    "HistoricalPeriod",
    "TextWitness",
    "Passage",
    "Bandha",
    "Position",
    "Hypothesis",
    "Evidence",
)


def _existing_indexes(graph) -> set[tuple[str, str]]:
    """Inspect existing FalkorDB indexes via CALL db.indexes()."""
    found: set[tuple[str, str]] = set()
    try:
        res = graph.ro_query("CALL db.indexes()")
        for row in res.result_set:
            # FalkorDB db.indexes() returns [label, properties, types, language, stopwords, entitytype, status]
            if len(row) >= 2:
                label = str(row[0])
                props = row[1]
                if isinstance(props, list):
                    for p in props:
                        found.add((label, str(p)))
                elif isinstance(props, str):
                    found.add((label, props))
    except Exception as exc:  # noqa: BLE001
        logger.warning("falkordb_list_indexes_warning", error=str(exc))
    return found


def initialize_graph_schema(graph_name: str | None = None) -> dict:
    """Idempotently initialize Stage 1 FalkorDB indexes and SchemaMeta version record."""
    settings = get_settings()
    graph = get_graph(graph_name)
    timeout = settings.falkordb_query_timeout_ms

    existing = _existing_indexes(graph)
    created_indexes: list[str] = []

    for label, prop in STAGE1_INDEX_SPECS:
        if (label, prop) in existing:
            continue
        cypher = f"CREATE INDEX FOR (n:{label}) ON (n.{prop})"
        try:
            graph.query(cypher, timeout=timeout)
            created_indexes.append(f"{label}.{prop}")
        except Exception as exc:  # noqa: BLE001
            # Handle race / already-indexed errors gracefully
            if "already indexed" in str(exc).lower():
                continue
            raise

    now_iso = datetime.now(timezone.utc).isoformat()
    graph.query(
        """
        MERGE (m:SchemaMeta {id: 'siri_bhoovalaya_schema'})
        SET m.version = $version,
            m.stage = 1,
            m.updated_at = $updated_at
        RETURN m.version
        """,
        params={"version": GRAPH_SCHEMA_VERSION, "updated_at": now_iso},
        timeout=timeout,
    )

    logger.info(
        "falkordb_schema_initialized",
        graph=graph_name or settings.falkordb_graph_name,
        version=GRAPH_SCHEMA_VERSION,
        created_indexes=created_indexes,
    )
    return {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "created_indexes": created_indexes,
        "reserved_future_labels": list(RESERVED_FUTURE_LABELS),
    }


def get_schema_version(graph_name: str | None = None) -> int | None:
    settings = get_settings()
    graph = get_graph(graph_name)
    res = graph.ro_query(
        "MATCH (m:SchemaMeta {id: 'siri_bhoovalaya_schema'}) RETURN m.version LIMIT 1",
        timeout=settings.falkordb_query_timeout_ms,
    )
    if res.result_set:
        return int(res.result_set[0][0])
    return None

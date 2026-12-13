"""Official FalkorDB client wrapper with connection reuse, timeouts, and health checks."""

import time
from falkordb import FalkorDB

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.logging_config import get_logger

logger = get_logger(__name__)

_client: FalkorDB | None = None


def get_falkordb_client() -> FalkorDB:
    global _client
    if _client is None:
        settings = get_settings()
        _client = FalkorDB(
            host=settings.falkordb_host,
            port=settings.falkordb_port,
            password=settings.falkordb_password or None,
            socket_timeout=max(5.0, settings.falkordb_query_timeout_ms / 1000.0 + 2.0),
            socket_connect_timeout=5.0,
        )
    return _client


def reset_falkordb_client() -> None:
    global _client
    _client = None


def get_graph(graph_name: str | None = None):
    settings = get_settings()
    name = graph_name or settings.falkordb_graph_name
    return get_falkordb_client().select_graph(name)


def check_falkordb_health() -> tuple[bool, float, dict | None, str | None]:
    settings = get_settings()
    start = time.perf_counter()
    try:
        client = get_falkordb_client()
        pong = client.connection.ping()
        if not pong:
            return False, (time.perf_counter() - start) * 1000.0, None, "FalkorDB ping returned false"
        graph = client.select_graph(settings.falkordb_graph_name)
        try:
            res = graph.ro_query("RETURN 1 AS ok", timeout=settings.falkordb_query_timeout_ms)
        except Exception as ro_exc:  # noqa: BLE001
            # FalkorDB v4 raises "Invalid graph operation on empty key" on RO_QUERY before first write
            if "empty key" in str(ro_exc).lower():
                res = graph.query("RETURN 1 AS ok", timeout=settings.falkordb_query_timeout_ms)
            else:
                raise
        ok_val = res.result_set[0][0] if res.result_set else None
        if ok_val != 1:
            return False, (time.perf_counter() - start) * 1000.0, None, "Unexpected Cypher health result"
        return (
            True,
            (time.perf_counter() - start) * 1000.0,
            {"graph": settings.falkordb_graph_name},
            None,
        )
    except Exception as exc:  # noqa: BLE001
        return False, (time.perf_counter() - start) * 1000.0, None, str(exc)

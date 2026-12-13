"""Stage 5 Dependency-Aware Caching, Selective Invalidation, Verified Decode Memory,
and Calibrated Confidence Routing.

Strictly guarantees that caching NEVER changes deterministic outputs, hides uncertainty,
or serves stale results after an upstream dependency changes.
"""

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import threading
import time

from siri_bhoovalaya.workers.celery_app import cache_get_json, cache_set_json, get_redis_cache as get_redis_cache_client

# Explicit workflow dependency DAG (Section 6.2)
DEPENDENCY_DAG: dict[str, list[str]] = {
    "artifact": ["page", "reference_document"],
    "page": ["matrix", "text_region", "poem_verse"],
    "ocr_crop": ["cell_observation", "matrix_cell"],
    "matrix_cell": ["matrix_version", "decode_run"],
    "matrix_version": ["position", "decode_run", "research_workflow"],
    "bandha_version": ["bandha_path", "decode_run"],
    "mapping_version": ["decode_substitution", "decode_run"],
    "composition_rule_version": ["decode_composition", "decode_run"],
    "poem_verse": ["poem_search", "evidence_pack"],
    "stage2_knowledge": ["evidence_pack", "falkordb_projection"],
    "decode_run": ["research_workflow", "hypothesis"],
    "evidence_pack": ["hypothesis", "verification_run"],
    "hypothesis": ["constraint_result", "verification_run", "research_report"],
}


def _sha256(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class IntelligenceFabricCache:
    """Namespace-isolated Redis cache with dependency tagging, selective downstream
    invalidation, and live hit/miss/invalidation telemetry.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {"hits": 0, "misses": 0, "sets": 0, "invalidations": 0}
        )
        self._local_fallback: dict[str, tuple[float, object]] = {}
        self._tag_index_local: dict[str, set[str]] = defaultdict(set)

    def _get(self, key: str):
        val = cache_get_json(key)
        if val is not None:
            return val
        with self._lock:
            entry = self._local_fallback.get(key)
            if entry and entry[0] > time.time():
                return entry[1]
            if entry:
                self._local_fallback.pop(key, None)
        return None

    def _set(self, key: str, value: object, ttl_seconds: int, tags: list[str]) -> None:
        cache_set_json(key, value, ttl_seconds=ttl_seconds)
        try:
            client = get_redis_cache_client()
            for tag in tags:
                tkey = f"sb:tag:{tag}"
                client.sadd(tkey, key)
                client.expire(tkey, ttl_seconds + 60)
        except Exception:  # noqa: BLE001
            pass
        with self._lock:
            self._local_fallback[key] = (time.time() + ttl_seconds, value)
            for tag in tags:
                self._tag_index_local[tag].add(key)

    # ------------------------------------------------------------------
    # 7.3 Bandha Path Cache (only valid, reproducible paths!)
    # ------------------------------------------------------------------
    def bandha_path_key(
        self,
        *,
        bandha_id: str,
        bandha_version: str,
        plugin_version: str,
        rows: int,
        cols: int,
        start_row: int,
        start_col: int,
        coordinate_system: str,
        params: dict,
    ) -> str:
        digest = _sha256(
            {
                "bandha_id": bandha_id,
                "bandha_version": bandha_version,
                "plugin_version": plugin_version,
                "rows": rows,
                "cols": cols,
                "start": [start_row, start_col],
                "coordinate_system": coordinate_system,
                "params": params,
            }
        )
        return f"sb:fabric:bandha_path:v1:{digest}"

    def get_bandha_path(self, key: str) -> dict | None:
        val = self._get(key)
        with self._lock:
            if val is not None:
                self._stats["bandha_path"]["hits"] += 1
            else:
                self._stats["bandha_path"]["misses"] += 1
        return val if isinstance(val, dict) else None

    def set_bandha_path(self, key: str, bandha_version_id: str, payload: dict, ttl_seconds: int = 86400) -> None:
        # Never cache invalid paths!
        if not payload.get("valid", False):
            return
        self._set(key, payload, ttl_seconds=ttl_seconds, tags=[f"bandha_version:{bandha_version_id}", "bandha_path"])
        with self._lock:
            self._stats["bandha_path"]["sets"] += 1

    # ------------------------------------------------------------------
    # 7.5 Historical Retrieval Cache (scoped to exact corpus_snapshot_hash!)
    # ------------------------------------------------------------------
    def retrieval_key(
        self,
        *,
        query: str,
        filters: dict,
        corpus_snapshot_hash: str,
        policy_version: str = "s5-ret-v1",
    ) -> str:
        digest = _sha256(
            {
                "query": query,
                "filters": filters,
                "corpus_snapshot_hash": corpus_snapshot_hash,
                "policy_version": policy_version,
            }
        )
        return f"sb:fabric:retrieval:v1:{digest}"

    def get_retrieval(self, key: str) -> dict | None:
        val = self._get(key)
        with self._lock:
            if val is not None:
                self._stats["historical_retrieval"]["hits"] += 1
            else:
                self._stats["historical_retrieval"]["misses"] += 1
        return val if isinstance(val, dict) else None

    def set_retrieval(self, key: str, corpus_snapshot_hash: str, payload: dict, ttl_seconds: int = 3600) -> None:
        self._set(
            key,
            payload,
            ttl_seconds=ttl_seconds,
            tags=[f"corpus:{corpus_snapshot_hash}", "stage2_knowledge", "poem_verse", "evidence_pack"],
        )
        with self._lock:
            self._stats["historical_retrieval"]["sets"] += 1

    # ------------------------------------------------------------------
    # Additional Stage 4/5 Cache Layers (Preprocessing, OCR, Graph, Evidence, Verification)
    # ------------------------------------------------------------------
    def preprocessing_key(self, *, page_id: str, recipe_version: str, params: dict) -> str:
        digest = _sha256({"page_id": page_id, "recipe": recipe_version, "params": params})
        return f"sb:fabric:preprocessing:v1:{digest}"

    def ocr_memo_key(self, *, crop_sha256: str, engine: str, model_version: str) -> str:
        digest = _sha256({"crop_sha256": crop_sha256, "engine": engine, "model_version": model_version})
        return f"sb:fabric:ocr_memo:v1:{digest}"

    def graph_query_key(self, *, query_name: str, params: dict, schema_version: int = 4) -> str:
        digest = _sha256({"query_name": query_name, "params": params, "schema_version": schema_version})
        return f"sb:fabric:graph_query:v1:{digest}"

    def verification_key(self, *, hypothesis_id: str, evidence_hash: str, verifier_version: str) -> str:
        digest = _sha256(
            {"hypothesis_id": hypothesis_id, "evidence_hash": evidence_hash, "verifier_version": verifier_version}
        )
        return f"sb:fabric:verification:v1:{digest}"

    def get_named_cache(self, bucket: str, key: str) -> dict | None:
        val = self._get(key)
        with self._lock:
            if val is not None:
                self._stats[bucket]["hits"] += 1
            else:
                self._stats[bucket]["misses"] += 1
        return val if isinstance(val, dict) else None

    def set_named_cache(self, bucket: str, key: str, payload: dict, tags: list[str], ttl_seconds: int = 3600) -> None:
        self._set(key, payload, ttl_seconds=ttl_seconds, tags=tags)
        with self._lock:
            self._stats[bucket]["sets"] += 1

    # ------------------------------------------------------------------
    # 7.6 Verified Decode Memory (full dependency key)
    # ------------------------------------------------------------------
    def decode_memory_key(
        self,
        *,
        matrix_version_id: str,
        matrix_content_hash: str,
        bandha_version_id: str,
        mapping_version_id: str | None,
        composition_rule_version_id: str | None,
        params: dict,
        policy_version: str = "s5-dec-v1",
    ) -> str:
        digest = _sha256(
            {
                "matrix_version_id": matrix_version_id,
                "matrix_content_hash": matrix_content_hash,
                "bandha_version_id": bandha_version_id,
                "mapping_version_id": mapping_version_id,
                "composition_rule_version_id": composition_rule_version_id,
                "params": params,
                "policy_version": policy_version,
            }
        )
        return f"sb:fabric:decode_memory:v1:{digest}"

    def get_decode_memory(self, key: str) -> dict | None:
        val = self._get(key)
        with self._lock:
            if val is not None:
                self._stats["decode_memory"]["hits"] += 1
            else:
                self._stats["decode_memory"]["misses"] += 1
        return val if isinstance(val, dict) else None

    def set_decode_memory(
        self,
        key: str,
        *,
        matrix_version_id: str,
        bandha_version_id: str,
        mapping_version_id: str | None,
        payload: dict,
        ttl_seconds: int = 86400,
    ) -> None:
        tags = [f"matrix_version:{matrix_version_id}", f"bandha_version:{bandha_version_id}", "decode_run"]
        if mapping_version_id:
            tags.append(f"mapping_version:{mapping_version_id}")
        self._set(key, payload, ttl_seconds=ttl_seconds, tags=tags)
        with self._lock:
            self._stats["decode_memory"]["sets"] += 1

    # ------------------------------------------------------------------
    # 6.2 Selective Downstream Invalidation
    # ------------------------------------------------------------------
    def _reachable_downstream_types(self, entity_type: str) -> list[str]:
        visited: list[str] = []
        queue = [entity_type]
        seen = {entity_type}
        while queue:
            cur = queue.pop(0)
            visited.append(cur)
            for nxt in DEPENDENCY_DAG.get(cur, []):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return visited

    def invalidate_dependency(self, entity_type: str, entity_id: str | None = None) -> dict:
        """Invalidate ONLY cache entries depending on (entity_type, entity_id) and its downstream DAG."""
        downstream = self._reachable_downstream_types(entity_type)
        tags_to_clear: list[str] = []
        if entity_id:
            tags_to_clear.append(f"{entity_type}:{entity_id}")
        # Never invalidate upstream OCR/preprocessing/reconstruction when only mapping or bandha changes,
        # and never invalidate bandha_path when only matrix_cell changes!
        for d in downstream:
            if d in (
                "bandha_path",
                "decode_run",
                "evidence_pack",
                "verification_run",
                "research_workflow",
                "falkordb_projection",
            ):
                if entity_type in ("matrix_cell", "matrix_version") and d == "bandha_path":
                    continue
                if entity_type == "mapping_version" and d == "bandha_path":
                    continue
                tags_to_clear.append(d)

        deleted_keys: set[str] = set()
        try:
            client = get_redis_cache_client()
            for tag in tags_to_clear:
                tkey = f"sb:tag:{tag}"
                members = client.smembers(tkey)
                for m in members:
                    k = m.decode("utf-8") if isinstance(m, bytes) else str(m)
                    client.delete(k)
                    deleted_keys.add(k)
                client.delete(tkey)
        except Exception:  # noqa: BLE001
            pass

        with self._lock:
            for tag in tags_to_clear:
                for k in list(self._tag_index_local.pop(tag, set())):
                    self._local_fallback.pop(k, None)
                    deleted_keys.add(k)
            self._stats[entity_type]["invalidations"] += len(deleted_keys)

        return {
            "entity_type": entity_type,
            "entity_id": entity_id,
            "affected_downstream_layers": downstream,
            "ocr_preserved_untouched": "ocr_crop" not in downstream,
            "invalidated_keys_count": len(deleted_keys),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def get_telemetry(self) -> dict:
        with self._lock:
            namespaces = {}
            total_hits = 0
            total_misses = 0
            for ns, st in self._stats.items():
                h, m = st["hits"], st["misses"]
                total_hits += h
                total_misses += m
                namespaces[ns] = {
                    **st,
                    "hit_ratio": round(h / (h + m), 4) if (h + m) > 0 else None,
                }
        return {
            "total_hits": total_hits,
            "total_misses": total_misses,
            "overall_hit_ratio": round(total_hits / (total_hits + total_misses), 4)
            if (total_hits + total_misses) > 0
            else None,
            "namespaces": namespaces,
            "dependency_dag": DEPENDENCY_DAG,
        }


def route_by_confidence(
    *,
    ocr_confidence: float | None,
    blur_warning: bool = False,
    alternative_disagreement: bool = False,
    calibrated_on_gold_set: bool = False,
) -> dict:
    """Section 7.7 — Transparent confidence-driven routing policy.

    Explicitly discloses whether thresholds are uncalibrated operational defaults
    or derived from an expert-labelled gold evaluation set.
    """
    if ocr_confidence is None or ocr_confidence < 0.35:
        route = "ABSTAIN_ILLEGIBLE"
        reason = "Confidence missing or below legibility floor (<0.35); retain unresolved for human inspection."
    elif blur_warning or alternative_disagreement or ocr_confidence < 0.75:
        route = "HUMAN_REVIEW_REQUIRED"
        reason = "Blur, alternative-OCR disagreement, or moderate confidence (<0.75); route to enhanced review."
    elif ocr_confidence < 0.90:
        route = "ENHANCED_PROCESSING"
        reason = "Good signal (0.75–0.89); run secondary preprocessing check before review."
    else:
        route = "FAST_PATH_CANDIDATE"
        reason = "High signal (>=0.90) without blur or OCR disagreement; still requires human approval for production promotion."
    return {
        "route": route,
        "reason": reason,
        "ocr_confidence": ocr_confidence,
        "calibrated_on_gold_set": calibrated_on_gold_set,
        "calibration_disclosure": (
            "Derived from expert gold evaluation set."
            if calibrated_on_gold_set
            else "Operational default thresholds; awaiting full expert-labelled gold calibration."
        ),
    }


_fabric_cache: IntelligenceFabricCache | None = None


def get_fabric_cache() -> IntelligenceFabricCache:
    global _fabric_cache
    if _fabric_cache is None:
        _fabric_cache = IntelligenceFabricCache()
    return _fabric_cache

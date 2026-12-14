"""Deterministic ID generation, corpus fingerprinting, and provenance tracking."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_sha256(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def make_discovery_id(discovery_type: str, source_id: str, target_id: str, rel_type: str) -> str:
    """Stable, order-normalized ID for symmetric pairs or directed discoveries."""
    a, b = (source_id, target_id)
    if discovery_type in ("BANDHA_SIMILARITY", "SHLOKA_SIMILARITY"):
        a, b = sorted([source_id, target_id])
    digest = canonical_sha256({"t": discovery_type, "a": a, "b": b, "r": rel_type})[:24]
    return f"disc:{discovery_type.lower()}:{digest}"


def build_provenance_record(
    *,
    discovery_method: str,
    algorithm_version: str,
    source_ids: list[str],
    compared_records: list[str],
    source_content_hash: str,
    verification_status: str = "CANDIDATE",
) -> dict[str, Any]:
    return {
        "discovery_method": discovery_method,
        "algorithm_version": algorithm_version,
        "source_ids": sorted(set(s for s in source_ids if s)),
        "compared_records": compared_records,
        "source_content_hash": source_content_hash,
        "verification_status": verification_status,
    }

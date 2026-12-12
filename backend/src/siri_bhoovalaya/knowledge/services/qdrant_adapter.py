"""Optional Qdrant semantic retrieval adapter (inactive by default until corpus justifies activation).

Vector similarity is strictly candidate retrieval, never an authority for historical facts.
"""

from siri_bhoovalaya.config import get_settings


class QdrantRetrievalAdapter:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.qdrant_enabled)

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "url": self.settings.qdrant_url if self.enabled else None,
            "collection": self.settings.qdrant_collection,
            "note": "Inactive by default; activate via QDRANT_ENABLED=true when approved passage corpus justifies semantic indexing.",
        }

    def hybrid_candidate_search(
        self,
        query_text: str,
        metadata_filters: dict | None = None,
        limit: int = 10,
    ) -> dict:
        if not self.enabled:
            return {
                "enabled": False,
                "candidates": [],
                "note": "Qdrant vector retrieval is not enabled; use metadata and FalkorDB graph queries.",
            }
        # Prepared extension point for Stage 4/5 activation once embedding model & Qdrant container are enabled
        return {
            "enabled": True,
            "query": query_text,
            "filters": metadata_filters or {},
            "limit": limit,
            "candidates": [],
        }

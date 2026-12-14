"""Model and Embedding provider adapters for the official FalkorDB GraphRAG SDK.

Supports:
  - `LiteLLM` & `LiteLLMEmbedder` from `graphrag_sdk` when configured via environment variables
    (`GRAPHRAG_LLM_MODEL`, `GRAPHRAG_EXTRACTION_MODEL`, `GRAPHRAG_EMBEDDING_MODEL`, or `LLM_MODEL`).
  - Deterministic, zero-hallucination `CharacterNGramEmbedder(Embedder)` (Unicode character 2-4 gram
    + phonetic-normalized feature hashing, L2-normalized) when no external embedding API is configured,
    enabling real FalkorDB vector index creation & cosine similarity retrieval across Kannada, Sanskrit,
    Prakrit, and IAST transliterations without requiring paid keys.
  - Strict, honest `UnconfiguredGraphRAGLLM(LLMInterface)` when no LLM provider is configured:
    never fabricates translations or historical claims; raises `GraphRAGProviderUnavailableError`.
"""

from __future__ import annotations

import hashlib
import math
import unicodedata
from typing import Any

from graphrag_sdk import Embedder, LiteLLM, LiteLLMEmbedder, LLMInterface
from graphrag_sdk.core.models import ChatMessage, LLMResponse

from siri_bhoovalaya.config import get_settings


class GraphRAGProviderUnavailableError(RuntimeError):
    """Raised when an LLM-backed GraphRAG operation is requested without a configured LLM provider."""


class CharacterNGramEmbedder(Embedder):
    """Deterministic, script-aware Unicode character n-gram embedder compatible with `graphrag_sdk.Embedder`.

    Produces reproducible L2-normalized dense float32 vectors of dimension `dimensions` (default 256)
    covering Kannada, Devanagari, and Latin/IAST transliteration n-grams so FalkorDB's native HNSW
    vector index (`db.idx.vector.queryNodes`) works deterministically in both air-gapped and cloud setups.
    """

    def __init__(self, dimensions: int = 256) -> None:
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return f"siri-bhoovalaya/unicode-ngram-v1-{self._dimensions}d"

    def _embed_single(self, text: str) -> list[float]:
        norm = unicodedata.normalize("NFC", (text or "").strip().lower())
        vec = [0.0] * self._dimensions
        if not norm:
            vec[0] = 1.0
            return vec

        # Word tokens + character 2/3/4-grams (captures Kannada/Sanskrit/Prakrit morphology & sandhi)
        tokens = norm.split()
        features: list[tuple[str, float]] = []
        for tok in tokens:
            features.append((f"w:{tok}", 2.0))
            padded = f"^{tok}$"
            for n in (2, 3, 4):
                if len(padded) >= n:
                    for i in range(len(padded) - n + 1):
                        features.append((f"g{n}:{padded[i : i + n]}", 1.0))

        for feat, weight in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign * weight

        norm_l2 = math.sqrt(sum(v * v for v in vec))
        if norm_l2 > 0.0:
            vec = [v / norm_l2 for v in vec]
        else:
            vec[0] = 1.0
        return vec

    def embed_query(self, text: str, **kwargs: Any) -> list[float]:
        return self._embed_single(text)

    def embed_documents(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        return [self._embed_single(t) for t in texts]

    async def aembed_query(self, text: str, **kwargs: Any) -> list[float]:
        return self._embed_single(text)

    async def aembed_documents(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        return [self._embed_single(t) for t in texts]


class UnconfiguredGraphRAGLLM(LLMInterface):
    """Explicitly honest placeholder LLM when no `GRAPHRAG_LLM_MODEL` / `LLM_PROVIDER` is configured."""

    def __init__(self) -> None:
        super().__init__(model_name="unconfigured")

    def invoke(self, messages: list[ChatMessage], **kwargs: Any) -> LLMResponse:
        raise GraphRAGProviderUnavailableError(
            "GraphRAG LLM provider is not configured. Set GRAPHRAG_LLM_MODEL "
            "(e.g., 'openai/gpt-4o-mini', 'gemini/gemini-2.0-flash', or 'ollama/llama3.1') "
            "and the corresponding provider API key in server environment variables."
        )

    async def ainvoke(self, messages: list[ChatMessage], **kwargs: Any) -> LLMResponse:
        return self.invoke(messages, **kwargs)

    def complete(self, messages: list[ChatMessage], **kwargs: Any) -> LLMResponse:
        return self.invoke(messages, **kwargs)


def resolve_graphrag_llm_model_name() -> str:
    """Resolve the configured LiteLLM model string from server environment settings."""
    settings = get_settings()
    if settings.graphrag_llm_model.strip():
        return settings.graphrag_llm_model.strip()
    if settings.llm_provider.strip() and settings.llm_provider.strip().lower() != "none" and settings.llm_model.strip():
        prov = settings.llm_provider.strip().lower()
        model = settings.llm_model.strip()
        if "/" in model:
            return model
        if prov == "openai_compatible":
            return f"openai/{model}"
        return f"{prov}/{model}"
    return ""


def build_graphrag_llm(*, role: str = "generation") -> tuple[LLMInterface, dict[str, Any]]:
    """Construct the official `graphrag_sdk.LiteLLM` provider or honest unconfigured adapter."""
    settings = get_settings()
    model_name = (
        settings.graphrag_extraction_model.strip()
        if role == "extraction" and settings.graphrag_extraction_model.strip()
        else resolve_graphrag_llm_model_name()
    )
    if not model_name:
        return UnconfiguredGraphRAGLLM(), {
            "configured": False,
            "provider": "unconfigured",
            "model": None,
            "role": role,
            "required_env": ["GRAPHRAG_LLM_MODEL (or LLM_PROVIDER + LLM_MODEL)", "Provider API key (e.g., OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY)"],
        }

    kwargs: dict[str, Any] = {"model": model_name}
    if settings.llm_api_base.strip():
        kwargs["api_base"] = settings.llm_api_base.strip()
    if settings.llm_api_key.strip():
        kwargs["api_key"] = settings.llm_api_key.strip()
    llm = LiteLLM(**kwargs)
    return llm, {
        "configured": True,
        "provider": "litellm",
        "model": model_name,
        "role": role,
    }


def build_graphrag_embedder() -> tuple[Embedder, dict[str, Any]]:
    """Construct `LiteLLMEmbedder` if configured, otherwise deterministic local `CharacterNGramEmbedder`."""
    settings = get_settings()
    dim = int(settings.graphrag_embedding_dimensions or 256)
    emb_model = settings.graphrag_embedding_model.strip()
    if emb_model:
        kwargs: dict[str, Any] = {"model": emb_model, "dimensions": dim}
        if settings.llm_api_base.strip():
            kwargs["api_base"] = settings.llm_api_base.strip()
        if settings.llm_api_key.strip():
            kwargs["api_key"] = settings.llm_api_key.strip()
        emb = LiteLLMEmbedder(**kwargs)
        return emb, {
            "configured": True,
            "provider": "litellm",
            "model": emb_model,
            "dimensions": dim,
            "is_local_fallback": False,
        }

    local_emb = CharacterNGramEmbedder(dimensions=dim)
    return local_emb, {
        "configured": True,
        "provider": "local_unicode_ngram",
        "model": local_emb.model_name,
        "dimensions": dim,
        "is_local_fallback": True,
        "note": "Using deterministic local 256-dim Unicode n-gram embedder; set GRAPHRAG_EMBEDDING_MODEL to switch to a neural embedding model (requires versioned re-indexing).",
    }

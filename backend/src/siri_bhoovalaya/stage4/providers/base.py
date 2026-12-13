"""Base contracts and exception types for provider-independent model adapters."""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Any
from pydantic import BaseModel, Field


class ModelProviderUnavailableError(RuntimeError):
    """Raised when no real model provider is configured or credentials are missing."""


class ModelInvocationError(RuntimeError):
    """Raised when a configured external model provider fails after retries."""


class ModelCapability(BaseModel):
    tool_calling: bool = False
    structured_output: bool = False
    streaming: bool = False
    vision: bool = False
    reasoning: bool = False


class ModelUsage(BaseModel):
    tokens_prompt: int = 0
    tokens_completion: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None
    latency_ms: float = 0.0


class ToolCallRequest(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ModelResponse(BaseModel):
    content: str = ""
    structured_json: dict[str, Any] | list[Any] | None = None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    usage: ModelUsage = Field(default_factory=ModelUsage)
    provider: str
    model: str
    finish_reason: str | None = None
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ModelProviderStatus(BaseModel):
    configured: bool
    available: bool
    provider: str
    model: str | None = None
    api_base: str | None = None
    api_key_configured: bool = False
    capabilities: ModelCapability = Field(default_factory=ModelCapability)
    reason: str | None = None


class BaseModelAdapter(ABC):
    """Abstract provider-independent model adapter."""

    provider_name: str = "unknown"

    def __init__(
        self,
        *,
        model: str,
        api_base: str = "",
        api_key: str = "",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        temperature: float = 0.1,
        cost_rates: dict[str, dict[str, float]] | None = None,
    ) -> None:
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, max_retries)
        self.temperature = temperature
        self.cost_rates = cost_rates or {}

    def estimate_cost(self, prompt_tokens: int, completion_tokens: int) -> float | None:
        rate = self.cost_rates.get(self.model)
        if not isinstance(rate, dict):
            return None
        in_rate = float(rate.get("input", 0.0))
        out_rate = float(rate.get("output", 0.0))
        if in_rate == 0.0 and out_rate == 0.0:
            return None
        return round((prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0, 8)

    @abstractmethod
    def capabilities(self) -> ModelCapability:
        raise NotImplementedError

    @abstractmethod
    def status(self) -> ModelProviderStatus:
        raise NotImplementedError

    @abstractmethod
    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        raise NotImplementedError

    def stream_complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Default streaming fallback emits complete delta + final usage chunk."""
        res = self.complete(
            messages,
            tools=tools,
            timeout_seconds=timeout_seconds,
            temperature=temperature,
        )
        if res.content:
            yield {"event": "delta", "content": res.content}
        yield {"event": "done", "response": res.model_dump()}

    @abstractmethod
    def probe(self) -> dict[str, Any]:
        """Verify live reachability of the provider endpoint."""
        raise NotImplementedError

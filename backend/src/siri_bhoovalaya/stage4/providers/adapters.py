"""Concrete HTTP adapters for OpenAI-compatible, Anthropic, Gemini, Ollama, and unconfigured providers."""

from collections.abc import Iterator
import json
import time
from typing import Any
import httpx

from siri_bhoovalaya.logging_config import get_logger
from siri_bhoovalaya.stage4.providers.base import (
    BaseModelAdapter,
    ModelCapability,
    ModelInvocationError,
    ModelProviderStatus,
    ModelProviderUnavailableError,
    ModelResponse,
    ModelUsage,
    ToolCallRequest,
)

logger = get_logger(__name__)


def _parse_json_maybe(raw: str | None) -> dict | list | None:
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            text = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]).strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, (dict, list)):
            return parsed
    except Exception:  # noqa: BLE001
        return None
    return None


class UnavailableModelAdapter(BaseModelAdapter):
    """Explicit adapter when no external LLM provider is configured. Never fabricates output."""

    provider_name = "none"

    def __init__(self, *, reason: str, provider: str = "none", model: str = "") -> None:
        super().__init__(model=model)
        self.reason = reason
        self.provider_name = provider or "none"

    def capabilities(self) -> ModelCapability:
        return ModelCapability()

    def status(self) -> ModelProviderStatus:
        return ModelProviderStatus(
            configured=False,
            available=False,
            provider=self.provider_name,
            model=self.model or None,
            api_key_configured=False,
            capabilities=self.capabilities(),
            reason=self.reason,
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        raise ModelProviderUnavailableError(self.reason)

    def probe(self) -> dict[str, Any]:
        return {
            "configured": False,
            "available": False,
            "provider": self.provider_name,
            "reason": self.reason,
        }


class OpenAICompatibleAdapter(BaseModelAdapter):
    """Adapter for OpenAI-compatible HTTP APIs (OpenAI, vLLM, OpenRouter, Ollama /v1, Groq)."""

    provider_name = "openai_compatible"

    def capabilities(self) -> ModelCapability:
        return ModelCapability(
            tool_calling=True,
            structured_output=True,
            streaming=True,
            vision=True,
            reasoning=True,
        )

    def status(self) -> ModelProviderStatus:
        ok = bool(self.api_base and self.model)
        return ModelProviderStatus(
            configured=ok,
            available=ok,
            provider=self.provider_name,
            model=self.model or None,
            api_base=self.api_base or None,
            api_key_configured=bool(self.api_key),
            capabilities=self.capabilities(),
            reason=None if ok else "Missing api_base or model name.",
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        if not self.api_base or not self.model:
            raise ModelProviderUnavailableError("OpenAI-compatible provider missing api_base or model.")
        url = f"{self.api_base}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if response_schema is not None and not tools:
            payload["response_format"] = {"type": "json_object"}

        timeout = timeout_seconds or self.timeout_seconds
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(url, headers=self._headers(), json=payload)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code >= 500 or resp.status_code == 429:
                    raise ModelInvocationError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                if resp.status_code >= 400:
                    raise ModelInvocationError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                content = msg.get("content") or ""
                parsed_tools: list[ToolCallRequest] = []
                for tc in msg.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args_raw = fn.get("arguments") or "{}"
                    try:
                        args = json.loads(args_raw) if isinstance(args_raw, str) else dict(args_raw)
                    except Exception:  # noqa: BLE001
                        args = {"raw": args_raw}
                    parsed_tools.append(
                        ToolCallRequest(
                            id=str(tc.get("id") or f"tc_{len(parsed_tools)}"),
                            name=str(fn.get("name") or ""),
                            arguments=args,
                        )
                    )
                usage_raw = data.get("usage") or {}
                p_tok = int(usage_raw.get("prompt_tokens") or 0)
                c_tok = int(usage_raw.get("completion_tokens") or 0)
                t_tok = int(usage_raw.get("total_tokens") or (p_tok + c_tok))
                return ModelResponse(
                    content=content,
                    structured_json=_parse_json_maybe(content),
                    tool_calls=parsed_tools,
                    usage=ModelUsage(
                        tokens_prompt=p_tok,
                        tokens_completion=c_tok,
                        total_tokens=t_tok,
                        estimated_cost_usd=self.estimate_cost(p_tok, c_tok),
                        latency_ms=latency_ms,
                    ),
                    provider=self.provider_name,
                    model=str(data.get("model") or self.model),
                    finish_reason=choice.get("finish_reason"),
                    raw_metadata={"id": data.get("id")},
                )
            except (httpx.HTTPError, ModelInvocationError) as exc:
                last_exc = exc
                logger.warning("llm_call_retry", provider=self.provider_name, attempt=attempt, error=str(exc))
                if attempt < self.max_retries:
                    time.sleep(min(2.0, 0.4 * (2**attempt)))
        raise ModelInvocationError(f"Provider call failed after {self.max_retries + 1} attempts: {last_exc}")

    def stream_complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> Iterator[dict[str, Any]]:
        if not self.api_base or not self.model:
            raise ModelProviderUnavailableError("OpenAI-compatible provider missing api_base or model.")
        url = f"{self.api_base}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
        acc_text = []
        with httpx.Client(timeout=timeout_seconds or self.timeout_seconds) as client:
            with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    raise ModelInvocationError(f"HTTP {resp.status_code}")
                for line in resp.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        parsed = json.loads(chunk)
                        delta = ((parsed.get("choices") or [{}])[0].get("delta") or {}).get("content")
                        if delta:
                            acc_text.append(delta)
                            yield {"event": "delta", "content": delta}
                    except Exception:  # noqa: BLE001
                        continue
        yield {
            "event": "done",
            "response": ModelResponse(
                content="".join(acc_text),
                structured_json=_parse_json_maybe("".join(acc_text)),
                provider=self.provider_name,
                model=self.model,
            ).model_dump(),
        }

    def probe(self) -> dict[str, Any]:
        if not self.api_base or not self.model:
            return {"configured": False, "available": False, "reason": "Missing api_base or model."}
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=min(10.0, self.timeout_seconds)) as client:
                resp = client.get(f"{self.api_base}/models", headers=self._headers())
            return {
                "configured": True,
                "available": resp.status_code < 400,
                "status_code": resp.status_code,
                "provider": self.provider_name,
                "model": self.model,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "configured": True,
                "available": False,
                "provider": self.provider_name,
                "model": self.model,
                "error": str(exc),
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }


class AnthropicAdapter(BaseModelAdapter):
    """Adapter for Anthropic Messages API (`/v1/messages`)."""

    provider_name = "anthropic"

    def capabilities(self) -> ModelCapability:
        return ModelCapability(
            tool_calling=True,
            structured_output=True,
            streaming=True,
            vision=True,
            reasoning=True,
        )

    def status(self) -> ModelProviderStatus:
        ok = bool(self.api_key and self.model)
        return ModelProviderStatus(
            configured=ok,
            available=ok,
            provider=self.provider_name,
            model=self.model or None,
            api_base=self.api_base or "https://api.anthropic.com",
            api_key_configured=bool(self.api_key),
            capabilities=self.capabilities(),
            reason=None if ok else "Missing Anthropic API key or model.",
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        if not self.api_key or not self.model:
            raise ModelProviderUnavailableError("Anthropic provider missing api_key or model.")
        base = self.api_base or "https://api.anthropic.com"
        system_parts = [m["content"] for m in messages if m.get("role") == "system"]
        conv_msgs = [
            {"role": m["role"], "content": m["content"]}
            for m in messages
            if m.get("role") in ("user", "assistant")
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 2048,
            "messages": conv_msgs,
            "temperature": self.temperature if temperature is None else temperature,
        }
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            payload["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                    "input_schema": t["function"].get("parameters", {"type": "object", "properties": {}}),
                }
                for t in tools
                if "function" in t
            ]
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        timeout = timeout_seconds or self.timeout_seconds
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(f"{base}/v1/messages", headers=headers, json=payload)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code >= 400:
                    raise ModelInvocationError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                text_parts: list[str] = []
                tool_calls: list[ToolCallRequest] = []
                for blk in data.get("content") or []:
                    if blk.get("type") == "text":
                        text_parts.append(blk.get("text") or "")
                    elif blk.get("type") == "tool_use":
                        tool_calls.append(
                            ToolCallRequest(
                                id=str(blk.get("id") or f"tc_{len(tool_calls)}"),
                                name=str(blk.get("name") or ""),
                                arguments=dict(blk.get("input") or {}),
                            )
                        )
                content = "\n".join(text_parts)
                usage_raw = data.get("usage") or {}
                p_tok = int(usage_raw.get("input_tokens") or 0)
                c_tok = int(usage_raw.get("output_tokens") or 0)
                return ModelResponse(
                    content=content,
                    structured_json=_parse_json_maybe(content),
                    tool_calls=tool_calls,
                    usage=ModelUsage(
                        tokens_prompt=p_tok,
                        tokens_completion=c_tok,
                        total_tokens=p_tok + c_tok,
                        estimated_cost_usd=self.estimate_cost(p_tok, c_tok),
                        latency_ms=latency_ms,
                    ),
                    provider=self.provider_name,
                    model=str(data.get("model") or self.model),
                    finish_reason=data.get("stop_reason"),
                )
            except (httpx.HTTPError, ModelInvocationError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(min(2.0, 0.4 * (2**attempt)))
        raise ModelInvocationError(f"Anthropic call failed: {last_exc}")

    def probe(self) -> dict[str, Any]:
        return {
            "configured": bool(self.api_key and self.model),
            "available": bool(self.api_key and self.model),
            "provider": self.provider_name,
            "model": self.model,
        }


class GeminiAdapter(BaseModelAdapter):
    """Adapter for Google Gemini Generative Language REST API."""

    provider_name = "gemini"

    def capabilities(self) -> ModelCapability:
        return ModelCapability(
            tool_calling=True,
            structured_output=True,
            streaming=True,
            vision=True,
            reasoning=True,
        )

    def status(self) -> ModelProviderStatus:
        ok = bool(self.api_key and self.model)
        return ModelProviderStatus(
            configured=ok,
            available=ok,
            provider=self.provider_name,
            model=self.model or None,
            api_base=self.api_base or "https://generativelanguage.googleapis.com/v1beta",
            api_key_configured=bool(self.api_key),
            capabilities=self.capabilities(),
            reason=None if ok else "Missing Gemini API key or model.",
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
        timeout_seconds: float | None = None,
        temperature: float | None = None,
    ) -> ModelResponse:
        if not self.api_key or not self.model:
            raise ModelProviderUnavailableError("Gemini provider missing api_key or model.")
        base = self.api_base or "https://generativelanguage.googleapis.com/v1beta"
        url = f"{base}/models/{self.model}:generateContent?key={self.api_key}"
        system_texts = [m["content"] for m in messages if m.get("role") == "system"]
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": [{"text": str(m.get("content") or "")}],
            }
            for m in messages
            if m.get("role") != "system"
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": self.temperature if temperature is None else temperature},
        }
        if system_texts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_texts)}]}
        if response_schema is not None and not tools:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t["function"]["name"],
                            "description": t["function"].get("description", ""),
                            "parameters": t["function"].get("parameters", {"type": "object", "properties": {}}),
                        }
                        for t in tools
                        if "function" in t
                    ]
                }
            ]
        timeout = timeout_seconds or self.timeout_seconds
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(url, json=payload)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code >= 400:
                    raise ModelInvocationError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                data = resp.json()
                cand = (data.get("candidates") or [{}])[0]
                parts = (cand.get("content") or {}).get("parts") or []
                text_parts: list[str] = []
                tool_calls: list[ToolCallRequest] = []
                for p in parts:
                    if "text" in p:
                        text_parts.append(p["text"])
                    if "functionCall" in p:
                        fc = p["functionCall"]
                        tool_calls.append(
                            ToolCallRequest(
                                id=f"tc_{len(tool_calls)}",
                                name=str(fc.get("name") or ""),
                                arguments=dict(fc.get("args") or {}),
                            )
                        )
                content = "\n".join(text_parts)
                meta = data.get("usageMetadata") or {}
                p_tok = int(meta.get("promptTokenCount") or 0)
                c_tok = int(meta.get("candidatesTokenCount") or 0)
                return ModelResponse(
                    content=content,
                    structured_json=_parse_json_maybe(content),
                    tool_calls=tool_calls,
                    usage=ModelUsage(
                        tokens_prompt=p_tok,
                        tokens_completion=c_tok,
                        total_tokens=p_tok + c_tok,
                        estimated_cost_usd=self.estimate_cost(p_tok, c_tok),
                        latency_ms=latency_ms,
                    ),
                    provider=self.provider_name,
                    model=self.model,
                    finish_reason=cand.get("finishReason"),
                )
            except (httpx.HTTPError, ModelInvocationError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(min(2.0, 0.4 * (2**attempt)))
        raise ModelInvocationError(f"Gemini call failed: {last_exc}")

    def probe(self) -> dict[str, Any]:
        if not self.api_key or not self.model:
            return {"configured": False, "available": False, "reason": "Missing Gemini API key or model."}
        base = self.api_base or "https://generativelanguage.googleapis.com/v1beta"
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=min(10.0, self.timeout_seconds)) as client:
                resp = client.get(f"{base}/models/{self.model}?key={self.api_key}")
            return {
                "configured": True,
                "available": resp.status_code < 400,
                "status_code": resp.status_code,
                "provider": self.provider_name,
                "model": self.model,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        except Exception as exc:  # noqa: BLE001
            return {"configured": True, "available": False, "provider": self.provider_name, "error": str(exc)}

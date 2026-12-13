"""Per-agent model adapter factory and runtime provider registry."""

import json
from typing import Any

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.stage4.providers.adapters import (
    AnthropicAdapter,
    GeminiAdapter,
    OpenAICompatibleAdapter,
    UnavailableModelAdapter,
)
from siri_bhoovalaya.stage4.providers.base import BaseModelAdapter

LIGHTWEIGHT_AGENTS = {
    "vision_digitization_agent",
    "pdf_matrix_reference_agent",
    "script_phonetic_agent",
    "script_glyph_agent",
    "bandha_decoding_agent",
    "poem_kannada_text_agent",
}

REASONING_AGENTS = {
    "orchestrator_agent",
    "spatial_structure_agent",
    "historical_research_agent",
    "hypothesis_agent",
    "adversarial_verifier",
}


def _safe_json_dict(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _resolve_model_for_agent(agent_name: str) -> str:
    settings = get_settings()
    overrides = _safe_json_dict(settings.llm_agent_models_json)
    if agent_name in overrides and str(overrides[agent_name]).strip():
        return str(overrides[agent_name]).strip()
    if agent_name in LIGHTWEIGHT_AGENTS and settings.llm_fast_model.strip():
        return settings.llm_fast_model.strip()
    if agent_name in REASONING_AGENTS and settings.llm_reasoning_model.strip():
        return settings.llm_reasoning_model.strip()
    return settings.llm_model.strip()


def get_agent_model_adapter(agent_name: str) -> BaseModelAdapter:
    """Resolve the real configured model adapter for a specialist agent.

    Never fabricates or falls back to fake AI output when unconfigured.
    """
    settings = get_settings()
    provider = (settings.llm_provider or "none").strip().lower()
    if not provider or provider == "none":
        return UnavailableModelAdapter(
            provider="none",
            reason=(
                "No LLM provider configured (LLM_PROVIDER is unset or 'none'). "
                "Deterministic tools and explicit research data remain active; generative AI synthesis is UNAVAILABLE."
            ),
        )

    model = _resolve_model_for_agent(agent_name)
    if not model:
        return UnavailableModelAdapter(
            provider=provider,
            reason=f"LLM_PROVIDER='{provider}' is set but no model is configured for agent '{agent_name}'.",
        )

    cost_rates = _safe_json_dict(settings.llm_cost_rates_json)
    api_base = settings.llm_api_base.strip()
    api_key = settings.llm_api_key.strip()

    if provider in ("openai", "openai_compatible", "ollama"):
        if provider == "ollama" and not api_base:
            api_base = "http://localhost:11434/v1"
        elif provider == "openai" and not api_base:
            api_base = "https://api.openai.com/v1"
        if not api_base:
            return UnavailableModelAdapter(
                provider=provider,
                model=model,
                reason=f"LLM_PROVIDER='{provider}' requires LLM_API_BASE to be configured.",
            )
        if provider != "ollama" and not api_key:
            return UnavailableModelAdapter(
                provider=provider,
                model=model,
                reason=f"LLM_PROVIDER='{provider}' requires LLM_API_KEY in environment.",
            )
        return OpenAICompatibleAdapter(
            model=model,
            api_base=api_base,
            api_key=api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            temperature=settings.llm_temperature,
            cost_rates=cost_rates,
        )

    if provider == "anthropic":
        if not api_key:
            return UnavailableModelAdapter(
                provider=provider,
                model=model,
                reason="LLM_PROVIDER='anthropic' requires LLM_API_KEY in environment.",
            )
        return AnthropicAdapter(
            model=model,
            api_base=api_base or "https://api.anthropic.com",
            api_key=api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            temperature=settings.llm_temperature,
            cost_rates=cost_rates,
        )

    if provider == "gemini":
        if not api_key:
            return UnavailableModelAdapter(
                provider=provider,
                model=model,
                reason="LLM_PROVIDER='gemini' requires LLM_API_KEY in environment.",
            )
        return GeminiAdapter(
            model=model,
            api_base=api_base or "https://generativelanguage.googleapis.com/v1beta",
            api_key=api_key,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            temperature=settings.llm_temperature,
            cost_rates=cost_rates,
        )

    return UnavailableModelAdapter(
        provider=provider,
        model=model,
        reason=f"Unsupported LLM_PROVIDER '{provider}'. Expected openai_compatible, ollama, anthropic, gemini, or none.",
    )


def get_model_registry_status() -> dict[str, Any]:
    """Return safe, secret-free status of provider configuration and per-agent routing."""
    agents = sorted(LIGHTWEIGHT_AGENTS | REASONING_AGENTS)
    per_agent = {name: get_agent_model_adapter(name).status().model_dump() for name in agents}
    orchestrator_status = per_agent["orchestrator_agent"]
    return {
        "ai_inference_status": "AVAILABLE" if orchestrator_status["available"] else "UNAVAILABLE",
        "primary_status": orchestrator_status,
        "agent_routing": per_agent,
        "deterministic_pipeline_status": "AVAILABLE",
    }


def probe_configured_provider() -> dict[str, Any]:
    """Run live reachability probe against the configured orchestrator model adapter."""
    adapter = get_agent_model_adapter("orchestrator_agent")
    return adapter.probe()

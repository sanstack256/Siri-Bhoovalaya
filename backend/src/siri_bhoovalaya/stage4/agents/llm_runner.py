"""Bounded, permission-enforced LLM tool-calling execution helper for Stage 4 specialist agents.

Strictly never fabricates AI output:
- Returns status='UNAVAILABLE' when no real LLM provider is configured.
- Returns status='FAILED' with exact error message if the configured provider errors.
- Enforces least-privilege AGENT_TOOL_PERMISSIONS and WorkflowBudgetConfig on every tool call.
"""

from collections.abc import Callable
import json
from typing import Any
from sqlalchemy.orm import Session

from siri_bhoovalaya.stage4.agents.contracts import (
    AGENT_TOOL_PERMISSIONS,
    sanitize_untrusted_text,
)
from siri_bhoovalaya.stage4.providers import (
    ModelInvocationError,
    ModelProviderUnavailableError,
    get_agent_model_adapter,
)
from siri_bhoovalaya.stage4.tools.registry import dispatch_tool, get_openai_tool_specs


def run_llm_agent_loop(
    db: Session,
    *,
    agent_name: str,
    execute_tool: Callable[[str, str, dict, Callable[[], Any]], Any],
    system_prompt: str,
    user_prompt: str,
    max_tool_turns: int = 3,
    response_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a real bounded tool-calling LLM reasoning loop if a provider is configured."""
    adapter = get_agent_model_adapter(agent_name)
    st = adapter.status()
    if not st.available:
        return {
            "ai_status": "UNAVAILABLE",
            "reason": st.reason or "LLM provider is not configured.",
            "provider": st.provider,
            "model": st.model,
            "tokens_prompt": 0,
            "tokens_completion": 0,
            "total_tokens": 0,
            "estimated_cost_usd": None,
            "content": None,
            "structured_json": None,
        }

    allowed = AGENT_TOOL_PERMISSIONS.get(agent_name, set())
    tools = get_openai_tool_specs(allowed)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": sanitize_untrusted_text(user_prompt, max_len=6000)[0]},
    ]

    total_p = 0
    total_c = 0
    total_cost: float | None = None
    last_resp = None

    try:
        for _turn in range(max_tool_turns):
            resp = adapter.complete(
                messages,
                tools=tools if tools else None,
                response_schema=response_schema if not tools else None,
            )
            last_resp = resp
            total_p += resp.usage.tokens_prompt
            total_c += resp.usage.tokens_completion
            if resp.usage.estimated_cost_usd is not None:
                total_cost = round((total_cost or 0.0) + resp.usage.estimated_cost_usd, 8)

            if not resp.tool_calls:
                break

            assistant_tool_calls = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                }
                for tc in resp.tool_calls
            ]
            messages.append(
                {
                    "role": "assistant",
                    "content": resp.content or "",
                    "tool_calls": assistant_tool_calls,
                }
            )
            for tc in resp.tool_calls:
                tool_res = execute_tool(
                    agent_name,
                    tc.name,
                    tc.arguments,
                    lambda t_name=tc.name, t_args=tc.arguments: dispatch_tool(db, t_name, t_args),
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": sanitize_untrusted_text(
                            json.dumps(tool_res, ensure_ascii=False, default=str),
                            max_len=4000,
                        )[0],
                    }
                )
        else:
            # Final synthesis pass without tool calls if budget turns exhausted
            resp = adapter.complete(messages, tools=None, response_schema=response_schema)
            last_resp = resp
            total_p += resp.usage.tokens_prompt
            total_c += resp.usage.tokens_completion
            if resp.usage.estimated_cost_usd is not None:
                total_cost = round((total_cost or 0.0) + resp.usage.estimated_cost_usd, 8)

        return {
            "ai_status": "AVAILABLE",
            "reason": None,
            "provider": last_resp.provider if last_resp else st.provider,
            "model": last_resp.model if last_resp else st.model,
            "tokens_prompt": total_p,
            "tokens_completion": total_c,
            "total_tokens": total_p + total_c,
            "estimated_cost_usd": total_cost,
            "content": last_resp.content if last_resp else "",
            "structured_json": last_resp.structured_json if last_resp else None,
        }
    except ModelProviderUnavailableError as exc:
        return {
            "ai_status": "UNAVAILABLE",
            "reason": str(exc),
            "provider": st.provider,
            "model": st.model,
            "tokens_prompt": total_p,
            "tokens_completion": total_c,
            "total_tokens": total_p + total_c,
            "estimated_cost_usd": total_cost,
            "content": None,
            "structured_json": None,
        }
    except ModelInvocationError as exc:
        return {
            "ai_status": "FAILED",
            "reason": str(exc),
            "provider": st.provider,
            "model": st.model,
            "tokens_prompt": total_p,
            "tokens_completion": total_c,
            "total_tokens": total_p + total_c,
            "estimated_cost_usd": total_cost,
            "content": None,
            "structured_json": None,
        }

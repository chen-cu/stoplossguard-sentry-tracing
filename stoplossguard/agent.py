"""StopLossGuard — Custom Multi-Turn Pre-Trade Risk Agent instrumented with Sentry 3.x."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Callable

from google import genai
from google.genai import types
import sentry_sdk
from sentry_sdk.consts import OP, SPANDATA
from sentry_sdk.traces import SpanStatus

from . import tools_v1, tools_v2

# Approximate Gemini Flash-Lite list pricing ($/1M tokens) for consistent cost tracking
INPUT_COST_PER_1M = 0.075
OUTPUT_COST_PER_1M = 0.30

SYSTEM_PROMPT_V1 = """You are StopLossGuard, a pre-trade risk and portfolio compliance assistant for a Taiwan equity trading desk.
Use the available tools to check portfolio holdings, quotes, order history, calendar restrictions, and position impact before answering.
Always report concrete numbers (position %, cash %, fees, stop-loss) and end with a clear PASS, WARN, or BLOCK verdict when evaluating an order."""

SYSTEM_PROMPT_V2 = """You are StopLossGuard v2, a strict pre-trade risk and portfolio compliance assistant for a Taiwan equity trading desk.
Rules:
1. Always rely on tool outputs for exact prices, disposition/halt status, position weights, cash reserves, fees, and stop-loss levels. Never do mental math when a tool can compute it.
2. If a tool returns a non-retryable ToolLookupError (e.g. unsupported US ticker), immediately accept the error and report it clearly — DO NOT retry with guessed ticker aliases.
3. If an order is resized in a follow-up turn, ALWAYS re-run calculate_position_impact with the new share count.
4. Keep responses concise, structured, and end order evaluations with an explicit PASS or BLOCK verdict."""


def _tool_map(mode: str) -> tuple[list[Callable[..., Any]], dict[str, Callable[..., Any]]]:
    funcs = tools_v1.TOOLS_V1 if mode == "v1" else tools_v2.TOOLS_V2
    return funcs, {fn.__name__: fn for fn in funcs}


def _estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return round(
        (input_tokens / 1_000_000) * INPUT_COST_PER_1M
        + (output_tokens / 1_000_000) * OUTPUT_COST_PER_1M,
        6,
    )


def _compact_history_for_v2(history: list[types.Content]) -> list[types.Content]:
    """Keep user/assistant turns and compact older raw tool response blobs.

    This prevents Turn 1 tool payloads from being re-billed on Turn 2 and Turn 3
    while preserving every exact figure synthesized into the assistant's prior replies.
    """
    compacted: list[types.Content] = []
    for msg in history:
        if msg.role in ("user", "model"):
            text_parts = [p for p in (msg.parts or []) if getattr(p, "text", None)]
            if text_parts:
                compacted.append(types.Content(role=msg.role, parts=text_parts))
    return compacted


class StopLossGuardAgent:
    """Multi-turn Gemini agent with Sentry Agent Tracing + Conversations."""

    def __init__(
        self,
        mode: str = "v1",
        conversation_id: str | None = None,
        scenario_id: str = "interactive",
        model: str | None = None,
    ) -> None:
        if mode not in ("v1", "v2"):
            raise ValueError(f"Unsupported mode: {mode}")
        self.mode = mode
        self.version = "1.0.0" if mode == "v1" else "2.0.0"
        self.agent_name = f"StopLossGuard-{mode}"
        self.conversation_id = conversation_id or f"conv_{mode}_{int(time.time())}"
        self.scenario_id = scenario_id
        self.model = model or os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

        api_key = os.environ.get("GOOGLE_CLOUD_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("Missing GOOGLE_CLOUD_API_KEY or GEMINI_API_KEY in environment.")
        self.client = genai.Client(api_key=api_key)

        self.tool_list, self.tool_registry = _tool_map(mode)
        self.system_prompt = SYSTEM_PROMPT_V1 if mode == "v1" else SYSTEM_PROMPT_V2
        self.history: list[types.Content] = []
        self.turn_index = 0
        self.max_tool_rounds = 6 if mode == "v1" else 5

    def ask(self, user_message: str) -> dict[str, Any]:
        """Run one user turn inside a fresh Sentry trace linked to this conversation."""
        self.turn_index += 1
        t0 = time.perf_counter()

        turn_input_tokens = 0
        turn_output_tokens = 0
        llm_calls = 0
        tool_calls_log: list[dict[str, Any]] = []
        tool_error_count = 0
        silent_empty_tool_count = 0
        tool_cache: dict[str, dict[str, Any]] = {}
        final_answer = ""
        trace_id = ""

        # Prepare conversation history for this turn
        if self.mode == "v2":
            self.history = _compact_history_for_v2(self.history)

        self.history.append(
            types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
        )

        with sentry_sdk.isolation_scope() as scope:
            sentry_sdk.new_trace()
            scope.set_conversation_id(self.conversation_id)
            scope.set_tag("agent.mode", self.mode)
            scope.set_tag("agent.version", self.version)
            scope.set_tag("scenario.id", self.scenario_id)
            scope.set_tag("conversation.turn", str(self.turn_index))
            scope.set_attribute("gen_ai.conversation.id", self.conversation_id)

            with sentry_sdk.start_span(
                name=f"invoke_agent {self.agent_name}",
                attributes={
                    "sentry.op": OP.GEN_AI_INVOKE_AGENT,
                    SPANDATA.GEN_AI_OPERATION_NAME: "invoke_agent",
                    SPANDATA.GEN_AI_AGENT_NAME: self.agent_name,
                    SPANDATA.GEN_AI_REQUEST_MODEL: self.model,
                    SPANDATA.GEN_AI_CONVERSATION_ID: self.conversation_id,
                    "agent.mode": self.mode,
                    "agent.version": self.version,
                    "scenario.id": self.scenario_id,
                    "conversation.turn": self.turn_index,
                    SPANDATA.GEN_AI_INPUT_MESSAGES: json.dumps(
                        [{"role": "user", "content": user_message}]
                    ),
                },
            ) as agent_span:
                trace_id = getattr(agent_span, "trace_id", "") or ""

                for round_idx in range(1, self.max_tool_rounds + 1):
                    response = None
                    for attempt in range(4):
                        try:
                            response = self.client.models.generate_content(
                                model=self.model,
                                contents=self.history,
                                config=types.GenerateContentConfig(
                                    system_instruction=self.system_prompt,
                                    tools=self.tool_list,
                                    automatic_function_calling=types.AutomaticFunctionCallingConfig(
                                        disable=True
                                    ),
                                    temperature=0.0,
                                ),
                            )
                            break
                        except Exception as exc:
                            if "429" in str(exc) and attempt < 3:
                                time.sleep(15 * (attempt + 1))
                                continue
                            raise
                    assert response is not None
                    llm_calls += 1

                    usage = getattr(response, "usage_metadata", None)
                    if usage:
                        in_tok = (getattr(usage, "prompt_token_count", 0) or 0) + (
                            getattr(usage, "tool_use_prompt_token_count", 0) or 0
                        )
                        out_tok = (getattr(usage, "candidates_token_count", 0) or 0) + (
                            getattr(usage, "thoughts_token_count", 0) or 0
                        )
                        turn_input_tokens += in_tok
                        turn_output_tokens += out_tok

                    # Append model response content to history
                    if response.candidates and response.candidates[0].content:
                        self.history.append(response.candidates[0].content)

                    fn_calls = response.function_calls or []
                    if not fn_calls:
                        final_answer = (response.text or "").strip()
                        break

                    # Execute each requested tool inside a Sentry execute_tool span
                    response_parts: list[types.Part] = []
                    for fc in fn_calls:
                        t_name = fc.name or "unknown_tool"
                        t_args = dict(fc.args or {})
                        cache_key = f"{t_name}:{json.dumps(t_args, sort_keys=True)}"

                        with sentry_sdk.start_span(
                            name=f"execute_tool {t_name}",
                            attributes={
                                "sentry.op": OP.GEN_AI_EXECUTE_TOOL,
                                SPANDATA.GEN_AI_OPERATION_NAME: "execute_tool",
                                SPANDATA.GEN_AI_AGENT_NAME: self.agent_name,
                                SPANDATA.GEN_AI_TOOL_NAME: t_name,
                                SPANDATA.GEN_AI_TOOL_INPUT: json.dumps(t_args),
                                SPANDATA.GEN_AI_CONVERSATION_ID: self.conversation_id,
                                "tool.round": round_idx,
                            },
                        ) as tool_span:
                            t_start = time.perf_counter()
                            tool_ok = True
                            cached_hit = False
                            result_payload: dict[str, Any]

                            if self.mode == "v2" and cache_key in tool_cache:
                                result_payload = tool_cache[cache_key]
                                cached_hit = True
                                tool_span.set_attribute("tool.cache_hit", True)
                            else:
                                fn = self.tool_registry.get(t_name)
                                if fn is None:
                                    err = KeyError(f"Unknown tool: {t_name}")
                                    tool_span.status = SpanStatus.ERROR
                                    sentry_sdk.capture_exception(err)
                                    tool_ok = False
                                    tool_error_count += 1
                                    result_payload = {"error": str(err)}
                                else:
                                    try:
                                        result_payload = fn(**t_args)
                                        if self.mode == "v2":
                                            tool_cache[cache_key] = result_payload
                                        # Track silent empty/soft-error tool responses in v1
                                        if self.mode == "v1" and (
                                            result_payload.get("data") is None
                                            and "data" in result_payload
                                            or result_payload.get("error")
                                            or (
                                                t_name == "get_order_history"
                                                and result_payload.get("records") == []
                                            )
                                            or (
                                                t_name == "check_event_calendar"
                                                and (
                                                    "/" in str(t_args.get("as_of_date", ""))
                                                    or ".TW" in str(t_args.get("symbol", "")).upper()
                                                )
                                            )
                                        ):
                                            silent_empty_tool_count += 1
                                            tool_span.set_attribute("tool.silent_degradation", True)
                                    except Exception as exc:
                                        tool_ok = False
                                        tool_error_count += 1
                                        tool_span.status = SpanStatus.ERROR
                                        tool_span.set_attribute("error.type", type(exc).__name__)
                                        sentry_sdk.capture_exception(exc)
                                        result_payload = {
                                            "error": type(exc).__name__,
                                            "message": str(exc),
                                            "retryable": False,
                                        }

                            t_ms = round((time.perf_counter() - t_start) * 1000, 2)
                            serialized = json.dumps(result_payload, ensure_ascii=False)
                            tool_span.set_attribute(
                                SPANDATA.GEN_AI_TOOL_OUTPUT,
                                serialized[:4000] + ("...[truncated]" if len(serialized) > 4000 else ""),
                            )
                            tool_span.set_attribute("tool.payload_chars", len(serialized))

                            tool_calls_log.append(
                                {
                                    "tool": t_name,
                                    "args": t_args,
                                    "ok": tool_ok,
                                    "cached": cached_hit,
                                    "payload_chars": len(serialized),
                                    "duration_ms": t_ms,
                                }
                            )

                            response_parts.append(
                                types.Part.from_function_response(
                                    name=t_name,
                                    response={"result": result_payload},
                                )
                            )

                    self.history.append(types.Content(role="user", parts=response_parts))
                else:
                    final_answer = "[Max tool rounds reached without final answer]"

                agent_span.set_attribute(SPANDATA.GEN_AI_USAGE_INPUT_TOKENS, turn_input_tokens)
                agent_span.set_attribute(SPANDATA.GEN_AI_USAGE_OUTPUT_TOKENS, turn_output_tokens)
                agent_span.set_attribute(
                    SPANDATA.GEN_AI_USAGE_TOTAL_TOKENS,
                    turn_input_tokens + turn_output_tokens,
                )
                agent_span.set_attribute("agent.llm_calls", llm_calls)
                agent_span.set_attribute("agent.tool_calls", len(tool_calls_log))
                agent_span.set_attribute("agent.tool_errors", tool_error_count)
                agent_span.set_attribute(
                    SPANDATA.GEN_AI_OUTPUT_MESSAGES,
                    json.dumps([{"role": "assistant", "content": final_answer[:2000]}]),
                )

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        total_tokens = turn_input_tokens + turn_output_tokens
        return {
            "turn": self.turn_index,
            "user_message": user_message,
            "answer": final_answer,
            "trace_id": trace_id,
            "conversation_id": self.conversation_id,
            "latency_ms": elapsed_ms,
            "llm_calls": llm_calls,
            "tool_calls": tool_calls_log,
            "tool_error_count": tool_error_count,
            "silent_degraded_tools": silent_empty_tool_count,
            "input_tokens": turn_input_tokens,
            "output_tokens": turn_output_tokens,
            "total_tokens": total_tokens,
            "estimated_cost_usd": _estimate_cost_usd(turn_input_tokens, turn_output_tokens),
        }

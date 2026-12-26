# StopLossGuard — Sentry Agent Tracing Challenge

A multi-turn **Pre-Trade Risk & Portfolio Compliance Agent** built on **Google GenAI (`gemini-3.5-flash-lite`)** and a lightweight, transparent Python agent harness, fully instrumented with **Sentry Agent Tracing (`sentry-sdk` 3.1.0)** — including `GoogleGenAIIntegration`, custom `gen_ai.invoke_agent` / `gen_ai.execute_tool` spans, and multi-turn **Conversations** (`scope.set_conversation_id`).

> Built for the [DEV × Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02).

## What This Repo Demonstrates

Running the exact same 3 multi-turn compliance conversations (7 turns total) against `v1.0.0` (baseline) and `v2.0.0` (fixed) exposes three classic, silent production agent failure modes that standard HTTP 200 logs completely miss — and proves how Sentry's **AI Agents Dashboard**, **AI Spans**, and **Conversations** view pinpoint and verify every fix:

1. **Unbounded Tool Payload + Multi-Turn Context Snowball (Wasted Tokens)** — `get_order_history("2330")` dumped 90 verbose OMS FIX audit records into history, causing Turn 1–3 input tokens to explode past **151,000+ tokens** for a single order check. Fixed via server-side audit projection + rolling turn compaction.
2. **Silent Broken Tool Calls Masked as `"status": "ok"` (Broken Tool Calls)** — Ticker aliases like `"2449.TW"` and `"0050.TW"` silently returned empty `trading_restricted: false` / `data: None` with `status: ok`, hiding broken tool calls from error monitoring, forcing wasted retry rounds, and missing `2449`'s disposition end date (`2026-12-30`) and upcoming earnings window. Fixed via typed symbol/date normalization + `SpanStatus.ERROR` & `sentry_sdk.capture_exception()` on unsupported symbols (`NVDA`).
3. **Multi-Turn Conversation Drift & Redundant Lookups (Conversations)** — Linked every turn via `gen_ai.conversation.id` so full chat replays, tool calls, and token growth are inspectable end-to-end in Sentry **Explore → Agents → Conversations**.

## Quickstart

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment

Copy `.env.example` to `.env` and add your free Gemini API key and Sentry DSN:

```bash
cp .env.example .env
```

```env
GOOGLE_CLOUD_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-3.5-flash-lite
SENTRY_DSN=https://public_key@o0.ingest.us.sentry.io/0
```

### 3. Run Unit Tests (Offline)

```bash
python -m unittest discover -s tests -v
```

### 4. Run the Full v1 vs v2 Benchmark (Streams Live Traces to Sentry)

```bash
python run_experiment.py v1
python run_experiment.py v2
```

This writes `results/benchmark_report.json` with exact token counts, latency, cost estimates, tool call logs, compliance verdicts, and Sentry Trace IDs for every turn.

### 5. Launch the Interactive Side-by-Side Web Demo

```bash
python demo_server.py
```

Open `http://127.0.0.1:8765` to inspect the v1 vs v2 trace comparison and run live prompts directly against either agent version.

## Project Structure

```text
stoplossguard/
  fixtures.py     # Deterministic portfolio, quotes, TWSE disposition calendar, 90-row FIX audit log
  telemetry.py    # Sentry 3.1.0 init with GoogleGenAIIntegration + gen_ai inputs/outputs collection
  tools_v1.py     # Baseline tools with silent failures & unbounded audit payload
  tools_v2.py     # Fixed tools with alias/date normalization, ToolLookupError, compact projection
  agent.py        # Custom multi-turn agent harness with gen_ai.invoke_agent, execute_tool, conversation_id
  evaluator.py    # Deterministic desk-compliance checker
run_experiment.py # Reproducible 3-conversation (7-turn) benchmark runner
demo_server.py    # Zero-dependency interactive web demo & live Sentry tracer
tests/            # Deterministic unit tests for tool fixes and exact risk math
```

## License

MIT

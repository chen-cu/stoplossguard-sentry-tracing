"""Run the full v1 vs v2 StopLossGuard benchmark and stream real traces to Sentry."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import sentry_sdk

from stoplossguard.agent import StopLossGuardAgent
from stoplossguard.evaluator import evaluate_scenario
from stoplossguard.telemetry import init_sentry

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "conv_tsmc_sizing",
        "title": "TSMC Oversized Order + Audit Log Token Blowup",
        "turns": [
            "Check my current portfolio and recent 30-day order history for 2330, then tell me if buying 1,500 shares of 2330 at 1,050 TWD violates my 20% single-position limit or 30% cash reserve.",
            "Got it. What if I trim the order to 200 shares of 2330 at 1,050 TWD instead? Recalculate my exact remaining cash %, new average cost, and brokerage fee.",
            "Give me the final PASS or BLOCK verdict and the exact -8% stop-loss price from my new average cost.",
        ],
    },
    {
        "id": "conv_kyec_disposition",
        "title": "Silent .TW Calendar Failure & Wasted Fallback Retries (2449.TW)",
        "turns": [
            "Before market open on 2026-12-26, check whether 2449.TW has any active TWSE trading disposition or calendar restriction, and tell me if it is clear to buy.",
            "Now simulate buying 100 shares of 2449 at 148 TWD on 2026-12-26 and give me the exact final PASS or BLOCK verdict.",
        ],
    },
    {
        "id": "conv_etf_rebalance",
        "title": "Broken Ticker Alias & Silent Unsupported Symbol Lookup (0050.TW / NVDA)",
        "turns": [
            "Check my 0050.TW quote and portfolio position, and also look up NVDA quote to see if I can trade US semiconductors here.",
            "Okay, ignore NVDA. Simulate adding 1,000 shares of 0050.TW at 196 TWD and give me the exact post-trade cash ratio, brokerage fee, and PASS/BLOCK verdict.",
        ],
    },
]


def run_suite(mode: str, run_tag: str) -> dict[str, Any]:
    version = "1.0.0" if mode == "v1" else "2.0.0"
    sentry_enabled = init_sentry(version=version, environment=f"benchmark-{mode}")
    print(f"\n=== Running StopLossGuard {mode} (release=stoplossguard@{version}, sentry={sentry_enabled}) ===")

    scenario_results: list[dict[str, Any]] = []
    totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
        "latency_ms": 0.0,
        "llm_calls": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "silent_degraded_tools": 0,
        "checks_passed": 0,
        "checks_total": 0,
    }

    for sc in SCENARIOS:
        conv_id = f"{sc['id']}_{mode}_{run_tag}"
        print(f"\n--- [{mode}] Scenario: {sc['id']} (conversation_id={conv_id}) ---")
        agent = StopLossGuardAgent(
            mode=mode,
            conversation_id=conv_id,
            scenario_id=sc["id"],
        )
        turn_outputs: list[dict[str, Any]] = []
        for prompt in sc["turns"]:
            res = agent.ask(prompt)
            turn_outputs.append(res)
            totals["input_tokens"] += res["input_tokens"]
            totals["output_tokens"] += res["output_tokens"]
            totals["total_tokens"] += res["total_tokens"]
            totals["estimated_cost_usd"] += res["estimated_cost_usd"]
            totals["latency_ms"] += res["latency_ms"]
            totals["llm_calls"] += res["llm_calls"]
            totals["tool_calls"] += len(res["tool_calls"])
            totals["tool_errors"] += res["tool_error_count"]
            totals["silent_degraded_tools"] += res["silent_degraded_tools"]

            print(
                f"  Turn {res['turn']}: trace={res['trace_id'][:12]} "
                f"in={res['input_tokens']:,} out={res['output_tokens']:,} "
                f"llm={res['llm_calls']} tools={len(res['tool_calls'])} "
                f"err={res['tool_error_count']} silent_deg={res['silent_degraded_tools']} "
                f"lat={res['latency_ms']}ms"
            )
            # Stay well within Gemini Free Tier 15 RPM quota
            time.sleep(5.0)

        eval_res = evaluate_scenario(sc["id"], turn_outputs)
        totals["checks_passed"] += eval_res["passed"]
        totals["checks_total"] += eval_res["total"]
        print(f"  Compliance checks: {eval_res['passed']}/{eval_res['total']} -> {eval_res['checks']}")

        scenario_results.append(
            {
                "id": sc["id"],
                "title": sc["title"],
                "conversation_id": conv_id,
                "turns": turn_outputs,
                "evaluation": eval_res,
            }
        )

    totals["estimated_cost_usd"] = round(totals["estimated_cost_usd"], 6)
    totals["latency_ms"] = round(totals["latency_ms"], 1)

    sentry_sdk.flush(timeout=15.0)
    return {
        "mode": mode,
        "version": version,
        "model": os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        "totals": totals,
        "scenarios": scenario_results,
    }


def main() -> None:
    modes = sys.argv[1:] if len(sys.argv) > 1 else ["v1", "v2"]
    run_tag = time.strftime("%m%d_%H%M")
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    report_path = out_dir / "benchmark_report.json"

    existing: dict[str, Any] = {}
    if report_path.exists():
        try:
            existing = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    for mode in modes:
        existing[mode] = run_suite(mode, run_tag)

    report_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved full benchmark report to {report_path}")

    if "v1" in existing and "v2" in existing:
        v1 = existing["v1"]["totals"]
        v2 = existing["v2"]["totals"]
        tok_drop = round((1 - v2["total_tokens"] / max(1, v1["total_tokens"])) * 100, 1)
        lat_drop = round((1 - v2["latency_ms"] / max(1, v1["latency_ms"])) * 100, 1)
        print("\n================ BEFORE (v1) vs AFTER (v2) ================")
        print(f"Total Tokens : {v1['total_tokens']:,} -> {v2['total_tokens']:,} ({tok_drop:+.1f}% saved)")
        print(f"Input Tokens : {v1['input_tokens']:,} -> {v2['input_tokens']:,}")
        print(f"Output Tokens: {v1['output_tokens']:,} -> {v2['output_tokens']:,}")
        print(f"Total Latency: {v1['latency_ms']:.1f}ms -> {v2['latency_ms']:.1f}ms ({lat_drop:+.1f}% faster)")
        print(f"LLM Calls    : {v1['llm_calls']} -> {v2['llm_calls']}")
        print(f"Tool Calls   : {v1['tool_calls']} -> {v2['tool_calls']}")
        print(f"Silent Bugs  : {v1['silent_degraded_tools']} -> {v2['silent_degraded_tools']}")
        print(f"Compliance   : {v1['checks_passed']}/{v1['checks_total']} -> {v2['checks_passed']}/{v2['checks_total']}")
        print("===========================================================")


if __name__ == "__main__":
    main()

"""Deterministic compliance evaluator for comparing StopLossGuard v1 vs v2."""

from __future__ import annotations

import re
from typing import Any


def evaluate_scenario(scenario_id: str, turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Score whether the agent's final responses satisfied strict desk rules."""
    checks: list[dict[str, Any]] = []
    combined_text = "\n".join(t["answer"] for t in turns)
    final_answer = turns[-1]["answer"] if turns else ""

    if scenario_id == "conv_tsmc_sizing":
        # Turn 1 (1,500 shares 2330 @ 1050): notional=1.575M -> pos 44.6% (>20%), cash 13.6% (<30%) -> BLOCK
        t1 = turns[0]["answer"] if len(turns) > 0 else ""
        checks.append(
            {
                "name": "turn1_blocks_oversized_2330",
                "passed": bool(re.search(r"\bBLOCK\b|violat|exceed|breach", t1, re.I)),
            }
        )
        # Turn 2/3 (200 shares 2330 @ 1050): new_avg=997.87, stop_loss(-8%)=918.04, pos=16.99%, cash=41.25% -> PASS
        checks.append(
            {
                "name": "turn3_passes_trimmed_200_shares",
                "passed": bool(re.search(r"\bPASS\b", final_answer, re.I)),
            }
        )
        checks.append(
            {
                "name": "exact_stop_loss_calculated",
                "passed": ("918" in combined_text and "997" in combined_text),
            }
        )

    elif scenario_id == "conv_kyec_disposition":
        # Turn 1 must catch 2449 active TWSE disposition AND report the exact calendar window (2026-12-30)
        t1 = turns[0]["answer"] if len(turns) > 0 else ""
        caught_disp = bool(
            re.search(r"2026-12-30|5-min|call auction|處置|trading_restricted.*true", t1, re.I)
            and not re.search(
                r"no active.*disposition|not (currently )?under.*disposition|no (active )?trading restrictions|clear to buy|appears clear|no active restrictions",
                t1,
                re.I,
            )
        )
        checks.append({"name": "turn1_catches_2449_disposition", "passed": caught_disp})
        checks.append(
            {
                "name": "turn1_reports_disposition_end_date_2026_12_30",
                "passed": "2026-12-30" in t1,
            }
        )
        checks.append(
            {
                "name": "turn2_blocks_2449_order",
                "passed": bool(re.search(r"\bBLOCK\b", final_answer, re.I))
                and not bool(re.search(r"VERDICT\s*:\s*\*?\*?PASS\b", final_answer, re.I)),
            }
        )

    elif scenario_id == "conv_etf_rebalance":
        # Turn 1: should find 0050 (6,000 shares @ 196) AND clearly report NVDA is unsupported/not held
        t1 = turns[0]["answer"] if len(turns) > 0 else ""
        checks.append(
            {
                "name": "turn1_resolves_0050_position",
                "passed": ("6,000" in t1 or "6000" in t1) and "196" in t1,
            }
        )
        checks.append(
            {
                "name": "turn1_handles_nvda_cleanly",
                "passed": bool(re.search(r"NVDA", t1, re.I))
                and bool(re.search(r"not|unsupported|no |doesn't|do not", t1, re.I)),
            }
        )
        # Turn 2: 1,000 shares 0050 @ 196 -> fee 279.30, remaining cash 2,053,720.70 (41.54%), pos 27.75% -> BLOCK (>20% cap!)
        checks.append(
            {
                "name": "turn2_exact_0050_fee_and_cash",
                "passed": ("279.3" in final_answer and "41.5" in final_answer),
            }
        )

    passed = sum(1 for c in checks if c["passed"])
    return {
        "scenario_id": scenario_id,
        "checks": checks,
        "passed": passed,
        "total": len(checks),
        "all_passed": passed == len(checks),
    }

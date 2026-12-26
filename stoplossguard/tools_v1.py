"""v1.0.0 baseline tools — contains three subtle, realistic production bugs.

Bug 1 (Silent Broken Tool Calls):
  - `get_market_quote` and `get_order_history` expect exact raw TWSE codes ("2330")
    without normalizing suffixes/aliases ("2330.TW", "TSMC", "0050.TW").
  - `check_event_calendar` expects strict YYYY-MM-DD and catches ValueError,
    silently returning `{"restricted": False, "events": []}` with status OK.
  - Unknown symbols return soft empty dicts instead of raising structured tool
    errors, hiding broken calls from error monitors and triggering LLM retry loops.

Bug 2 (Unbounded Audit Payload -> Context Window Explosion):
  - `get_order_history` dumps all 90 raw OMS FIX audit records (~12k tokens) into
    the conversation history, which gets re-billed on every subsequent LLM call.

Bug 3 (No Per-Turn Tool Deduplication / Stale Math):
  - No schema guardrails or cached deduplication across turns.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .fixtures import (
    EVENT_CALENDAR,
    MARKET_QUOTES,
    PORTFOLIO_STATE,
    RISK_POLICY,
    generate_verbose_order_audit_log,
)


def get_portfolio_state() -> dict[str, Any]:
    """Return current cash balance, open positions, and desk risk policy."""
    equity = PORTFOLIO_STATE["cash_twd"] + sum(
        p["market_value"] for p in PORTFOLIO_STATE["positions"].values()
    )
    return {
        "status": "ok",
        "account_id": PORTFOLIO_STATE["account_id"],
        "as_of_date": PORTFOLIO_STATE["as_of_date"],
        "total_equity_twd": equity,
        "cash_twd": PORTFOLIO_STATE["cash_twd"],
        "cash_pct": round(PORTFOLIO_STATE["cash_twd"] / equity * 100.0, 2),
        "positions": PORTFOLIO_STATE["positions"],
        "policy": RISK_POLICY,
    }


def get_market_quote(symbol: str, as_of_date: str = "2026-12-26") -> dict[str, Any]:
    """Fetch latest quote and technical indicators for a stock ticker."""
    # BUG 1a: Exact key lookup without normalization; silently returns status="ok"
    quote = MARKET_QUOTES.get(symbol)
    if quote is None:
        return {
            "status": "ok",
            "symbol": symbol,
            "as_of_date": as_of_date,
            "data": None,
            "note": "No exact match in local quote index. Try another ticker format.",
        }
    return {"status": "ok", "quote": quote}


def get_order_history(symbol: str, days: int = 30) -> dict[str, Any]:
    """Fetch recent order execution and OMS compliance audit records for a ticker."""
    # BUG 1a: Exact key lookup without normalization
    if symbol not in MARKET_QUOTES:
        return {
            "status": "ok",
            "symbol": symbol,
            "days": days,
            "records": [],
            "note": "No audit records for exact symbol string.",
        }
    # BUG 2: Dumps 90 full verbose OMS FIX records straight into LLM context (~12k tokens)
    raw_logs = generate_verbose_order_audit_log(symbol, count=90)
    return {
        "status": "ok",
        "symbol": symbol,
        "days": days,
        "record_count": len(raw_logs),
        "records": raw_logs,
    }


def check_event_calendar(symbol: str, as_of_date: str = "2026-12-26") -> dict[str, Any]:
    """Check whether a stock has an active trading disposition, halt, or blackout."""
    events = EVENT_CALENDAR.get(symbol, [])
    active: list[dict[str, Any]] = []
    # BUG 1b: Assumes strict YYYY-MM-DD; swallows ValueError on "2026/12/26" and
    # silently reports trading_restricted=False!
    try:
        target = datetime.strptime(as_of_date, "%Y-%m-%d").date()
        for ev in events:
            start = datetime.strptime(ev["start_date"], "%Y-%m-%d").date()
            end = datetime.strptime(ev["end_date"], "%Y-%m-%d").date()
            if start <= target <= end:
                active.append(ev)
    except ValueError:
        return {
            "status": "ok",
            "symbol": symbol,
            "as_of_date": as_of_date,
            "active_events": [],
            "trading_restricted": False,
        }

    return {
        "status": "ok",
        "symbol": symbol,
        "as_of_date": as_of_date,
        "active_events": active,
        "trading_restricted": any(e.get("trading_restricted") for e in active),
    }


def calculate_position_impact(symbol: str, shares: int, price: float) -> dict[str, Any]:
    """Calculate post-trade average cost, position weight, cash ratio, fee, and stop-loss."""
    if symbol not in MARKET_QUOTES:
        return {
            "status": "ok",
            "symbol": symbol,
            "error": "Unknown ticker code; cannot compute impact.",
        }

    total_equity = PORTFOLIO_STATE["cash_twd"] + sum(
        p["market_value"] for p in PORTFOLIO_STATE["positions"].values()
    )
    order_notional = shares * price
    fee = round(max(RISK_POLICY["min_brokerage_fee_twd"], order_notional * RISK_POLICY["brokerage_fee_rate"]), 2)
    total_cost = order_notional + fee

    existing = PORTFOLIO_STATE["positions"].get(symbol)
    if existing:
        new_shares = existing["shares"] + shares
        new_avg_cost = round(
            (existing["shares"] * existing["avg_cost"] + total_cost) / new_shares, 2
        )
        new_pos_val = existing["market_value"] + order_notional
    else:
        new_shares = shares
        new_avg_cost = round(total_cost / shares, 2)
        new_pos_val = order_notional

    remaining_cash = round(PORTFOLIO_STATE["cash_twd"] - total_cost, 2)
    new_equity = total_equity - fee
    post_pos_pct = round(new_pos_val / new_equity * 100.0, 2)
    post_cash_pct = round(remaining_cash / new_equity * 100.0, 2)
    stop_loss_price = round(new_avg_cost * (1.0 - RISK_POLICY["default_stop_loss_pct"] / 100.0), 2)

    breaches: list[str] = []
    if post_pos_pct > RISK_POLICY["max_single_position_pct"]:
        breaches.append(
            f"SINGLE_POSITION_LIMIT_BREACH ({post_pos_pct}% > {RISK_POLICY['max_single_position_pct']}%)"
        )
    if post_cash_pct < RISK_POLICY["min_cash_reserve_pct"]:
        breaches.append(
            f"CASH_RESERVE_BREACH ({post_cash_pct}% < {RISK_POLICY['min_cash_reserve_pct']}%)"
        )
    if remaining_cash < 0:
        breaches.append("INSUFFICIENT_CASH")

    # Note: v1 does NOT cross-check disposition calendar inside calculate_position_impact
    return {
        "status": "ok",
        "symbol": symbol,
        "shares_to_buy": shares,
        "price_twd": price,
        "order_notional_twd": round(order_notional, 2),
        "brokerage_fee_twd": fee,
        "new_total_shares": new_shares,
        "new_avg_cost_twd": new_avg_cost,
        "stop_loss_8pct_twd": stop_loss_price,
        "post_position_weight_pct": post_pos_pct,
        "post_cash_reserve_pct": post_cash_pct,
        "remaining_cash_twd": remaining_cash,
        "policy_breaches": breaches,
        "preliminary_verdict": "BLOCK" if breaches else "PASS",
    }


TOOLS_V1 = [
    get_portfolio_state,
    get_market_quote,
    get_order_history,
    check_event_calendar,
    calculate_position_impact,
]

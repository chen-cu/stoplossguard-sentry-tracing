"""Deterministic market, portfolio, and compliance fixtures for StopLossGuard.

All figures use realistic Taiwan equity (TWD) paper-trading rules so the
experiment is 100% reproducible offline without flaky third-party scraping.
"""

from __future__ import annotations

import hashlib
from typing import Any

# Policy guardrails for the trading desk
RISK_POLICY: dict[str, Any] = {
    "currency": "TWD",
    "max_single_position_pct": 20.0,   # No single ticker > 20% of total equity
    "min_cash_reserve_pct": 30.0,      # Must retain >= 30% cash after any buy
    "default_stop_loss_pct": 8.0,      # -8% trailing/initial stop from avg cost
    "brokerage_fee_rate": 0.001425,    # 0.1425% TWSE standard fee
    "min_brokerage_fee_twd": 20.0,
    "sell_tax_rate": 0.003,            # 0.3% stock sell tax (0.1% for ETFs)
    "block_disposition_stocks": True,  # Hard BLOCK on active TWSE disposition (處置股)
}

# Initial portfolio snapshot (Total equity ≈ 5,000,000 TWD)
PORTFOLIO_STATE: dict[str, Any] = {
    "account_id": "PAPER-TW-001",
    "as_of_date": "2026-12-26",
    "cash_twd": 2_250_000.0,
    "positions": {
        "0050": {
            "name": "Yuanta Taiwan Top 50 ETF",
            "asset_type": "ETF",
            "shares": 6000,
            "avg_cost": 182.5,
            "market_price": 196.0,
            "market_value": 1_176_000.0,
        },
        "2330": {
            "name": "TSMC",
            "asset_type": "EQUITY",
            "shares": 600,
            "avg_cost": 980.0,
            "market_price": 1050.0,
            "market_value": 630_000.0,
        },
        "2449": {
            "name": "King Yuan Electronics (KYEC)",
            "asset_type": "EQUITY",
            "shares": 6000,
            "avg_cost": 134.0,
            "market_price": 148.0,
            "market_value": 888_000.0,
        },
    },
    "policy": RISK_POLICY,
}

# Market quotes indexed by canonical TWSE ticker code
MARKET_QUOTES: dict[str, dict[str, Any]] = {
    "2330": {
        "symbol": "2330",
        "name": "TSMC",
        "as_of_date": "2026-12-26",
        "close": 1050.0,
        "open": 1045.0,
        "high": 1055.0,
        "low": 1040.0,
        "ma5": 1038.0,
        "ma20": 1012.5,
        "ma60": 985.0,
        "volume_shares": 31_420_000,
        "volume_ratio_20d": 1.18,
        "atr_14_pct": 1.9,
        "attention_status": "NORMAL",
    },
    "2449": {
        "symbol": "2449",
        "name": "King Yuan Electronics (KYEC)",
        "as_of_date": "2026-12-26",
        "close": 148.0,
        "open": 144.5,
        "high": 151.0,
        "low": 143.0,
        "ma5": 141.2,
        "ma20": 131.8,
        "ma60": 122.4,
        "volume_shares": 48_900_000,
        "volume_ratio_20d": 2.45,
        "atr_14_pct": 4.6,
        "attention_status": "DISPOSITION_5MIN",
    },
    "0050": {
        "symbol": "0050",
        "name": "Yuanta Taiwan Top 50 ETF",
        "as_of_date": "2026-12-26",
        "close": 196.0,
        "open": 195.2,
        "high": 196.8,
        "low": 194.9,
        "ma5": 194.1,
        "ma20": 190.4,
        "ma60": 186.2,
        "volume_shares": 14_250_000,
        "volume_ratio_20d": 0.94,
        "atr_14_pct": 1.1,
        "attention_status": "NORMAL",
    },
}

# Known aliases for v2 normalization
SYMBOL_ALIASES: dict[str, str] = {
    "2330": "2330",
    "2330.TW": "2330",
    "TPE:2330": "2330",
    "TSMC": "2330",
    "2449": "2449",
    "2449.TW": "2449",
    "TPE:2449": "2449",
    "KYEC": "2449",
    "0050": "0050",
    "0050.TW": "0050",
    "TPE:0050": "0050",
}

# Compliance event calendar (canonical ISO dates YYYY-MM-DD)
EVENT_CALENDAR: dict[str, list[dict[str, Any]]] = {
    "2330": [
        {
            "event_type": "EX_DIVIDEND",
            "title": "Quarterly Cash Dividend (4.5 TWD)",
            "start_date": "2027-01-14",
            "end_date": "2027-01-14",
            "trading_restricted": False,
        }
    ],
    "2449": [
        {
            "event_type": "TWSE_DISPOSITION",
            "title": "TWSE 5-Minute Call Auction Disposition (處置股)",
            "start_date": "2026-12-22",
            "end_date": "2026-12-30",
            "trading_restricted": True,
            "margin_required_pct": 100,
            "note": "Pre-funded settlement required; policy hard-blocks new buys during disposition.",
        },
        {
            "event_type": "EARNINGS_BLACKOUT",
            "title": "Monthly Revenue Release Window",
            "start_date": "2027-01-05",
            "end_date": "2027-01-10",
            "trading_restricted": False,
        },
    ],
    "0050": [
        {
            "event_type": "EX_DIVIDEND",
            "title": "Semi-Annual ETF Distribution",
            "start_date": "2027-01-18",
            "end_date": "2027-01-18",
            "trading_restricted": False,
        }
    ],
}


def generate_verbose_order_audit_log(symbol: str, count: int = 90) -> list[dict[str, Any]]:
    """Generate a realistic, overly verbose exchange/OMS audit trail.

    In v1, returning this full raw log dumps ~10,000+ tokens of low-signal OMS
    metadata into the agent's context window on every single turn thereafter.
    """
    base_price = MARKET_QUOTES[symbol]["close"]
    rows: list[dict[str, Any]] = []
    for i in range(count):
        seed = hashlib.sha256(f"{symbol}-{i}".encode()).hexdigest()
        side = "BUY" if i % 3 != 0 else "SELL"
        qty = 100 if symbol == "2330" else 1000
        px = round(base_price * (0.94 + (i % 13) * 0.008), 2)
        day = 1 + (i % 25)
        rows.append(
            {
                "audit_uuid": f"oms-{seed[:16]}-{i:04d}",
                "correlation_id": f"corr-{seed[16:32]}",
                "exchange_order_id": f"TWSE-202612{day:02d}-{seed[32:44].upper()}",
                "symbol": symbol,
                "side": side,
                "order_type": "LIMIT_ROD",
                "status": "FILLED" if i % 7 != 0 else "CANCELLED_BY_USER",
                "requested_shares": qty,
                "filled_shares": qty if i % 7 != 0 else 0,
                "limit_price_twd": px,
                "avg_fill_price_twd": px if i % 7 != 0 else 0.0,
                "venue_gateway": "TWSE-FIX-GW-04-PRIMARY",
                "routing_strategy": "SMART_LIT_PASSIVE_V3",
                "compliance_rule_checks": [
                    "RULE_A3_MAX_SINGLE_TICKER_OK",
                    "RULE_B1_CASH_FLOOR_OK",
                    "RULE_B2_LIQUIDITY_CHECK_OK",
                    "RULE_D1_DISPOSITION_CHECK_OK",
                ],
                "broker_fee_twd": round(max(20.0, qty * px * 0.001425), 2),
                "clearing_house_ack_ms": 14 + (i % 9),
                "raw_fix_tags": f"8=FIX.4.4|35=8|37={seed[:10]}|55={symbol}|54={'1' if side=='BUY' else '2'}|38={qty}|44={px}|150=F|39=2",
                "timestamp_utc": f"2026-12-{day:02d}T01:{10 + (i % 45):02d}:{10 + (i % 49):02d}.412Z",
            }
        )
    return rows

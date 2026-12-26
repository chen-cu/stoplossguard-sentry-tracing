"""Unit tests verifying StopLossGuard v1 bugs vs v2 compliance fixes."""

from __future__ import annotations

import json
import unittest

from stoplossguard import tools_v1, tools_v2


class TestStopLossGuardFixes(unittest.TestCase):
    def test_v1_silently_misses_slash_date_disposition(self) -> None:
        """v1 swallows ValueError on '2026/12/26' and reports trading_restricted=False."""
        res = tools_v1.check_event_calendar("2449", "2026/12/26")
        self.assertEqual(res["status"], "ok")
        self.assertFalse(res["trading_restricted"])
        self.assertEqual(res["active_events"], [])

    def test_v2_normalizes_slash_date_and_catches_disposition(self) -> None:
        """v2 parses '2026/12/26' and flags 2449 as active TWSE disposition."""
        res = tools_v2.check_event_calendar("2449", "2026/12/26")
        self.assertEqual(res["as_of_date"], "2026-12-26")
        self.assertTrue(res["trading_restricted"])
        self.assertEqual(res["active_events"][0]["event_type"], "TWSE_DISPOSITION")

    def test_v2_blocks_buy_on_disposition_stock(self) -> None:
        """v2 hard-blocks even a small order on an active disposition stock."""
        impact = tools_v2.calculate_position_impact("2449.TW", shares=100, price=148.0, as_of_date="2026/12/26")
        self.assertEqual(impact["final_verdict"], "BLOCK")
        self.assertTrue(impact["trading_restricted"])
        self.assertTrue(any("DISPOSITION" in b for b in impact["policy_breaches"]))

    def test_v2_normalizes_tw_aliases_and_raises_on_unsupported(self) -> None:
        self.assertEqual(tools_v2.normalize_symbol("2330.TW"), "2330")
        self.assertEqual(tools_v2.normalize_symbol("TSMC"), "2330")
        self.assertEqual(tools_v2.normalize_symbol("0050.TW"), "0050")
        with self.assertRaises(tools_v2.ToolLookupError):
            tools_v2.normalize_symbol("NVDA")

    def test_v2_audit_history_payload_compaction(self) -> None:
        """v2 shrinks the 90-row raw OMS FIX payload by >95%."""
        v1_bytes = len(json.dumps(tools_v1.get_order_history("2330")))
        v2_bytes = len(json.dumps(tools_v2.get_order_history("2330.TW")))
        reduction_pct = (1.0 - v2_bytes / v1_bytes) * 100.0
        self.assertGreater(reduction_pct, 95.0)

    def test_exact_2330_trimmed_order_math(self) -> None:
        """200 shares of 2330 @ 1,050 TWD should PASS all desk risk limits."""
        impact = tools_v2.calculate_position_impact("2330", shares=200, price=1050.0)
        self.assertEqual(impact["final_verdict"], "PASS")
        self.assertAlmostEqual(impact["brokerage_fee_twd"], 299.25, places=2)
        self.assertAlmostEqual(impact["new_avg_cost_twd"], 997.87, places=2)
        self.assertAlmostEqual(impact["stop_loss_8pct_twd"], 918.04, places=2)
        self.assertAlmostEqual(impact["post_position_weight_pct"], 16.99, places=2)
        self.assertAlmostEqual(impact["post_cash_reserve_pct"], 41.26, places=2)

    def test_exact_0050_add_order_math(self) -> None:
        """1,000 shares of 0050 @ 196 TWD breaches 20% single-position cap (27.75%)."""
        impact = tools_v2.calculate_position_impact("0050.TW", shares=1000, price=196.0)
        self.assertEqual(impact["final_verdict"], "BLOCK")
        self.assertAlmostEqual(impact["brokerage_fee_twd"], 279.30, places=2)
        self.assertAlmostEqual(impact["post_cash_reserve_pct"], 41.54, places=2)
        self.assertAlmostEqual(impact["post_position_weight_pct"], 27.75, places=2)

    def test_benchmark_report_integrity(self) -> None:
        """Verify saved benchmark_report.json has zero leaked secrets and consistent v1/v2 metrics."""
        from pathlib import Path

        rep_path = Path(__file__).resolve().parent.parent / "results" / "benchmark_report.json"
        raw = rep_path.read_text(encoding="utf-8")
        self.assertNotIn("AQ.", raw)
        self.assertNotIn("ingest.us.sentry.io", raw)
        data = json.loads(raw)
        self.assertEqual(data["v1"]["totals"]["checks_passed"], 8)
        self.assertEqual(data["v1"]["totals"]["checks_total"], 9)
        self.assertEqual(data["v2"]["totals"]["checks_passed"], 9)
        self.assertEqual(data["v2"]["totals"]["checks_total"], 9)
        self.assertLess(data["v2"]["totals"]["total_tokens"], data["v1"]["totals"]["total_tokens"] * 0.2)


if __name__ == "__main__":
    unittest.main()

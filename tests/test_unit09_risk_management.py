"""单元 09 固定仓位、波动率目标、调仓阈值和止损测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIT08_PATH = PROJECT_ROOT / "examples" / "unit08" / "analyze_overfitting.py"
UNIT09_PATH = PROJECT_ROOT / "examples" / "unit09" / "manage_risk.py"
UNIT08 = runpy.run_path(str(UNIT08_PATH))
UNIT09 = runpy.run_path(str(UNIT09_PATH))
generate_synthetic_prices = UNIT08["generate_synthetic_prices"]
apply_rebalance_threshold = UNIT09["apply_rebalance_threshold"]
apply_stop_loss = UNIT09["apply_stop_loss"]
backtest_position = UNIT09["backtest_position"]
build_market_state = UNIT09["build_market_state"]
build_stop_loss_counterexample = UNIT09["build_stop_loss_counterexample"]
build_strategy_comparison = UNIT09["build_strategy_comparison"]
build_volatility_managed_position = UNIT09["build_volatility_managed_position"]
run_risk_management = UNIT09["run_risk_management"]


class RiskManagementTest(unittest.TestCase):
    def setUp(self) -> None:
        self.prices = generate_synthetic_prices()
        self.market = build_market_state(self.prices)

    def test_volatility_uses_only_returns_known_before_position(self) -> None:
        returns = self.market["asset_return"]
        expected = returns.iloc[1:21].std(ddof=1) * (252**0.5)

        self.assertTrue(pd.isna(self.market.loc[20, "lagged_volatility"]))
        self.assertAlmostEqual(self.market.loc[21, "lagged_volatility"], expected)

    def test_volatility_position_respects_maximum(self) -> None:
        managed = build_volatility_managed_position(self.market)

        self.assertTrue(managed["position"].between(0.0, 0.8).all())
        self.assertTrue(managed["position"].gt(0).any())

    def test_small_rebalance_is_ignored_but_exit_is_forced(self) -> None:
        desired = pd.Series([0.50, 0.55, 0.62, 0.04])
        signal = pd.Series([1.0, 1.0, 1.0, 0.0])

        actual = apply_rebalance_threshold(desired, signal, minimum_change=0.1)

        self.assertEqual(actual.tolist(), [0.5, 0.5, 0.62, 0.0])

    def test_cost_is_charged_on_fractional_turnover(self) -> None:
        position = pd.Series([0.0, 0.5] + [0.5] * (len(self.market) - 2))

        backtest = backtest_position(self.market, position, cost_rate=0.001)

        self.assertAlmostEqual(backtest.loc[1, "turnover"], 0.5)
        self.assertAlmostEqual(backtest.loc[1, "transaction_cost"], 0.0005)

    def test_stop_acts_after_trigger_and_enforces_cooldown(self) -> None:
        market = pd.DataFrame(
            {
                "date": pd.date_range("2024-01-01", periods=6),
                "close": [100, 98, 96, 97, 99, 100],
                "regime": ["demo"] * 6,
                "asset_return": [pd.NA, -0.02, -0.020408, 0.010417, 0.020619, 0.010101],
            }
        )
        intended = pd.Series([0.0, 0.5, 0.5, 0.5, 0.5, 0.5])

        actual, events = apply_stop_loss(
            market,
            intended,
            stop_loss=0.03,
            cooldown_periods=2,
        )

        self.assertEqual(actual.tolist(), [0.0, 0.5, 0.5, 0.0, 0.0, 0.5])
        self.assertEqual(events["trigger_date"].tolist(), [pd.Timestamp("2024-01-03")])

    def test_default_comparison_contains_five_strategies(self) -> None:
        comparison, _, stop_events, daily = build_strategy_comparison(self.market)

        self.assertEqual(
            comparison["strategy"].tolist(),
            [
                "full",
                "fixed_50",
                "volatility_no_threshold",
                "volatility_managed",
                "volatility_with_stop",
            ],
        )
        self.assertEqual(len(daily), 360)
        self.assertGreaterEqual(len(stop_events), 1)

    def test_default_comparison_matches_documented_core_results(self) -> None:
        comparison, _, stop_events, _ = build_strategy_comparison(self.market)
        report = comparison.set_index("strategy")

        self.assertAlmostEqual(report.loc["full", "total_return"], 0.176454)
        self.assertAlmostEqual(
            report.loc["volatility_managed", "total_return"],
            0.11321495705938589,
        )
        self.assertAlmostEqual(
            report.loc["volatility_managed", "max_drawdown"],
            -0.13845752588054683,
        )
        self.assertAlmostEqual(
            report.loc["volatility_with_stop", "total_return"],
            0.12823620856288032,
        )
        self.assertEqual(
            stop_events["trigger_date"].tolist(),
            [pd.Timestamp("2024-02-12")],
        )

    def test_stop_counterexample_misses_rebound(self) -> None:
        detail, summary = build_stop_loss_counterexample()

        self.assertEqual(detail["stop_position"].tolist(), [0.0, 0.5, 0, 0, 0, 0])
        self.assertAlmostEqual(summary["no_stop_return"], 0.014285985500000153)
        self.assertAlmostEqual(summary["stop_return"], -0.010994749999999942)
        self.assertGreater(summary["no_stop_return"], summary["stop_return"])

    def test_run_writes_comparison_daily_events_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            input_path = directory / "prices.csv"
            self.prices.to_csv(input_path, index=False, date_format="%Y-%m-%d")

            comparison, daily, events = run_risk_management(input_path, directory)

            self.assertEqual(len(comparison), 5)
            self.assertEqual(len(daily), 360)
            self.assertGreaterEqual(len(events), 1)
            self.assertEqual(len(list(directory.iterdir())), 6)
            self.assertTrue((directory / "risk_management.png").is_file())
            self.assertTrue((directory / "stop_counterexample.csv").is_file())


if __name__ == "__main__":
    unittest.main()

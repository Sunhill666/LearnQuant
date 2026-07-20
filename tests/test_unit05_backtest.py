"""单元 05 延迟持仓、成本、收益与基准测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples" / "unit05" / "run_backtest.py"
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
build_target_positions = SCRIPT["build_target_positions"]
calculate_backtest = SCRIPT["calculate_backtest"]
load_prices = SCRIPT["load_prices"]
run_backtest = SCRIPT["run_backtest"]
summarize_backtest = SCRIPT["summarize_backtest"]


class BacktestTest(unittest.TestCase):
    def setUp(self) -> None:
        targets = build_target_positions(load_prices(), window=3)
        self.backtest = calculate_backtest(targets, cost_rate=0.001)
        self.by_date = self.backtest.set_index("date")

    def test_target_position_is_delayed_by_one_bar(self) -> None:
        jan_5 = self.by_date.loc[pd.Timestamp("2024-01-05")]
        jan_8 = self.by_date.loc[pd.Timestamp("2024-01-08")]

        self.assertEqual(jan_5["target_position"], 1.0)
        self.assertEqual(jan_5["position"], 0.0)
        self.assertEqual(jan_8["position"], 1.0)

    def test_position_earns_only_its_matching_asset_return(self) -> None:
        jan_8 = self.by_date.loc[pd.Timestamp("2024-01-08")]
        jan_10 = self.by_date.loc[pd.Timestamp("2024-01-10")]

        self.assertAlmostEqual(jan_8["gross_return"], 103.1 / 102.4 - 1)
        self.assertEqual(jan_10["position"], 0.0)
        self.assertEqual(jan_10["gross_return"], 0.0)

    def test_turnover_and_cost_follow_position_changes(self) -> None:
        summary = summarize_backtest(self.backtest)

        self.assertEqual(summary["trades"], 4)
        self.assertEqual(summary["total_turnover"], 4.0)
        self.assertAlmostEqual(summary["total_cost"], 0.004)
        self.assertAlmostEqual(
            self.by_date.loc[pd.Timestamp("2024-01-08"), "transaction_cost"],
            0.001,
        )

    def test_cost_reduces_return_on_each_position_change(self) -> None:
        trade_rows = self.backtest["turnover"].gt(0)
        differences = (
            self.backtest.loc[trade_rows, "gross_return"]
            - self.backtest.loc[trade_rows, "net_return"]
        )

        self.assertTrue(differences.eq(0.001).all())
        self.assertLess(
            self.backtest["net_wealth"].iloc[-1],
            self.backtest["gross_wealth"].iloc[-1],
        )

    def test_benchmark_matches_first_and_last_close(self) -> None:
        expected = 105.5 / 100.8

        self.assertAlmostEqual(self.backtest["benchmark_wealth"].iloc[-1], expected)

    def test_invalid_cost_rate_is_rejected(self) -> None:
        targets = build_target_positions(load_prices(), window=3)

        with self.assertRaisesRegex(ValueError, "小于 1"):
            calculate_backtest(targets, cost_rate=1.0)

    def test_run_backtest_writes_result_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            result_path = output_directory / "backtest.csv"
            chart_path = output_directory / "backtest.png"

            backtest, _ = run_backtest(
                result_path=result_path,
                chart_path=chart_path,
            )

            self.assertEqual(len(backtest), 10)
            self.assertTrue(result_path.is_file())
            self.assertTrue(chart_path.is_file())
            self.assertGreater(chart_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

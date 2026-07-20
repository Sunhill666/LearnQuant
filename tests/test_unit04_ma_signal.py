"""单元 04 移动平均线、信号和目标持仓测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples" / "unit04" / "build_ma_signal.py"
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
build_signal_table = SCRIPT["build_signal_table"]
load_prices = SCRIPT["load_prices"]
run_strategy = SCRIPT["run_strategy"]
summarize_signals = SCRIPT["summarize_signals"]


class MovingAverageSignalTest(unittest.TestCase):
    def test_three_day_average_and_warmup_are_correct(self) -> None:
        signals = build_signal_table(load_prices(), window=3)

        self.assertTrue(signals.loc[:1, "sma"].isna().all())
        self.assertAlmostEqual(signals.loc[2, "sma"], (100.8 + 101.7 + 101.2) / 3)
        self.assertEqual(signals.loc[2, "signal"], "cash")
        self.assertEqual(signals.loc[2, "target_position"], 0.0)

    def test_sample_signal_changes_can_be_checked_by_date(self) -> None:
        signals = build_signal_table(load_prices(), window=3).set_index("date")

        expected = {
            "2024-01-04": "cash",
            "2024-01-05": "long",
            "2024-01-09": "cash",
            "2024-01-10": "long",
            "2024-01-12": "cash",
            "2024-01-15": "long",
        }
        for date, signal in expected.items():
            self.assertEqual(signals.loc[pd.Timestamp(date), "signal"], signal)

    def test_price_equal_to_average_means_cash(self) -> None:
        prices = pd.DataFrame(
            {
                "symbol": ["DEMO", "DEMO", "DEMO"],
                "date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "close": [100.0, 100.0, 100.0],
            }
        )

        signals = build_signal_table(prices, window=3)

        self.assertEqual(signals.loc[2, "signal"], "cash")
        self.assertEqual(signals.loc[2, "target_position"], 0.0)

    def test_summary_counts_only_decided_positions(self) -> None:
        summary = summarize_signals(build_signal_table(load_prices(), window=3))

        self.assertEqual(summary["observations"], 10)
        self.assertEqual(summary["warmup_days"], 2)
        self.assertEqual(summary["long_days"], 5)
        self.assertEqual(summary["cash_days"], 3)
        self.assertEqual(summary["position_changes"], 5)

    def test_invalid_window_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "大于或等于 2 的整数"):
            build_signal_table(load_prices(), window=1)

    def test_strategy_writes_result_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            result_path = output_directory / "signals.csv"
            chart_path = output_directory / "signals.png"

            signals, _ = run_strategy(
                result_path=result_path,
                chart_path=chart_path,
            )

            self.assertEqual(len(signals), 10)
            self.assertTrue(result_path.is_file())
            self.assertTrue(chart_path.is_file())
            self.assertGreater(chart_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

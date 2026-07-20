"""单元 03 收益率与复利计算测试。"""

import math
from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples" / "unit03" / "calculate_returns.py"
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
calculate_returns = SCRIPT["calculate_returns"]
load_prices = SCRIPT["load_prices"]
run_analysis = SCRIPT["run_analysis"]
summarize_returns = SCRIPT["summarize_returns"]


class ReturnsTest(unittest.TestCase):
    def test_two_returns_compound_instead_of_add(self) -> None:
        prices = pd.DataFrame(
            {
                "symbol": ["DEMO", "DEMO", "DEMO"],
                "date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "close": [100.0, 110.0, 99.0],
            }
        )

        returns = calculate_returns(prices)

        self.assertTrue(pd.isna(returns.loc[0, "simple_return"]))
        self.assertAlmostEqual(returns.loc[1, "simple_return"], 0.10)
        self.assertAlmostEqual(returns.loc[2, "simple_return"], -0.10)
        self.assertAlmostEqual(returns.loc[2, "wealth_index"], 0.99)
        self.assertAlmostEqual(returns.loc[2, "cumulative_return"], -0.01)

    def test_log_returns_are_additive(self) -> None:
        prices = pd.DataFrame(
            {
                "symbol": ["DEMO", "DEMO", "DEMO"],
                "date": pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"]),
                "close": [100.0, 110.0, 99.0],
            }
        )

        returns = calculate_returns(prices)
        total_from_logs = math.exp(returns["log_return"].sum()) - 1

        self.assertAlmostEqual(total_from_logs, -0.01)

    def test_sample_total_matches_first_and_last_close(self) -> None:
        returns = calculate_returns(load_prices())
        summary = summarize_returns(returns)

        self.assertEqual(summary["observations"], 10)
        self.assertEqual(summary["return_periods"], 9)
        self.assertAlmostEqual(summary["total_return"], 105.50 / 100.80 - 1)

    def test_analysis_writes_result_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            result_path = output_directory / "returns.csv"
            chart_path = output_directory / "returns.png"

            returns, _ = run_analysis(
                result_path=result_path,
                chart_path=chart_path,
            )

            self.assertEqual(len(returns), 10)
            self.assertTrue(result_path.is_file())
            self.assertTrue(chart_path.is_file())
            self.assertGreater(chart_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

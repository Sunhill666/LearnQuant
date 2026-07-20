"""单元 06 收益、风险、回撤和交易统计测试。"""

import math
from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIT05_PATH = PROJECT_ROOT / "examples" / "unit05" / "run_backtest.py"
UNIT06_PATH = PROJECT_ROOT / "examples" / "unit06" / "evaluate_performance.py"
UNIT05 = runpy.run_path(str(UNIT05_PATH))
UNIT06 = runpy.run_path(str(UNIT06_PATH))
build_target_positions = UNIT05["build_target_positions"]
calculate_backtest = UNIT05["calculate_backtest"]
load_prices = UNIT05["load_prices"]
build_performance_report = UNIT06["build_performance_report"]
calculate_drawdown = UNIT06["calculate_drawdown"]
evaluate_return_series = UNIT06["evaluate_return_series"]
run_evaluation = UNIT06["run_evaluation"]


class PerformanceTest(unittest.TestCase):
    def setUp(self) -> None:
        targets = build_target_positions(load_prices(), window=3)
        self.backtest = calculate_backtest(targets, cost_rate=0.001)

    def test_drawdown_uses_running_peak(self) -> None:
        wealth = pd.Series([1.0, 1.1, 0.99, 1.2])

        drawdown = calculate_drawdown(wealth)

        self.assertEqual(drawdown.iloc[0], 0.0)
        self.assertAlmostEqual(drawdown.iloc[2], -0.10)
        self.assertEqual(drawdown.iloc[3], 0.0)

    def test_total_return_and_annualization_are_compounded(self) -> None:
        returns = pd.Series([0.10, -0.10])
        wealth = (1 + returns).cumprod()

        metrics = evaluate_return_series(
            returns,
            wealth,
            periods_per_year=2,
            annual_risk_free_rate=0.0,
        )

        self.assertAlmostEqual(metrics["total_return"], -0.01)
        self.assertAlmostEqual(metrics["annualized_return"], -0.01)

    def test_win_rate_and_profit_loss_ratio_exclude_zero_days(self) -> None:
        returns = pd.Series([0.0, 0.10, -0.05, 0.0])
        wealth = (1 + returns).cumprod()

        metrics = evaluate_return_series(
            returns,
            wealth,
            periods_per_year=4,
            annual_risk_free_rate=0.0,
        )

        self.assertEqual(metrics["win_rate"], 0.5)
        self.assertAlmostEqual(metrics["profit_loss_ratio"], 2.0)

    def test_zero_volatility_has_no_sharpe_ratio(self) -> None:
        returns = pd.Series([0.0, 0.0, 0.0])
        wealth = (1 + returns).cumprod()

        metrics = evaluate_return_series(returns, wealth, periods_per_year=3)

        self.assertTrue(math.isnan(metrics["sharpe_ratio"]))

    def test_sample_report_compares_same_nine_periods(self) -> None:
        report, daily = build_performance_report(self.backtest)

        self.assertEqual(report.loc["strategy_net", "return_periods"], 9)
        self.assertEqual(report.loc["benchmark", "return_periods"], 9)
        self.assertAlmostEqual(
            report.loc["strategy_net", "total_return"],
            self.backtest["net_wealth"].iloc[-1] - 1,
        )
        self.assertAlmostEqual(
            report.loc["benchmark", "total_return"],
            105.5 / 100.8 - 1,
        )
        self.assertAlmostEqual(
            report.loc["strategy_net", "max_drawdown"],
            daily["strategy_drawdown"].min(),
        )
        self.assertEqual(report.loc["strategy_net", "total_turnover"], 4.0)

    def test_run_evaluation_writes_report_daily_data_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            backtest_path = output_directory / "backtest.csv"
            report_path = output_directory / "report.csv"
            daily_path = output_directory / "daily.csv"
            chart_path = output_directory / "chart.png"
            self.backtest.to_csv(backtest_path, index=False, date_format="%Y-%m-%d")

            report, daily = run_evaluation(
                backtest_path=backtest_path,
                report_path=report_path,
                daily_path=daily_path,
                chart_path=chart_path,
            )

            self.assertEqual(len(report), 2)
            self.assertEqual(len(daily), 10)
            self.assertTrue(report_path.is_file())
            self.assertTrue(daily_path.is_file())
            self.assertTrue(chart_path.is_file())
            self.assertGreater(chart_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

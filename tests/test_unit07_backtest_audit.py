"""单元 07 未来函数、成本、价格口径、成交和选择偏差测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIT05_PATH = PROJECT_ROOT / "examples" / "unit05" / "run_backtest.py"
UNIT07_PATH = PROJECT_ROOT / "examples" / "unit07" / "audit_backtest.py"
UNIT05 = runpy.run_path(str(UNIT05_PATH))
UNIT07 = runpy.run_path(str(UNIT07_PATH))
build_target_positions = UNIT05["build_target_positions"]
calculate_backtest = UNIT05["calculate_backtest"]
load_unit05_prices = UNIT05["load_prices"]
build_audit_report = UNIT07["build_audit_report"]
compound_return = UNIT07["compound_return"]
load_prices = UNIT07["load_prices"]
make_mixed_scale_prices = UNIT07["make_mixed_scale_prices"]
make_oracle_execution = UNIT07["make_oracle_execution"]
make_same_bar_lookahead = UNIT07["make_same_bar_lookahead"]
run_audit = UNIT07["run_audit"]
select_best_two_periods = UNIT07["select_best_two_periods"]


class BacktestAuditTest(unittest.TestCase):
    def setUp(self) -> None:
        targets = build_target_positions(load_unit05_prices(), window=3)
        self.backtest = calculate_backtest(targets, cost_rate=0.001)
        self.prices = load_prices()
        self.correct_return = float(self.backtest["net_wealth"].iloc[-1] - 1)

    def test_same_bar_lookahead_uses_unshifted_target(self) -> None:
        wrong_returns = make_same_bar_lookahead(self.backtest)

        self.assertAlmostEqual(
            wrong_returns.loc[3],
            self.backtest.loc[3, "asset_return"] - 0.001,
        )
        self.assertGreater(compound_return(wrong_returns), self.correct_return)

    def test_ignoring_costs_matches_gross_wealth(self) -> None:
        gross_return = float(self.backtest["gross_wealth"].iloc[-1] - 1)

        self.assertGreater(gross_return, self.correct_return)

    def test_mixed_price_scale_creates_impossible_jump(self) -> None:
        mixed = make_mixed_scale_prices(self.prices)

        self.assertGreater(mixed["return"].max(), 1.0)
        self.assertLess(self.backtest["asset_return"].max(), 0.02)

    def test_oracle_execution_outperforms_correct_backtest(self) -> None:
        oracle_returns = make_oracle_execution(self.backtest, self.prices)

        self.assertGreater(compound_return(oracle_returns), self.correct_return)

    def test_best_two_periods_are_selected_after_observation(self) -> None:
        selected = select_best_two_periods(self.backtest)

        self.assertEqual(
            (selected["start_date"].strftime("%Y-%m-%d"), selected["end_date"].strftime("%Y-%m-%d")),
            ("2024-01-05", "2024-01-08"),
        )
        self.assertGreater(float(selected["return"]), self.correct_return)

    def test_report_contains_all_five_experiments(self) -> None:
        report, daily = build_audit_report(self.backtest, self.prices)

        self.assertEqual(
            report["experiment"].tolist(),
            [
                "same_bar_lookahead",
                "ignore_costs",
                "mixed_price_scale",
                "oracle_execution",
                "best_two_periods",
            ],
        )
        self.assertEqual(len(daily), 10)
        self.assertTrue(report["difference"].gt(0).all())

    def test_run_audit_writes_all_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            backtest_path = output_directory / "backtest.csv"
            report_path = output_directory / "audit.csv"
            detail_path = output_directory / "daily.csv"
            checklist_path = output_directory / "checklist.md"
            chart_path = output_directory / "chart.png"
            self.backtest.to_csv(backtest_path, index=False, date_format="%Y-%m-%d")

            report, daily = run_audit(
                backtest_path=backtest_path,
                report_path=report_path,
                detail_path=detail_path,
                checklist_path=checklist_path,
                chart_path=chart_path,
            )

            self.assertEqual(len(report), 5)
            self.assertEqual(len(daily), 10)
            self.assertTrue(report_path.is_file())
            self.assertTrue(detail_path.is_file())
            self.assertTrue(checklist_path.is_file())
            self.assertIn("未来", checklist_path.read_text(encoding="utf-8"))
            self.assertTrue(chart_path.is_file())
            self.assertGreater(chart_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

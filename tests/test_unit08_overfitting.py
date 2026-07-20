"""单元 08 参数扫描、样本切分、稳健性与滚动验证测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIT08_PATH = PROJECT_ROOT / "examples" / "unit08" / "analyze_overfitting.py"
UNIT08 = runpy.run_path(str(UNIT08_PATH))
build_robustness_report = UNIT08["build_robustness_report"]
calculate_backtest = UNIT08["calculate_backtest"]
choose_window = UNIT08["choose_window"]
evaluate_slice = UNIT08["evaluate_slice"]
generate_synthetic_prices = UNIT08["generate_synthetic_prices"]
run_experiment = UNIT08["run_experiment"]
reveal_out_of_sample = UNIT08["reveal_out_of_sample"]
scan_in_sample = UNIT08["scan_in_sample"]
walk_forward_validate = UNIT08["walk_forward_validate"]


class OverfittingExperimentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.prices = generate_synthetic_prices()

    def test_synthetic_prices_are_reproducible_and_change_regime(self) -> None:
        repeated = generate_synthetic_prices()

        self.assertEqual(len(self.prices), 360)
        self.assertTrue(self.prices.equals(repeated))
        self.assertEqual(self.prices.loc[239, "regime"], "persistent")
        self.assertEqual(self.prices.loc[240, "regime"], "mean_reverting")

    def test_position_is_delayed_after_signal(self) -> None:
        backtest = calculate_backtest(self.prices, window=10)

        self.assertTrue(
            backtest["position"].iloc[1:].reset_index(drop=True).equals(
                backtest["target_position"].iloc[:-1].fillna(0.0).reset_index(drop=True)
            )
        )

    def test_scan_uses_only_in_sample_slice(self) -> None:
        scan = scan_in_sample(self.prices, windows=(5, 10, 20))
        backtest = calculate_backtest(self.prices, window=10)
        row = scan.loc[scan["window"] == 10].iloc[0]

        self.assertNotIn("out_of_sample_return", scan.columns)
        self.assertAlmostEqual(
            row["in_sample_return"],
            evaluate_slice(backtest, 0, 240)["return"],
        )

    def test_out_of_sample_is_revealed_after_window_selection(self) -> None:
        scan = scan_in_sample(self.prices, windows=(5, 10, 20))
        selected = choose_window(scan)
        revealed = reveal_out_of_sample(self.prices, scan)
        row = revealed.loc[revealed["window"] == 10].iloc[0]
        backtest = calculate_backtest(self.prices, window=10)

        self.assertEqual(choose_window(revealed), selected)
        self.assertAlmostEqual(
            row["out_of_sample_return"],
            evaluate_slice(backtest, 240, 360)["return"],
        )

    def test_default_experiment_matches_documented_core_results(self) -> None:
        scan = scan_in_sample(self.prices)
        selected = choose_window(scan)
        revealed = reveal_out_of_sample(self.prices, scan)
        row = revealed.loc[revealed["window"] == selected].iloc[0]

        self.assertEqual(selected, 3)
        self.assertAlmostEqual(row["in_sample_return"], 0.44291983031536275)
        self.assertAlmostEqual(row["out_of_sample_return"], -0.1846712913812777)

    def test_walk_forward_stays_before_final_test_period(self) -> None:
        rolling = walk_forward_validate(self.prices, windows=(5, 10, 20))

        self.assertEqual(len(rolling), 3)
        self.assertLessEqual(
            rolling["validation_end"].max(),
            self.prices.loc[239, "date"],
        )

    def test_robustness_checks_cost_and_split_changes(self) -> None:
        scan = scan_in_sample(self.prices, windows=(5, 10, 20))
        selected = choose_window(scan)
        report = build_robustness_report(
            self.prices,
            selected,
            windows=(5, 10, 20),
        )

        self.assertEqual(
            report["check"].value_counts().to_dict(),
            {"cost": 3, "split": 3},
        )

    def test_run_experiment_writes_all_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            result = run_experiment(output_directory)

            self.assertIn(result["selected_window"], range(2, 61))
            self.assertEqual(len(list(output_directory.iterdir())), 6)
            self.assertTrue((output_directory / "overfitting_diagnostics.png").is_file())


if __name__ == "__main__":
    unittest.main()

"""单元 10 报告输入检查、统一指标、哈希和端到端产物测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UNIT10_PATH = PROJECT_ROOT / "examples" / "unit10" / "build_research_report.py"
UNIT10 = runpy.run_path(str(UNIT10_PATH))
build_manifest = UNIT10["build_manifest"]
build_unified_metrics = UNIT10["build_unified_metrics"]
load_inputs = UNIT10["load_inputs"]
render_report = UNIT10["render_report"]
run_report_pipeline = UNIT10["run_report_pipeline"]
validate_inputs = UNIT10["validate_inputs"]
build_environment = UNIT10["build_environment"]


class ResearchReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tables = load_inputs()
        cls.checks = validate_inputs(cls.tables)
        cls.metrics = build_unified_metrics(cls.tables)

    def test_all_automatic_checks_pass(self) -> None:
        self.assertGreaterEqual(len(self.checks), 10)
        self.assertEqual(set(self.checks["status"]), {"PASS"})

    def test_unified_metrics_include_benchmark_and_five_strategies(self) -> None:
        self.assertTrue(self.metrics.columns.is_unique)
        self.assertEqual(
            self.metrics["strategy"].tolist(),
            [
                "price_only_benchmark",
                "full",
                "fixed_50",
                "volatility_no_threshold",
                "volatility_managed",
                "volatility_with_stop",
            ],
        )
        full = self.metrics.set_index("strategy").loc["full"]
        self.assertAlmostEqual(full["total_return"], 0.17645396189136942)
        self.assertAlmostEqual(full["out_of_sample_return"], -0.1846712913812777)

    def test_manifest_records_sha256_for_every_input(self) -> None:
        manifest = build_manifest(UNIT10["DEFAULT_INPUT_PATHS"])

        self.assertEqual(len(manifest), 8)
        self.assertTrue(manifest["sha256"].str.fullmatch(r"[0-9a-f]{64}").all())

    def test_report_rejects_primary_hypothesis_and_lists_limits(self) -> None:
        manifest = build_manifest(UNIT10["DEFAULT_INPUT_PATHS"])
        report = render_report(
            self.tables,
            self.metrics,
            self.checks,
            manifest,
            build_environment(),
        )

        self.assertIn("主要假设不成立", report)
        self.assertIn("数据不支持以下陈述", report)
        self.assertIn("不对应真实证券", report)
        self.assertIn("uv run python examples/unit10/build_research_report.py", report)

    def test_validation_rejects_misaligned_daily_dates(self) -> None:
        corrupted = {name: table.copy() for name, table in self.tables.items()}
        corrupted["risk_daily"].loc[0, "date"] = corrupted["risk_daily"].loc[1, "date"]

        with self.assertRaisesRegex(ValueError, "daily_alignment"):
            validate_inputs(corrupted)

    def test_validation_reports_missing_columns(self) -> None:
        corrupted = {name: table.copy() for name, table in self.tables.items()}
        corrupted["prices"] = corrupted["prices"].drop(columns="close")

        with self.assertRaisesRegex(ValueError, "prices_columns: 缺少字段: close"):
            validate_inputs(corrupted)

    def test_pipeline_writes_six_report_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)

            report, metrics, checks = run_report_pipeline(
                output_directory=output_directory
            )

            self.assertIn("## 结论", report)
            self.assertEqual(len(metrics), 6)
            self.assertEqual(set(checks["status"]), {"PASS"})
            self.assertEqual(len(list(output_directory.iterdir())), 6)
            self.assertTrue((output_directory / "research_report.md").is_file())
            self.assertTrue((output_directory / "research_overview.png").is_file())


if __name__ == "__main__":
    unittest.main()

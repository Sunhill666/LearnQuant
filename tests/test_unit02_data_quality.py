"""单元 02 数据清洗和质量审计测试。"""

import json
from pathlib import Path
import runpy
import tempfile
import unittest

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples" / "unit02" / "check_data_quality.py"
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
RAW_PATH = SCRIPT["RAW_PATH"]
CALENDAR_PATH = SCRIPT["CALENDAR_PATH"]
audit_prices = SCRIPT["audit_prices"]
clean_unambiguous_issues = SCRIPT["clean_unambiguous_issues"]
read_calendar = SCRIPT["read_calendar"]
read_raw_prices = SCRIPT["read_raw_prices"]
run_pipeline = SCRIPT["run_pipeline"]


class DataQualityTest(unittest.TestCase):
    def setUp(self) -> None:
        raw_prices = read_raw_prices()
        self.prices, self.actions = clean_unambiguous_issues(raw_prices)
        self.calendar = read_calendar()

    def issue_codes(self, prices: pd.DataFrame) -> set[str]:
        return {issue.code for issue in audit_prices(prices, self.calendar)}

    def test_unambiguous_cleaning_produces_expected_data(self) -> None:
        expected = pd.read_csv(
            PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv",
            parse_dates=["date"],
        )

        pd.testing.assert_frame_equal(self.prices, expected, check_dtype=False)
        action_counts = {action["code"]: action["count"] for action in self.actions}
        self.assertEqual(action_counts["strip_symbol_whitespace"], 1)
        self.assertEqual(action_counts["drop_exact_duplicates"], 1)
        self.assertEqual(action_counts["sort_by_symbol_and_date"], 1)

    def test_missing_value_is_reported(self) -> None:
        prices = self.prices.copy()
        prices.loc[0, "close"] = None

        self.assertIn("missing_values", self.issue_codes(prices))

    def test_invalid_ohlc_is_reported(self) -> None:
        prices = self.prices.copy()
        prices.loc[0, "high"] = prices.loc[0, "close"] - 1

        self.assertIn("invalid_ohlc", self.issue_codes(prices))

    def test_negative_volume_is_reported(self) -> None:
        prices = self.prices.copy()
        prices.loc[0, "volume"] = -1

        self.assertIn("negative_volume", self.issue_codes(prices))

    def test_missing_trading_session_is_reported(self) -> None:
        prices = self.prices.iloc[1:].copy()

        self.assertIn("missing_sessions", self.issue_codes(prices))

    def test_conflicting_duplicate_key_is_reported(self) -> None:
        conflict = self.prices.iloc[[0]].copy()
        conflict["close"] = conflict["close"] + 1
        prices = pd.concat([self.prices, conflict], ignore_index=True)

        self.assertIn("duplicate_keys", self.issue_codes(prices))

    def test_pipeline_writes_passed_report_data_and_chart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            processed_path = output_directory / "clean.csv"
            report_path = output_directory / "report.json"
            chart_path = output_directory / "chart.png"

            report = run_pipeline(
                raw_path=RAW_PATH,
                calendar_path=CALENDAR_PATH,
                processed_path=processed_path,
                report_path=report_path,
                chart_path=chart_path,
            )

            saved_report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "passed")
            self.assertEqual(saved_report["quality_issues"], [])
            self.assertTrue(processed_path.is_file())
            self.assertTrue(chart_path.is_file())


if __name__ == "__main__":
    unittest.main()

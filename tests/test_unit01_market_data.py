"""单元 01 行情结构与图表生成测试。"""

from pathlib import Path
import runpy
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples" / "unit01" / "inspect_ohlcv.py"
SCRIPT = runpy.run_path(str(SCRIPT_PATH))
load_prices = SCRIPT["load_prices"]
save_overview = SCRIPT["save_overview"]


class MarketDataTest(unittest.TestCase):
    def test_sample_data_passes_ohlcv_checks(self) -> None:
        prices = load_prices()

        self.assertEqual(len(prices), 10)
        self.assertEqual(prices["symbol"].unique().tolist(), ["DEMO_ETF"])
        self.assertEqual(prices["date"].min().strftime("%Y-%m-%d"), "2024-01-02")
        self.assertEqual(prices["date"].max().strftime("%Y-%m-%d"), "2024-01-15")

    def test_high_below_close_is_rejected(self) -> None:
        prices = load_prices()
        prices.loc[0, "high"] = prices.loc[0, "close"] - 1

        with tempfile.TemporaryDirectory() as temporary_directory:
            invalid_path = Path(temporary_directory) / "invalid.csv"
            prices.to_csv(invalid_path, index=False)

            with self.assertRaisesRegex(ValueError, "OHLC 关系不合理"):
                load_prices(invalid_path)

    def test_overview_png_is_created(self) -> None:
        prices = load_prices()

        with tempfile.TemporaryDirectory() as temporary_directory:
            output_path = Path(temporary_directory) / "overview.png"
            save_overview(prices, output_path)

            self.assertTrue(output_path.is_file())
            self.assertGreater(output_path.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

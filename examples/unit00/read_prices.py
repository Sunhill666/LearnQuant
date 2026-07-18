"""读取单元 00 的固定教学行情并输出摘要。"""

from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
REQUIRED_COLUMNS = {"symbol", "date", "open", "high", "low", "close", "volume"}


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取教学行情，并执行本单元需要的最小结构检查。"""
    prices = pd.read_csv(path, parse_dates=["date"])

    if prices.empty:
        raise ValueError("行情文件不能为空")

    missing_columns = REQUIRED_COLUMNS.difference(prices.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"行情文件缺少必要列: {missing}")

    if not prices["date"].is_monotonic_increasing:
        raise ValueError("行情必须按日期从早到晚排列")

    return prices


def main() -> None:
    prices = load_prices()
    symbols = ", ".join(prices["symbol"].drop_duplicates())
    start_date = prices["date"].min().date().isoformat()
    end_date = prices["date"].max().date().isoformat()

    print(f"数据文件: {DATA_PATH.relative_to(PROJECT_ROOT)}")
    print("读取成功")
    print(f"标的: {symbols}")
    print(f"记录数: {len(prices)}")
    print(f"日期范围: {start_date} -> {end_date}")
    print("\n前 3 行:")
    print(prices.head(3).to_string(index=False))


if __name__ == "__main__":
    main()

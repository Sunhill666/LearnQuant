"""检查单元 01 的 OHLCV 关系，并生成第一张行情图。"""

from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
OUTPUT_PATH = PROJECT_ROOT / "outputs" / "unit01" / "demo_etf_ohlcv.png"


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取行情并检查 OHLCV 的基本结构关系。"""
    prices = pd.read_csv(path, parse_dates=["date"])

    required_columns = {"symbol", "date", "open", "high", "low", "close", "volume"}
    missing_columns = required_columns.difference(prices.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"行情文件缺少必要列: {missing}")

    if prices.empty:
        raise ValueError("行情文件不能为空")
    dates_are_sorted = prices.groupby("symbol", sort=False)["date"].apply(
        lambda dates: dates.is_monotonic_increasing
    )
    if not dates_are_sorted.all():
        raise ValueError("每个标的的行情必须按日期从早到晚排列")
    if prices.duplicated(["symbol", "date"]).any():
        raise ValueError("每个标的每天只能有一条日线记录")

    price_columns = ["open", "high", "low", "close"]
    if not (prices[price_columns] > 0).all().all():
        raise ValueError("OHLC 价格必须为正数")
    if not (prices["volume"] >= 0).all():
        raise ValueError("成交量不能为负数")

    highest_open_or_close = prices[["open", "close"]].max(axis=1)
    lowest_open_or_close = prices[["open", "close"]].min(axis=1)
    valid_ohlc = (
        (prices["high"] >= highest_open_or_close)
        & (prices["low"] <= lowest_open_or_close)
        & (prices["high"] >= prices["low"])
    )
    if not valid_ohlc.all():
        bad_dates = prices.loc[~valid_ohlc, "date"].dt.strftime("%Y-%m-%d")
        raise ValueError(f"OHLC 关系不合理: {', '.join(bad_dates)}")

    return prices


def save_overview(prices: pd.DataFrame, output_path: Path = OUTPUT_PATH) -> None:
    """绘制每日价格区间、开收盘价和成交量。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    figure, (price_axis, volume_axis) = plt.subplots(
        2,
        1,
        figsize=(10, 6),
        height_ratios=(3, 1),
        sharex=True,
    )

    dates = prices["date"]
    price_axis.vlines(
        dates,
        prices["low"],
        prices["high"],
        color="#94a3b8",
        linewidth=2,
        label="Low–High range",
    )
    price_axis.scatter(
        dates,
        prices["open"],
        color="#2563eb",
        marker="^",
        s=45,
        label="Open",
        zorder=3,
    )
    price_axis.plot(
        dates,
        prices["close"],
        color="#dc2626",
        marker="o",
        linewidth=1.8,
        label="Close",
        zorder=3,
    )
    price_axis.set_title("DEMO_ETF daily OHLCV")
    price_axis.set_ylabel("Price (CNY per unit)")
    price_axis.grid(alpha=0.25)
    price_axis.legend(loc="upper left", ncols=3)

    volume_axis.bar(dates, prices["volume"], color="#64748b", width=0.7)
    volume_axis.set_ylabel("Volume")
    volume_axis.set_xlabel("Trading date")
    volume_axis.grid(axis="y", alpha=0.25)
    volume_axis.tick_params(axis="x", rotation=30)

    figure.tight_layout()
    figure.savefig(output_path, dpi=150)
    plt.close(figure)


def main() -> None:
    prices = load_prices()
    first_day = prices.iloc[0]
    calendar_days = (prices["date"].max() - prices["date"].min()).days + 1

    print("OHLCV 检查通过")
    print(f"记录数: {len(prices)} 个交易日")
    print(f"自然日跨度: {calendar_days} 天")
    print(
        "首日行情: "
        f"{first_day['date']:%Y-%m-%d}, "
        f"开 {first_day['open']:.2f}, "
        f"高 {first_day['high']:.2f}, "
        f"低 {first_day['low']:.2f}, "
        f"收 {first_day['close']:.2f}, "
        f"量 {int(first_day['volume'])}"
    )

    save_overview(prices)
    print(f"图表已保存: {OUTPUT_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

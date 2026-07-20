"""从收盘价计算单期收益、累计收益和净值曲线。"""

import math
from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
RESULT_PATH = PROJECT_ROOT / "outputs" / "unit03" / "returns.csv"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit03" / "returns_and_wealth.png"


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取并验证本单元计算收益所需的日期和收盘价。"""
    prices = pd.read_csv(path, parse_dates=["date"])
    required_columns = {"symbol", "date", "close"}
    missing_columns = sorted(required_columns.difference(prices.columns))
    if missing_columns:
        raise ValueError(f"行情缺少必要列: {', '.join(missing_columns)}")

    prices = prices.loc[:, ["symbol", "date", "close"]].copy()
    if prices.empty:
        raise ValueError("行情不能为空")
    if prices[["symbol", "date", "close"]].isna().any().any():
        raise ValueError("证券代码、日期和收盘价不能缺失")
    if prices["symbol"].nunique() != 1:
        raise ValueError("本单元示例每次只计算一个标的")
    if prices["date"].duplicated().any():
        raise ValueError("同一标的不能出现重复日期")
    if prices["close"].le(0).any():
        raise ValueError("计算收益的收盘价必须大于 0")

    return prices.sort_values("date", kind="stable").reset_index(drop=True)


def calculate_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """计算简单收益率、对数收益率、累计收益和初始净值为 1 的曲线。"""
    result = prices.copy()
    previous_close = result["close"].shift(1)
    price_ratio = result["close"] / previous_close

    result["simple_return"] = price_ratio - 1
    result["log_return"] = price_ratio.map(math.log)
    result["wealth_index"] = (1 + result["simple_return"].fillna(0)).cumprod()
    result["cumulative_return"] = result["wealth_index"] - 1
    return result


def summarize_returns(returns: pd.DataFrame) -> dict[str, float | int]:
    """汇总可用手工公式复核的收益结果。"""
    periods = int(returns["simple_return"].notna().sum())
    if periods == 0:
        raise ValueError("至少需要两个价格才能计算收益")

    start_close = float(returns["close"].iloc[0])
    end_close = float(returns["close"].iloc[-1])
    total_return = float(returns["cumulative_return"].iloc[-1])
    expected_total_return = end_close / start_close - 1
    if not math.isclose(total_return, expected_total_return, abs_tol=1e-12):
        raise ValueError("累计收益未通过首尾价格复核")

    return {
        "observations": len(returns),
        "return_periods": periods,
        "start_close": start_close,
        "end_close": end_close,
        "total_return": total_return,
        "arithmetic_mean_daily_return": float(returns["simple_return"].mean()),
        "geometric_mean_daily_return": (1 + total_return) ** (1 / periods) - 1,
    }


def save_chart(returns: pd.DataFrame, path: Path) -> None:
    """绘制价格、单期收益和净值，展示三种序列的不同含义。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, (price_axis, return_axis, wealth_axis) = plt.subplots(
        3,
        1,
        figsize=(10, 8),
        height_ratios=(2, 1, 2),
        sharex=True,
    )

    price_axis.plot(returns["date"], returns["close"], marker="o", color="#2563eb")
    price_axis.set_ylabel("Close (CNY)")
    price_axis.set_title("Price, daily return and wealth index")
    price_axis.grid(alpha=0.25)

    return_axis.bar(
        returns["date"], returns["simple_return"] * 100, color="#64748b", width=0.7
    )
    return_axis.axhline(0, color="#0f172a", linewidth=0.8)
    return_axis.set_ylabel("Return (%)")
    return_axis.grid(axis="y", alpha=0.25)

    wealth_axis.plot(
        returns["date"], returns["wealth_index"], marker="o", color="#dc2626"
    )
    wealth_axis.axhline(1, color="#0f172a", linewidth=0.8)
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.set_xlabel("Trading date")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.tick_params(axis="x", rotation=30)

    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_analysis(
    data_path: Path = DATA_PATH,
    result_path: Path = RESULT_PATH,
    chart_path: Path = CHART_PATH,
) -> tuple[pd.DataFrame, dict[str, float | int]]:
    """运行完整收益分析并保存明细与图表。"""
    prices = load_prices(data_path)
    returns = calculate_returns(prices)
    summary = summarize_returns(returns)

    result_path.parent.mkdir(parents=True, exist_ok=True)
    returns.to_csv(result_path, index=False, date_format="%Y-%m-%d")
    save_chart(returns, chart_path)
    return returns, summary


def main() -> None:
    returns, summary = run_analysis()
    preview = returns.loc[:, ["date", "close", "simple_return", "wealth_index"]].copy()
    preview["date"] = preview["date"].dt.strftime("%Y-%m-%d")
    preview["simple_return"] = preview["simple_return"].map(
        lambda value: "--" if pd.isna(value) else f"{value:.4%}"
    )
    preview["wealth_index"] = preview["wealth_index"].map(lambda value: f"{value:.6f}")
    print(preview.to_string(index=False))
    print()
    print(f"价格观测: {summary['observations']} 个")
    print(f"收益区间: {summary['return_periods']} 个")
    print(f"累计收益: {summary['total_return']:.4%}")
    print(f"日简单收益算术平均: {summary['arithmetic_mean_daily_return']:.4%}")
    print(f"日复合收益几何平均: {summary['geometric_mean_daily_return']:.4%}")
    print(f"收益明细: {RESULT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"分析图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

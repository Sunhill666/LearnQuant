"""运行一个时间关系明确、包含交易成本和基准的最小回测。"""

from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
RESULT_PATH = PROJECT_ROOT / "outputs" / "unit05" / "backtest.csv"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit05" / "backtest_wealth.png"
SMA_WINDOW = 3
COST_RATE = 0.001


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取并验证回测所需的单标的日频收盘价。"""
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
        raise ValueError("本单元示例每次只回测一个标的")
    if prices["date"].duplicated().any():
        raise ValueError("同一标的不能出现重复日期")
    if prices["close"].le(0).any():
        raise ValueError("收盘价必须大于 0")

    return prices.sort_values("date", kind="stable").reset_index(drop=True)


def build_target_positions(
    prices: pd.DataFrame, window: int = SMA_WINDOW
) -> pd.DataFrame:
    """复用单元 04 的规则，生成移动平均线和目标持仓。"""
    if isinstance(window, bool) or not isinstance(window, int) or window < 2:
        raise ValueError("移动平均窗口必须是大于或等于 2 的整数")

    result = prices.copy()
    result["sma"] = result["close"].rolling(
        window=window,
        min_periods=window,
    ).mean()
    result["target_position"] = pd.Series(pd.NA, index=result.index, dtype="Float64")
    indicator_is_ready = result["sma"].notna()
    result.loc[indicator_is_ready & (result["close"] > result["sma"]), "target_position"] = 1.0
    result.loc[indicator_is_ready & (result["close"] <= result["sma"]), "target_position"] = 0.0
    return result


def calculate_backtest(
    targets: pd.DataFrame,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """将延迟后的持仓、资产收益和交易成本连接为策略净值。"""
    if not 0 <= cost_rate < 1:
        raise ValueError("单边交易成本率必须大于或等于 0 且小于 1")

    result = targets.copy()
    result["asset_return"] = result["close"].pct_change(fill_method=None)

    # 收盘后产生的目标持仓只能用于下一根日线；预热期从现金仓位开始。
    result["position"] = result["target_position"].shift(1).fillna(0.0)
    previous_position = result["position"].shift(1).fillna(0.0)
    result["turnover"] = (result["position"] - previous_position).abs()
    result["transaction_cost"] = result["turnover"] * cost_rate

    result["gross_return"] = result["position"] * result["asset_return"]
    result["net_return"] = result["gross_return"] - result["transaction_cost"]
    result["gross_wealth"] = (1 + result["gross_return"].fillna(0.0)).cumprod()
    result["net_wealth"] = (1 + result["net_return"].fillna(0.0)).cumprod()
    result["benchmark_wealth"] = (
        1 + result["asset_return"].fillna(0.0)
    ).cumprod()
    return result


def summarize_backtest(backtest: pd.DataFrame) -> dict[str, float | int]:
    """汇总策略、成本和买入持有基准的核心结果。"""
    return {
        "observations": len(backtest),
        "trades": int(backtest["turnover"].gt(0).sum()),
        "total_turnover": float(backtest["turnover"].sum()),
        "total_cost": float(backtest["transaction_cost"].sum()),
        "gross_total_return": float(backtest["gross_wealth"].iloc[-1] - 1),
        "net_total_return": float(backtest["net_wealth"].iloc[-1] - 1),
        "benchmark_total_return": float(backtest["benchmark_wealth"].iloc[-1] - 1),
    }


def save_chart(backtest: pd.DataFrame, path: Path) -> None:
    """绘制实际持仓以及策略与基准的净值曲线。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, (position_axis, wealth_axis) = plt.subplots(
        2,
        1,
        figsize=(10, 7),
        height_ratios=(1, 3),
        sharex=True,
    )

    position_axis.step(
        backtest["date"],
        backtest["position"],
        where="pre",
        color="#64748b",
    )
    position_axis.scatter(
        backtest["date"],
        backtest["position"],
        color="#64748b",
        s=28,
    )
    position_axis.set_yticks([0, 1], labels=["Cash", "Long"])
    position_axis.set_ylim(-0.15, 1.15)
    position_axis.set_ylabel("Position")
    position_axis.grid(axis="y", alpha=0.25)

    wealth_axis.plot(
        backtest["date"],
        backtest["gross_wealth"],
        color="#2563eb",
        marker="o",
        label="Strategy gross",
    )
    wealth_axis.plot(
        backtest["date"],
        backtest["net_wealth"],
        color="#dc2626",
        marker="o",
        label="Strategy net",
    )
    wealth_axis.plot(
        backtest["date"],
        backtest["benchmark_wealth"],
        color="#16a34a",
        marker="o",
        label="Buy and hold (price-only)",
    )
    wealth_axis.axhline(1, color="#0f172a", linewidth=0.8)
    wealth_axis.set_title("Delayed-position backtest with transaction costs")
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.set_xlabel("Trading date")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.legend()
    wealth_axis.tick_params(axis="x", rotation=30)

    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_backtest(
    data_path: Path = DATA_PATH,
    result_path: Path = RESULT_PATH,
    chart_path: Path = CHART_PATH,
    window: int = SMA_WINDOW,
    cost_rate: float = COST_RATE,
) -> tuple[pd.DataFrame, dict[str, float | int]]:
    """运行完整回测，并保存逐日明细和图表。"""
    prices = load_prices(data_path)
    targets = build_target_positions(prices, window)
    backtest = calculate_backtest(targets, cost_rate)
    summary = summarize_backtest(backtest)

    result_path.parent.mkdir(parents=True, exist_ok=True)
    backtest.to_csv(result_path, index=False, date_format="%Y-%m-%d")
    save_chart(backtest, chart_path)
    return backtest, summary


def main() -> None:
    backtest, summary = run_backtest()
    preview = backtest.loc[
        :,
        [
            "date",
            "target_position",
            "position",
            "asset_return",
            "turnover",
            "transaction_cost",
            "net_return",
            "net_wealth",
        ],
    ].copy()
    preview["date"] = preview["date"].dt.strftime("%Y-%m-%d")
    preview["target_position"] = preview["target_position"].map(
        lambda value: "--" if pd.isna(value) else f"{value:.1f}"
    )
    for column in ["asset_return", "transaction_cost", "net_return"]:
        preview[column] = preview[column].map(
            lambda value: (
                "--"
                if pd.isna(value)
                else f"{0.0 if value == 0 else value:.4%}"
            )
        )
    for column in ["position", "turnover"]:
        preview[column] = preview[column].map(lambda value: f"{value:.1f}")
    preview["net_wealth"] = preview["net_wealth"].map(lambda value: f"{value:.6f}")

    print(preview.to_string(index=False))
    print()
    print(f"持仓调整: {summary['trades']} 次")
    print(f"累计单边换手: {summary['total_turnover']:.1f}")
    print(f"单期成本率合计: {summary['total_cost']:.4%}")
    print(f"策略毛收益: {summary['gross_total_return']:.4%}")
    print(f"策略净收益: {summary['net_total_return']:.4%}")
    print(f"买入持有收益: {summary['benchmark_total_return']:.4%}")
    print(f"回测明细: {RESULT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"净值图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

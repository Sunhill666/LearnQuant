"""计算移动平均线，并生成每日信号和目标持仓。"""

from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
RESULT_PATH = PROJECT_ROOT / "outputs" / "unit04" / "signals.csv"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit04" / "sma_signal.png"
SMA_WINDOW = 3


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取并验证计算移动平均线所需的单标的收盘价。"""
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
        raise ValueError("收盘价必须大于 0")

    return prices.sort_values("date", kind="stable").reset_index(drop=True)


def build_signal_table(
    prices: pd.DataFrame, window: int = SMA_WINDOW
) -> pd.DataFrame:
    """根据收盘价与简单移动平均线的关系生成目标持仓。"""
    if isinstance(window, bool) or not isinstance(window, int) or window < 2:
        raise ValueError("移动平均窗口必须是大于或等于 2 的整数")

    result = prices.copy()
    result["sma"] = result["close"].rolling(
        window=window,
        min_periods=window,
    ).mean()

    result["signal"] = pd.Series(pd.NA, index=result.index, dtype="string")
    indicator_is_ready = result["sma"].notna()
    result.loc[indicator_is_ready & (result["close"] > result["sma"]), "signal"] = (
        "long"
    )
    result.loc[indicator_is_ready & (result["close"] <= result["sma"]), "signal"] = (
        "cash"
    )
    result["target_position"] = result["signal"].map(
        {"long": 1.0, "cash": 0.0}
    )
    return result


def summarize_signals(signals: pd.DataFrame) -> dict[str, int]:
    """汇总预热、持有、空仓与目标持仓切换次数。"""
    decided_positions = signals["target_position"].dropna()
    transitions = decided_positions.ne(decided_positions.shift(1))
    position_changes = max(int(transitions.sum()) - 1, 0)
    return {
        "observations": len(signals),
        "warmup_days": int(signals["sma"].isna().sum()),
        "long_days": int(signals["signal"].eq("long").sum()),
        "cash_days": int(signals["signal"].eq("cash").sum()),
        "position_changes": position_changes,
    }


def save_chart(signals: pd.DataFrame, path: Path, window: int = SMA_WINDOW) -> None:
    """绘制收盘价、移动平均线和每日目标持仓。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, (price_axis, position_axis) = plt.subplots(
        2,
        1,
        figsize=(10, 7),
        height_ratios=(3, 1),
        sharex=True,
    )

    price_axis.plot(
        signals["date"],
        signals["close"],
        marker="o",
        color="#2563eb",
        label="Close",
    )
    price_axis.plot(
        signals["date"],
        signals["sma"],
        marker="o",
        color="#f59e0b",
        label=f"SMA ({window} days)",
    )
    price_axis.set_title("Close, simple moving average and target position")
    price_axis.set_ylabel("Price (CNY)")
    price_axis.grid(alpha=0.25)
    price_axis.legend()

    position_axis.step(
        signals["date"],
        signals["target_position"],
        where="post",
        color="#dc2626",
    )
    position_axis.scatter(
        signals["date"],
        signals["target_position"],
        color="#dc2626",
        s=28,
    )
    position_axis.set_yticks([0, 1], labels=["Cash", "Long"])
    position_axis.set_ylim(-0.15, 1.15)
    position_axis.set_ylabel("Target")
    position_axis.set_xlabel("Signal date")
    position_axis.grid(axis="y", alpha=0.25)
    position_axis.tick_params(axis="x", rotation=30)

    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_strategy(
    data_path: Path = DATA_PATH,
    result_path: Path = RESULT_PATH,
    chart_path: Path = CHART_PATH,
    window: int = SMA_WINDOW,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """运行指标和信号流程，并保存研究表与图表。"""
    prices = load_prices(data_path)
    signals = build_signal_table(prices, window)
    summary = summarize_signals(signals)

    result_path.parent.mkdir(parents=True, exist_ok=True)
    signals.to_csv(result_path, index=False, date_format="%Y-%m-%d")
    save_chart(signals, chart_path, window)
    return signals, summary


def main() -> None:
    signals, summary = run_strategy()
    preview = signals.loc[
        :, ["date", "close", "sma", "signal", "target_position"]
    ].copy()
    preview["date"] = preview["date"].dt.strftime("%Y-%m-%d")
    preview["sma"] = preview["sma"].map(
        lambda value: "--" if pd.isna(value) else f"{value:.4f}"
    )
    preview["signal"] = preview["signal"].fillna("warming_up")
    preview["target_position"] = preview["target_position"].map(
        lambda value: "--" if pd.isna(value) else f"{value:.1f}"
    )

    print(preview.to_string(index=False))
    print()
    print(f"价格观测: {summary['observations']} 个")
    print(f"均线预热: {summary['warmup_days']} 天")
    print(f"目标持有: {summary['long_days']} 天")
    print(f"目标空仓: {summary['cash_days']} 天")
    print(f"目标持仓切换: {summary['position_changes']} 次")
    print(f"信号明细: {RESULT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"信号图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

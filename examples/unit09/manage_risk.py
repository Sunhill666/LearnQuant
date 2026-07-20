"""将策略信号与资金规模分开，并比较仓位约束和止损的影响。"""

from pathlib import Path
import math

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_PATH = PROJECT_ROOT / "outputs" / "unit08" / "synthetic_prices.csv"
OUTPUT_DIRECTORY = PROJECT_ROOT / "outputs" / "unit09"
COMPARISON_PATH = OUTPUT_DIRECTORY / "risk_comparison.csv"
DAILY_PATH = OUTPUT_DIRECTORY / "risk_management_daily.csv"
STOP_EVENTS_PATH = OUTPUT_DIRECTORY / "stop_events.csv"
STOP_COUNTEREXAMPLE_PATH = OUTPUT_DIRECTORY / "stop_counterexample.csv"
CHART_PATH = OUTPUT_DIRECTORY / "risk_management.png"

SMA_WINDOW = 3
COST_RATE = 0.001
PERIODS_PER_YEAR = 252
FIXED_POSITION = 0.5
VOLATILITY_LOOKBACK = 20
TARGET_VOLATILITY = 0.06
MAX_POSITION = 0.8
MIN_REBALANCE = 0.1
STOP_LOSS = 0.015
STOP_COOLDOWN = 5


def load_prices(path: Path = INPUT_PATH) -> pd.DataFrame:
    """读取单元 08 生成的固定种子虚构价格。"""
    if not path.is_file():
        raise FileNotFoundError(
            "没有找到单元 08 的虚构价格，请先运行 "
            "uv run python examples/unit08/analyze_overfitting.py"
        )

    prices = pd.read_csv(path, parse_dates=["date"])
    required = {"date", "close", "regime"}
    missing = sorted(required.difference(prices.columns))
    if missing:
        raise ValueError(f"价格数据缺少必要列: {', '.join(missing)}")
    if prices.empty or prices[["date", "close", "regime"]].isna().any().any():
        raise ValueError("价格数据不能为空或包含缺失值")
    if prices["date"].duplicated().any() or prices["close"].le(0).any():
        raise ValueError("日期不能重复，收盘价必须大于 0")
    return (
        prices.loc[:, ["date", "close", "regime"]]
        .sort_values("date")
        .reset_index(drop=True)
    )


def build_market_state(
    prices: pd.DataFrame,
    window: int = SMA_WINDOW,
    volatility_lookback: int = VOLATILITY_LOOKBACK,
) -> pd.DataFrame:
    """生成延迟后的方向信号与只使用过去收益的波动率估计。"""
    if window < 2 or volatility_lookback < 2:
        raise ValueError("均线和波动率窗口必须大于或等于 2")

    result = prices.copy()
    result["asset_return"] = result["close"].pct_change(fill_method=None)
    result["sma"] = result["close"].rolling(window, min_periods=window).mean()
    result["signal"] = pd.Series(pd.NA, index=result.index, dtype="Float64")
    ready = result["sma"].notna()
    result.loc[ready & (result["close"] > result["sma"]), "signal"] = 1.0
    result.loc[ready & (result["close"] <= result["sma"]), "signal"] = 0.0

    # 当日收益收盘后才完整可知，因此仓位和波动率估计都延迟一个时点。
    result["base_position"] = result["signal"].shift(1).fillna(0.0)
    observed_volatility = (
        result["asset_return"]
        .rolling(volatility_lookback, min_periods=volatility_lookback)
        .std(ddof=1)
        * math.sqrt(PERIODS_PER_YEAR)
    )
    result["lagged_volatility"] = observed_volatility.shift(1)
    return result


def apply_rebalance_threshold(
    desired_position: pd.Series,
    signal_position: pd.Series,
    minimum_change: float = MIN_REBALANCE,
) -> pd.Series:
    """忽略过小调仓，但方向信号离场时始终清仓。"""
    if not 0 <= minimum_change <= 1:
        raise ValueError("最小调仓阈值必须位于 0 到 1 之间")

    positions = []
    previous = 0.0
    for desired, signal in zip(desired_position, signal_position, strict=True):
        desired_value = float(desired) if pd.notna(desired) else 0.0
        if float(signal) == 0.0:
            current = 0.0
        elif abs(desired_value - previous) >= minimum_change:
            current = desired_value
        else:
            current = previous
        positions.append(current)
        previous = current
    return pd.Series(positions, index=desired_position.index, dtype="float64")


def build_volatility_managed_position(
    market: pd.DataFrame,
    target_volatility: float = TARGET_VOLATILITY,
    maximum_position: float = MAX_POSITION,
    minimum_change: float = MIN_REBALANCE,
) -> pd.DataFrame:
    """根据滞后波动率缩放仓位，并应用上限和调仓阈值。"""
    if target_volatility <= 0:
        raise ValueError("目标波动率必须大于 0")
    if not 0 < maximum_position <= 1:
        raise ValueError("本单元最大仓位必须位于 0 到 1 之间")

    result = market.copy()
    volatility_scale = target_volatility / result["lagged_volatility"]
    result["uncapped_position"] = result["base_position"] * volatility_scale
    result["desired_position"] = result["uncapped_position"].clip(
        lower=0.0,
        upper=maximum_position,
    )
    result["desired_position"] = result["desired_position"].fillna(0.0)
    result["position"] = apply_rebalance_threshold(
        result["desired_position"],
        result["base_position"],
        minimum_change,
    )
    return result


def apply_stop_loss(
    market: pd.DataFrame,
    intended_position: pd.Series,
    stop_loss: float = STOP_LOSS,
    cooldown_periods: int = STOP_COOLDOWN,
) -> tuple[pd.Series, pd.DataFrame]:
    """收盘后检查持仓期跌幅，触发后从下一时点起暂停持仓。"""
    if not 0 < stop_loss < 1:
        raise ValueError("止损阈值必须位于 0 到 1 之间")
    if (
        isinstance(cooldown_periods, bool)
        or not isinstance(cooldown_periods, int)
        or cooldown_periods < 1
    ):
        raise ValueError("止损冷静期必须是大于或等于 1 的整数")

    positions = []
    events = []
    cooldown_remaining = 0
    trade_wealth = 1.0

    for index, intended in enumerate(intended_position.astype(float)):
        intended_value = float(intended)
        if cooldown_remaining > 0:
            current = 0.0
            cooldown_remaining -= 1
            trade_wealth = 1.0
        elif intended_value == 0.0:
            current = 0.0
            trade_wealth = 1.0
        else:
            current = intended_value

        positions.append(current)

        asset_return = market.loc[index, "asset_return"]
        if current > 0 and pd.notna(asset_return):
            trade_wealth *= 1 + float(asset_return)
            trade_drawdown = trade_wealth - 1
            if trade_drawdown <= -stop_loss:
                cooldown_remaining = cooldown_periods
                events.append(
                    {
                        "trigger_date": market.loc[index, "date"],
                        "close": market.loc[index, "close"],
                        "trade_drawdown": trade_drawdown,
                        "cooldown_periods": cooldown_periods,
                    }
                )

    return (
        pd.Series(positions, index=intended_position.index, dtype="float64"),
        pd.DataFrame(
            events,
            columns=[
                "trigger_date",
                "close",
                "trade_drawdown",
                "cooldown_periods",
            ],
        ),
    )


def backtest_position(
    market: pd.DataFrame,
    position: pd.Series,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """在统一成本口径下回测给定仓位序列。"""
    if not 0 <= cost_rate < 1:
        raise ValueError("单边交易成本率必须大于或等于 0 且小于 1")
    if len(position) != len(market) or position.isna().any():
        raise ValueError("仓位必须与行情等长且不能缺失")
    if position.lt(0).any() or position.gt(1).any():
        raise ValueError("本单元仓位必须位于 0 到 1 之间")
    if float(position.iloc[0]) != 0.0:
        raise ValueError("回测必须从空仓开始")

    result = market.loc[:, ["date", "close", "regime", "asset_return"]].copy()
    result["position"] = position.astype(float)
    result["turnover"] = (
        result["position"] - result["position"].shift(1).fillna(0.0)
    ).abs()
    result["transaction_cost"] = result["turnover"] * cost_rate
    result["gross_return"] = result["position"] * result["asset_return"]
    result["net_return"] = result["gross_return"] - result["transaction_cost"]
    result["wealth"] = (1 + result["net_return"].fillna(0.0)).cumprod()
    result["drawdown"] = result["wealth"] / result["wealth"].cummax() - 1
    return result


def summarize_strategy(name: str, backtest: pd.DataFrame) -> dict[str, object]:
    """汇总收益、风险、仓位和交易行为。"""
    returns = backtest["net_return"].dropna().astype(float)
    annualized_volatility = float(returns.std(ddof=1) * math.sqrt(PERIODS_PER_YEAR))
    sharpe_ratio = (
        float(returns.mean() / returns.std(ddof=1) * math.sqrt(PERIODS_PER_YEAR))
        if returns.std(ddof=1) > 0
        else float("nan")
    )
    return {
        "strategy": name,
        "total_return": float(backtest["wealth"].iloc[-1] - 1),
        "annualized_volatility": annualized_volatility,
        "max_drawdown": float(backtest["drawdown"].min()),
        "sharpe_ratio": sharpe_ratio,
        "average_position": float(backtest["position"].mean()),
        "cash_ratio": float((1 - backtest["position"]).mean()),
        "total_turnover": float(backtest["turnover"].sum()),
        "total_cost": float(backtest["transaction_cost"].sum()),
    }


def build_stop_loss_counterexample() -> tuple[pd.DataFrame, dict[str, float]]:
    """构造先跌后反弹路径，展示止损可能锁定亏损并错过恢复。"""
    asset_returns = pd.Series(
        [float("nan"), -0.02, 0.04, 0.02, -0.01, 0.0],
        dtype="float64",
    )
    closes = 100 * (1 + asset_returns.fillna(0.0)).cumprod()
    market = pd.DataFrame(
        {
            "date": pd.bdate_range("2024-06-03", periods=len(asset_returns)),
            "close": closes,
            "regime": "rebound_demo",
            "asset_return": asset_returns,
        }
    )
    intended_position = pd.Series(
        [0.0, 0.5, 0.5, 0.5, 0.5, 0.5],
        index=market.index,
        dtype="float64",
    )
    stopped_position, _ = apply_stop_loss(
        market,
        intended_position,
        stop_loss=STOP_LOSS,
        cooldown_periods=STOP_COOLDOWN,
    )
    no_stop = backtest_position(market, intended_position)
    with_stop = backtest_position(market, stopped_position)

    detail = market.copy()
    detail["no_stop_position"] = no_stop["position"]
    detail["stop_position"] = with_stop["position"]
    detail["no_stop_wealth"] = no_stop["wealth"]
    detail["stop_wealth"] = with_stop["wealth"]
    summary = {
        "no_stop_return": float(no_stop["wealth"].iloc[-1] - 1),
        "stop_return": float(with_stop["wealth"].iloc[-1] - 1),
    }
    return detail, summary


def build_strategy_comparison(
    market: pd.DataFrame,
) -> tuple[
    pd.DataFrame,
    dict[str, pd.DataFrame],
    pd.DataFrame,
    pd.DataFrame,
]:
    """构造五种仓位方案，并生成同口径比较。"""
    full_position = market["base_position"].astype(float)
    fixed_position = full_position * FIXED_POSITION
    volatility_managed = build_volatility_managed_position(market)
    stop_position, stop_events = apply_stop_loss(
        market,
        volatility_managed["position"],
    )

    backtests = {
        "full": backtest_position(market, full_position),
        "fixed_50": backtest_position(market, fixed_position),
        "volatility_no_threshold": backtest_position(
            market,
            volatility_managed["desired_position"],
        ),
        "volatility_managed": backtest_position(
            market,
            volatility_managed["position"],
        ),
        "volatility_with_stop": backtest_position(market, stop_position),
    }
    comparison = pd.DataFrame(
        [summarize_strategy(name, backtest) for name, backtest in backtests.items()]
    )

    daily = market.loc[
        :, ["date", "close", "regime", "asset_return", "lagged_volatility"]
    ].copy()
    daily["signal_position"] = market["base_position"]
    daily["volatility_desired_position"] = volatility_managed["desired_position"]
    for name, backtest in backtests.items():
        daily[f"{name}_position"] = backtest["position"]
        daily[f"{name}_net_return"] = backtest["net_return"]
        daily[f"{name}_wealth"] = backtest["wealth"]
        daily[f"{name}_drawdown"] = backtest["drawdown"]
    return comparison, backtests, stop_events, daily


def save_comparison_chart(
    market: pd.DataFrame,
    backtests: dict[str, pd.DataFrame],
    path: Path,
) -> None:
    """绘制仓位、净值和回撤对照。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(3, 1, figsize=(11, 12), constrained_layout=True)
    colors = {
        "full": "#0f172a",
        "fixed_50": "#2563eb",
        "volatility_no_threshold": "#64748b",
        "volatility_managed": "#7c3aed",
        "volatility_with_stop": "#dc2626",
    }

    position_axis, wealth_axis, drawdown_axis = axes
    for name, backtest in backtests.items():
        if name == "volatility_no_threshold":
            continue
        position_axis.plot(
            market["date"],
            backtest["position"],
            label=name,
            color=colors[name],
            alpha=0.9,
        )
        wealth_axis.plot(
            market["date"],
            backtest["wealth"],
            label=name,
            color=colors[name],
        )
        drawdown_axis.plot(
            market["date"],
            backtest["drawdown"] * 100,
            label=name,
            color=colors[name],
        )

    position_axis.set_title("Position sizing separates exposure from direction")
    position_axis.set_ylabel("Position")
    position_axis.set_ylim(-0.05, 1.05)
    position_axis.grid(alpha=0.25)
    position_axis.legend(ncol=2)

    wealth_axis.set_title("Net wealth with the same transaction cost")
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.legend(ncol=2)

    drawdown_axis.set_title("Drawdown comparison")
    drawdown_axis.set_ylabel("Drawdown (%)")
    drawdown_axis.set_xlabel("Synthetic observation date")
    drawdown_axis.grid(alpha=0.25)
    drawdown_axis.legend(ncol=2)

    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_risk_management(
    input_path: Path = INPUT_PATH,
    output_directory: Path = OUTPUT_DIRECTORY,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """运行风险管理实验并保存比较表、逐日数据、止损事件和图表。"""
    prices = load_prices(input_path)
    market = build_market_state(prices)
    comparison, backtests, stop_events, daily = build_strategy_comparison(market)
    counterexample, _ = build_stop_loss_counterexample()

    output_directory.mkdir(parents=True, exist_ok=True)
    comparison.to_csv(output_directory / COMPARISON_PATH.name, index=False)
    daily.to_csv(
        output_directory / DAILY_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    stop_events.to_csv(
        output_directory / STOP_EVENTS_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    counterexample.to_csv(
        output_directory / STOP_COUNTEREXAMPLE_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    save_comparison_chart(
        market,
        backtests,
        output_directory / CHART_PATH.name,
    )
    return comparison, daily, stop_events


def main() -> None:
    comparison, daily, stop_events = run_risk_management()
    _, counterexample_summary = build_stop_loss_counterexample()
    display = comparison.copy()
    for column in [
        "total_return",
        "annualized_volatility",
        "max_drawdown",
        "average_position",
        "cash_ratio",
        "total_cost",
    ]:
        display[column] = display[column].map(lambda value: f"{value:.4%}")
    display["sharpe_ratio"] = display["sharpe_ratio"].map(
        lambda value: f"{value:.4f}"
    )
    display["total_turnover"] = display["total_turnover"].map(
        lambda value: f"{value:.4f}"
    )
    print(display.to_string(index=False))
    print()
    forced_cash = (
        (daily["volatility_managed_position"] > 0)
        & (daily["volatility_with_stop_position"] == 0)
    ).sum()
    print(f"止损触发: {len(stop_events)} 次")
    print(f"止损后被迫空仓: {forced_cash} 个时点")
    print(
        "反弹反例（不止损 / 止损）: "
        f"{counterexample_summary['no_stop_return']:.4%} / "
        f"{counterexample_summary['stop_return']:.4%}"
    )
    print(f"同口径比较: {COMPARISON_PATH.relative_to(PROJECT_ROOT)}")
    print(f"逐日诊断: {DAILY_PATH.relative_to(PROJECT_ROOT)}")
    print(f"止损事件: {STOP_EVENTS_PATH.relative_to(PROJECT_ROOT)}")
    print(f"止损反例: {STOP_COUNTEREXAMPLE_PATH.relative_to(PROJECT_ROOT)}")
    print(f"对照图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

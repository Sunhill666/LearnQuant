"""从单元 05 的逐日回测结果生成基础绩效报告和回撤图。"""

import math
from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKTEST_PATH = PROJECT_ROOT / "outputs" / "unit05" / "backtest.csv"
REPORT_PATH = PROJECT_ROOT / "outputs" / "unit06" / "performance_report.csv"
DAILY_PATH = PROJECT_ROOT / "outputs" / "unit06" / "performance_daily.csv"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit06" / "wealth_and_drawdown.png"
PERIODS_PER_YEAR = 252
ANNUAL_RISK_FREE_RATE = 0.0

REQUIRED_COLUMNS = [
    "date",
    "net_return",
    "net_wealth",
    "asset_return",
    "benchmark_wealth",
    "turnover",
]


def load_backtest(path: Path = BACKTEST_PATH) -> pd.DataFrame:
    """读取并验证单元 05 生成的逐日回测结果。"""
    if not path.is_file():
        raise FileNotFoundError(
            "没有找到单元 05 回测结果，请先运行 "
            "uv run python examples/unit05/run_backtest.py"
        )

    backtest = pd.read_csv(path, parse_dates=["date"])
    missing_columns = sorted(set(REQUIRED_COLUMNS).difference(backtest.columns))
    if missing_columns:
        raise ValueError(f"回测结果缺少必要列: {', '.join(missing_columns)}")

    backtest = backtest.loc[:, REQUIRED_COLUMNS].copy()
    if backtest.empty:
        raise ValueError("回测结果不能为空")
    if backtest["date"].isna().any() or backtest["date"].duplicated().any():
        raise ValueError("回测日期不能缺失或重复")
    if backtest[["net_wealth", "benchmark_wealth", "turnover"]].isna().any().any():
        raise ValueError("净值和换手不能缺失")
    if backtest[["net_wealth", "benchmark_wealth"]].le(0).any().any():
        raise ValueError("净值必须大于 0")

    return backtest.sort_values("date", kind="stable").reset_index(drop=True)


def calculate_drawdown(wealth: pd.Series) -> pd.Series:
    """计算每个时点相对历史最高净值的回撤。"""
    running_peak = wealth.cummax()
    return wealth / running_peak - 1


def evaluate_return_series(
    returns: pd.Series,
    wealth: pd.Series,
    periods_per_year: int = PERIODS_PER_YEAR,
    annual_risk_free_rate: float = ANNUAL_RISK_FREE_RATE,
) -> dict[str, float | int]:
    """按统一口径计算一条日收益序列的基础绩效指标。"""
    if periods_per_year <= 0:
        raise ValueError("每年期数必须大于 0")
    if annual_risk_free_rate <= -1:
        raise ValueError("年化无风险利率必须大于 -100%")

    valid_returns = returns.dropna().astype(float)
    if len(valid_returns) < 2:
        raise ValueError("至少需要两个有效收益区间才能评价表现")
    if valid_returns.le(-1).any():
        raise ValueError("单期收益不能小于或等于 -100%")

    return_periods = len(valid_returns)
    total_return = float((1 + valid_returns).prod() - 1)
    annualized_return = (1 + total_return) ** (periods_per_year / return_periods) - 1

    periodic_volatility = float(valid_returns.std(ddof=1))
    annualized_volatility = periodic_volatility * math.sqrt(periods_per_year)
    periodic_risk_free_rate = (1 + annual_risk_free_rate) ** (1 / periods_per_year) - 1
    excess_returns = valid_returns - periodic_risk_free_rate
    sharpe_ratio = (
        float(excess_returns.mean() / periodic_volatility * math.sqrt(periods_per_year))
        if periodic_volatility > 0
        else math.nan
    )

    drawdown = calculate_drawdown(wealth.astype(float))
    nonzero_returns = valid_returns[valid_returns.ne(0)]
    positive_returns = nonzero_returns[nonzero_returns.gt(0)]
    negative_returns = nonzero_returns[nonzero_returns.lt(0)]
    win_rate = (
        float(len(positive_returns) / len(nonzero_returns))
        if not nonzero_returns.empty
        else math.nan
    )
    profit_loss_ratio = (
        float(positive_returns.mean() / abs(negative_returns.mean()))
        if not positive_returns.empty and not negative_returns.empty
        else math.nan
    )

    return {
        "return_periods": return_periods,
        "total_return": total_return,
        "annualized_return": annualized_return,
        "annualized_volatility": annualized_volatility,
        "max_drawdown": float(drawdown.min()),
        "sharpe_ratio": sharpe_ratio,
        "win_rate": win_rate,
        "profit_loss_ratio": profit_loss_ratio,
    }


def build_performance_report(
    backtest: pd.DataFrame,
    periods_per_year: int = PERIODS_PER_YEAR,
    annual_risk_free_rate: float = ANNUAL_RISK_FREE_RATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """生成策略与基准指标表，以及带回撤的逐日数据。"""
    strategy_metrics = evaluate_return_series(
        backtest["net_return"],
        backtest["net_wealth"],
        periods_per_year,
        annual_risk_free_rate,
    )
    benchmark_metrics = evaluate_return_series(
        backtest["asset_return"],
        backtest["benchmark_wealth"],
        periods_per_year,
        annual_risk_free_rate,
    )

    return_periods = int(strategy_metrics["return_periods"])
    strategy_metrics["total_turnover"] = float(backtest["turnover"].sum())
    strategy_metrics["annualized_turnover"] = (
        float(backtest["turnover"].sum()) / return_periods * periods_per_year
    )
    benchmark_metrics["total_turnover"] = math.nan
    benchmark_metrics["annualized_turnover"] = math.nan

    report = pd.DataFrame(
        [strategy_metrics, benchmark_metrics],
        index=pd.Index(["strategy_net", "benchmark"], name="series"),
    )

    daily = backtest.loc[
        :, ["date", "net_wealth", "benchmark_wealth", "turnover"]
    ].copy()
    daily["strategy_drawdown"] = calculate_drawdown(daily["net_wealth"])
    daily["benchmark_drawdown"] = calculate_drawdown(daily["benchmark_wealth"])
    return report, daily


def save_chart(daily: pd.DataFrame, path: Path) -> None:
    """绘制策略与基准的净值和回撤。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, (wealth_axis, drawdown_axis) = plt.subplots(
        2,
        1,
        figsize=(10, 7),
        height_ratios=(2, 1),
        sharex=True,
    )

    wealth_axis.plot(
        daily["date"],
        daily["net_wealth"],
        color="#dc2626",
        marker="o",
        label="Strategy net",
    )
    wealth_axis.plot(
        daily["date"],
        daily["benchmark_wealth"],
        color="#16a34a",
        marker="o",
        label="Buy and hold (price-only)",
    )
    wealth_axis.axhline(1, color="#0f172a", linewidth=0.8)
    wealth_axis.set_title("Wealth and drawdown")
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.legend()

    drawdown_axis.plot(
        daily["date"],
        daily["strategy_drawdown"] * 100,
        color="#dc2626",
        label="Strategy drawdown",
    )
    drawdown_axis.plot(
        daily["date"],
        daily["benchmark_drawdown"] * 100,
        color="#16a34a",
        label="Benchmark drawdown",
    )
    drawdown_axis.axhline(0, color="#0f172a", linewidth=0.8)
    drawdown_axis.set_ylabel("Drawdown (%)")
    drawdown_axis.set_xlabel("Trading date")
    drawdown_axis.grid(alpha=0.25)
    drawdown_axis.legend()
    drawdown_axis.tick_params(axis="x", rotation=30)

    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_evaluation(
    backtest_path: Path = BACKTEST_PATH,
    report_path: Path = REPORT_PATH,
    daily_path: Path = DAILY_PATH,
    chart_path: Path = CHART_PATH,
    periods_per_year: int = PERIODS_PER_YEAR,
    annual_risk_free_rate: float = ANNUAL_RISK_FREE_RATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """运行绩效评价，并保存指标表、逐日回撤和图表。"""
    backtest = load_backtest(backtest_path)
    report, daily = build_performance_report(
        backtest,
        periods_per_year,
        annual_risk_free_rate,
    )

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(report_path)
    daily.to_csv(daily_path, index=False, date_format="%Y-%m-%d")
    save_chart(daily, chart_path)
    return report, daily


def format_metric(metric: str, value: float) -> str:
    """将指标格式化为适合命令行核对的文本。"""
    if pd.isna(value):
        return "--"
    if metric in {
        "total_return",
        "annualized_return",
        "annualized_volatility",
        "max_drawdown",
        "win_rate",
    }:
        return f"{value:.4%}"
    if metric in {"sharpe_ratio", "profit_loss_ratio"}:
        return f"{value:.4f}"
    return f"{value:.2f}"


def main() -> None:
    report, _ = run_evaluation()
    metrics = [
        ("total_return", "总收益"),
        ("annualized_return", "年化收益"),
        ("annualized_volatility", "年化波动率"),
        ("max_drawdown", "最大回撤"),
        ("sharpe_ratio", "夏普比率"),
        ("win_rate", "非零收益日胜率"),
        ("profit_loss_ratio", "平均盈亏比（日）"),
        ("total_turnover", "样本累计单边换手"),
        ("annualized_turnover", "机械年化换手"),
    ]

    rows = []
    for metric, label in metrics:
        rows.append(
            {
                "metric": label,
                "strategy_net": format_metric(
                    metric, float(report.loc["strategy_net", metric])
                ),
                "benchmark": format_metric(
                    metric, float(report.loc["benchmark", metric])
                ),
            }
        )
    print(pd.DataFrame(rows).to_string(index=False))
    print()
    print(f"收益区间: {int(report.loc['strategy_net', 'return_periods'])} 个")
    print(f"年化期数假设: {PERIODS_PER_YEAR}")
    print(f"年化无风险利率: {ANNUAL_RISK_FREE_RATE:.2%}")
    print(f"绩效报告: {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"逐日回撤: {DAILY_PATH.relative_to(PROJECT_ROOT)}")
    print(f"净值与回撤图: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

"""主动制造五类回测错误，并与诚实参照逐项比较。"""

from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKTEST_PATH = PROJECT_ROOT / "outputs" / "unit05" / "backtest.csv"
DATA_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily.csv"
REPORT_PATH = PROJECT_ROOT / "outputs" / "unit07" / "backtest_audit.csv"
DETAIL_PATH = PROJECT_ROOT / "outputs" / "unit07" / "audit_daily.csv"
CHECKLIST_PATH = PROJECT_ROOT / "outputs" / "unit07" / "backtest_review_checklist.md"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit07" / "flawed_vs_honest.png"
COST_RATE = 0.001

BACKTEST_COLUMNS = [
    "date",
    "target_position",
    "position",
    "asset_return",
    "turnover",
    "gross_return",
    "net_return",
    "gross_wealth",
    "net_wealth",
    "benchmark_wealth",
]
PRICE_COLUMNS = ["date", "open", "high", "low", "close"]

CHECKLIST = """# 回测审查清单

- [ ] 数据来源、日期、频率、单位和复权口径有明确记录。
- [ ] 研究标的或股票池在当时可知，没有只保留后来存活的资产。
- [ ] 指标和信号只使用决策时已经可获得的数据，不存在未来函数。
- [ ] 目标持仓、成交假设、实际持仓和收益区间按时间对齐。
- [ ] 成交价格在当时可以提交订单，且考虑停牌、涨跌停和流动性。
- [ ] 买入、卖出、滑点、税费和其他成本没有被遗漏。
- [ ] 策略与基准使用相同日期和一致的收益口径。
- [ ] 标的、区间和参数不是看完结果后只展示最优者。
- [ ] 样本内选择与样本外验证明确分开。
- [ ] 原始数据、配置、代码和结果能够被重复运行与追溯。
"""


def load_backtest(path: Path = BACKTEST_PATH) -> pd.DataFrame:
    """读取并验证单元 05 的正确回测基线。"""
    if not path.is_file():
        raise FileNotFoundError(
            "没有找到单元 05 回测结果，请先运行 "
            "uv run python examples/unit05/run_backtest.py"
        )

    backtest = pd.read_csv(path, parse_dates=["date"])
    missing_columns = sorted(set(BACKTEST_COLUMNS).difference(backtest.columns))
    if missing_columns:
        raise ValueError(f"回测结果缺少必要列: {', '.join(missing_columns)}")
    if backtest.empty:
        raise ValueError("回测结果不能为空")
    if backtest["date"].isna().any() or backtest["date"].duplicated().any():
        raise ValueError("回测日期不能缺失或重复")

    return backtest.loc[:, BACKTEST_COLUMNS].sort_values("date").reset_index(drop=True)


def load_prices(path: Path = DATA_PATH) -> pd.DataFrame:
    """读取用于价格口径和成交价格实验的 OHLC 数据。"""
    prices = pd.read_csv(path, parse_dates=["date"])
    missing_columns = sorted(set(PRICE_COLUMNS).difference(prices.columns))
    if missing_columns:
        raise ValueError(f"行情缺少必要列: {', '.join(missing_columns)}")

    prices = prices.loc[:, PRICE_COLUMNS].sort_values("date").reset_index(drop=True)
    if prices.empty or prices[PRICE_COLUMNS].isna().any().any():
        raise ValueError("OHLC 行情不能为空或包含缺失值")
    return prices


def compound_return(returns: pd.Series) -> float:
    """将一组简单收益复合为总收益。"""
    return float((1 + returns.dropna().astype(float)).prod() - 1)


def make_same_bar_lookahead(
    backtest: pd.DataFrame, cost_rate: float = COST_RATE
) -> pd.Series:
    """错误地让当日目标持仓获得当日资产收益。"""
    wrong_position = backtest["target_position"].fillna(0.0)
    previous_position = wrong_position.shift(1).fillna(0.0)
    turnover = (wrong_position - previous_position).abs()
    return wrong_position * backtest["asset_return"] - turnover * cost_rate


def make_mixed_scale_prices(prices: pd.DataFrame) -> pd.DataFrame:
    """故意把 2024-01-10 之前的价格缩小一半，制造口径断裂。"""
    mixed = prices.loc[:, ["date", "close"]].copy()
    mixed.loc[mixed["date"] < pd.Timestamp("2024-01-10"), "close"] *= 0.5
    mixed["return"] = mixed["close"].pct_change(fill_method=None)
    return mixed


def make_oracle_execution(
    backtest: pd.DataFrame,
    prices: pd.DataFrame,
    cost_rate: float = COST_RATE,
) -> pd.Series:
    """错误地在进场日买最低价、离场日卖最高价。"""
    aligned = backtest.loc[:, ["date", "position"]].merge(
        prices,
        on="date",
        how="inner",
        validate="one_to_one",
    )
    if len(aligned) != len(backtest):
        raise ValueError("回测日期与 OHLC 日期不一致")

    oracle_returns = pd.Series(0.0, index=aligned.index, dtype="float64")
    oracle_returns.iloc[0] = float("nan")
    for index in range(1, len(aligned)):
        previous_position = float(aligned.loc[index - 1, "position"])
        current_position = float(aligned.loc[index, "position"])
        previous_close = float(aligned.loc[index - 1, "close"])
        current_close = float(aligned.loc[index, "close"])

        if previous_position == 0 and current_position == 1:
            oracle_returns.iloc[index] = (
                current_close / float(aligned.loc[index, "low"]) - 1 - cost_rate
            )
        elif previous_position == 1 and current_position == 0:
            oracle_returns.iloc[index] = (
                float(aligned.loc[index, "high"]) / previous_close - 1 - cost_rate
            )
        elif current_position == 1:
            oracle_returns.iloc[index] = current_close / previous_close - 1

    return oracle_returns


def select_best_two_periods(backtest: pd.DataFrame) -> dict[str, object]:
    """看完全部结果后，挑出收益最高的连续两个区间。"""
    valid = backtest.loc[backtest["net_return"].notna(), ["date", "net_return"]]
    if len(valid) < 2:
        raise ValueError("至少需要两个有效收益区间")

    candidates = []
    for index in range(1, len(valid)):
        pair = valid.iloc[index - 1 : index + 1]
        candidates.append(
            {
                "start_date": pair["date"].iloc[0],
                "end_date": pair["date"].iloc[1],
                "return": compound_return(pair["net_return"]),
            }
        )
    return max(candidates, key=lambda candidate: float(candidate["return"]))


def build_audit_report(
    backtest: pd.DataFrame,
    prices: pd.DataFrame,
    cost_rate: float = COST_RATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """运行五类错误实验并生成比较表和逐日诊断数据。"""
    correct_strategy_return = float(backtest["net_wealth"].iloc[-1] - 1)
    correct_asset_return = float(backtest["benchmark_wealth"].iloc[-1] - 1)

    lookahead_return = make_same_bar_lookahead(backtest, cost_rate)
    oracle_return = make_oracle_execution(backtest, prices, cost_rate)
    mixed_prices = make_mixed_scale_prices(prices)
    best_pair = select_best_two_periods(backtest)

    report = pd.DataFrame(
        [
            {
                "experiment": "same_bar_lookahead",
                "flawed_result": compound_return(lookahead_return),
                "honest_reference": correct_strategy_return,
                "scope": "strategy total return",
                "detail": "当日目标持仓直接乘当日收益",
            },
            {
                "experiment": "ignore_costs",
                "flawed_result": float(backtest["gross_wealth"].iloc[-1] - 1),
                "honest_reference": correct_strategy_return,
                "scope": "strategy total return",
                "detail": "删除全部交易成本",
            },
            {
                "experiment": "mixed_price_scale",
                "flawed_result": compound_return(mixed_prices["return"]),
                "honest_reference": correct_asset_return,
                "scope": "asset total return",
                "detail": "2024-01-10 前价格错误缩小一半",
            },
            {
                "experiment": "oracle_execution",
                "flawed_result": compound_return(oracle_return),
                "honest_reference": correct_strategy_return,
                "scope": "strategy total return",
                "detail": "进场买当日最低，离场卖当日最高",
            },
            {
                "experiment": "best_two_periods",
                "flawed_result": float(best_pair["return"]),
                "honest_reference": correct_strategy_return,
                "scope": "selected vs full strategy return",
                "detail": (
                    f"事后选择 {best_pair['start_date']:%Y-%m-%d}"
                    f" 至 {best_pair['end_date']:%Y-%m-%d}"
                ),
            },
        ]
    )
    report["difference"] = report["flawed_result"] - report["honest_reference"]

    daily = backtest.loc[
        :, ["date", "asset_return", "target_position", "position", "net_return"]
    ].copy()
    daily["lookahead_return"] = lookahead_return
    daily["oracle_return"] = oracle_return
    daily = daily.merge(
        mixed_prices.rename(
            columns={"close": "mixed_close", "return": "mixed_scale_return"}
        ),
        on="date",
        how="left",
        validate="one_to_one",
    )
    return report, daily


def save_comparison_chart(report: pd.DataFrame, path: Path) -> None:
    """为每类错误分别绘制错误结果和诚实参照。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(
        len(report),
        1,
        figsize=(10, 12),
        constrained_layout=True,
    )
    for axis, row in zip(axes, report.itertuples(index=False), strict=True):
        values = [row.flawed_result * 100, row.honest_reference * 100]
        bars = axis.barh(
            ["Flawed", "Honest reference"],
            values,
            color=["#dc2626", "#2563eb"],
        )
        axis.axvline(0, color="#0f172a", linewidth=0.8)
        axis.set_title(row.experiment.replace("_", " "))
        axis.set_xlabel("Return (%)")
        axis.grid(axis="x", alpha=0.25)
        axis.margins(x=0.12)
        for bar, value in zip(bars, values, strict=True):
            axis.annotate(
                f"{value:.4f}%",
                xy=(value, bar.get_y() + bar.get_height() / 2),
                xytext=(4 if value >= 0 else -4, 0),
                textcoords="offset points",
                ha="left" if value >= 0 else "right",
                va="center",
            )

    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_audit(
    backtest_path: Path = BACKTEST_PATH,
    data_path: Path = DATA_PATH,
    report_path: Path = REPORT_PATH,
    detail_path: Path = DETAIL_PATH,
    checklist_path: Path = CHECKLIST_PATH,
    chart_path: Path = CHART_PATH,
    cost_rate: float = COST_RATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """运行全部错误实验，并保存报告、明细、清单和图表。"""
    backtest = load_backtest(backtest_path)
    prices = load_prices(data_path)
    report, daily = build_audit_report(backtest, prices, cost_rate)

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(report_path, index=False)
    daily.to_csv(detail_path, index=False, date_format="%Y-%m-%d")
    checklist_path.write_text(CHECKLIST, encoding="utf-8")
    save_comparison_chart(report, chart_path)
    return report, daily


def main() -> None:
    report, daily = run_audit()
    display = report.loc[
        :, ["experiment", "flawed_result", "honest_reference", "difference"]
    ].copy()
    for column in ["flawed_result", "honest_reference", "difference"]:
        display[column] = display[column].map(lambda value: f"{value:.4%}")
    print(display.to_string(index=False))
    print()
    print(f"正确策略净收益: {report.loc[0, 'honest_reference']:.4%}")
    print(f"原始价格最大单日收益: {daily['asset_return'].max():.4%}")
    print(f"混合口径最大单日收益: {daily['mixed_scale_return'].max():.4%}")
    print(f"审查报告: {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"逐日诊断: {DETAIL_PATH.relative_to(PROJECT_ROOT)}")
    print(f"审查清单: {CHECKLIST_PATH.relative_to(PROJECT_ROOT)}")
    print(f"对照图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

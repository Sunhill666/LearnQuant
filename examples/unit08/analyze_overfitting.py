"""只用样本内数据选择移动平均参数，再检查样本外与滚动表现。"""

from pathlib import Path
import random

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIRECTORY = PROJECT_ROOT / "outputs" / "unit08"
PRICES_PATH = OUTPUT_DIRECTORY / "synthetic_prices.csv"
SCAN_PATH = OUTPUT_DIRECTORY / "parameter_scan.csv"
BACKTEST_PATH = OUTPUT_DIRECTORY / "selected_backtest.csv"
ROLLING_PATH = OUTPUT_DIRECTORY / "walk_forward.csv"
ROBUSTNESS_PATH = OUTPUT_DIRECTORY / "robustness.csv"
CHART_PATH = OUTPUT_DIRECTORY / "overfitting_diagnostics.png"

RANDOM_SEED = 20240720
OBSERVATIONS = 360
SPLIT_INDEX = 240
WINDOWS = tuple(range(2, 61))
COST_RATE = 0.001


def generate_synthetic_prices(
    observations: int = OBSERVATIONS,
    seed: int = RANDOM_SEED,
) -> pd.DataFrame:
    """生成先呈动量、后呈均值回归特征的可复现虚构价格。"""
    if observations < 120:
        raise ValueError("合成实验至少需要 120 个观测")

    generator = random.Random(seed)
    structural_break = observations * 2 // 3
    previous_return = 0.0
    close = 100.0
    rows: list[dict[str, object]] = []

    for index, date in enumerate(pd.bdate_range("2023-01-02", periods=observations)):
        innovation = generator.gauss(0.0, 0.0035)
        if index < structural_break:
            daily_return = 0.00015 + 0.72 * previous_return + innovation
            regime = "persistent"
        else:
            daily_return = 0.00015 - 0.72 * previous_return + innovation
            regime = "mean_reverting"

        daily_return = max(daily_return, -0.08)
        close *= 1 + daily_return
        rows.append(
            {
                "date": date,
                "close": close,
                "regime": regime,
            }
        )
        previous_return = daily_return

    return pd.DataFrame(rows)


def validate_windows(windows: tuple[int, ...]) -> None:
    """验证待扫描窗口，避免重复或无意义参数。"""
    if not windows:
        raise ValueError("至少需要一个移动平均窗口")
    if len(set(windows)) != len(windows):
        raise ValueError("移动平均窗口不能重复")
    invalid_window = any(
        isinstance(window, bool) or not isinstance(window, int) or window < 2
        for window in windows
    )
    if invalid_window:
        raise ValueError("移动平均窗口必须是大于或等于 2 的整数")


def calculate_backtest(
    prices: pd.DataFrame,
    window: int,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """使用尾随均线、延迟持仓和单边成本运行一次回测。"""
    validate_windows((window,))
    if not 0 <= cost_rate < 1:
        raise ValueError("单边交易成本率必须大于或等于 0 且小于 1")
    if prices.empty or prices[["date", "close"]].isna().any().any():
        raise ValueError("日期和收盘价不能为空或包含缺失值")

    result = prices.sort_values("date").reset_index(drop=True).copy()
    result["asset_return"] = result["close"].pct_change(fill_method=None)
    result["sma"] = result["close"].rolling(window, min_periods=window).mean()
    result["target_position"] = pd.Series(pd.NA, index=result.index, dtype="Float64")
    ready = result["sma"].notna()
    result.loc[ready & (result["close"] > result["sma"]), "target_position"] = 1.0
    result.loc[ready & (result["close"] <= result["sma"]), "target_position"] = 0.0

    result["position"] = result["target_position"].shift(1).fillna(0.0)
    previous_position = result["position"].shift(1).fillna(0.0)
    result["turnover"] = (result["position"] - previous_position).abs()
    result["net_return"] = (
        result["position"] * result["asset_return"]
        - result["turnover"] * cost_rate
    )
    result["net_wealth"] = (1 + result["net_return"].fillna(0.0)).cumprod()
    return result


def compound_return(returns: pd.Series) -> float:
    """将一段简单收益复合为总收益。"""
    return float((1 + returns.dropna().astype(float)).prod() - 1)


def evaluate_slice(backtest: pd.DataFrame, start: int, end: int) -> dict[str, float]:
    """评价左闭右开的指定时间片段。"""
    if not 0 <= start < end <= len(backtest):
        raise ValueError("评价区间超出回测范围")
    selected = backtest.iloc[start:end]
    return {
        "return": compound_return(selected["net_return"]),
        "turnover": float(selected["turnover"].sum()),
    }


def scan_in_sample(
    prices: pd.DataFrame,
    windows: tuple[int, ...] = WINDOWS,
    end: int = SPLIT_INDEX,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """只评价样本内区间，避免参数选择接触样本外答案。"""
    validate_windows(windows)
    if not max(windows) < end <= len(prices):
        raise ValueError("样本内终点必须为参数预热留下足够数据")

    rows = []
    for window in windows:
        backtest = calculate_backtest(prices, window, cost_rate)
        in_sample = evaluate_slice(backtest, 0, end)
        rows.append(
            {
                "window": window,
                "in_sample_return": in_sample["return"],
                "in_sample_turnover": in_sample["turnover"],
            }
        )
    return pd.DataFrame(rows)


def reveal_out_of_sample(
    prices: pd.DataFrame,
    in_sample_scan: pd.DataFrame,
    start: int = SPLIT_INDEX,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """参数锁定后，揭晓各窗口的样本外表现以绘制诊断图。"""
    if not 0 < start < len(prices):
        raise ValueError("样本外起点必须位于价格序列内部")

    revealed = in_sample_scan.copy()
    out_returns = []
    out_turnovers = []
    for window in revealed["window"]:
        backtest = calculate_backtest(prices, int(window), cost_rate)
        out_of_sample = evaluate_slice(backtest, start, len(backtest))
        out_returns.append(out_of_sample["return"])
        out_turnovers.append(out_of_sample["turnover"])
    revealed["out_of_sample_return"] = out_returns
    revealed["out_of_sample_turnover"] = out_turnovers
    return revealed


def choose_window(scan: pd.DataFrame) -> int:
    """只按样本内收益选择冠军；收益相同时选择更短窗口。"""
    required = {"window", "in_sample_return"}
    if scan.empty or not required.issubset(scan.columns):
        raise ValueError("参数扫描结果不完整")
    ranked = scan.sort_values(
        ["in_sample_return", "window"],
        ascending=[False, True],
        kind="stable",
    )
    return int(ranked.iloc[0]["window"])


def walk_forward_validate(
    prices: pd.DataFrame,
    windows: tuple[int, ...] = WINDOWS,
    in_sample_end: int = SPLIT_INDEX,
    initial_train_size: int = 120,
    validation_size: int = 40,
    cost_rate: float = COST_RATE,
) -> pd.DataFrame:
    """只在最终样本外区间之前做扩展窗口滚动验证。"""
    rows = []
    train_end = initial_train_size
    fold = 1
    while train_end + validation_size <= in_sample_end:
        history = prices.iloc[: train_end + validation_size].copy()
        scan = scan_in_sample(history, windows, train_end, cost_rate)
        selected_window = choose_window(scan)
        selected_backtest = calculate_backtest(history, selected_window, cost_rate)
        validation = evaluate_slice(
            selected_backtest,
            train_end,
            len(selected_backtest),
        )
        selected = scan.loc[scan["window"] == selected_window].iloc[0]
        rows.append(
            {
                "fold": fold,
                "train_start": history["date"].iloc[0],
                "train_end": history["date"].iloc[train_end - 1],
                "validation_start": history["date"].iloc[train_end],
                "validation_end": history["date"].iloc[-1],
                "selected_window": selected_window,
                "train_return": selected["in_sample_return"],
                "validation_return": validation["return"],
            }
        )
        train_end += validation_size
        fold += 1
    return pd.DataFrame(rows)


def build_robustness_report(
    prices: pd.DataFrame,
    selected_window: int,
    windows: tuple[int, ...] = WINDOWS,
) -> pd.DataFrame:
    """改变成本和切分日期，检查结果是否依赖单一设定。"""
    rows: list[dict[str, object]] = []
    for cost_rate in (0.0005, 0.001, 0.002):
        backtest = calculate_backtest(prices, selected_window, cost_rate)
        rows.append(
            {
                "check": "cost",
                "setting": f"{cost_rate:.2%}",
                "selected_window": selected_window,
                "out_of_sample_return": evaluate_slice(
                    backtest, SPLIT_INDEX, len(backtest)
                )["return"],
            }
        )

    for split_index in (220, 240, 260):
        scan = scan_in_sample(prices, windows, split_index, COST_RATE)
        window = choose_window(scan)
        backtest = calculate_backtest(prices, window, COST_RATE)
        rows.append(
            {
                "check": "split",
                "setting": prices["date"].iloc[split_index].strftime("%Y-%m-%d"),
                "selected_window": window,
                "out_of_sample_return": evaluate_slice(
                    backtest,
                    split_index,
                    len(backtest),
                )["return"],
            }
        )
    return pd.DataFrame(rows)


def save_diagnostic_chart(
    prices: pd.DataFrame,
    scan: pd.DataFrame,
    selected_window: int,
    selected_backtest: pd.DataFrame,
    rolling: pd.DataFrame,
    path: Path,
) -> None:
    """绘制参数曲面、选定策略净值和滚动验证结果。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(3, 1, figsize=(11, 12), constrained_layout=True)

    parameter_axis, wealth_axis, rolling_axis = axes
    parameter_axis.plot(
        scan["window"],
        scan["in_sample_return"] * 100,
        label="In-sample",
        color="#2563eb",
    )
    parameter_axis.plot(
        scan["window"],
        scan["out_of_sample_return"] * 100,
        label="Out-of-sample",
        color="#dc2626",
    )
    parameter_axis.axvline(selected_window, color="#0f172a", linestyle="--")
    parameter_axis.set_title("Parameter scan: neighboring windows matter")
    parameter_axis.set_xlabel("SMA window")
    parameter_axis.set_ylabel("Total return (%)")
    parameter_axis.grid(alpha=0.25)
    parameter_axis.legend()

    wealth_axis.plot(
        prices["date"],
        selected_backtest["net_wealth"],
        color="#7c3aed",
        label=f"Selected window = {selected_window}",
    )
    wealth_axis.axvline(
        prices["date"].iloc[SPLIT_INDEX],
        color="#0f172a",
        linestyle="--",
        label="Out-of-sample begins",
    )
    wealth_axis.set_title("Selected strategy across the structural break")
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.legend()

    rolling_axis.bar(
        rolling["fold"],
        rolling["validation_return"] * 100,
        color=[
            "#16a34a" if value >= 0 else "#dc2626"
            for value in rolling["validation_return"]
        ],
    )
    rolling_axis.axhline(0, color="#0f172a", linewidth=0.8)
    rolling_axis.set_title("Walk-forward validation inside the in-sample period")
    rolling_axis.set_xlabel("Fold")
    rolling_axis.set_ylabel("Validation return (%)")
    rolling_axis.set_xticks(rolling["fold"])
    rolling_axis.grid(axis="y", alpha=0.25)

    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_experiment(
    output_directory: Path = OUTPUT_DIRECTORY,
) -> dict[str, object]:
    """运行完整样本内外实验并保存可核对结果。"""
    prices = generate_synthetic_prices()
    in_sample_scan = scan_in_sample(prices)
    selected_window = choose_window(in_sample_scan)
    scan = reveal_out_of_sample(prices, in_sample_scan)
    selected_backtest = calculate_backtest(prices, selected_window)
    rolling = walk_forward_validate(prices)
    robustness = build_robustness_report(prices, selected_window)

    output_directory.mkdir(parents=True, exist_ok=True)
    prices.to_csv(
        output_directory / PRICES_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    scan.to_csv(output_directory / SCAN_PATH.name, index=False)
    selected_backtest.to_csv(
        output_directory / BACKTEST_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    rolling.to_csv(
        output_directory / ROLLING_PATH.name,
        index=False,
        date_format="%Y-%m-%d",
    )
    robustness.to_csv(output_directory / ROBUSTNESS_PATH.name, index=False)
    save_diagnostic_chart(
        prices,
        scan,
        selected_window,
        selected_backtest,
        rolling,
        output_directory / CHART_PATH.name,
    )

    selected = scan.loc[scan["window"] == selected_window].iloc[0]
    return {
        "prices": prices,
        "scan": scan,
        "selected_window": selected_window,
        "in_sample_return": float(selected["in_sample_return"]),
        "out_of_sample_return": float(selected["out_of_sample_return"]),
        "rolling": rolling,
        "robustness": robustness,
    }


def main() -> None:
    result = run_experiment()
    in_sample_end = result["prices"]["date"].iloc[SPLIT_INDEX - 1]
    out_of_sample_start = result["prices"]["date"].iloc[SPLIT_INDEX]
    out_of_sample_end = result["prices"]["date"].iloc[-1]
    print(f"样本内区间: 2023-01-02 至 {in_sample_end:%Y-%m-%d}")
    print(
        f"样本外区间: {out_of_sample_start:%Y-%m-%d} "
        f"至 {out_of_sample_end:%Y-%m-%d}"
    )
    print(f"样本内选中窗口: {result['selected_window']}")
    print(f"选中窗口样本内收益: {result['in_sample_return']:.4%}")
    print(f"选中窗口样本外收益: {result['out_of_sample_return']:.4%}")
    print()
    rolling_display = result["rolling"].loc[
        :, ["fold", "selected_window", "train_return", "validation_return"]
    ].copy()
    for column in ["train_return", "validation_return"]:
        rolling_display[column] = rolling_display[column].map(
            lambda value: f"{value:.4%}"
        )
    print("滚动验证:")
    print(rolling_display.to_string(index=False))
    print()
    print(f"参数扫描: {SCAN_PATH.relative_to(PROJECT_ROOT)}")
    print(f"滚动验证: {ROLLING_PATH.relative_to(PROJECT_ROOT)}")
    print(f"稳健性检查: {ROBUSTNESS_PATH.relative_to(PROJECT_ROOT)}")
    print(f"诊断图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

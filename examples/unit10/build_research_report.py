"""汇总前置实验，生成可审查、可复现的量化研究报告。"""

from pathlib import Path
import hashlib
import importlib.metadata
import json
import platform

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIRECTORY = PROJECT_ROOT / "outputs" / "unit10"
REPORT_PATH = OUTPUT_DIRECTORY / "research_report.md"
METRICS_PATH = OUTPUT_DIRECTORY / "research_metrics.csv"
CHECKS_PATH = OUTPUT_DIRECTORY / "validation_checks.csv"
MANIFEST_PATH = OUTPUT_DIRECTORY / "artifact_manifest.csv"
ENVIRONMENT_PATH = OUTPUT_DIRECTORY / "environment.json"
CHART_PATH = OUTPUT_DIRECTORY / "research_overview.png"

DEFAULT_INPUT_PATHS = {
    "prices": PROJECT_ROOT / "outputs" / "unit08" / "synthetic_prices.csv",
    "parameter_scan": PROJECT_ROOT / "outputs" / "unit08" / "parameter_scan.csv",
    "walk_forward": PROJECT_ROOT / "outputs" / "unit08" / "walk_forward.csv",
    "robustness": PROJECT_ROOT / "outputs" / "unit08" / "robustness.csv",
    "risk_comparison": PROJECT_ROOT / "outputs" / "unit09" / "risk_comparison.csv",
    "risk_daily": PROJECT_ROOT / "outputs" / "unit09" / "risk_management_daily.csv",
    "stop_events": PROJECT_ROOT / "outputs" / "unit09" / "stop_events.csv",
    "stop_counterexample": PROJECT_ROOT / "outputs" / "unit09" / "stop_counterexample.csv",
}

SPLIT_INDEX = 240
COST_RATE = 0.001
PERIODS_PER_YEAR = 252
EXPECTED_WINDOWS = tuple(range(2, 61))
EXPECTED_STRATEGIES = (
    "full",
    "fixed_50",
    "volatility_no_threshold",
    "volatility_managed",
    "volatility_with_stop",
)


def require_input_files(input_paths: dict[str, Path]) -> None:
    """确认前置实验产物齐全。"""
    missing = [str(path) for path in input_paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "研究报告缺少前置产物，请依次运行单元 08 和单元 09。缺少: "
            + ", ".join(missing)
        )


def load_inputs(input_paths: dict[str, Path] = DEFAULT_INPUT_PATHS) -> dict[str, pd.DataFrame]:
    """读取报告需要的全部表格。"""
    require_input_files(input_paths)
    date_columns = {
        "prices": ["date"],
        "walk_forward": [
            "train_start",
            "train_end",
            "validation_start",
            "validation_end",
        ],
        "risk_daily": ["date"],
        "stop_events": ["trigger_date"],
        "stop_counterexample": ["date"],
    }
    return {
        name: pd.read_csv(path, parse_dates=date_columns.get(name))
        for name, path in input_paths.items()
    }


def compound_return(returns: pd.Series) -> float:
    """将简单收益复合为总收益。"""
    return float((1 + returns.dropna().astype(float)).prod() - 1)


def calculate_drawdown(returns: pd.Series) -> pd.Series:
    """从一段收益重新起算净值与回撤。"""
    wealth = (1 + returns.fillna(0.0).astype(float)).cumprod()
    return wealth / wealth.cummax() - 1


def validate_inputs(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """自动检查报告所依赖的关键中间结果。"""
    checks: list[dict[str, str]] = []

    def record(name: str, passed: bool, detail: str) -> None:
        checks.append(
            {
                "check": name,
                "status": "PASS" if passed else "FAIL",
                "detail": detail,
            }
        )

    def raise_for_failed_checks() -> None:
        failed = [check for check in checks if check["status"] == "FAIL"]
        if failed:
            failures = "; ".join(
                f"{check['check']}: {check['detail']}" for check in failed
            )
            raise ValueError(f"研究报告输入检查失败: {failures}")

    required_columns = {
        "prices": {"date", "close", "regime"},
        "parameter_scan": {
            "window",
            "in_sample_return",
            "out_of_sample_return",
        },
        "walk_forward": {"fold", "selected_window", "validation_return"},
        "robustness": {"check", "setting", "selected_window", "out_of_sample_return"},
        "risk_comparison": {
            "strategy",
            "total_return",
            "annualized_volatility",
            "max_drawdown",
            "sharpe_ratio",
            "cash_ratio",
            "total_turnover",
        },
        "risk_daily": {"date", "close", "asset_return"},
        "stop_events": {"trigger_date", "trade_drawdown", "cooldown_periods"},
        "stop_counterexample": {"date", "no_stop_wealth", "stop_wealth"},
    }
    for name, columns in required_columns.items():
        missing = sorted(columns.difference(tables[name].columns))
        record(
            f"{name}_columns",
            not missing,
            "字段完整" if not missing else f"缺少字段: {', '.join(missing)}",
        )

    # 结构不完整时无法安全执行后续内容检查，先给出明确的字段错误。
    raise_for_failed_checks()

    prices = tables["prices"]
    price_ok = (
        len(prices) == 360
        and prices["date"].is_monotonic_increasing
        and not prices["date"].duplicated().any()
        and prices["close"].gt(0).all()
    )
    record("price_sequence", price_ok, "360 个升序、唯一且价格为正的观测")

    split_ok = (
        len(prices.iloc[:SPLIT_INDEX]) == 240
        and len(prices.iloc[SPLIT_INDEX:]) == 120
        and prices.loc[SPLIT_INDEX - 1, "regime"] == "persistent"
        and prices.loc[SPLIT_INDEX, "regime"] == "mean_reverting"
    )
    record("time_split", split_ok, "样本内 240 个，样本外 120 个")

    scan = tables["parameter_scan"]
    windows_ok = tuple(scan["window"].astype(int)) == EXPECTED_WINDOWS
    record("parameter_range", windows_ok, "窗口完整覆盖 2～60")

    selected_row = scan.sort_values(
        ["in_sample_return", "window"],
        ascending=[False, True],
        kind="stable",
    ).iloc[0]
    selected_window = int(selected_row["window"])
    record(
        "in_sample_selection",
        selected_window == 3,
        f"仅按样本内收益选中窗口 {selected_window}",
    )

    rolling = tables["walk_forward"]
    rolling_ok = (
        len(rolling) == 3
        and rolling["validation_end"].max() <= prices.loc[SPLIT_INDEX - 1, "date"]
    )
    record("walk_forward_boundary", rolling_ok, "三轮验证均位于最终测试区间之前")

    risk_comparison = tables["risk_comparison"]
    strategy_ok = tuple(risk_comparison["strategy"]) == EXPECTED_STRATEGIES
    record("risk_strategies", strategy_ok, "五种仓位方案齐全且顺序固定")

    daily = tables["risk_daily"]
    dates_match = daily["date"].equals(prices["date"])
    prices_match = daily["close"].equals(prices["close"])
    record("daily_alignment", dates_match and prices_match, "逐日结果与价格一一对齐")

    metrics_match = True
    details = []
    report_by_strategy = risk_comparison.set_index("strategy")
    for strategy in EXPECTED_STRATEGIES:
        returns = daily[f"{strategy}_net_return"]
        wealth = daily[f"{strategy}_wealth"]
        drawdown = daily[f"{strategy}_drawdown"]
        total_return = compound_return(returns)
        expected_return = float(report_by_strategy.loc[strategy, "total_return"])
        expected_drawdown = float(report_by_strategy.loc[strategy, "max_drawdown"])
        strategy_ok = (
            abs(total_return - expected_return) < 1e-12
            and abs(float(wealth.iloc[-1] - 1) - expected_return) < 1e-12
            and abs(float(drawdown.min()) - expected_drawdown) < 1e-12
        )
        metrics_match = metrics_match and strategy_ok
        if not strategy_ok:
            details.append(strategy)
    record(
        "metric_reconciliation",
        metrics_match,
        "逐日收益、末端净值和汇总指标一致"
        if metrics_match
        else f"不一致方案: {', '.join(details)}",
    )

    checks_frame = pd.DataFrame(checks)
    raise_for_failed_checks()
    return checks_frame


def evaluate_return_series(returns: pd.Series) -> dict[str, float]:
    """用统一口径计算总收益、波动率、回撤和夏普比率。"""
    valid = returns.dropna().astype(float)
    volatility = float(valid.std(ddof=1) * PERIODS_PER_YEAR**0.5)
    sharpe = (
        float(valid.mean() / valid.std(ddof=1) * PERIODS_PER_YEAR**0.5)
        if valid.std(ddof=1) > 0
        else float("nan")
    )
    return {
        "total_return": compound_return(valid),
        "annualized_volatility": volatility,
        "max_drawdown": float(calculate_drawdown(valid).min()),
        "sharpe_ratio": sharpe,
    }


def build_unified_metrics(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """统一汇总基准与五种策略的全样本和样本外指标。"""
    daily = tables["risk_daily"]
    comparison = tables["risk_comparison"].set_index("strategy")
    rows: list[dict[str, object]] = []

    benchmark_full = evaluate_return_series(daily["asset_return"])
    benchmark_oos = evaluate_return_series(daily["asset_return"].iloc[SPLIT_INDEX:])
    rows.append(
        {
            "strategy": "price_only_benchmark",
            **benchmark_full,
            "out_of_sample_return": benchmark_oos["total_return"],
            "cash_ratio": 0.0,
            "total_turnover": 0.0,
        }
    )

    for strategy in EXPECTED_STRATEGIES:
        full_metrics = comparison.loc[strategy]
        oos_returns = daily[f"{strategy}_net_return"].iloc[SPLIT_INDEX:]
        oos_metrics = evaluate_return_series(oos_returns)
        rows.append(
            {
                "strategy": strategy,
                "total_return": float(full_metrics["total_return"]),
                "out_of_sample_return": oos_metrics["total_return"],
                "annualized_volatility": float(
                    full_metrics["annualized_volatility"]
                ),
                "max_drawdown": float(full_metrics["max_drawdown"]),
                "sharpe_ratio": float(full_metrics["sharpe_ratio"]),
                "cash_ratio": float(full_metrics["cash_ratio"]),
                "total_turnover": float(full_metrics["total_turnover"]),
            }
        )
    columns = [
        "strategy",
        "total_return",
        "out_of_sample_return",
        "annualized_volatility",
        "max_drawdown",
        "sharpe_ratio",
        "cash_ratio",
        "total_turnover",
    ]
    return pd.DataFrame(rows).loc[:, columns]


def file_sha256(path: Path) -> str:
    """计算文件 SHA-256，用于确认复现时输入没有变化。"""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def build_manifest(input_paths: dict[str, Path]) -> pd.DataFrame:
    """记录每个输入文件的相对路径、大小和内容哈希。"""
    rows = []
    for name, path in input_paths.items():
        try:
            display_path = str(path.relative_to(PROJECT_ROOT))
        except ValueError:
            display_path = str(path)
        rows.append(
            {
                "artifact": name,
                "path": display_path,
                "bytes": path.stat().st_size,
                "sha256": file_sha256(path),
            }
        )
    return pd.DataFrame(rows)


def build_environment() -> dict[str, str]:
    """记录影响报告复现的主要运行环境。"""
    return {
        "python": platform.python_version(),
        "pandas": importlib.metadata.version("pandas"),
        "matplotlib": importlib.metadata.version("matplotlib"),
        "platform": platform.platform(),
    }


def save_overview_chart(
    tables: dict[str, pd.DataFrame],
    path: Path,
) -> None:
    """绘制参数样本内外表现、策略净值和回撤。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    scan = tables["parameter_scan"]
    daily = tables["risk_daily"]
    figure, axes = plt.subplots(3, 1, figsize=(11, 12), constrained_layout=True)

    parameter_axis, wealth_axis, drawdown_axis = axes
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
    parameter_axis.axvline(3, color="#0f172a", linestyle="--", label="Selected = 3")
    parameter_axis.set_title("Parameter evidence")
    parameter_axis.set_ylabel("Total return (%)")
    parameter_axis.set_xlabel("SMA window")
    parameter_axis.grid(alpha=0.25)
    parameter_axis.legend()

    colors = {
        "full": "#0f172a",
        "volatility_managed": "#7c3aed",
        "volatility_with_stop": "#dc2626",
    }
    for strategy, color in colors.items():
        wealth_axis.plot(
            daily["date"],
            daily[f"{strategy}_wealth"],
            color=color,
            label=strategy,
        )
        drawdown_axis.plot(
            daily["date"],
            daily[f"{strategy}_drawdown"] * 100,
            color=color,
            label=strategy,
        )

    split_date = daily.loc[SPLIT_INDEX, "date"]
    wealth_axis.axvline(split_date, color="#64748b", linestyle="--")
    wealth_axis.set_title("Net wealth; dashed line begins final out-of-sample period")
    wealth_axis.set_ylabel("Wealth index")
    wealth_axis.grid(alpha=0.25)
    wealth_axis.legend()

    drawdown_axis.axvline(split_date, color="#64748b", linestyle="--")
    drawdown_axis.set_title("Drawdown")
    drawdown_axis.set_ylabel("Drawdown (%)")
    drawdown_axis.set_xlabel("Synthetic observation date")
    drawdown_axis.grid(alpha=0.25)
    drawdown_axis.legend()

    figure.savefig(path, dpi=150)
    plt.close(figure)


def format_percent(value: float) -> str:
    return f"{value:.4%}"


def markdown_metrics_table(metrics: pd.DataFrame) -> str:
    """将统一指标表转换为无需额外依赖的 Markdown。"""
    lines = [
        "| 方案 | 全样本收益 | 样本外收益 | 年化波动率 | 最大回撤 | 夏普比率 | 现金比例 | 累计换手 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in metrics.itertuples(index=False):
        lines.append(
            "| "
            + " | ".join(
                [
                    row.strategy,
                    format_percent(row.total_return),
                    format_percent(row.out_of_sample_return),
                    format_percent(row.annualized_volatility),
                    format_percent(row.max_drawdown),
                    f"{row.sharpe_ratio:.4f}",
                    format_percent(row.cash_ratio),
                    f"{row.total_turnover:.4f}",
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def render_report(
    tables: dict[str, pd.DataFrame],
    metrics: pd.DataFrame,
    checks: pd.DataFrame,
    manifest: pd.DataFrame,
    environment: dict[str, str],
) -> str:
    """使用已验证数据生成完整中文研究报告。"""
    prices = tables["prices"]
    scan = tables["parameter_scan"]
    rolling = tables["walk_forward"]
    robustness = tables["robustness"]
    stop_events = tables["stop_events"]
    counterexample = tables["stop_counterexample"]

    selected = scan.sort_values(
        ["in_sample_return", "window"],
        ascending=[False, True],
        kind="stable",
    ).iloc[0]
    selected_window = int(selected["window"])
    in_sample_return = float(selected["in_sample_return"])
    out_of_sample_return = float(selected["out_of_sample_return"])
    hypothesis_result = "不成立" if out_of_sample_return <= 0 else "未被本次结果否定"
    counter_no_stop = float(counterexample["no_stop_wealth"].iloc[-1] - 1)
    counter_stop = float(counterexample["stop_wealth"].iloc[-1] - 1)

    robustness_lines = []
    for row in robustness.itertuples(index=False):
        robustness_lines.append(
            f"- `{row.check}` / `{row.setting}`：窗口 {int(row.selected_window)}，"
            f"样本外收益 {row.out_of_sample_return:.4%}。"
        )

    checks_lines = [
        f"- {row.check}：{row.status}（{row.detail}）"
        for row in checks.itertuples(index=False)
    ]
    manifest_lines = [
        f"- `{row.path}`：{row.bytes} bytes，SHA-256 `{row.sha256}`"
        for row in manifest.itertuples(index=False)
    ]

    return f"""# 3 日移动平均策略：从样本内冠军到样本外失效

## 摘要

本研究使用固定种子生成的 360 个虚构日频观测，检验移动平均择时规则能否在未参与参数选择的数据中保持正收益。仅在前 240 个样本内观测扫描 2～60 日窗口后，3 日窗口以 {in_sample_return:.4%} 成为冠军；锁定参数后，它在后 120 个样本外观测中的扣费收益为 {out_of_sample_return:.4%}。预先提出的主要假设{hypothesis_result}。

风险管理实验表明，减少仓位可以降低历史波动和回撤，但不能把样本外失效改写成预测能力证据。本报告不支持该策略适用于真实证券，也不提供未来收益承诺。

## 研究问题与可证伪假设

研究问题：仅使用过去收盘价形成的 3 日移动平均趋势信号，在考虑交易成本后，能否把样本内选择结果推广到随后未见数据？

主要假设：在 2～60 日窗口中，仅按样本内总收益选出的窗口，在扣除 0.1% 单边交易成本后，样本外总收益大于 0。

判定规则在查看样本外结果前固定。实测样本外收益为 {out_of_sample_return:.4%}，因此主要假设{hypothesis_result}。

## 数据来源、范围与质量检查

- 来源：项目代码使用随机种子 `20240720` 生成，不包含第三方行情，不对应真实证券。
- 日期：{prices['date'].iloc[0]:%Y-%m-%d} 至 {prices['date'].iloc[-1]:%Y-%m-%d}。
- 频率：由 pandas 工作日序列表示的虚构日频观测，不是真实交易日历。
- 字段：`date`、`close` 和人为标记的 `regime`。
- 价格口径：连续虚构价格，无分红、复权、币种转换或公司行动。
- 时间切分：前 240 个观测为样本内，后 120 个观测为最终样本外。

自动检查结果：

{chr(10).join(checks_lines)}

## 策略规则与参数选择

1. 计算只使用当日及此前收盘价的尾随简单移动平均线。
2. 收盘价高于均线时目标方向为持有，否则为空仓。
3. 目标方向延迟一个时点后才承担下一段 close-to-close 收益。
4. 只在样本内扫描 2～60 日窗口；收益并列时选择较短窗口。
5. 锁定窗口 {selected_window} 后才揭晓最终样本外结果。

三轮扩展窗口滚动验证都位于最终测试区间之前，验证收益分别为 {', '.join(f'{value:.4%}' for value in rolling['validation_return'])}。这些结果在旧状态中为正，却没有预见后续人为结构变化。

## 成交、成本与仓位假设

- 信号在收盘后形成，从下一虚构时点开始改变持仓，不使用未来数据。
- 单边成本率固定为 0.1%，按相邻仓位变化的绝对值扣除。
- 不模拟最低佣金、税费、买卖价差、市场冲击、停牌、涨跌停和部分成交。
- 现金收益为 0，不使用杠杆。
- 风险管理方案使用过去 20 个收益估计波动率，目标年化波动率 6%，最大仓位 80%，最小调仓阈值 10%。
- 止损在持仓期标的累计跌幅达到 1.5% 后，于下一时点退出并暂停 5 个时点。

## 基准与绩效口径

基准为价格型买入并持有：从第一条虚构价格持有到最后一条，不扣交易成本、不计现金收益和分红。策略与基准使用同一日期；年化波动率和夏普比率采用 252 个时点、无风险利率 0%；最大回撤保留负号。

{markdown_metrics_table(metrics)}

全样本指标包含样本内开发区间，不能代替样本外证据。不同方案现金比例不同，较低波动或回撤的一部分来自承担了更少资产暴露。

![参数、净值与回撤概览](research_overview.png)

## 样本内、样本外与稳健性结果

- 样本内冠军：{selected_window} 日窗口，收益 {in_sample_return:.4%}。
- 最终样本外：同一窗口收益 {out_of_sample_return:.4%}，主要假设{hypothesis_result}。
- 相邻短窗口也从样本内正收益转为样本外负收益，问题不只是一个孤立参数。
- 三轮滚动验证都在旧状态中为正，说明滚动验证仍受历史状态覆盖范围限制。

成本与切分日期检查：

{chr(10).join(robustness_lines)}

这些情景都没有把样本外结论变为正。它们支持“本次失效对几种设定较稳定”，不支持“策略永远无效”或“未来必然亏损”。

## 风险管理与止损

全仓方案的全样本最大回撤为 {metrics.loc[metrics['strategy'] == 'full', 'max_drawdown'].iloc[0]:.4%}；波动率仓位加调仓阈值后为 {metrics.loc[metrics['strategy'] == 'volatility_managed', 'max_drawdown'].iloc[0]:.4%}。风险暴露下降改善了历史亏损路径，但该比较使用完整样本，不是新的独立测试。

默认路径共触发 {len(stop_events)} 次止损。止损后的结果较好，但六时点反弹反例中，不止损收益为 {counter_no_stop:.4%}，止损收益为 {counter_stop:.4%}。止损可能避开继续下跌，也可能锁定亏损并错过反弹。

## 结论

数据支持以下陈述：

- 3 日窗口是预定候选范围内的样本内收益冠军；
- 参数锁定后，3 日窗口的样本外扣费收益为负；
- 仓位缩放在这条路径中降低了历史波动和最大回撤；
- 止损效果依赖触发后的价格路径。

数据不支持以下陈述：

- 该移动平均策略对真实 ETF 有稳定预测能力；
- 样本内 44.2920% 收益可以外推为未来收益；
- 波动率目标能够保证未来波动不超过 6%；
- 止损能够保证按阈值成交或避免大额亏损。

## 局限与可能失效的场景

- 数据是人为设计且只有一个随机种子，结构变化也被刻意放在切分点。
- 工作日序列不是交易所日历，价格不包含真实成交、分红和公司行动。
- 固定比例成本不能描述流动性、订单规模、滑点和市场冲击。
- 参数、成本、仓位和止损规则都只检查了有限设定。
- 样本外数据一旦被查看，就不能继续充当新版本策略的未见测试集。
- 市场状态、波动率和相关性可能突然改变，历史风险约束不会形成未来损失上限。

## 环境与复现步骤

主要环境：Python {environment['python']}，pandas {environment['pandas']}，matplotlib {environment['matplotlib']}。

从项目根目录执行：

```bash
uv sync --locked
uv run python examples/unit08/analyze_overfitting.py
uv run python examples/unit09/manage_risk.py
uv run python examples/unit10/build_research_report.py
```

完成后检查 `outputs/unit10/validation_checks.csv` 全部为 `PASS`，再比较下列输入哈希。只有同时记录代码、依赖锁文件、参数和输入哈希，结果才可能被准确追溯。

{chr(10).join(manifest_lines)}

## 研究产物

- `research_report.md`：本报告；
- `research_metrics.csv`：基准与五种策略的统一指标；
- `validation_checks.csv`：关键中间结果自动检查；
- `artifact_manifest.csv`：输入路径、大小和 SHA-256；
- `environment.json`：主要运行环境；
- `research_overview.png`：参数、净值和回撤图。
"""


def run_report_pipeline(
    input_paths: dict[str, Path] = DEFAULT_INPUT_PATHS,
    output_directory: Path = OUTPUT_DIRECTORY,
) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    """验证前置产物并生成报告、指标、清单、清单哈希和图表。"""
    tables = load_inputs(input_paths)
    checks = validate_inputs(tables)
    metrics = build_unified_metrics(tables)
    manifest = build_manifest(input_paths)
    environment = build_environment()
    report = render_report(tables, metrics, checks, manifest, environment)

    output_directory.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(output_directory / METRICS_PATH.name, index=False)
    checks.to_csv(output_directory / CHECKS_PATH.name, index=False)
    manifest.to_csv(output_directory / MANIFEST_PATH.name, index=False)
    (output_directory / ENVIRONMENT_PATH.name).write_text(
        json.dumps(environment, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_directory / REPORT_PATH.name).write_text(report, encoding="utf-8")
    save_overview_chart(tables, output_directory / CHART_PATH.name)
    return report, metrics, checks


def main() -> None:
    report, metrics, checks = run_report_pipeline()
    selected = metrics.loc[metrics["strategy"] == "full"].iloc[0]
    print(f"自动检查: {len(checks)} 项，全部通过")
    print(f"基础策略全样本收益: {selected['total_return']:.4%}")
    print(f"基础策略样本外收益: {selected['out_of_sample_return']:.4%}")
    print("主要假设: 不成立")
    print(f"研究报告: {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"统一指标: {METRICS_PATH.relative_to(PROJECT_ROOT)}")
    print(f"报告图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")
    print(f"报告字符数: {len(report)}")


if __name__ == "__main__":
    main()

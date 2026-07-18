"""清洗单元 02 的原始行情，并生成可重复的数据质量报告。"""

from dataclasses import asdict, dataclass
import json
from pathlib import Path

import matplotlib
import pandas as pd


matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_etf_daily_raw.csv"
CALENDAR_PATH = PROJECT_ROOT / "docs" / "public" / "data" / "demo_market_calendar.csv"
PROCESSED_PATH = PROJECT_ROOT / "data" / "processed" / "demo_etf_daily.csv"
REPORT_PATH = PROJECT_ROOT / "outputs" / "unit02" / "data_quality_report.json"
CHART_PATH = PROJECT_ROOT / "outputs" / "unit02" / "cleaned_prices.png"

KEY_COLUMNS = ["symbol", "date"]
PRICE_COLUMNS = ["open", "high", "low", "close"]
NUMERIC_COLUMNS = [*PRICE_COLUMNS, "volume"]
REQUIRED_COLUMNS = [*KEY_COLUMNS, *NUMERIC_COLUMNS]


@dataclass(frozen=True)
class QualityIssue:
    """一类数据质量问题及其影响范围。"""

    code: str
    count: int
    detail: str


def read_raw_prices(path: Path = RAW_PATH) -> pd.DataFrame:
    """读取原始 CSV，不在读取阶段悄悄修复内容。"""
    return pd.read_csv(path)


def read_calendar(path: Path = CALENDAR_PATH) -> pd.DatetimeIndex:
    """读取明确给定的市场交易日历。"""
    calendar = pd.read_csv(path)
    if "date" not in calendar.columns:
        raise ValueError("交易日历缺少 date 列")

    dates = pd.to_datetime(calendar["date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        raise ValueError("交易日历包含无法解析的日期")
    if dates.duplicated().any():
        raise ValueError("交易日历包含重复日期")

    return pd.DatetimeIndex(dates.sort_values())


def clean_unambiguous_issues(
    raw_prices: pd.DataFrame,
) -> tuple[pd.DataFrame, list[dict]]:
    """只修复不需要猜测的格式、完全重复和排序问题。"""
    missing_columns = sorted(set(REQUIRED_COLUMNS).difference(raw_prices.columns))
    if missing_columns:
        raise ValueError(f"原始行情缺少必要列: {', '.join(missing_columns)}")

    prices = raw_prices.loc[:, REQUIRED_COLUMNS].copy()

    original_symbols = prices["symbol"].astype("string")
    stripped_symbols = original_symbols.str.strip()
    stripped_count = int(original_symbols.ne(stripped_symbols).sum())
    prices["symbol"] = stripped_symbols

    prices["date"] = pd.to_datetime(prices["date"], format="%Y-%m-%d", errors="coerce")
    for column in NUMERIC_COLUMNS:
        prices[column] = pd.to_numeric(prices[column], errors="coerce")

    rows_before_deduplication = len(prices)
    prices = prices.drop_duplicates().copy()
    duplicate_count = rows_before_deduplication - len(prices)

    sorted_prices = prices.sort_values(KEY_COLUMNS, kind="stable")
    was_sorted = prices.index.tolist() == sorted_prices.index.tolist()
    prices = sorted_prices.reset_index(drop=True)

    actions = [
        {
            "code": "strip_symbol_whitespace",
            "count": stripped_count,
            "detail": "去除证券代码首尾空白",
        },
        {
            "code": "drop_exact_duplicates",
            "count": duplicate_count,
            "detail": "删除所有字段均相同的重复行",
        },
        {
            "code": "sort_by_symbol_and_date",
            "count": int(not was_sorted),
            "detail": "按 symbol 和 date 升序排列",
        },
    ]
    return prices, actions


def audit_prices(
    prices: pd.DataFrame, expected_dates: pd.DatetimeIndex
) -> list[QualityIssue]:
    """检查行情结构、数值关系和交易日覆盖。"""
    missing_columns = sorted(set(REQUIRED_COLUMNS).difference(prices.columns))
    if missing_columns:
        return [
            QualityIssue(
                code="missing_columns",
                count=len(missing_columns),
                detail=f"缺少必要列: {', '.join(missing_columns)}",
            )
        ]

    issues: list[QualityIssue] = []
    if prices.empty:
        return [QualityIssue("empty_data", 1, "行情表不能为空")]

    missing_counts = prices[REQUIRED_COLUMNS].isna().sum()
    missing_counts = missing_counts[missing_counts > 0]
    if not missing_counts.empty:
        detail = ", ".join(
            f"{column}={int(count)}" for column, count in missing_counts.items()
        )
        issues.append(QualityIssue("missing_values", int(missing_counts.sum()), detail))

    duplicate_keys = prices.duplicated(KEY_COLUMNS, keep=False)
    if duplicate_keys.any():
        issues.append(
            QualityIssue(
                "duplicate_keys",
                int(duplicate_keys.sum()),
                "同一 symbol 和 date 出现多条记录",
            )
        )

    dates_are_sorted = prices.groupby("symbol", sort=False, dropna=False)["date"].apply(
        lambda dates: dates.dropna().is_monotonic_increasing
    )
    if not dates_are_sorted.all():
        issues.append(QualityIssue("unsorted_dates", 1, "标的内部日期没有升序排列"))

    nonpositive_prices = prices[PRICE_COLUMNS].le(0).any(axis=1)
    if nonpositive_prices.any():
        issues.append(
            QualityIssue(
                "nonpositive_prices",
                int(nonpositive_prices.sum()),
                "OHLC 价格必须大于 0",
            )
        )

    negative_volume = prices["volume"].lt(0)
    if negative_volume.any():
        issues.append(
            QualityIssue(
                "negative_volume",
                int(negative_volume.sum()),
                "成交量不能小于 0",
            )
        )

    complete_ohlc = prices[PRICE_COLUMNS].notna().all(axis=1)
    highest_open_or_close = prices[["open", "close"]].max(axis=1)
    lowest_open_or_close = prices[["open", "close"]].min(axis=1)
    invalid_ohlc = complete_ohlc & ~(
        (prices["high"] >= highest_open_or_close)
        & (prices["low"] <= lowest_open_or_close)
        & (prices["high"] >= prices["low"])
    )
    if invalid_ohlc.any():
        issues.append(
            QualityIssue(
                "invalid_ohlc",
                int(invalid_ohlc.sum()),
                "最高价或最低价超出 OHLC 基本关系",
            )
        )

    actual_dates = pd.DatetimeIndex(prices["date"].dropna().unique())
    missing_dates = expected_dates.difference(actual_dates)
    if not missing_dates.empty:
        missing = ", ".join(missing_dates.strftime("%Y-%m-%d"))
        issues.append(
            QualityIssue(
                "missing_sessions", len(missing_dates), f"缺少交易日: {missing}"
            )
        )

    unexpected_dates = actual_dates.difference(expected_dates)
    if not unexpected_dates.empty:
        unexpected = ", ".join(unexpected_dates.strftime("%Y-%m-%d"))
        issues.append(
            QualityIssue(
                "unexpected_sessions",
                len(unexpected_dates),
                f"出现日历外日期: {unexpected}",
            )
        )

    return issues


def save_chart(prices: pd.DataFrame, path: Path) -> None:
    """绘制清洗后的收盘价和成交量，供人工复核。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, (price_axis, volume_axis) = plt.subplots(
        2, 1, figsize=(10, 6), height_ratios=(3, 1), sharex=True
    )
    price_axis.plot(prices["date"], prices["close"], marker="o", color="#dc2626")
    price_axis.set_title("Cleaned DEMO_ETF daily data")
    price_axis.set_ylabel("Close (CNY per unit)")
    price_axis.grid(alpha=0.25)

    volume_axis.bar(prices["date"], prices["volume"], color="#64748b", width=0.7)
    volume_axis.set_ylabel("Volume")
    volume_axis.set_xlabel("Trading date")
    volume_axis.grid(axis="y", alpha=0.25)
    volume_axis.tick_params(axis="x", rotation=30)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_pipeline(
    raw_path: Path = RAW_PATH,
    calendar_path: Path = CALENDAR_PATH,
    processed_path: Path = PROCESSED_PATH,
    report_path: Path = REPORT_PATH,
    chart_path: Path = CHART_PATH,
) -> dict:
    """运行清洗和审计流程，并写出数据、报告与图表。"""
    raw_prices = read_raw_prices(raw_path)
    expected_dates = read_calendar(calendar_path)
    clean_prices, actions = clean_unambiguous_issues(raw_prices)
    issues = audit_prices(clean_prices, expected_dates)

    report = {
        "status": "passed" if not issues else "failed",
        "raw_rows": len(raw_prices),
        "clean_rows": len(clean_prices),
        "cleaning_actions": actions,
        "quality_issues": [asdict(issue) for issue in issues],
    }

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    if issues:
        details = "; ".join(issue.detail for issue in issues)
        raise ValueError(f"数据质量检查失败: {details}")

    processed_path.parent.mkdir(parents=True, exist_ok=True)
    clean_prices.to_csv(processed_path, index=False, date_format="%Y-%m-%d")
    save_chart(clean_prices, chart_path)
    return report


def main() -> None:
    report = run_pipeline()
    actions = {action["code"]: action["count"] for action in report["cleaning_actions"]}

    print(f"原始记录: {report['raw_rows']} 行")
    print(f"去除代码首尾空白: {actions['strip_symbol_whitespace']} 行")
    print(f"删除完全重复记录: {actions['drop_exact_duplicates']} 行")
    print(f"日期重新排序: {'是' if actions['sort_by_symbol_and_date'] else '否'}")
    print(f"清洗后记录: {report['clean_rows']} 行")
    print("数据质量检查: 通过（0 个问题）")
    print(f"清洗数据: {PROCESSED_PATH.relative_to(PROJECT_ROOT)}")
    print(f"质量报告: {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    print(f"检查图表: {CHART_PATH.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()

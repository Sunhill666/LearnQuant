# 测试

测试将随教程代码逐步加入，优先覆盖可以用小样本手工验证的关键逻辑：

- 收益率与复利；
- 信号和持仓的时间偏移；
- 换手与交易成本；
- 净值与最大回撤；
- 样本内外切分不泄漏未来数据。

## 当前测试

```bash
uv run python -m unittest discover -s tests -v
```

- `test_unit01_market_data.py`：固定 OHLCV 样例、非法最高价和图表生成。
- `test_unit02_data_quality.py`：确定性清洗、缺失值、冲突重复、非法数值、交易日覆盖和结果文件。
- `test_unit03_returns.py`：简单收益、对数收益、复利净值、首尾价格复核和结果文件。
- `test_unit04_ma_signal.py`：均线预热、指定日期信号、目标持仓切换和结果文件。
- `test_unit05_backtest.py`：持仓延迟、收益归属、换手、交易成本、基准和结果文件。
- `test_unit06_performance.py`：年化、波动率、回撤、夏普、胜率、盈亏比、换手和结果文件。
- `test_unit07_backtest_audit.py`：未来函数、成本遗漏、价格口径、事后成交、选择偏差和审查产物。
- `test_unit08_overfitting.py`：参数扫描、时间切分、样本外隔离、滚动验证和稳健性检查。
- `test_unit09_risk_management.py`：固定仓位、波动率目标、仓位上限、调仓阈值、止损和同口径比较。
- `test_unit10_research_report.py`：报告输入校验、统一指标、可证伪结论、文件哈希和完整报告产物。

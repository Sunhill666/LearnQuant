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

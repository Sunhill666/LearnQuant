---
title: '教学样例数据'
description: '查看 LearnQuant 固定样例数据的文件入口、用途及对应的数据口径说明。'
---

# 教学样例数据

此目录只存放体积较小、来源和授权明确、内容固定的教学数据。

| 数据文件 | 元数据 | 用途 |
| --- | --- | --- |
| [`demo_etf_daily.csv`](/data/demo_etf_daily.csv) | [固定行情说明](./demo-etf-daily) | 单元 00 使用的合成日频行情 |
| [`demo_etf_daily_raw.csv`](/data/demo_etf_daily_raw.csv) | [待清洗行情说明](./demo-etf-daily-raw) | 单元 02 使用的待清洗行情 |
| [`demo_market_calendar.csv`](/data/demo_market_calendar.csv) | [交易日历说明](./demo-etf-daily-raw#配套交易日历) | `DEMO` 市场教学交易日历 |

`DEMO_ETF` 不对应真实证券。不要将合成数据与后续单元引入的真实市场数据混用。

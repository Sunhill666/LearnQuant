# Learn Quant

[![Website](https://img.shields.io/badge/website-quant.instanext.cn-2563eb)](https://quant.instanext.cn)
[![Vercel](https://img.shields.io/badge/deploy-Vercel-000000?logo=vercel)](https://quant.instanext.cn)
[![VitePress](https://img.shields.io/badge/docs-VitePress-5C73E7?logo=vitepress&logoColor=white)](https://vitepress.dev/)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](./LICENSE)

面向程序员的中文量化实战教程。文档站由 VitePress 构建，量化示例使用 Python 3.12 和 uv 运行。

## 技术与功能

- [VitePress](https://vitepress.dev/)：教程文档与本地全文搜索
- [Vercel](https://vercel.com/)：持续部署与自定义域名
- [Python 3.12](https://www.python.org/) 与 [uv](https://docs.astral.sh/uv/)：量化示例及可复现环境

## 本地运行文档

需要 Node.js 22 或更高版本，以及 pnpm：

```bash
pnpm install
pnpm docs:dev
```

生产构建：

```bash
pnpm docs:build
pnpm docs:preview
```

## 运行量化示例

```bash
uv sync --locked
uv run python examples/unit00/read_prices.py
```

## 项目结构

```text
docs/                 VitePress 文档站
├── .vitepress/       站点配置与全局集成
├── guide/            学习路线
├── units/            各实战单元
├── reference/        术语与数据说明
└── public/data/      教程使用的固定样例数据
examples/             各单元的可运行 Python 示例
data/processed/       示例运行后生成的清洗数据
planning/             内部单元规划与写作模板
src/learn_quant/      随教程逐步沉淀的可复用代码
tests/                示例代码的内部验证
```

教程正文从 [docs/units/00-getting-started.md](docs/units/00-getting-started.md) 开始。

## 许可证

本项目采用 [MIT License](./LICENSE)。

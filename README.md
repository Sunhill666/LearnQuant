# Learn Quant

面向程序员的中文量化实战教程。文档站由 VitePress 构建，量化示例使用 Python 3.12 和 uv 运行。

项目仓库：[Sunhill666/LearnQuant](https://github.com/Sunhill666/LearnQuant)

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
├── .vitepress/       站点配置
├── guide/            教程大纲
├── units/            各实战单元
├── reference/        术语与数据说明
└── public/data/      教程使用的固定样例数据
examples/             各单元的可运行 Python 示例
data/processed/       示例运行后生成的清洗数据
src/learn_quant/      随教程逐步沉淀的可复用代码
tests/                示例代码的内部验证
```

教程正文从 [docs/units/00-getting-started.md](docs/units/00-getting-started.md) 开始。

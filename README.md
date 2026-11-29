# SampleCraft AI

图文数据生产与质量迭代工作台。批次运营原型包含「今天的工作」、评测文件导入、坏例诊断、生产计划、制作与质检、版本交付。可独立打开单条样本工作台。

产品与代码审阅从 [项目交接](docs/HANDOFF.md) 开始。实测记录和待验证的设计都在其中给出入口。

```powershell
Set-Location D:/axm2/samplecraft-ai
python -B -X utf8 -m samplecraft.start --db .local/batch-trial/workspace.sqlite3 --port 8043
```

打开 [批次工作台](http://127.0.0.1:8043/)，点击「体验示例」。自动测试一键运行 `python -B -X utf8 tools/test_all.py`。浏览器、API、业务和评测的验证清单见 [自动测试与人工试用](docs/TESTING.md)。

从静态图文任务的模型失败出发，形成定向生产简报，完成制作、局部返工、审核和版本化交付。有明确提示/上下文/外部新模型等干预时，再单独复测。

## 运行首条闭环

从项目目录运行，使用 Python 3.10+ 与本机已有的 Pillow。演示参数接收一个新输出目录。

```powershell
Set-Location D:/axm2/samplecraft-ai
python -X utf8 -m samplecraft.demo .local/demo-first-slice
python -X utf8 -m samplecraft --help
python -X utf8 -m unittest discover -s tests -v
```

演示会保存自制静态图、SQLite、逐版修改记录和 `data-package.zip`。原图和案例均标记为合成示例。日常命令支持 `intake → draft → approve → submit → review → revise → publish → export`，其中 `revise` 仅处理退回指定字段。每个命令用 `--help` 查看参数。首条验证范围见[任务与验收契约](docs/FIRST_SLICE.md)。

## 文件导航

| 文件 | 作用 |
|---|---|
| [AGENTS.md](AGENTS.md) | 项目规则与当前授权 |
| [memory.md](memory.md) | 最新状态、事实、未决项和下一步 |
| [开发逻辑与顺序](docs/DEVELOPMENT_SEQUENCE.md) | 阶段依赖、交付、验收与停止条件 |
| [简化架构](docs/ARCHITECTURE.md) | 运行架构与离线评测分开 |
| [决策记录](docs/DECISIONS.md) | 选择及理由 |
| [历史研究索引](docs/RESEARCH_INDEX.md) | 只读关联旧竞品、三图、数据字典与实验 |
| [测试基线](docs/qa-baseline.json) | 上传前最近一轮自动测试的结果 |

## 简化运行图

![运行架构](docs/diagrams/runtime-architecture.png)

[SVG原图](docs/diagrams/runtime-architecture.svg) · [Mermaid逻辑源](docs/diagrams/runtime-architecture.mmd)。评价另见架构说明，不再与运行服务混画。

主界面从迭代单接续当前任务。预置批次使用合成静态图和人工模板。分组来自导入数据，由运营确认去向。批次交付后可登记等待复测，效果对照尚只接在单条交付页。定向生产规划为主假设，局部返工为重点体验优化。

当前下一步是准备真实失败材料与独立评分，接入同模型对照前明确调用预算。历史Agent净增0是原方案开发题成绩，当前没有新的对照成绩。

旧目录不搬迁。工作区备份、原始实验和本机测试产物保存在本机。

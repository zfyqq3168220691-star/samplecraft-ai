# SampleCraft AI

面向视觉 AI 数据团队的本地协作工作台。从静态图文坏例导入、分流与派工，走到样本制作、独立质检、冻结交付及批次效果评价。

产品与代码审阅从 [项目交接](docs/HANDOFF.md) 开始。实测记录和待验证的设计都在其中给出入口。

岗位工作流改版已完成：首页可选待办卡片、三类常用任务筛选、编辑/返工与审核/复审归入任务详情；项目数据和交付记录后端分页，样本内查看版本表及字段对比。80 项 Python、原 6 类 Edge 加列表/岗位改版场景通过，4 种业务身份共 21 次菜单访问。新版体验端口 **8048**，原账号及数据保留。 [改版范围](docs/ROLE_WORKFLOW_RESTRUCTURE.md) · [实际验收](docs/ROLE_WORKFLOW_VERIFICATION.json)


前轮任务列表改版：统一表格、状态与批次筛选、搜索、分页、右侧只读预览和返回恢复。工作总览默认优先待办，手机可直接看到状态与操作。 [改版范围及实际截图](docs/TASK_LIST_REDESIGN.md) · [本轮验收](docs/TASK_LIST_VERIFICATION.json)

此前阶段补齐完整合成体验数据、平台/项目管理与业务身份分离、私人草稿与左下角账号中心，并准备 Assistant/Copilot 的统一知识权限。 [体验数据与六账号](docs/DEMO_DATA.md) · [权限矩阵和迁移](docs/ACCESS_CONTROL.md) · [AI 工作空间准备](docs/AI_KNOWLEDGE_ARCHITECTURE.md)

岗位如何分工和交接，见 [四岗位业务逻辑图与竞品借鉴](docs/ROLE_WORKFLOW.md)。

最新界面采用「三类日常生产用户＋按需模型评测」的工作身份。项目在顶部切换，侧栏按岗位显示四字功能模块，公共资料按权限展示。 [岗位名称与导航说明](docs/ROLE_NAVIGATION.md)

S2.3 的人工验收从 [集中验收清单](docs/NEXT_MANUAL_ACCEPTANCE.md) 开始。本地审核工具独立于产品导航，支持公开候选审核、冻结采集问题、核对 Target Model 原答以及导出六张兼容采集表。

```powershell
Set-Location D:/axm2/samplecraft-ai
python -B -X utf8 -m samplecraft.admin --db .local/experience-demo/workspace.sqlite3 experience --confirm SYNTHETIC_DEMO
python -B -X utf8 -m samplecraft.start --db .local/experience-demo/workspace.sqlite3 --port 8048
```

`experience` 初次创建独立体验库并一次性输出六个测试账号和随机密码，口令请留在本机。打开 [岗位工作台](http://127.0.0.1:8048/)，用 `demo-operations` 登录即可看到预置的 20 条合成材料和不同阶段任务。四个业务账号仍为 demo-operations、demo-production、demo-qa、demo-model；管理另用 demo-project_admin 和 demo-platform_admin。左下角账号菜单支持个人资料与退出切换。 [体验与恢复](docs/DEMO_DATA.md)

独立正式本机库使用 `python -B -X utf8 -m samplecraft.admin --db .local/team/workspace.sqlite3 init --username 管理员用户名`。用户名使用字母或数字开头的英文标识，密码由终端安全读取。默认 `python -B -X utf8 -m samplecraft.start` 启动该库。旧数据库的保全、回退与导入见 [迁移说明](docs/COLLABORATION.md#数据库迁移与回退)。

自动测试一键运行 `python -B -X utf8 tools/test_all.py`。 [自动测试与人工试用](docs/TESTING.md)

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

运营确认分流与生产计划，制作和质检处理各自的待办，模型与评测岗位在冻结交付对应的任务中登记、评分及决策。产品内使用本机配置生成结构化提案，批准、审核、交付和采纳由有权限的账号完成。 [配置与实验命令](docs/COLLABORATION.md)

当前 S3 阻断于真实数据门槛和独立运行授权，真实模型推理、真实效果、S4 与 S5 均为 `NOT_RUN`。历史 Agent 净增 0 属于旧方案的六道开发题。 [A/B/C 实验工具](experiments/routing_pilot/README.md)

旧目录不搬迁。工作区备份、原始实验和本机测试产物保存在本机。

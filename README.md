# SampleCraft AI

图文数据标注与质量协作工作台，面向数据运营、标注、质检和模型评测岗位。

在同一个工作链路中绑定项目规范、组织批次、完成标注与定向返修、进行两级审核并冻结交付。岗位Agent可关联静态图片、规范和处理记录调查问题，在授权范围内执行，疑难事项交由对应岗位确认。

[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

## 可以做什么

| 岗位 | 主要工作 |
| --- | --- |
| 数据运营负责人 | 维护规范、核实图文问题、编制生产计划、派工、跟进与验收交付 |
| 数据标注专员 | 在总览中完成首次标注、导入导出、根据驳回范围返修、确认提交 |
| 数据质检专员 | 一审、二审、指定返修字段、查看依据与历史；两阶段由同一获派质检账号执行 |
| 模型评测人员 | 核验获派冻结交付、登记独立评测协议与报告，按预登记门槛评价 |

主要特点：

- **跨岗位协同**：不同账号看到自己的工作总览，任务、规范、版本和交付资料相互关联。
- **多模态Agent调查执行**：按任务选择调查范围，检索绑定规范、核对原图及局部区域、提出或执行受限动作；待确认事项可保存续办。
- **定向返修与质量闭环**：只修改驳回字段，新版本重新审核，保留来源、处理依据与冻结交付记录。

同时提供默认与Linear两种主题、可交互产品引导、本人私有的上下文问答，以及独立的人工／普通VLM／固定工作流对照实验工具。

## 快速开始

推荐Python 3.12，运行依赖为Pillow及用于Excel读写的openpyxl。Node.js 22+与Microsoft Edge用于可选自动化测试，不是运行网页的必要条件。

```bash
git clone https://github.com/zfyqq3168220691-star/samplecraft-ai.git
cd samplecraft-ai
python -m venv .venv
```

激活虚拟环境：Windows PowerShell运行`.venv\Scripts\Activate.ps1`；macOS／Linux运行`source .venv/bin/activate`。

```bash
python -m pip install -r requirements.txt
python -B -X utf8 tools/setup_showcase.py
python -B -X utf8 -m samplecraft.start --db .local/open-source-demo/workspace.sqlite3 --port 8064
```

打开[产品引导](http://127.0.0.1:8064/#welcome)或[账号登录](http://127.0.0.1:8064/#login)。这两个地址需要先在自己的电脑启动服务，并非在线托管演示。

初始化工具不需要作者的数据库或任何模型服务，会：

1. 校验仓库内24张CC0照片和原始许可记录。
2. 建立10批、120条图文记录的独立展示库，覆盖标注、返修、一审、二审、交付和评测阶段。
3. 生成六个岗位／管理账号的随机密码，在终端按岗位编号显示，并仅保存至本机`.local/open-source-demo/accounts.json`。
4. 生成独立恢复快照，不发起模型请求。

初始化拒绝覆盖已有目录。需要另一套资料时，使用`python -B -X utf8 tools/setup_showcase.py --out .local/another-demo`，并在启动命令中改用对应数据库。初始资料及调查回放是明确标记的控制案例；原图在不同批次复用，不计作120张独立照片。

## 从哪里开始体验

- 未登录：产品引导可切换四岗位视角，体验独立的标注、返修、一审和交付过程。导览Agent是**预置轨迹**，导入与下载仅操作浏览器体验数据。
- 标注账号：工作总览 → 待处理／待返修 → 进入任务、保存草稿并确认提交。正式平台支持Excel／CSV文件交换；公开导览支持CSV导入和CSV／JSON导出。
- 质检账号：工作总览 → 待一审 → 通过或驳回 → 待二审 → 人工复核。
- 运营账号：项目规范 → 生产管理 → 组织制作与审核 → 交付管理；问题分流是疑似模型问题的可选入口。
- 评测账号：工作总览处理获派评价，交付数据查看固定版本与清单；交付齐套核验与模型效果评价分开。

[完整演示路线](docs/RELEASE_SHOWCASE.md) · [统一总览](docs/UNIFIED_ROLE_WORKSPACE.md) · [引导操作](docs/GUIDE_WORKSPACE_ACTIONS.md)

## 模型与Agent边界

项目包含模型适配、权限过滤检索、视觉调查工具、批量执行与人工确认门禁。启动上述离线展示不需要密钥，模型调用需另行配置后端Provider、预算与资料传输权限；前端不收集API密钥。

- 标注建议由本人确认后写入草稿，不自动提交。
- 质检Agent只处理获准一审，二审保持人工。
- 规范发布、生产范围批准、派工、交付和正式采纳保留人工门禁。
- 不支持视频；不随仓库分发模型权重或自动下载模型。

**工程流程可体验，不代表真实模型效果已经通过验证。**公开展示使用受控案例和预置状态，真实实验开发集与保留集尚未达到准入门槛；不宣称Agent净增、训练提升或真实团队收益。历史联调、失败及局限保留在文档中，私人原始运行记录不公开。

[模型与协作配置](docs/COLLABORATION.md) · [Agent边界](docs/BATCH_ROLE_AGENTS.md) · [RAG与视觉工具](docs/RAG_VISION_V3.md) · [A/B/C实验工具](experiments/routing_pilot/README.md)

## 架构与数据

Python单体服务、SQLite、文件存储和原生HTML／CSS／JavaScript。服务默认绑定本机回环地址；不需要Redis、向量数据库或Agent框架。

- 业务账号、项目、规范、任务、版本与交付通过统一权限架构关联。
- 私人草稿、对话和附件按本人范围访问，知识检索按项目与资料权限过滤。
- 原图、已提交版本与冻结交付保留，不用后来的返修覆盖旧版本。
- 实验输入、人工金标准与私有保留集分别管理，不将保留集答案送入普通模型入口。

[系统架构](docs/ARCHITECTURE.md) · [业务权限](docs/COLLABORATION.md) · [开发顺序](docs/DEVELOPMENT_SEQUENCE.md)

## 自动化检查

不调用真实模型的主要检查命令：

```bash
python -B -X utf8 tools/test_all.py
node tests/workspace-navigation.mjs
python -B -X utf8 tools/test_tour.py
python -B -X utf8 tools/test_tour.py --actions-only
python -B -X utf8 tools/test_release_showcase.py --unified-only
```

完整浏览器检查使用Windows上的Microsoft Edge和Node.js 22+，测试库与产物放在`.local/qa/`。未安装Edge时不能将浏览器检查记为通过；其他平台可以先运行`python -B -X utf8 -m unittest discover -s tests -v`及独立实验测试。GitHub Actions沿用仓库现有Windows工作流，执行`tools/test_all.py`的后端与主要Edge链路；导览与统一总览的专项命令可在本机分别运行。工作流关闭真实模型调用。

[测试说明](docs/TESTING.md) · [最近公开发布核验](docs/OPEN_SOURCE_RELEASE.md)

## 开源与资料来源

原创代码和项目文档采用[MIT许可证](LICENSE)。展示照片按各自CC0声明使用，逐件作者、链接、许可和哈希见[第三方说明](THIRD_PARTY_NOTICES.md)。仓库不包含作者本机账号密码、数据库、API密钥、私人图片或模型原始日志。

本项目仍是本地原型；公开互联网部署需另外评估安全与运维要求。请参阅[安全说明](SECURITY.md)。反馈问题时附上复现步骤、操作岗位和脱敏日志，不要上传密钥或客户数据。

[交接状态](docs/HANDOFF.md) · [最新上下文](memory.md) · [会话记录](docs/SESSION_LOG.md)

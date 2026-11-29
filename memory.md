# 项目上下文记忆

更新：2026-11-30。状态摘要，不是执行授权。开新会话先读AGENTS，再读此文件。

## 当前状态

- GitHub 私有仓库为 [samplecraft-ai](https://github.com/zfyqq3168220691-star/samplecraft-ai)，默认分支 `main`。远端审阅从 [项目交接](docs/HANDOFF.md) 开始。
- 用户要求每次阶段更新后提交和推送，并核对远端提交。私有数据、原始输出和本机凭据不进 Git。
- S2.1 通过，S2.2 可开始采集。本机 `.local/experiments/routing_pilot/real-v1/` 已有 6 张空表。门槛为 12 个真实 dev 与 4 个真实 holdout，当前分别为 0，`DATA_NOT_READY`，未进入 S3。44 项 Python 测试和两条 Edge 流程通过。 [采集指南](experiments/routing_pilot/DATA_COLLECTION_GUIDE.md) · [验证摘要](experiments/routing_pilot/VERIFICATION.json)
- S2 为 `S2_PREPARED_DATA_NOT_READY`。独立 A/B/C 工具和协议完成。19 项原有测试加 15 项 S2 测试实跑通过，Edge 2/2，真实模型调用 0。4 条合成开发控制覆盖全部四类，各 1 条。真实坏例和独立保留题均 0。 [工具包](experiments/routing_pilot/README.md) · [验证摘要](experiments/routing_pilot/VERIFICATION.json)
- 当前阶段：批次运营原型已跑通。今天的工作、批量导入、坏例分流、生产批准、制作与质检、批次交付可人工试用。
- 最新验证：19 项 Python 检查和 2 条 Edge 流程通过。批次用例导入 3 条，分流 2 组，改标 1 条，返工 1 条，发布 2 条并确认等待复测。报告见 `docs/TESTING.md`。
- 批次试用在 127.0.0.1:8043，库为 `.local/batch-trial/workspace.sqlite3`，点击「体验示例」启动 3 条合成记录。同一个浏览器记住最近样本和未提交的编辑草稿。
- 已复现并修复零生产组缺少引导、样本页返回不清。进行中的练习保留用户分流选择。19 项 Python 检查和 2 条 Edge 端到端通过，另回归无生产分流调整与 3 条返回路径。四岗位协作仍为候选，当前无账号、派单或项目权限。
- 本机试用已启动在 127.0.0.1:8042，以 `.local/manual-trial/workspace.sqlite3` 保存人工进度，内有待补证合成案例。自动测试数据和 QA 报告在独立目录。真实模型运行、动态 Agent 增量仍为 NOT_RUN。
- 项目名称：SampleCraft AI，路径为 `D:/axm2/samplecraft-ai`。领域为图文数据生产与质量迭代。
- 已实现：图片和问题记录导入、简报批准、人工审核与局部返工、固定发布和 ZIP。批次目标、分流和交付存在 SQLite。批次分组来自导入文件，实际判断由用户完成，效果对照仍在单条交付入口。
- VERIFIED：1 个合成案例从 V1 退回到 V2 发布，5 项业务测试通过，分别进程重开后原包可复现。演示在 `.local/demo-first-slice`，输出标注合成。真实模型调用数 0。
- 后续新实验预算：未授权。历史余额不得自动沿用。
- 整理核验：424个历史文件hash一致、变更0；根AGENTS备份一致；简化图已打开检查。详细数字见setup_verification.json，这些不代表AI或业务通过。

## 不变的产品约束

- 用户：小型视觉AI应用团队的数据运营或AI PM。单人作品集可复现实验，不冒充真实企业团队。
- 任务：静态图片描述/图文一致性。禁止视频；前端不提供API接入入口。
- 链路：失败问题→定向生产简报→制作/局部返工→审核→固定版本交付；有明确干预才按需复测。
- 优先差异假设：有意义的对照数据生产规划；理解反馈后准确局部返工；交付用途与结果可核对。均未证明优于成熟竞品。

## 已有证据与局限

- VERIFIED（历史实验范围）：原图文模型接口、看图、工具循环能够运行；原6道开发题中固定流程和动态Agent自动成功均3/6，Agent净增0。
- 原始结论为NO_GO当前三个月方案；新选定方向不推翻它。旧实验没有充分验证真实坏例→新数据生产→独立复测。
- VERIFIED（官方资料/源码）：已研究Label Studio、Labelbox、Encord、FiftyOne、V7；这些产品已有大量筛选、预标注、审核、返工、模型评价和反馈能力，不宣传市场空白。
- NOT_RUN：真实材料生产闭环、模型与Agent对照、冻结保留集、视觉消融、竞品同题。
- NOT_VERIFIED：真实团队收益、采用/采购、竞争优势、新Agent增量和模型改善。
- 数据包不会让未改变的模型自动学习；提示/少样本上下文/外部训练的新模型必须明确区分。

## 架构

当前为本机 Web + 单体后端 + 一个后台任务进程 + SQLite 原图与业务数据。模型建议有本机接口，自动测试使用桩服务。SQLite 适配单人原型。
独立评测用离线脚本、受限输入和金标准，不做常驻评价平台。简化部署不取消权限隔离、版本、预算或失败留存。

## 下一步

1. 按 S2 契约收集可追溯、可授权的真实坏例，人工核实金标准并按图像家族留下独立保留集，再决定 S3。
2. 真实模型运行另核查模型能力、调用次数、Token 和费用。对照结果用于决定接入固定 AI 或动态 Agent。
3. 开发集和未来独立保留集分开。界面范围随具体验证扩展。

## 证据导航

- [架构](docs/ARCHITECTURE.md) · [开发顺序](docs/DEVELOPMENT_SEQUENCE.md) · [决策](docs/DECISIONS.md) · [会话记录](docs/SESSION_LOG.md)。
- [历史原结论](D:/axm2/vision-data-delivery-prephase0/DECISION.md)。
- [竞品研究](D:/axm2/vision-data-product-design/COMPETITOR_RESEARCH.md)。
- [旧产品设计](D:/axm2/vision-data-product-design/PRODUCT_DESIGN.md)及[逻辑数据字典](D:/axm2/vision-data-product-design/DATA_DICTIONARY.md)；旧复杂架构留档，以本项目架构为当前候选。

## 更新规则

只更新发生变化的状态，原始输出另存；保留失败与旧结论，不写密钥或伪造用户。此文件不自动同步，依靠AGENTS要求在相关任务开始读取、结束按授权更新。

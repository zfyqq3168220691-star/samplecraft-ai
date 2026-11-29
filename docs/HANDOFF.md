# SampleCraft AI 项目交接

目标用户是小型视觉 AI 团队中负责模型效果的数据运营或 AI PM。工作从一批静态图文坏例开始。运营验证问题后，决定补数据、修参考答案、等待补证或转交模型负责人。补产有覆盖目标、人工质检和冻结版本交付。

## 当前能跑到哪里

- 本机单人工作台支持批量导入、同批补传、坏例分流、审核生产计划、制作、局部返工、质检和批次 ZIP 交付。交付后可记录等待复测。
- 单条样本链路支持合成输入下的离线评分和采纳登记。批次效果对照、真实账号权限、派工和跨岗位待办仍待实现。
- 最近一轮自动测试为 19 项 Python 检查、2 条 Edge 端到端流程，另回归了无生产分流和三种返回路径。真实模型效果和新版 Agent 增量为 `NOT_RUN`。 [测试基线](qa-baseline.json)
- 历史六题实验中，固定流程和动态 Agent 均成功 3/6，Agent 净增 0。它描述旧实验。新版批次原型尤其需要验证「根据图文证据正确分流，再用最少的有效样本满足生产目标」。
- S2 独立实验工具包已交付。人工、普通 VLM、固定工作流可使用同一评分器。S2 实跑 34 项 Python 测试及两条 Edge 流程。符合 S2 的真实模型坏例和独立保留题仍为 0，状态为 `S2_PREPARED_DATA_NOT_READY`。 [工具包](../experiments/routing_pilot/README.md) · [验证摘要](../experiments/routing_pilot/VERIFICATION.json)
- S2.1 通过准入和保护测试，S2.2 采集表可直接使用。正式评分只用真实来源做主指标，至少 12 条真实 dev 和 4 条真实 holdout。holdout 另需冻结协议与保管人释放。44 项 Python 加两条 Edge 流程实跑通过，真实案例仍为 0/12 和 0/4。真实模型对照未运行。 [采集指南](../experiments/routing_pilot/DATA_COLLECTION_GUIDE.md)

## 到哪里看代码与设计

| 资料 | 内容 |
|---|---|
| [README](../README.md) | 本机启动、试用与测试 |
| [架构](ARCHITECTURE.md) | 单体服务、后台任务、SQLite 和离线评分 |
| [岗位协作候选设计](DECISIONS.md#2026-11-29--岗位协作候选设计) | 运营、制作、质检、模型或评测负责人如何交接 |
| [批次业务代码](../samplecraft/batches.py) | 批量导入、问题分流、生产计划、交付门槛 |
| [版本与审核代码](../samplecraft/core.py) | 样本版本、审核及可修改字段 |
| [界面](../samplecraft/static/batch.js) | 首页、各阶段视图和恢复进度 |

## 与竞品对照时的重点

FiftyOne 已有项目、批次、个人待办、审核和按失败选择下一轮标注数据。它也能使用视觉语言模型辅助预标注。Label Studio Enterprise 与 Labelbox 提供岗位、质检和返工流程。新设计的差异仍是候选，需要用相同任务比较分流准确、合格生产单准备时间、有效覆盖和返工量。 [FiftyOne 项目](https://docs.voxel51.com/enterprise/projects.html) · [FiftyOne 迭代流程](https://docs.voxel51.com/getting_started/annotation/07_iteration.html) · [Label Studio 岗位权限](https://labelstud.io/guide/label_studio_compare) · [Labelbox 审核](https://labelbox.com/guides/how-to-customize-your-annotation-review-process/)

下一步先收集可授权的真实目标模型坏例、人工确认金标准并按图片家族留出保留集。跨岗位派工至移交复测仍是候选设计。机器配置、历史项目、试用库、原始输出和浏览器产物保存在本机。

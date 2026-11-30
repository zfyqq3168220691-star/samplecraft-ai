# SampleCraft AI 项目交接

目标用户是小型视觉 AI 团队中负责模型效果的数据运营或 AI PM。工作从一批静态图文坏例开始。运营验证问题后，决定补数据、修参考答案、等待补证或转交模型负责人。补产有覆盖目标、人工质检和冻结版本交付。

## 当前能跑到哪里

岗位工作流改版已完成：首页可选待办卡片、三类常用任务筛选、编辑/返工与审核/复审归入任务详情；项目数据和交付记录后端分页，样本内查看版本表及字段对比。80 项 Python、原 6 类 Edge 加列表/岗位改版场景通过，4 种业务身份共 21 次菜单访问。新版体验端口 **8048**，原账号及数据保留。 [改版范围](ROLE_WORKFLOW_RESTRUCTURE.md) · [实际验收](ROLE_WORKFLOW_VERIFICATION.json)


- 前轮列表改版统一标注、质检、评价及运营批次的展示；样本标题、编号与版本分列，右侧预览不改变任务状态，返回保留筛选。工作总览优先待办。76 项 Python 与原 6 类 Edge 场景加新增列表场景通过。前轮入口 8047，原账号和体验库保留。 [范围与截图](TASK_LIST_REDESIGN.md) · [本轮验证](TASK_LIST_VERIFICATION.json)

- 此前阶段新增幂等完整演示数据、独立项目管理员、资源授权服务、私人草稿、盲审、左下角资料与头像。平台管理员和项目管理员无默认业务读取权，运营不能管理成员。 [现状审计](BUSINESS_ACCESS_AUDIT.md) · [权限矩阵](ACCESS_CONTROL.md) · [体验指南](DEMO_DATA.md)
- Assistant/Copilot 已确认产品定位，本轮只准备权限、对话/附件和知识资源契约、受控查询与只读工具接口。完整聊天、多模态推理和 RAG 尚未开放，入口仅展示准备状态。 [下一步架构](AI_KNOWLEDGE_ARCHITECTURE.md)

- 岗位导航已接入共享外壳。顶部切换项目，侧栏按数据运营负责人、数据标注专员、数据质检专员和按需模型评测身份展示功能，公共资料延用原接口鉴权；旧账号与业务数据保留。 [工作身份与导航](ROLE_NAVIGATION.md)

- S2.3 已增加候选图片导入、Target Model 批量采集器、本机人工审核页和六表导出。保留集实际配置、提示、数据、释放凭据与盲包绑定。外部效果采纳要求提前登记并由独立账号复核。 [集中验收](NEXT_MANUAL_ACCEPTANCE.md) · [素材报告](S23_PUBLIC_CANDIDATES.md) · [模型准备](S23_MODEL_READINESS.md)

- 默认启动四岗位协作。运营导入与分流，制作处理已分派样本，质检独立审核，运营确认交付，评测岗位复核干预效果。历史单人工具仍可用兼容入口和未升级库运行。 [启动与体验](COLLABORATION.md)
- 同一交付支持多次评价。数据生产质量复用 S2 评分，目标模型效果对照绑定冻结清单、测试集与干预配置，独立展示改善、退化和缺失。 [架构](ARCHITECTURE.md)
- 服务端启用项目与对象级权限、会话及审计。模型适配、提案与盲包执行器已实现，真实推理与新版 Agent 增量为 `NOT_RUN`。验收详情见 [工程验证](TESTING.md)。
- 历史六题实验中，固定流程和动态 Agent 均成功 3/6，Agent 净增 0。它描述旧实验。新版批次原型尤其需要验证「根据图文证据正确分流，再用最少的有效样本满足生产目标」。
- S2 独立实验工具包已交付。人工、普通 VLM、固定工作流可使用同一评分器。S2 实跑 34 项 Python 测试及两条 Edge 流程。符合 S2 的真实模型坏例和独立保留题仍为 0，状态为 `S2_PREPARED_DATA_NOT_READY`。 [工具包](../experiments/routing_pilot/README.md) · [验证摘要](../experiments/routing_pilot/VERIFICATION.json)
- S2.1 通过准入和保护测试，S2.2 采集表可直接使用。正式评分只用真实来源做主指标，至少 12 条真实 dev 和 4 条真实 holdout。holdout 另需冻结协议与保管人释放。44 项 Python 加两条 Edge 流程实跑通过，真实案例仍为 0/12 和 0/4。真实模型对照未运行。 [采集指南](../experiments/routing_pilot/DATA_COLLECTION_GUIDE.md)

## 到哪里看代码与设计

| 资料 | 内容 |
|---|---|
| [README](../README.md) | 本机启动、试用与测试 |
| [架构](ARCHITECTURE.md) | 单体服务、后台任务、SQLite 和离线评分 |
| [岗位协作演示](COLLABORATION.md) | 运营、制作、质检、模型与评测四岗位操作，迁移与配置 |
| [批次业务代码](../samplecraft/batches.py) | 批量导入、问题分流、生产计划、交付门槛 |
| [版本与审核代码](../samplecraft/core.py) | 样本版本、审核及可修改字段 |
| [界面](../samplecraft/static/batch.js) | 首页、各阶段视图和恢复进度 |

## 与竞品对照时的重点

FiftyOne 已有项目、批次、个人待办、审核和按失败选择下一轮标注数据。它也能使用视觉语言模型辅助预标注。Label Studio Enterprise 与 Labelbox 提供岗位、质检和返工流程。新设计的差异仍是候选，需要用相同任务比较分流准确、合格生产单准备时间、有效覆盖和返工量。 [FiftyOne 项目](https://docs.voxel51.com/enterprise/projects.html) · [FiftyOne 迭代流程](https://docs.voxel51.com/getting_started/annotation/07_iteration.html) · [Label Studio 岗位权限](https://labelstud.io/guide/label_studio_compare) · [Labelbox 审核](https://labelbox.com/guides/how-to-customize-your-annotation-review-process/)

下一步先收集可授权的真实目标模型坏例、人工确认金标准并按图片家族留出保留集。当前 S3 为 `BLOCKED`。机器配置、历史项目、试用库、原始输出与浏览器产物保存在本机。

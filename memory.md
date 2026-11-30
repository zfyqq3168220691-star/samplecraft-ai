# 项目上下文记忆

更新：2026-11-30。状态摘要，不是执行授权。开新会话先读AGENTS，再读此文件。

## 当前状态

- 岗位工作流改版已完成：首页可选待办卡片、三类常用任务筛选、编辑/返工与审核/复审归入任务详情；项目数据和交付记录后端分页，样本内查看版本表及字段对比。80 项 Python、原 6 类 Edge 加列表/岗位改版场景通过，4 种业务身份共 21 次菜单访问。新版体验端口 **8048**，原账号及数据保留。 [改版范围](docs/ROLE_WORKFLOW_RESTRUCTURE.md) · [实际验收](docs/ROLE_WORKFLOW_VERIFICATION.json) 仅工程改版；真实dev0/12、holdout0/4、S3 BLOCKED、S4/S5 NOT_RUN、真实模型请求0。


- 前轮列表示意图改版已实现：统一任务/批次表格、搜索筛选分页、授权只读预览与返回恢复，总览优先待办，手机直接显示状态和动作；数据资产长资料折叠。76 项 Python、原 6 类 Edge 加新增列表场景通过，真实推理 0。预览端口改为 **8047**，同一体验库和六账号；旧 8046 服务保留。 [范围和实际截图](docs/TASK_LIST_REDESIGN.md) · [验证](docs/TASK_LIST_VERIFICATION.json)。原复杂批次内表单、完整资产列表切换及真实用户体验仍待后续。

- 最新阶段完成完整合成体验、统一授权和账号中心。平台管理员、独立项目管理员、四业务身份分离；运营不能管理成员，私人对话/草稿默认 owner 可见，质检盲审去除结构化制作人标识。迁移到 v5 前备份，旧项目仅创建者初始管理，原成员保留。 [权限](docs/ACCESS_CONTROL.md)
- 新体验库 `.local/experience-demo/workspace.sqlite3` 有 6 账号、5 批次、20 图文、18 任务、3 交付、2 评价；恢复只新建轮次，旧用户数据不删除。当前预览 **8048**，四业务密码沿用旧说明，新管理凭据见忽略文件 `.local/experience-demo/test-accounts.txt`。此前停止旧服务的命令被自动审批拒绝（blocked by policy），旧服务保留，不作为本轮验收入口。前轮六账号实际登录退出验证通过；本轮8048已核对HTTP200及team.js哈希与磁盘一致。 [体验指南](docs/DEMO_DATA.md)
- 最终实跑 74 项 Python、6 类 Edge 场景、33 次业务菜单访问，原流程与实验门禁保留。 [验收](docs/BUSINESS_ACCESS_VERIFICATION.json) · [审计](docs/BUSINESS_ACCESS_AUDIT.md)
- Assistant/Copilot、平台/项目双层知识及私有对话已确认架构；本轮只有资源契约、受控文本查询、对话存储与只读工具接口，无完整聊天 UI、真实推理或向量 RAG。 [后续边界](docs/AI_KNOWLEDGE_ARCHITECTURE.md)。真实数据和 S3–S5 状态未变，调用预算仍无新授权。

- 岗位导航已接入界面：三类日常生产用户（数据运营负责人、数据标注专员、数据质检专员）及按需模型评测人员；保留原四种权限和账号。顶部切换项目，侧栏四字功能模块，公共资料按权限读取原数据；待处理与等待他人分开。 [实现及边界](docs/ROLE_NAVIGATION.md)
- 前轮导航验收为 63 项 Python、4 条 Edge 流程通过，4 种身份共 31 次菜单访问，另核验跨项目隔离、2/3 条授权素材、详情返回及手机首屏。当时使用 8044 的 s23-demo，本轮新入口改为 8046。 [前轮验收](docs/ROLE_NAVIGATION_VERIFICATION.json)

- 已核查 FiftyOne Enterprise、Label Studio Enterprise、Encord 官方岗位与工作流资料，新增 [四岗位业务泳道图和模块映射](docs/ROLE_WORKFLOW.md)。图示当前链路，明确 REFER 调查派工等尚未接通环节，未新增业务功能。

- S2.3 工具与自动验收就绪。候选素材、目标模型采集、独立本机审核、Holdout 执行门禁、批次采纳预登记及独立来源复核已接入。真实集合仍为 0/12 和 0/4，S3 `BLOCKED`、S4/S5 `NOT_RUN`。 [下课后集中验收](docs/NEXT_MANUAL_ACCEPTANCE.md) · [S2.3 验证](docs/S23_VERIFICATION.json)

- GitHub 私有仓库为 [samplecraft-ai](https://github.com/zfyqq3168220691-star/samplecraft-ai)，默认分支 `main`。远端审阅从 [项目交接](docs/HANDOFF.md) 开始。
- 用户要求每次阶段更新后提交和推送，并核对远端提交。私有数据、原始输出和本机凭据不进 Git。
- S2.1 通过，S2.2 可开始采集。本机 `.local/experiments/routing_pilot/real-v1/` 已有 6 张空表。门槛为 12 个真实 dev 与 4 个真实 holdout，当前分别为 0，`DATA_NOT_READY`，未进入 S3。44 项 Python 测试和两条 Edge 流程通过。 [采集指南](experiments/routing_pilot/DATA_COLLECTION_GUIDE.md) · [验证摘要](experiments/routing_pilot/VERIFICATION.json)
- S2 为 `S2_PREPARED_DATA_NOT_READY`。独立 A/B/C 工具和协议完成。19 项原有测试加 15 项 S2 测试实跑通过，Edge 2/2，真实模型调用 0。4 条合成开发控制覆盖全部四类，各 1 条。真实坏例和独立保留题均 0。 [工具包](experiments/routing_pilot/README.md) · [验证摘要](experiments/routing_pilot/VERIFICATION.json)
- 当前版本有真实账号与四岗位工作台、项目及对象权限、派工和审核状态机、批次交付与评价，运营与评测可追溯同一冻结清单。新增演示请开独立库，历史试用库保留。 [现场体验](docs/COLLABORATION.md)
- P1–P5 历史验收为 54 项 Python 和 3 条 Edge 通过。跨岗位用例验证 4 个账号、分派 2 条、受限返工 1 条、合成复测 2 题、拒绝越权及合成采纳。 [验收](docs/MVP_VERIFICATION.json)
- 已接入服务端本机模型提案、固定多模态工作流和 S3 盲包执行器。本轮只跑 Mock。真实 S3 `BLOCKED`，真实模型成效、S4、S5 均 `NOT_RUN`。
- 项目名称：SampleCraft AI，路径为 `D:/axm2/samplecraft-ai`。领域为图文数据生产与质量迭代。
- 单条与旧批次兼容模式保留。未迁移单人库使用 `--legacy`，已迁移协作库走身份入口。真实效果不能由单条或批次演示推断。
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

本机 Web 单体配一个兼容任务进程。SQLite 协作库以事务、WAL 和迁移备份保存原图、版本、账号、分派与评价。模型适配默认关闭真实调用，实验用本机桩验证。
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

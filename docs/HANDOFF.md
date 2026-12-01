# SampleCraft AI 项目交接

## 2026-12-02最新：开源发布完成

GitHub仓库已公开，MIT许可证与匿名访问核验通过。源码294e928的CI 46699576240 SUCCESS：141项及主Edge四岗21模块通过。首次使用按README安装Pillow/openpyxl后运行tools/setup_showcase.py，不依赖作者私有数据；生成账号只留.local。最终文档补记skip ci，已验证源码不变。现有工作流保留，导览/统一总览专项另有本机核验。真实实验与模型效果状态不变。[发布结果](OPEN_SOURCE_RELEASE_VERIFICATION.json)。

## 2026-12-02：MIT开源发布准备

仓库已整理为可首次克隆运行的本地原型：README、MIT、第三方来源、安全说明及tools/setup_showcase.py。新工具仅写.local全新目录并生成新随机账号，无模型调用。Git换行规则保护许可证据原始哈希。完整Edge链路21模块及干净源码六账号登录通过；初轮Python141项中的两个旧断言已修订并定向通过。远端及CI待实际核对。[发布记录](OPEN_SOURCE_RELEASE.md)。

## 2026-12-02最新：引导页操作补齐

原合并只同步导航，漏掉引导的任务操作。本轮已补总览文件交换、按分类批量Agent、可重开的处理记录，移除重复详情操作。引导导入CSV、导出CSV/JSON；正式平台原Excel/CSV不变。15项Node、9组新Edge和19项封面回归通过，3份资源与8064一致；未模型调用、重启或Git上传。[说明](GUIDE_WORKSPACE_ACTIONS.md)。

## 2026-12-02最新：三岗位统一工作总览

标注、质检、评测使用同一完整首页处理各自任务，导入导出与条件Agent入口集中，删除重复任务导航。运营模块、评测交付资料库、原详情/权限/审核门禁保留；旧链接和列表状态兼容。当前8064/PID110832，原展示库与账号不变。

9组合并及19项封面Edge通过，Node导航/状态检查通过。实机8资源一致、48张表内容与表集合、59条预算预留及配置未变；0模型调用，未全量/CI或Git上传。[操作与核验](UNIFIED_ROLE_WORKSPACE.md)。

## 2026-12-01最新：展示收尾资料包

当前预览8064/PID96728，运行库`.local/samplecraft-showcase-v1/workspace.sqlite3`，原六账号密码沿用，需要重新登录。独立展示项目“视觉语言数据生产”：10批×12=120图文、99任务、103版本、135分阶段审核、3交付、12只读Agent回放；全库24张不同CC0照片，跨批复用不算120张独立图片。两套完整规范各两版，封面24图案例，登录与封面特点改为跨岗位协同/多模态Agent调查执行/定向返修与质量闭环。

原experience-demo库8批77图文55任务及6原调查保持，账号登录哈希6/6一致，共享59条预算预留及配置未变。快照baseline.sqlite3及manifest.json在展示目录，恢复必须新目录、不重置模型预算。9项新Python、3项原续办回归、两份Node、19项封面Edge、四岗20模块及实际24图哈希核验通过。真实模型0调用，未全量/CI或Git上传；真实实验状态不变。

[使用与恢复](RELEASE_SHOWCASE.md) · [核验](RELEASE_SHOWCASE_VERIFICATION.json)

## 2026-12-01最新：按岗位组织封面体验

入口8064/PID108744保持，不重启服务。删除重复岗位体验区与顶部岗位分工；四岗都有工作总览，卡片筛选本岗待办，记录点击进入本岗处理，任务完成不自动跳岗。9条预置阶段快照让11个岗位分类初始都有数据，五流程可直接体验。岗位位置与资料在独立sessionStorage v2保存；共用1张CC0照片，不宣称9张图片、真实企业案例或模型坏例。19项隔离Edge、两份Node状态检查及实际服务匿名检查通过，最终详情宽920px。8张关键业务表、59条预算预留及配置保持，模型0调用，未全量/CI或上传Git。

[说明](ROLE_LED_COVER.md) · [核验](ROLE_LED_COVER_VERIFICATION.json)

## 2026-12-01最新：可交互产品导览

入口8064/PID108744。/#welcome首屏铺满桌面可用高度，渐清入场与轻浮动；悬停/焦点暂停，减少动态效果和手机禁用持续浮动。截图预览改为浏览器内交互案例，五流程/四岗位共享sessionStorage进度，可完成驳回、限定返修、重新一审二审、冻结与JSON下载。Agent为明确标示的预置调查，不调用模型，不读写生产业务。18项隔离Edge检查、纯状态检查及实际1440×900匿名短检查通过；8张原表哈希、59条预算预留记录及配置保持，真实/Mock调用0，未全量/CI或上传Git。

[说明](INTERACTIVE_COVER.md) · [核验](INTERACTIVE_COVER_VERIFICATION.json)

## 2026-12-01最新：产品引导与登录

优先读PRODUCT_ENTRANCE.md及核验。入口8064/PID79236/schema11，/#welcome随时可看，/#login仅未登录显示；已登录访问登录链接会回工作总览。公开入口不请求业务数据，示例截图来源为隔离测试库，非当前用户业务。原账号/权限和8张原表哈希保持，未模型调用或Git上传；全量回归NOT_RUN。

[本轮说明](PRODUCT_ENTRANCE.md) · [核验](PRODUCT_ENTRANCE_VERIFICATION.json)


## 2026-12-01最新：默认与Linear风格

先读UI_STYLES.md与核验。入口8064/PID114884/schema11，旧业务数据保持。主题偏好仅当前浏览器存储，默认/Linear二选一；新增theme.js/themes.css，保留旧基础样式。右上切主题、左侧切项目。四岗位12页面及存储失败提示已检查，未全量/CI或推送Git，无模型调用。

[本轮说明](UI_STYLES.md) · [核验](UI_STYLES_VERIFICATION.json)


## 2026-12-01最新：Agent任务与确认续办

先读AGENT_TASK_CENTER.md及核验。入口8064/PID52304/schema11，原业务表逐表哈希保持。Agent任务接管记录与待确认入口，岗位协作已移除。私有确认草稿带阶段指纹及修订号；只读打开零调用，续办继续原run并检查原门禁与预算。4项定向Python/6项Edge行为通过，无真实模型请求；不重跑或重置既有共享账本。

[本轮说明](AGENT_TASK_CENTER.md) · [核验](AGENT_TASK_CENTER_VERIFICATION.json)


## 当前交接：上下文问答与阶段门禁

先读CONTEXTUAL_COLLABORATION.md及对应核验，再读memory。当前服务8064/PID118104、schema v10，6账号8批77图文55任务及密码保持。新私有问答按任务/问题/运行/规范版本授权；旧引用撤权会遮蔽回答。动作先打开合格任务选择器，逐条分流，已取得证据后格式异常交人工。

本轮真实8请求存在语义与格式失败，未声称自动分流稳定。共享预算核验为51/120次，不能重置；正式真实数据仍0/12和0/4。未全量回归、CI或Git上传。后续先做本机集中体验与语义复核。

[本轮说明](CONTEXTUAL_COLLABORATION.md) · [核验](CONTEXTUAL_COLLABORATION_VERIFICATION.json)

以下为此前轮次记录，数量、端口及额度以本节和实时账本为准。


## 2026-12-01：列表批量岗位 Agent

列表已提供：标注预标注/返修建议、质检批量一审、运营分流/生产计划、评测交付核验；详情通用Agent输入面板移除。返修直接编辑获准字段，标注导入导出保留；评测直接开始、可报告阻碍，图片只开放本人获派交付的冻结成员。

当前入口 **http://127.0.0.1:8064/**，账号密码不变。6账号、8批次、77图文、55任务保留，体验库迁移v9。新预算独立账本为`.local/batch-agent-20261201/live-config.budget.sqlite3`，不得重置旧60次账本。

21项不同定向Python检查、四岗位精简Edge流程通过，必要修复复查记录保留；未跑全量/CI、未推送Git。真实10条运行/34次请求（DeepSeek24、千问10），已知Usage估算¥0.702358、保守预留¥2.670711、账单UNKNOWN。原始请求、输出和失败在`.local/batch-agent-20261201/`。

预标注、返修草稿、一审及运营动作有真实运行记录；完整评测长任务尚未稳定通过。503、权限缺口、上下文超限和收尾格式异常均留档；修复与离线格式重放不改写旧成绩。不能声称语义全对、Agent净增或业务收益。新额度最高¥8/120次/输入240万/输出30万，共享账本最多余86次，另受Token/费用限制。

真实dev0/12、holdout0/4，S3 BLOCKED，S4/S5 NOT_RUN。独立聊天自由推理本轮未开启；目标模型效果需独立数据、人工金标准与冻结真实对照。

详见 [岗位使用与局限](BATCH_ROLE_AGENTS.md) 和 [核验](BATCH_AGENT_VERIFICATION.json)。旧条目为历史状态，以本节为当前。


2026-12-01最新：入口8064、PID122888。优先读 [RAG/视觉V3](RAG_VISION_V3.md) 与 [本轮核验](RAG_VISION_V3_VERIFICATION.json)，再读项目memory。完整规则检索、逐条视觉证据、原像素裁切和门禁已接入；新增模型调用0，效果NOT_RUN，旧54次/余6次账本保留；新¥2/24次诊断尚未授权。下文包含此前阶段交接。

2026-12-01最新：8064已追加两批各12条受控照片案例，原两批5条未改。默认本期/全部范围仅影响展示；工具栏导出选项收进居中弹窗，业务表格六列分层。两项后端检查及最终三岗位Edge通过，实际下载12行CSV；无模型调用、无Git上传。[本轮说明](SHOWCASE_AND_TABLE_LAYOUT.md)。

2026-12-01最新：入口8064，v7两级审核由同一质检账号操作；返修版本重新两审，表格导入只保存本人草稿。三个活跃任务升级，两条完成历史保留，不补造二审。批量图片清单、生产进度、标注模板、质检清单和交付文件已接入。未上传Git或调用模型。[本轮实际范围](TWO_STAGE_REVIEW_AND_EXCHANGE.md)。

目标用户是小型视觉AI团队的数据运营负责人、数据标注专员和数据质检专员，模型评测按需参与。工作正常从规范与待标注图片开始；已有模型坏例经核实后可进入补产链，不要求每批都是坏例。

**2026-12-01当前状态**：8062为当前体验入口；2批5图5任务，2份长规范。首页可操作事项与等待协作分开，验收详情明确下一岗位及动作。旧5批20条登记演示已备份后替换，6账号及个人资源保留。10项Python及一次精简Edge通过；真实模型调用0、费用0，不上传Git。详见[SPEC_DRIVEN_PRODUCTION](SPEC_DRIVEN_PRODUCTION.md)。下列旧轮次状态仅作历史追溯。

## 当前能跑到哪里

最新本地界面更新：首页恢复满宽卡片并补齐批次归属；名称和关联批次可点开详情；SampleCraft AI置于账号分隔线上方；聊天重做为单输入框、图标上传与按需引用，个人资料只保留一个入口。规范由运营创建/发布，质检及评测可提交修订建议。入口 **8050**，原账号和数据保留。本轮只做3项后端针对性检查、Node逻辑与一次最终精简Edge验证；未跑全量回归或CI，未提交/上传Git，真实模型仍NOT_RUN。 [范围与证据](UI_POLISH_AND_NAVIGATION.md)

本地最新更新：问题组、生产单和验收批次分别展示，运营详情改为抽屉；项目规范增加Markdown长文档、草稿/发布和任务绑定版本；SampleCraft AI接入独立助手、岗位协作及权限内章节检索。真实模型仍关闭。新版入口 **8049**，原账号和数据保留。只做7项针对性测试与一次精简Edge检查，未跑完整回归或CI，未提交/推送Git。 [更新范围和边界](WORKFLOW_AND_KNOWLEDGE_UPDATE.md)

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
# 最新交接：2026-12-01 岗位 Agent

优先读 [ROLE_AGENT_IMPLEMENTATION.md](ROLE_AGENT_IMPLEMENTATION.md) 和 [核验](ROLE_AGENT_VERIFICATION.json)。入口8064/最终PID89208，v8，8批77条55任务。原账号/原行保留。新增 `samplecraft/agents.py`、`agent_budget.py`、`role_showcase.py`、`static/role-agent.js`、`tests/test_role_agents.py`；岗位权限、返修采纳、一审/二审边界、共享预算不能绕过。

本轮授权¥8/60次，54次已使用，最多剩6次；真实费用UNKNOWN，按Usage估算¥0.671054。共享账本在被忽略的模型配置旁，重启/切数据库不可重置额度。不自动跑新实验、不上传Git。真实dev0/12、holdout0/4，Agent增量NOT_RUN。

# 2026-12-01 RAG／视觉 V3 交接

优先读 [RAG_VISION_V3.md](RAG_VISION_V3.md)。新增`retrieval.py`、`visual_evidence.py`、`tests/test_evidence_tools.py`、`tools/prepare_evidence_diagnostic.py`；岗位Agent改用具体条款/逐条视觉事实和可复现裁切，旧记录保留，旧契约不可继续执行。14项不同定向检查通过，真实模型新增0，效果NOT_RUN。4题诊断包和新¥2/24次方案待授权，不能直接执行。旧54次及余6次账本不可重置。

# 本机协作使用与迁移

最新体验入口使用 [完整合成数据与六账号指南](DEMO_DATA.md)。四业务账号均为普通业务身份，项目管理和平台管理使用两个独立账号；运营派工使用 workers 名单，不能从旧 members 接口授予角色。左下角头像菜单可修改本人资料及退出切换。

## 三类日常生产用户与按需评测协作

当前四个演示账号代表四种工作权限，不要求企业必须雇用四种独立岗位。可兼岗，独立质检及正式来源复核仍遵守操作者分离。项目在顶部切换，功能在侧栏选择。 [工作身份与导航](ROLE_NAVIGATION.md)

先按 [README](../README.md) 创建独立测试库及四账号。推荐依次操作同一测试项目。

| 岗位 | 操作 | 下一步由谁处理 |
|---|---|---|
| 数据运营负责人 | 打开「坏例分流 → 体验示例」或导入自己的已授权材料。检查原图、模型原答、参考答案及证据。将「参照物选错」两条选为补生产，另一组可转交调查或按图核实后走更正分支。进入「生产派工」保存最低覆盖数 2 和生产要求，批准后分别指定标注与质检账号 | 数据标注专员 |
| 数据标注专员 | 从「标注任务」打开样本，接单并开始。「样本编辑」可继续制作中的任务。填写正确描述、反例、标注事实和依据并提交 | 数据质检专员 |
| 数据质检专员 | 从「质量审核」打开已提交任务并领取审核。第一条退回「反例描述」，填写反馈。标注账号从「返工处理」只改获准字段；质检从「退回复审」检查新版本，批准并完成两条任务 | 数据运营负责人 |
| 数据运营负责人 | 在「批次交付」确认覆盖和版本，冻结发布。需要明确的效果评价时再移交评测账号；无需每批都评价 | 按需模型评测人员 |
| 模型评测人员 | 从「交付接收」接单，「评价协议」登记后导入离线报告，「效果对比」检查结果并记录人工复核和决定。运营可回到同批次查看记录 | 批次负责人 |

实际批量导入可从迭代单下载模板。一次上传 `records.json` 和相应的图片。清单里已登记但暂时缺图的素材可以补传，补齐后再进入生产批准。演示资料和账号均用于测试。

## 生成合成评价报告

```powershell
python -B -X utf8 -m samplecraft.demo .local/collab-demo/eval-fixtures --evaluation-fixtures
```

在评价任务内选择「目标模型效果」与「合成演示」。填写命令输出的测试集 SHA-256，基线填 `base`，候选填 `candidate`，干预填「合成对照」，模型、版本及提示版本填明确的测试标识。登记后，打开评价标题下的记录 ID 并运行以下命令。

```powershell
python -B -X utf8 -m samplecraft.batch_results --db .local/collab-demo/workspace.sqlite3 --id <评价ID> --suite .local/collab-demo/eval-fixtures/suite.json --predictions .local/collab-demo/eval-fixtures/batch-predictions.json --reference synthetic-example --out .local/collab-demo/eval-fixtures/report.json
```

将 `report.json` 导入同一评价。样本数为 2。正确数从 1 到 2 属于人工构造的离线正例。确认复核后可以记为「不采纳」或「停止」。

数据生产质量评价使用 [S2 独立评分器](../experiments/routing_pilot/score.py) 的产出。在同一 CLI 用 `--routing-report <评分报告.json>` 替代 `--suite` 与 `--predictions`。网页展示三组质量、人工量表及记录完整性。受保护保留集界面只展示聚合信息。当前目标效果的内建评分复用左右关系分类规则，其他图文语义任务仍需独立人工判据。

## 数据库迁移与回退

- 先关闭**待迁移库自身**的服务。推荐用 `python -m samplecraft.admin --db <旧库绝对路径> backup --out <新备份绝对路径>` 将旧库复制到独立位置。可以先迁移该副本并试用。所有覆盖性回退由操作者在停服后选择已有备份并另启。备份目标须不存在，使用 SQLite online backup 与 `quick_check`。
- `python -m samplecraft.admin --db <待迁移副本或库> migrate` 自动创建必要的迁移前备份，随后启用 WAL，逐条事务应用版本 1–3。版本 1 增加账号、项目、会话与审计，版本 2 增加任务，版本 3 增加批次评价。已有业务表、图片字节、历史样本和原操作人字段沿用。升级过的库从协作入口打开，兼容单人模式使用未升级的备份或原库，命令 `samplecraft.start --legacy --db <旧库>`。
- 初始化管理员，用管理页建项目和成员。经操作者明确确认后可将旧记录关联至指定项目。使用 `python -m samplecraft.admin --db <已升级协作库> claim-legacy --project <项目ID> --by <管理员账号> --confirm CLAIM_ALL_UNASSIGNED`。这一命令关联该库全部未归属记录；不同项目的历史库请先分别迁移。历史 actor 保留作记录，后续协作以登录会话确定身份。

## 模型适配与追踪

服务端可配置 `SAMPLECRAFT_MODEL_CONFIG_PATH` 指向本机 `.local` 内的 JSON。字段为 `name`、`base_url`、`model`、`version`、`api_key_env`、`timeout`、`max_input_tokens`、`max_output_tokens`、`image_token_bound`、`max_retries`、`max_cost_micros`、`input_cost_micros_per_token`、`output_cost_micros_per_token`、`currency` 与 `mode`。每题预算为两阶段合计，计价参数采用货币的百万分之一，图片上界应按供应商模型与尺寸确认。估算费用与可信账单区分，缺 Usage 时记 `UNKNOWN`。配置中只放密钥环境变量名。

本机 LM Studio 可用 `SAMPLECRAFT_LOCAL_MODEL`、`SAMPLECRAFT_LOCAL_MODEL_VERSION` 和可选 `SAMPLECRAFT_MODEL_PORT` 指定。真实开关默认关闭，有明确授权时仍需独立启用 `SAMPLECRAFT_ENABLE_LIVE_MODEL=1` 和主动确认。浏览器的坏例诊断和制作任务仅允许本机推理，输出提案由人采纳或修改。模型轨迹写到数据库同目录的 `model-traces/`。API 响应显示提案、确定性检查标记、资源记录与运行 ID。任务取消在步骤间生效，超时请求保留痕迹并停止自动重发。

外部 OpenAI-compatible 地址由盲包 CLI 使用，另需 `SAMPLECRAFT_ALLOW_EXTERNAL_MODEL=1`、模型密钥环境变量、冻结证据及显式费用和传输授权。当前未运行任何实际模型。 [S3 命令与门槛](../experiments/routing_pilot/README.md#s3-开发集执行器)

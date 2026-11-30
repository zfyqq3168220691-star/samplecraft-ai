# S2 坏例分流与定向生产规划

本工具包离线校验、冻结、导出和评分。目标是用同一批静态图文坏例比较人工、普通 VLM 和优化固定流程的分流与生产建议。现有工作台、SQLite 业务结构和左右分类评分器独立保留。旧 jobs.py 的 template 只生成四字段生产简报。

当前为 **S2_PREPARED_DATA_NOT_READY**。第一次录入请从 [真实案例采集指南](DATA_COLLECTION_GUIDE.md) 开始。实际测试见 [VERIFICATION.json](VERIFICATION.json)。

## 数据与金标准

- `real_model_failure` 来自可核对的目标模型运行。保留原图、原问题、原样输出、来源、许可、模型名称、版本和原始运行引用。由人查阅原图及原始记录后确认事实、分流、理由和处理要求。缺实际失败或来源依据的记录先留在收集表。
- `synthetic_control` 是有明确可查事实的原创或授权控制案例。模型名、版本和运行引用都为 null，输出文字为实验构造。四个原创开发控制覆盖左右反转、错误参考答案、遮挡、图像未传入的模拟链路记录。
- `test_fixture` 只在自动测试的临时目录生成，须显式启用 `--profile fixture`。它与 pilot 数据、实际预测封套和外部导出互斥。

试点最低门槛为 12 条真实开发记录和 4 条真实独立保留记录。合成控制以及测试夹具不计入。这是试点准入数量，样本量仍不足以外推。当前没有符合本轮契约的真实目标模型坏例和独立保留集。 [材料盘点](DATA_AUDIT.md)

录入时用 [案例收集表](templates/case_intake.csv)。`collect build` 按 [case_schema.json](case_schema.json) 转成标准输入，空白的可空字段保留为 null，原图 SHA-256 自动计算。图片用单帧 PNG、JPEG 或 WebP。程序核对原文件哈希、家族和登记关系。未登记的近重复由人逐项核查并记录。就绪还需要逐条原始证据核查、人工家族复核、划分记录和保留集保管记录。冻结凭据同时绑定原始运行文件及四份复核表的哈希。

**verified 表示参考答案已经经过独立证据核实，不表示参考答案一定正确。** unverified 表示参考答案尚未获得充分核实。原文保存在 `reference_answer`，已独立确认的图中事实放在 `accepted_fact` 并保留 `fact_basis`。未确认内容放在 `unconfirmed_content`。WAIT 可以没有确定答案，仍要记录看不清或缺证的依据。REFER 使用可核对的请求、模型配置或评测链路证据。

金标准用 [gold_schema.json](gold_schema.json)，物理上放在 `private/`。真实记录只接受 `human_confirmed`，合成控制接受 `control_authored` 或 `human_confirmed`，测试夹具只接受 `fixture_only`。仅 PRODUCE 有计划验收标准。保留集在提示与策略冻结前不参与开发。

## 执行协议

| 组 | 执行方式 | 输出与约束 |
|---|---|---|
| A `manual` | 人工看盲包，依次核对原图、回答、参考答案、已确认事实及依据，用 [人工基线表](templates/manual_baseline.csv) | 在看见 B/C 输出前开始，完成人工分流、原因、动作和生产计划。封存 CSV 和转换后的 JSON 以及哈希。记录开始与结束时间、有效处理时间和修改。 |
| B `ordinary_vlm` | [单次 VLM 提示](prompts/ordinary_vlm_v1.md) | 一次真实模型调用，原图及与 A 相同的业务字段。直接输出结构化方案，无工具、循环或补跑。 |
| C `fixed_pipeline` | [两阶段固定流程](prompts/fixed_pipeline_v1.md) | 先提取图像证据，再用同一图片、原始资料及阶段一输出制定方案。最后离线校验结构、证据和素材权限。最多两次模型调用，无动态工具选择。保留被校验拦截的原始结果和拦截原因。 |

三组使用同一份导出包。B/C 提前固定同一模型及版本、输入和输出总 Token 上限。C 在两个阶段间预分配上限，累加两次调用的实际用量。原始模型答复、阶段输出和校验结果保存在本机。预测文件按 [prediction_schema.json](prediction_schema.json) 组织。其 `input_sha256` 对应冻结输入，`split` 对应评测集合，`prompt_version` 记录具体提示版本。人工封套用 null 模型和预算，模型调用为 0。

记录实际调用次数、耗时、Token 与可核实的账单。使用量和费用未知时写 `UNKNOWN`。只有可核对的账单条目才填写费用、货币和账单引用。单独记录传输失败或无结构化结果，保留原始返回。实际发生调用而无可评分预测时，保留调用日志并单独汇总消耗。评分报告的已知资源合计只覆盖随预测提交的记录。

人工指标包括 `handling_seconds`、`edits`、`overturned_ai_decisions`、`invalid_produced`、`reworks`。耗时为主动处理秒数，修改次数为保存的实质修订次数，推翻指人工改变已出现的 AI 分流，无效生产数和返工数据来自实际任务记录。未发生且可明确核为零时填 0，未观察时写 UNKNOWN。

## S3 开发集执行器

当前真实 S3 为 `BLOCKED`，正式数据为 dev 0/12、holdout 0/4。本轮只通过本机 Mock 验证传图、B/C 调用顺序、输出、失败记录及续跑。之后获得新的真实运行授权且保管人出具 `DATA_READY` 时，再按 `execute.py --help` 操作。命令样式如下，输出目录和配置均留在本机。

```powershell
python -B -X utf8 -m experiments.routing_pilot.execute prepare --cases <inputs/cases.json> --freeze <private/freeze.json> --out <.local/独立开发集盲包>
python -B -X utf8 -m experiments.routing_pilot.execute run --pack <开发集盲包> --provider <本机配置JSON> --out <.local/独立运行目录> --confirm CONFIRM_LIVE_MODEL
```

- `prepare` 核对冻结输入、12/4、原始证据和人工复核记录后，仅生成 `dev` 盲包。外部供应商另要求 `prepare --external`，对每个素材单独检查传输许可；适配层还有独立真实和外部开关与费用上限。合成控制可以用本机处理，不能使用外部传输通行证，除非具有程序规定的外部证据与授权。`--fixture` 仅接受测试夹具并且只允许本机 Mock。
- `run` 仅接收盲包、模型配置、独立提示文件和输出目录。运行目录记录盲包哈希、实际提示哈希、模型版本与共用预算。B 最多一条请求，C 最多两条请求，S3 关闭自动重试。添加 `CANCEL` 可阻止后续请求，移除后只继续未曾开始的题。两组包含同一冻结 ID；失败结果在独立评分中仍进入分母。
- 单题一旦留有执行目录，失败、网络结果不确定和未完成都保留，续跑不重发。`ordinary_vlm.json` 和 `fixed_pipeline.json` 是当前可用于评分的派生预测。手工 A 仍用已预冻结的 CSV 记录，按下文转换。`summary.json` 统计实际调用、失败、已知/未知资源。Mock 输出使用 `record_kind=fixture`，无法进入正式评分。
- S2.3 同一执行器支持 `prepare --split holdout --freeze <freeze.json> --protocol-dir <协议目录> --release <holdout_release.json>`。`run` 同时提供三份凭据。`plan.json` 需锁定实际 `provider_sha256`，计算方式为 `execute.provider_fingerprint(ai.Provider.load(配置路径))`。实际 `ordinary_vlm.md`、`fixed_pipeline.md`、预算、模型和 Provider 指纹必须匹配；释放锚点外另存已授权盲包内容摘要。执行器不接收金标准。原 `score` 仍为独立评分入口。

### S2.3 从图片开始采集

`acquire import` 读取带逐图许可的本地清单；自动查验格式、SHA-256、重复和轻量感知哈希。`acquire partition` 先留出保留候选，同一疑似家族不得跨组。`human_review serve` 分离 dev 与保留人入口，人工检查来源、写中性问题、随后可回看原始回答。`acquire freeze` 锁题，`acquire run` 以单独登记的 Target Model 跑题，调用次数和批次费用先预留。`human_review export` 将完全复核的实际模型错误转为原有六表，复用 `collect` 与 12/4 准入。具体操作见 [集中验收](../../docs/NEXT_MANUAL_ACCEPTANCE.md)。

## 评分

- 正式评分要求 pilot 数据为 `DATA_READY`。主指标仅计算 `real_model_failure`。合成控制在独立区块展示分母和结果。夹具输出标记 `FIXTURE_ONLY`。不就绪的 pilot 不生成对照结论。
- holdout 的正式导出与评分需要冻结协议和保管人释放凭据。协议锁定实际提示内容、模型版本、预算和运行协议，评分会检查结果配置是否一致。释放后调整策略需另建实验版本并使用未见过的保留集。能直接打开本机源文件的人员仍可绕过 CLI。
- 三组使用同一冻结 case_id 分母。漏题记缺失，非法枚举和重复题记无效，额外 ID 单列。报告每种分流的精确率和召回、总体准确率与配对新增及退化。没有对应分母时指标为 null。
- 自动识别无充分事实却补生产、未核实参考答案却改标、应改标或转交却补产。期待直接处理的案例被无期限搁置也计为严重项。金标准预先定义了 `wait_sla_hours` 时，超过时限亦计入。严重案例按题计一次，同时列出全部触发原因。
- 生产计划只针对金标准为 PRODUCE 的题。隐藏组名并打乱顺序后，由人看原图及冻结要求分别评分。五项量表每项 0、1、2，分别是 `target_error`（目标错误准确）、`single_variable`（只改变目标变量）、`valid_contrast`（形成有效对照）、`fact_preservation`（保留其他事实）、`coverage_and_stop`（覆盖和停止条件可执行）。0 表示缺失或错误，1 表示部分达成且需修改，2 表示完整达成。满分 10。缺少合法计划计 0，有计划而未经人工评分则记待评。根因合理性可按同一批证据人工复核。评分器对自由文本无语义判分。
- 人工量表文件为 `{schema_version, input_sha256, split, ratings}`。每行含 `group`、`case_id`、`rater` 及以五项量表名为键的 `scores`。人工组与评分者为同一人时记录可识别风险。LLM 可帮助整理原始记录，最终值来自人工。

## 运行命令

从仓库根目录运行。真实资料、冻结凭据和所有输出放在已被 Git 忽略的 `.local/experiments/routing_pilot/` 下。各命令均为离线文件操作。

```powershell
$p = ".local/experiments/routing_pilot/controls-s21"
python -B -X utf8 -m experiments.routing_pilot.controls --dest $p
python -B -X utf8 -m experiments.routing_pilot.validate check --cases "$p/inputs/cases.json" --gold "$p/private/gold.json"
$sha = (Get-FileHash -LiteralPath "$p/inputs/cases.json" -Algorithm SHA256).Hash.ToLowerInvariant()
python -B -X utf8 -m experiments.routing_pilot.validate export --cases "$p/inputs/cases.json" --input-sha256 $sha --split dev --dest "$p/blind-dev"
```

控制例命令已生成私有冻结凭据，其 `DATA_NOT_READY` 表示没有真实材料。补齐后把 `$p` 指向新的真实试验目录。示例中的路径应指向准备完毕的文件。

```powershell
python -B -X utf8 -m experiments.routing_pilot.validate freeze --cases "$p/inputs/cases.json" --gold "$p/private/gold.json" --dest "$p/private/freeze.json"
$sha = (Get-FileHash -LiteralPath "$p/inputs/cases.json" -Algorithm SHA256).Hash.ToLowerInvariant()
python -B -X utf8 -m experiments.routing_pilot.manual_csv --csv "$p/private/manual.csv" --input-sha256 $sha --split dev --dest "$p/private/manual.json"
python -B -X utf8 -m experiments.routing_pilot.score --cases "$p/inputs/cases.json" --gold "$p/private/gold.json" --freeze "$p/private/freeze.json" --split dev --manual "$p/private/manual.json" --ordinary-vlm "$p/private/ordinary-vlm.json" --fixed-pipeline "$p/private/fixed-pipeline.json" --ratings "$p/private/ratings.json" --dest "$p/private/scores-dev.json"
python -B -X utf8 tools/test_all.py
```

导出不接收金标准路径和内容。普通 dev 导出读取输入清单与原图。外部导出另核对权限与来源记录，holdout 另核对释放凭据和协议锁。盲包只含允许的业务字段和去掉容器元数据的图像像素。保留导出包 SHA-256。脚本不会发送网络请求。自由文本或图片可见内容若包含人为贴上的标签，需导出前人工发现。模型运行时只交付盲包。

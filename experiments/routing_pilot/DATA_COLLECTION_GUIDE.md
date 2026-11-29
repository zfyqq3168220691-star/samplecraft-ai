# 从第一条真实案例开始

此流程使用本机表格与命令。当前阶段可以开始收集，尚未获得真实案例。最低门槛为 **12 条真实 dev 和 4 条真实 holdout**。合成控制与测试夹具不计入。已初始化的本机目录不进入 Git。

## 1. 初始化

```powershell
Set-Location D:/axm2/samplecraft-ai
$p = ".local/experiments/routing_pilot/real-v1"
python -B -X utf8 -m experiments.routing_pilot.collect init --root $p
```

看到 `COLLECTION_INITIALIZED` 即可。重复执行保留已填写的文件。此时只有空白表和目录，运行 build 会提示「尚无案例」。表格保存为 CSV UTF-8，保留原表头。

## 2. 找到和记录一条真实失败

1. 从有权限的既有记录找原图和某次真实模型输出。选视觉关系判断、对象指代、遮挡或参考答案冲突的案例。先核对输出来自那一次实际运行。有截图或日志时保存原文件，能导出的原始记录优先。只存证据需要的内容，保留完整回答及能核实模型、输入和请求的必要字段。
2. 把单帧 PNG、JPEG 或 WebP 原图存入 `inputs/images/`。把原始请求、返回或可核对的日志存入 `private/raw/`。原图如需另做裁切或转码，保留源图并登记亲缘关系。
3. 在 `inputs/case_intake.csv` 填一行。用中性 case_id，例如 `SC-0001`。图片路径填 `images/原文件.png`，SHA-256 可留空自动计算。来源填 `real_model_failure`，照录来源、许可、模型名、实际版本或部署快照、原问题、原回答及运行引用。请求配置、附件信息和影响结果的上下文填 `run_context`。查不到版本或原始记录时保留为待补件。人工改写出来的回答不能作为真实模型输出。
4. 在 `private/review_records/evidence.csv` 写同一个 case_id，`run_path` 填相对于 `private/raw` 的路径。记录授权依据、核查人、含时区的核查时间和两个 yes，分别表示核对过原运行和素材权利。可先填 `authorization=local_only`。只有能查到外部模型传输许可才填 `external_allowed`，并记录 `external_permission_reference`。外部导出程序只核对材料记录，调用模型还需另行确认。

## 3. 核实事实并归类

**verified 表示参考答案已经经过独立证据核实，不表示参考答案一定正确。** unverified 表示参考答案尚未获得充分核实。先原样抄写参考答案，另写你从图片或记录独立确认的事实、可定位的依据和未确认内容。拿不准的事实留空，不能从模型输出倒推。

| 去向 | 人工怎么判断 |
|---|---|
| PRODUCE | 参考答案与可靠事实相符、模型答错、能制作针对该错误的有效对照。 |
| CORRECT | 独立证据支持原参考答案有误。保留原文与纠正事实，说明如何修。 |
| WAIT | 事实、视角、规范或证据不足。写明缺什么和补齐后怎么复核。 |
| REFER | 有证据显示请求、模型配置或评测链路存在问题。附上排查线索与应接手的负责人类别。 |

在 `private/gold_review.csv` 填同一 case_id、分流、根因、原因、必要动作、严重程度、真实核查人，以及 `human_confirmed`。只有 PRODUCE 填生产验收条件，一行一项，支持 CSV 引号包裹的多行单元格。复核尚未完成时保留原材料，等证据齐全再转正式输入。独立证据核查可由本人完成，记录由同一人采集和核查的限制。未确认的真实案例不能冻结。

## 4. 归家族、划分、封存

- 对照原图、裁切、旋转、镜像、缩放、近重复与同源连拍。相关图片沿用同一个 `image_family_id`，已知衍生源哈希填 JSON 数组，例 `["…"]`，未知或无衍生可留空。跨集合只分配完全不同的家族。
- 在 `families.csv` 逐案记 family_id、复核人、时间、三个 yes 与判断依据。核查包含字节重复、裁切等变换及全批近重复。程序能发现已登记的重复与亲缘，未登记的视觉近重复由人核查。
- 在 `splits.csv` 逐案写 dev 或 holdout、划分人、时间和理由。优先在调整提示之前划分。保留集在锁定正式协议前不进入开发资料或提示词。由保管人在 `custody.csv` 记录保管人、封存时间、存放位置、谁能访问及 `unused_for_tuning=yes`。单人执行时可由本人保管，使用时只给模型开发准备 dev 盲包。保留集人工标注是数据准备，后续不得根据这些题调参。
- 所有时间用带时区的 ISO 8601 格式，例如 PowerShell 的 `Get-Date -Format o`。按实际时间填写，不从文件时间推断。

## 5. 生成标准数据并核对结果

```powershell
python -B -X utf8 -m experiments.routing_pilot.collect build --root $p
python -B -X utf8 -m experiments.routing_pilot.validate check --cases "$p/inputs/cases.json" --gold "$p/private/gold.json"
```

第一条正确录入后，预期 `COLLECTION_BUILT`、`cases=1`、`DATA_NOT_READY`。构建自动核对路径、格式、SHA-256、重复 case_id、重复图片及字段。缺少字段时显示文件、行和原因。未完成的复核项显示在报告中。正式冻结要求至少 12/4、完整原始证据和权利记录、人工金标准、家族复核、独立划分及保管。只有 check 显示 `DATA_READY` 后执行：

```powershell
python -B -X utf8 -m experiments.routing_pilot.validate freeze --cases "$p/inputs/cases.json" --gold "$p/private/gold.json" --dest "$p/private/freeze.json"
$sha = (Get-FileHash -LiteralPath "$p/inputs/cases.json" -Algorithm SHA256).Hash.ToLowerInvariant()
python -B -X utf8 -m experiments.routing_pilot.validate export --cases "$p/inputs/cases.json" --input-sha256 $sha --split dev --dest "$p/blind-dev"
```

冻结后如需修改数据，另建版本。实际运行 B/C 前，根据使用环境确认模型和费用。授权外部传输时在同一导出命令追加 `--external` 并选择新输出目录。导出过程会拦住缺少授权的案例，未发出网络请求。把 dev 盲包单独传给相应操作者。达到 `DATA_READY` 且实际推理权限明确后，才可以进入 S3。

## 6. S3 之后释放保留集

开发选择已冻结后，准备 `private/protocol/plan.json`，填 `experiment_id`、`model`、`model_version`、`budget`（每题总 `input_tokens` 和 `output_tokens`）及 `prompt_versions`（`manual`、`ordinary_vlm`、`fixed_pipeline` 三个键）。同目录保存实际使用的 `ordinary_vlm.md`、`fixed_pipeline.md`，以及写明执行条件、人工组步骤、截止点和评测规则的 `protocol.md`。

```powershell
$protocol = "$p/private/protocol"
python -B -X utf8 -m experiments.routing_pilot.holdout lock --protocol-dir $protocol
python -B -X utf8 -m experiments.routing_pilot.holdout release --cases "$p/inputs/cases.json" --gold "$p/private/gold.json" --freeze "$p/private/freeze.json" --protocol-dir $protocol --dest "$p/private/holdout_release.json" --by "<custody.csv 中的保管人>" --confirm RELEASE_HOLDOUT
python -B -X utf8 -m experiments.routing_pilot.validate export --cases "$p/inputs/cases.json" --input-sha256 $sha --split holdout --dest "$p/blind-holdout" --protocol-dir $protocol --release "$p/private/holdout_release.json"
```

正式 holdout 评分也传 `--protocol-dir` 和 `--release`。导出会检查释放凭据、输入、图片与协议，释放和评分还会重新核对冻结的金标准与原始证据。流程门禁适用于命令，拥有本地文件访问权的人仍能直接读取。曾经用保留集调过参的策略必须另编实验版本，并换一批从未用于开发的保留集。

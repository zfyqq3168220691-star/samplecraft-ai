# SampleCraft AI 下课后集中验收

**可以一次完成**的工作是四岗位体验、开发候选的图片检查、选择中性问题和授权少量本机 Target Model 请求。**需要真实回答后**才能确认真实坏例、导出六表与冻结数据。独立 Decision Model 对照在 `DATA_READY` 后另行授权。

## A. 四岗位产品体验

最新一轮请优先使用 [完整业务体验数据与六账号](DEMO_DATA.md)，本机新版入口为 http://127.0.0.1:8046/ 。下方 s23-demo 命令和步骤保留为历史空白演示流程；不要重置旧试用库。除四业务流程外，本轮应额外确认运营无成员管理、项目管理员无默认业务数据、平台管理员独立，以及左下角昵称头像菜单。真实模型与图片准入仍按 B–E 单独验收。

最新界面按数据运营负责人、数据标注专员、数据质检专员和按需模型评测组织，四个账号代表权限分工。岗位入口及模块名称见 [导航说明](ROLE_NAVIGATION.md)。

首次创建独立测试库。重复试用时沿用已有库或使用新目录。

```powershell
Set-Location D:/axm2/samplecraft-ai
python -B -X utf8 -m samplecraft.admin --db .local/s23-demo/workspace.sqlite3 demo --confirm SYNTHETIC_DEMO
python -B -X utf8 -m samplecraft.start --db .local/s23-demo/workspace.sqlite3 --port 8044
```

| 账号 | 这一轮做什么 | 预期 |
|---|---|---|
| `demo-operations` | 打开「坏例分流 → 体验示例」。分流「参照物选错」为补生产，另一组转交。在「生产派工」设置覆盖数 2，批准计划并分派，标注人和质检人分别指定 | 两条真实派工记录出现在不同账号工作台；尚无法发布 |
| `demo-production` | 接收两条任务，填写正例、反例及图中依据并提交。返工时只改被指定字段 | 两条进入待审核；返工保留原版本 |
| `demo-qa` | 退回一条的反例字段；收到新版本后审核并完成两条 | 退回原因与审核人可查，通过后支持批次发布 |
| `demo-operations` | 核对批次覆盖，冻结、发布，移交给 `demo-model` | ZIP 中两个版本可追溯；模型账号看到任务 |
| `demo-model` | 登记「合成演示」评价，导入离线示例报告，经人工复核记录「不采纳」 | 页面显示两题分母；合成数据无法正式采纳 |

访问 [工作台](http://127.0.0.1:8044/)，初始测试密码来自终端。合成评价文件和命令见 [协作演示](COLLABORATION.md#生成合成评价报告)。真实外部报告须在成绩可见前冻结范围、题目 ID、最少有效样本、净增和退化/缺失标准，并由独立运营账号核对来源。

## B. 图片候选人工检查

```powershell
$routingLocal = '.local/experiments/routing_pilot'
$candidateRoot = "$routingLocal/s23-candidates"
python -B -X utf8 -m experiments.routing_pilot.human_review serve --root $candidateRoot --split dev --port 8051
```

使用命令实际输出的带私密片段链接。入口显示原图、候选草稿、许可、署名、原件哈希、缺项和近重复提示。优先选 6–8 张不同家族的开发图片。逐条检查是否有两件可唯一指代的物体、从观察者视角能否比较，以及是否存在遮挡、私人信息或图片许可疑点。确认后写中性问题，使用「批准此问题运行」并保存。无来源标签可先留空，仍可运行，答案之后人工核查。离散标签只有在预先有可靠来源时才填写 `left/right/unknown/yes/no`。审核页“上一条/下一条”会保存更改的草稿。

保留候选由保管人从 `--split holdout --custodian` 独立入口检查，使用另一端口和单独的运行输出；普通开发入口看不到这些素材。家族提示为辅助，需人核查裁切、镜像、原拍摄序列和可疑近重复。候选详情见 [素材筛选报告](S23_PUBLIC_CANDIDATES.md)。

## C. 单独确认真实 Target Model 运行

先明确同意「本机 Qwen3-VL-2B-Instruct Q4_K_M，最多 6–8 次，仅已核准 dev 图片，API 预算 0，允许启动本机推理端点」。已有权重和模型投影文件可复用。核对已启动端点的实际模型 ID 和快照，将服务端配置放在 `.local`，使用 `name/base_url/model/version/mode` 等字段。`base_url` 使用 `http://127.0.0.1:<端口>/v1`，`mode` 为 `live`，`max_retries=0`。模型不开启自动外传。 [环境及预算](S23_MODEL_READINESS.md) · [Provider 字段](COLLABORATION.md#模型适配与追踪)

批准问题后运行冻结。此动作封存该集合所选题目、顺序、图片哈希与参考来源。可先冻结全部人工核准题，再只授权 8 次；其余题留在预算阻断分母。获得后续授权才用同一目录、同一 Provider 和 `--extend-budget` 提高**累计**上限，仅继续尚未尝试的题。得到首次授权后再运行下方最后两行。

```powershell
$routingLocal = '.local/experiments/routing_pilot'
$candidateRoot = "$routingLocal/s23-candidates"
python -B -X utf8 -m experiments.routing_pilot.acquire freeze --root $candidateRoot --split dev --out "$routingLocal/s23-target-dev.json"
$env:SAMPLECRAFT_ENABLE_LIVE_MODEL = '1'
python -B -X utf8 -m experiments.routing_pilot.acquire run --root $candidateRoot --questions "$routingLocal/s23-target-dev.json" --out "$routingLocal/s23-target-dev-run" --provider '.local/s23-target-provider.json' --max-calls 8 --max-cost-micros 0 --confirm CONFIRM_LIVE_MODEL
```

正常答复、疑似错答和失败请求均留存。同一目录续跑跳过已尝试或状态不明的请求。中断时若遗留 `RUNNING` 锁，由操作者先确认进程已停止再移除锁；保留每题记录目录。

## D. 真实坏例确认与导出

返回 B 的审核入口，另加 `--run "$routingLocal/s23-target-dev-run"`。实际查看原始图文与请求记录，确认模型错误、参考答案是否核实，写认可事实、可见依据、四类分流及后续动作。补生产须给验收标准。对正确答复、接口失败、问题歧义或缺授权的案例保留原记录，不勾选「可归档的真实模型失败」。

保留候选同法独立运行和审核，路径分别使用 `s23-target-holdout.json`、`s23-target-holdout-run`。两集合足量并完成核验后，由保管人用 `human_review export --root $candidateRoot --out "$routingLocal/real-s23" --dev-run "$routingLocal/s23-target-dev-run" --holdout-run "$routingLocal/s23-target-holdout-run" --by <保管人> --confirm EXPORT_REVIEWED_CASES` 一次写入兼容六张表，并运行原有 `collect.build`。之后通过 `validate freeze --cases <inputs/cases.json> --gold <private/gold.json> --dest <private/freeze.json>` 验证准入。成功须同时有真实 dev ≥12、独立 holdout ≥4、完整签核与无跨家族冲突。若未达到门槛，状态保留 `DATA_NOT_READY`，无需重复手工填表。

## E. S3 独立 A/B/C

1. 在访问结果前冻结适用范围、严重错误判据、四类分流正确率、计划量表与人工复核、缺失分母、耗时及 Token。小样本的门槛由本次假设和风险设定，新增 `min_valid` 等字段不给统一统计学默认值。出现素材证明缺项、严重错误或对照组配置不一致，保留结果并停止正式采纳。该步骤只需人工确认规则，分母与配对结果由程序计算。
2. `execute prepare --cases <inputs/cases.json> --freeze <private/freeze.json> --out <dev盲包>`。A 组按同一输入填写实际人工时间、决定和计划。使用 [人工模板](../experiments/routing_pilot/templates/manual_baseline.csv)，由 `manual_csv --csv <填写后的CSV> --input-sha256 <冻结摘要> --split dev --dest <manual.json>` 转换。先完成 A 再查看 B/C。
3. Decision Model 独立授权后，用 `execute run --pack <dev盲包> --provider <Decision配置> --out <独立结果目录> --confirm CONFIRM_LIVE_MODEL` 运行。B 一次直答，C 两步固定流程，共用输入与 Token 上限。现有 `score` 合并三组 JSON 并结合金标准独立评分。具体参数见 [实验协议](../experiments/routing_pilot/README.md)。
4. Holdout 在 S3 完成后由保管人冻结协议、Provider 摘要与实际提示文件，主动释放，单独授权运行。开发账号继续用 dev 盲包；保留答案由保管人独立评分。当前阶段无需执行此步。

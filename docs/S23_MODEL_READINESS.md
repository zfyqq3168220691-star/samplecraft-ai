# S2.3 模型环境与授权准备

核对日期为 2026-11-30。检查只读取模型索引、版本、端口状态、模型文件摘要、显存和凭据是否存在。真实推理、外传、付费请求均为 0，真实模型效果为 `NOT_RUN`。

| 检查 | 实际证据 | 判断 |
|---|---|---|
| 本机资源 | RTX 4060 Laptop GPU，8188 MiB 显存，约 31.7 GiB RAM | 适合先试已有 2B 量化视觉模型，速度和图像精度需实测 |
| LM Studio | 已运行应用 0.4.13.0，`lms server status` 报服务未运行，`127.0.0.1:1234` 无监听 | 有运行时，模型端点尚未就绪 |
| LM Studio 模型索引 | `openai/gpt-oss-20b@mxfp4` 的 `vision=false`。另有 `nomic-embed-text-v1.5` 文字嵌入 | 当前索引无原生视觉模型，无法直接担任 Target Model |
| 已有视觉权重 | `D:/axm2/ip-studio-ops-phase0/weights/`，见下表。旧项目曾通过 CUDA 版 `llama-server` 用 OpenAI-compatible 接口加载，SampleCraft 本轮未启动它 | 本地优先候选为 Qwen3-VL-2B-Instruct Q4_K_M。需要启动已有运行时并用授权的开发图片进行小批测试 |
| 凭据与防护 | `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY`、`OPENAI_API_KEY` 在进程中已设置。`SAMPLECRAFT_MODEL_CONFIG_PATH`、`SAMPLECRAFT_LOCAL_MODEL` 以及 live/external 开关均未设置 | 实际密钥可用性 `UNKNOWN`。未打印值、未访问网络模型端点 |

| 已有文件 | SHA-256 |
|---|---|
| `Qwen3-VL-2B-Instruct-Q4_K_M.gguf`，1,107,409,856 字节 | `c58d0e9dabbd77b4e78f3b5e8bf761ed2e2dd5a491bd68558c426ea57a306c33` |
| `mmproj-Qwen3-VL-2B-Instruct-F16.gguf`，819,394,752 字节 | `2a57153fe566cca74616c71494b8e950549cc0a93fb6114ff8864dc20ed36d87` |

已核对的历史模型仓库提交为 `638b17f2fb5077ba9bf55aec35261b6371c0587d`。正式配置建议 `version` 同时记录仓库提交和 GGUF 量化。LM Studio 和旧 llama-server 的接口都属于 `/v1/chat/completions`，适配器以 `image_url` 传 base64；具体本机模型 ID、加载成功、图片解析、JSON 服从度需另测。 [Qwen 官方模型卡](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) · [GGUF 权重](https://huggingface.co/lmstudio-community/Qwen3-VL-2B-Instruct-GGUF/tree/638b17f2fb5077ba9bf55aec35261b6371c0587d) · [LM Studio 接口](https://lmstudio.ai/docs/developer/openai-compat)

本机已准备 `.local/s23-target-provider.json`，它是未启用的本机配置草案。现有 `llama-server.exe` 配入同目录的 CUDA 动态库后，`--version` 返回 `33aeb17`，`--help` 确认权重投影和模型别名参数。加载模型及实际 JSON 服从度仍待授权。在获得本机启动和推理授权后，可在独立终端执行以下命令；`PATH` 的改动只作用于该终端进程。

```powershell
$modelBackend = Join-Path $env:USERPROFILE '.lmstudio/extensions/backends'
$env:Path = (Join-Path $modelBackend 'vendor/win-llama-cuda12-vendor-v2') + ';' + $env:Path
$modelServer = Join-Path $modelBackend 'llama.cpp-win-x86_64-nvidia-cuda12-avx2-2.83.0/llama-server.exe'
$modelWeights = 'D:/axm2/ip-studio-ops-phase0/weights'
& $modelServer --model "$modelWeights/Qwen3-VL-2B-Instruct-Q4_K_M.gguf" --mmproj "$modelWeights/mmproj-Qwen3-VL-2B-Instruct-F16.gguf" --host 127.0.0.1 --port 8386 --alias samplecraft-qwen-vl-2b --ctx-size 8192 --n-gpu-layers 99 --parallel 1 --jinja --no-webui --no-context-shift --image-min-tokens 1024
```

## 两项独立授权

1. **Target Model 采集。** 建议先授权本地 6–8 张人工确认的 dev 图片，每题一次。需要更多覆盖再确认总数，整批最多一题一请求，运行命令须填写 `--max-calls`、`--max-cost-micros`，本机模型配置为 `mode=live`，显式发送 `CONFIRM_LIVE_MODEL`，进程内设置 `SAMPLECRAFT_ENABLE_LIVE_MODEL=1`。本地模型 API 预算 0，耗时、电力和效果 `UNKNOWN`。有效坏例比例未知，候选数量不能预测能否达到 12/4。
2. **Decision Model 实验。** 达到真实 12/4 并冻结后另行授权。若正式 dev 恰为 12 条，A 组无模型调用，B 最多 12、C 最多 24；若包含额外合格记录，最多 `3 × dev 盲包案例数`。正式 holdout 另获保管人释放和模型调用授权；恰为 4 题时 B/C 共最多 12。预算按各组输入、输出上限、图片 Token 估算和本地/外部供应商区分。

外部备选为官方 `deepseek-flash`，供应商当前标记 `DeepSeek-V4.1-Flash-1017`，别名未来可能更新。当前候选全部只登记本机处理，任何外部使用需另核对素材权利及传输许可、供应商模型和数据条款、预算、真实调用开关和 `SAMPLECRAFT_ALLOW_EXTERNAL_MODEL=1`。按公开峰时无缓存输入 $0.30/百万、输出 $1.20/百万估算，30 次、每次预留 4,000 输入（含图）和 512 输出时约 **$0.0544**。这是预算计算示例，实际账单 `UNKNOWN`；适配器以货币百万分之一的整数费率保守向上取整。 [DeepSeek 官方视觉接口](https://api-docs.deepseek.com/guides/vision/) · [官方价格](https://api-docs.deepseek.com/quick_start/pricing/)

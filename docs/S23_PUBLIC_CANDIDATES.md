# S2.3 公开候选素材

于 2026-11-30 下载并校验 30 张单帧 JPEG，共 12,281,514 字节。图片与逐图清单仅保存在 `D:/axm2/samplecraft-ai/.local/experiments/routing_pilot/s23-candidates/`。每张均记录来源、版本或页面 ID、文件名、SHA-256、许可、作者署名和依据。人工审核状态均为待核实，已批准模型传输为 0。

| 来源 | 可读文件 | 授权证据及使用方式 |
|---|---:|---|
| Wikimedia Commons | 5 | 逐文件页与元数据的署名和 CC BY-SA 许可，4 张 4.0，1 张 3.0。使用时保留逐图署名、许可链接和改动说明，重用受适用的相同方式共享条款约束。部分下载返回 429 后停止重试该路径。 [Commons 素材重用](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia) |
| Open Images validation | 25 | 官方逐图元数据标为 CC BY 2.0，逐条检查摄影师原始 Flickr 文件页的许可控件后，从官方说明的 CVDF 图像地址下载。已失效或无法印证许可的链接留在本机审计记录，未纳入 25 张。标注从验证集的人核查标签及边界框取得。 [官方资料](https://storage.googleapis.com/openimages/web/download_v6.html) · [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) |

- 预留 **20 张开发候选、10 张保留候选**。按图片哈希对家族分组后划分。SHA-256 无完全重复，轻量感知哈希未提示相似对；仍需人确认裁切、镜像和同拍摄序列。普通开发审核入口限开发组。保留组的逐图信息留给保管人。
- 草稿为左右关系 16 张、同类对象指代 8 张、遮挡 6 张。遮挡与多物体提示来自公开 bbox 标注；其余来自对象类别或图库描述。文字草稿只提示要复核什么。正式的观察者视角、参照物及事实仍由人确认。
- 状态属于**候选图**。已形成的人工金标准 0，已验证的 Target Model 错误 0。来源筛选按明确授权和对象标注，逐图可辨识性、隐私及任务适配仍由人检查。

本机 `candidates.json` 和 `preparation_stats.json` 提供可追溯清单及计数。用户操作入口见 [集中验收清单](NEXT_MANUAL_ACCEPTANCE.md#b-图片候选人工检查)。历史材料另见 [8 张图片与 13 份输出盘点](S23_HISTORICAL_AUDIT.json)。

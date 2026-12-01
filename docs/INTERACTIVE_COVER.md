# 可交互产品引导

## 2026-12-02最新：总览操作补齐

三岗位引导总览现支持按状态的Agent批量操作、来源与图片依据展开、处理记录续看，以及真实文件选择预览／草稿导入和CSV/JSON下载；移除标注、质检详情里的重复入口。[完整说明](GUIDE_WORKSPACE_ACTIONS.md)。

## 最新修订：岗位导向

以下为第一版串行导览的历史说明。当前已删除独立岗位区，改为各岗总览和可直接进入的阶段任务，使用sessionStorage v2，不再要求从零走完整条链。[当前方案](ROLE_LED_COVER.md) · [本轮核验](ROLE_LED_COVER_VERIFICATION.json)。

2026-12-01。用户批准将截图式封面升级为可操作的产品导览；没有扩展正式业务流程或调用模型。

入口：[本机引导页](http://127.0.0.1:8064/#welcome)。Ctrl+F5刷新；右上角始终为“进入工作台”。登录后仍使用真实账号权限，导览里的岗位切换不改变身份。

## 访客可以做什么

首屏为占满桌面可用高度的文案与小型工作台。右侧可以直接点击，也可放大体验。下方五个流程环节和四个岗位视角复用同一份案例进度，不是互不关联的按钮演示。

建议体验顺序：

1. 运营确认《生活场景图像描述规范 V1》。
2. 选择原图，命名批次，指定标注和质检负责人并派发。
3. 标注员查看已预填参考稿，保存或修改后确认提交。
4. 质检员查看规范、原图和当前版本，展开预置Agent调查，确认只核对可见部分。首稿的正反描述相同，可按建议驳回。
5. 标注员查看驳回依据，确认采用仅修改对照描述的返修建议，再次提交。
6. 质检员完成新版本的一审、二审；运营冻结交付，下载本地JSON清单。
7. 评测视角核验交付字段与审核齐套，不生成虚构的模型效果分数。

也可以先自行修正参考稿再提交。对于未满足前置条件的步骤，保留阻塞说明和下一步入口；不能跳过一审直接二审、在返修时覆盖保护字段或修改已冻结交付。

## 数据与模型边界

- 这是浏览器内独立导览，不是另一套生产系统。所有状态在单独的`sessionStorage`键`samplecraft-guide-v1`中，刷新可恢复，重新体验只清除此案例进度。
- 公共页仅请求会话状态和同源静态文件，不请求项目、任务、知识库或Agent执行API。未连接业务数据库写入；不会保存或覆盖用户现有工作。
- Agent区域明确标注“预置调查轨迹”。没有隐藏调用、伪造等待时间、模型运行记录或推理成绩。
- 首稿问题是为了讲解审核流程而预置的对照不一致，不是真实目标模型坏例。原图真实，但导览参考事实不是人工确认金标准。
- 验收器仅检查此固定引导案例的字段与已登记形状对照，不能推广为开放图文语义评分器。
- 导出包含`guided_example`、`NOT_RUN`、`preset_walkthrough`与`NOT_HUMAN_CONFIRMED`标识，保留规范、原图来源、版本和实际本地操作历史。

## 图片来源

原图：[Futuro House no. 001, kitchen area, sink, kitchen table](https://commons.wikimedia.org/wiki/File:Futuro_House_no._001,_kitchen_area,_sink,_kitchen_table.jpg)，作者Vikebe，[CC0](https://creativecommons.org/publicdomain/zero/1.0/deed.en)。沿用此前已登记、已下载的960×720图片，无本轮外部图片下载。

静态文件`samplecraft/static/guide-scene.jpg`与原素材SHA-256相同：`c122b7227de1d7617a6899ebe46f68fcd56c83b6a3600d2f4505103d0b75f9d8`。图片使用contain完整展示，不裁切或修改证据图像。授权资料原记录：`docs/data/showcase-december-v1.json`。

## 动效与布局

参考用户提供的[旧项目封面](https://rack-boot-nutritional-league.trycloudflare.com/product-v6/)中入场由模糊到清晰、轻位移与浮动的表达方式，没有搬用该项目文件或依赖。

本项目封面使用约0.7秒渐清入场、6秒周期的6px轻浮动；悬停和键盘焦点进入时暂停。下方内容滚入可视区时渐清。手机/粗指针停止持续浮动；`prefers-reduced-motion`下内容直接可见、无浮动。动画与导览样式限定公共入口，不延长正式工作台交互动画。

桌面首屏高度扣除76px页头；窄屏按内容自然排列。默认与Linear保持各自配色，可操作项蓝色，业务状态保留语义色。主题切换不清空导览进度。

## 实现与核验

新增`tour-state.js`（纯状态机）、`tour-ui.js`（可复用本机导览组件）、`tour.css`和许可图片；`entrance.js`接入三个共享进度的展示区域，`team.html`加载资源，`web.py`仅增加静态映射。没有依赖安装或数据库迁移。

精简检查命令：

```powershell
cd D:/axm2/samplecraft-ai
node tests/tour-state.mjs
D:/conda/python.exe -B -X utf8 tools/test_tour.py
```

`tools/test_tour.py`创建独立临时库、关闭模型开关，用现有账号工程夹具执行Edge检查；缺少Edge会明确报告未运行。该命令不依赖本机私有图片或密钥。

实际结果与证据见[本轮核验](INTERACTIVE_COVER_VERIFICATION.json)。未运行全量回归或GitHub CI；未提交或推送Git。导览跑通不构成真实Agent增益、业务价值或独立用户可用性结论。

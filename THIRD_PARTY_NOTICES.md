# 第三方来源与许可

项目原创代码及文档使用根目录的MIT许可证。第三方材料按各自许可使用，MIT不替代这些材料的原始许可。

## 展示照片

`samplecraft/static/release-images/`包含24张来自Wikimedia Commons的CC0照片。逐件保留作者、原始页面、下载地址、许可链接、文件SHA-256及处理记录：

- [图片来源与许可清单](docs/data/RELEASE_IMAGE_SOURCES.json)
- [原始许可响应](docs/data/release-image-provenance/)
- [控制案例清单](docs/data/showcase-december-v1.json)

`samplecraft/static/guide-scene.jpg`与其中`WM-199353258.jpg`为同一文件，作者Vikebe；来源为[Futuro House厨房场景](https://commons.wikimedia.org/wiki/File:Futuro_House_no._001,_kitchen_area,_sink,_kitchen_table.jpg)，使用[CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)。项目内的界面截图也可能包含这些照片。

24张原图在不同阶段复用，120条图文记录不代表120张独立照片。参考文本、工作进度、审核及Agent回放为项目制作的控制案例，不是原作者提供的标签、真实企业记录或人工金标准。

## 界面参考

Linear主题参考[StyleKit的Linear风格规范](https://www.stylekit.top/api/design/linear-style/design.md?locale=zh)，由本项目实现主题适配；具体来源和项目改动记录见[UI_STYLES.md](docs/UI_STYLES.md)。仓库不分发该站完整design.md或第三方字体文件。项目与Linear、StyleKit不存在官方关联。

## 运行依赖与工具

- Python标准库与运行时：[Python许可证](https://docs.python.org/3/license.html)。
- Pillow为声明安装的图片处理依赖，不在仓库中内置：[Pillow许可证](https://github.com/python-pillow/Pillow/blob/main/LICENSE)。
- openpyxl 3.1.5用于Excel文件读写，按其MIT许可证使用，不在仓库中内置：[openpyxl项目与许可](https://openpyxl.readthedocs.io/)。
- Node.js及Microsoft Edge仅用于可选的本地浏览器检查，不随项目分发。
- GitHub Actions组件按各自仓库许可证使用，版本在`.github/workflows/checks.yml`声明。

本项目不分发模型权重、第三方API密钥、客户数据或其他平台的原始标注项目。

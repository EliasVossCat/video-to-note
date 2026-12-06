# 第三方组件与许可证

本仓库**不打包**任何外部二进制或模型，全部由 `scripts/setup.py` 或你手动安装。

> 这里只列许可证；**作者署名与逐项感谢见 [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)**。
下表列出用途、来源和许可证；**以各自仓库的 LICENSE 为准**。

## 核心依赖（setup.py 会装）

| 组件 | 用途 | 许可证 | 来源 |
| --- | --- | --- | --- |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | 本地转写引擎 | MIT | pip |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | 推理后端 | MIT | pip 依赖 |
| [PyAV](https://github.com/PyAV-Org/PyAV) | 解码 mp4/m4a（不依赖系统 ffmpeg） | BSD-3-Clause | pip 依赖 |
| [OpenAI Whisper 模型](https://github.com/openai/whisper) | `turbo` / `base` 权重 | MIT | ModelScope / HF 镜像 |
| [trafilatura](https://github.com/adbar/trafilatura) | 网页正文抽取 | Apache-2.0 | pip |
| [zhconv](https://github.com/gumblex/zhconv) | 繁体 → 简体 | MIT | pip |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | B站/通用取流 | Unlicense | pip |
| [Playwright](https://github.com/microsoft/playwright-python) | 驱动真实浏览器（抖音取流） | Apache-2.0 | pip + `playwright install chromium` |

## 系统工具（需自行安装）

| 工具 | 用途 | 许可证 | 安装 |
| --- | --- | --- | --- |
| [FFmpeg](https://ffmpeg.org/) | 抽帧、切片、合轨 | LGPL-2.1+ / GPL（看构建） | Windows：`winget install Gyan.FFmpeg` |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) | 图片 OCR | Apache-2.0 | [Windows 安装包](https://github.com/UB-Mannheim/tesseract/wiki) |
| [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | `chi_sim` / `eng` 语言包 | Apache-2.0 | `setup.py ocr-langs` 自动下 |

## 可选：现成应用（不随包分发，只给地址）

| 应用 | 用途 | 许可证 | 地址 |
| --- | --- | --- | --- |
| **知乎导出器**（locense/zhihu-exporter-extension） | 把知乎文章导成 Markdown + 图片 | ⚠️ **未声明 LICENSE** | https://github.com/locense/zhihu-exporter-extension/releases |
| **猫抓 cat-catch**（xifangczy/cat-catch） | 网页媒体嗅探 | **GPL-3.0** | https://github.com/xifangczy/cat-catch |
| **云析 YunX-Desktop**（tidain/YunX-Desktop） | 多平台取流/下载 | **AGPL-3.0** | https://github.com/tidain/YunX-Desktop |
| **Bili23 Downloader** | B站视频/字幕导出 | 见仓库 | https://github.com/Bili23-Dev/Bili23-Downloader |
| **DouK-Downloader**（JoeanAmier/TikTokDownloader） | 抖音/TikTok 取流（图集/批量，可选） | **GPL-3.0** | https://github.com/JoeanAmier/TikTokDownloader |
| **Filee**（KnifeLemon/Filee） | 格式转换 + 引擎（ffmpeg/tesseract 来源） | **MIT** | https://github.com/KnifeLemon/Filee |

> 表中 DouK-Downloader 为**未验证**的可选方案：不打包、不并码，仅用户自行安装后通过本机 HTTP 调用。

### 三条许可提醒

1. **知乎导出器没有 LICENSE** → 默认「保留所有权利」。本仓库只给地址，**不再分发**；你自己用可以，别打包给别人。
2. **云析是 AGPL-3.0** → 若你把它**或它的代码**并进自己的分发工具，整个工具必须 AGPL 开源。我们只通过它的本机桥接调用，未复制代码。
3. **猫抓是 GPL-3.0** → 同上，不分发、不改打包；`ingest_catch.py` 只是消费它发出的 URL。

## 依赖的「协议」不涉及版权

- B站 API 的 WBI 签名是公开算法；本项目不实现它（用 yt-dlp）。
- 各平台内容版权归原作者；本项目只做**个人学习/备份**取证，不提供转载能力。

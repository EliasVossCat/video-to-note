# 致谢与出处

这个项目能跑起来，**一大半功劳不是我的**。下面按「用了什么」分类写清楚——如果你发现哪一项漏了，请开 issue，我补。

---

## 一、直接依赖（代码/引擎/模型）

| 项目 | 作者 / 组织 | 许可证 | 我们用它做什么 |
| --- | --- | --- | --- |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | SYSTRAN（Guillaume Klein 等） | MIT | 本地转写引擎 |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | OpenNMT | MIT | 推理后端 |
| [PyAV](https://github.com/PyAV-Org/PyAV) | PyAV 社区 | BSD-3-Clause | 解 mp4/m4a（所以不依赖系统 ffmpeg） |
| [OpenAI Whisper](https://github.com/openai/whisper) | OpenAI | MIT | `turbo` / `base` 模型权重 |
| [trafilatura](https://github.com/adbar/trafilatura) | Adrien Barbaresi | Apache-2.0 | 网页正文抽取 |
| [zhconv](https://github.com/gumblex/zhconv) | gumblex | MIT | 繁体 → 简体 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | yt-dlp 贡献者 | Unlicense | B站/通用音轨与字幕 |
| [Playwright](https://github.com/microsoft/playwright-python) | Microsoft | Apache-2.0 | 驱动真实浏览器取流 |
| [FFmpeg](https://ffmpeg.org/) | FFmpeg 团队 | LGPL/GPL | 抽帧、切片、合轨 |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) / [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | Google / tesseract 社区 | Apache-2.0 | 图片 OCR 与中文语言包 |

---

## 二、协议与格式参考（读了别人源码才写对的）

> 这几项**没有复制任何代码**，只是读源码搞清了协议/格式，然后用 Python 自己实现。但知识来自他们，必须标明。

| 项目 | 作者 | 许可证 | 我们学到了什么 | 落地在哪 |
| --- | --- | --- | --- | --- |
| [YunX-Desktop（云析）](https://github.com/tidain/YunX-Desktop) | tidain（安卓端 CYQawa） | AGPL-3.0 | 本机桥接在 `127.0.0.1:37021–37030`、`GET /ping` 发 token、`POST /video {platform,url,title,pageUrl}` 静默入队 | `submit_yunx.py` / `ingest_yunx.py` |
| [cat-catch（猫抓）](https://github.com/xifangczy/cat-catch) | xifangczy | GPL-3.0 | `send2local*` 配置项、`invokeText` 模板变量（`${url}/${referer}/${cookie}`）、自动推送只在 webRequest 路径 | `ingest_catch.py` |
| [zhihu-exporter-extension（知乎导出器）](https://github.com/locense/zhihu-exporter-extension) | locense | ⚠️ 未声明 LICENSE | 导出物格式：YAML frontmatter（title/author/source/published_at）+ `assets/` 目录结构 | `ingest_zhihu.py` |
| [Bili23-Downloader](https://github.com/Bili23-Dev/Bili23-Downloader) | Bili23-Dev | 见仓库 | B站字幕导出链路（`x/player/wbi/v2` + 字幕类型选择） | `references/platforms.md` 的 B站一节 |
| [Filee](https://github.com/KnifeLemon/Filee) | KnifeLemon | MIT | 引擎目录布局（其自带 ffmpeg/tesseract，`paths.py` 会去那里找现成的） | `paths.py` 的可执行文件探测 |

---

## 三、思路与实测启发（踩坑经验来自别人）

| 来源 | 作者 | 帮到我们什么 |
| --- | --- | --- |
| [douyin-api-bypass](https://github.com/yangyanlu06/douyin-api-bypass) | yangyanlu06 | 证明「分享页 SSR 已空 / detail 接口 403」，唯一稳定解是**真实浏览器截 XHR** |
| [douyin-ai-video-downloader](https://github.com/Awake118/douyin-ai-video-downloader) | Awake118 | 用 CDP 读播放器真实直链的做法 |
| [MisakaNet 的教训记录](https://github.com/Ikalus1988/MisakaNet/blob/main/lessons/contrib/douyin-share-link-defeats-automated-extractors-send-file-not-link.md) | Ikalus1988 | yt-dlp 抖音失败的确切原因（缺 `a_bogus`，喂 cookie 也没用） |
| [Shared Video Transcriber](https://github.com/ZY-ZhichaoYu/shared-video-transcriber) | ZY-ZhichaoYu | 「官方字幕优先 + 本地 ASR 兜底」的整体思路（这个项目的前身） |
| [obsidian-knowledge-os](https://github.com/EliasVossCat/Anything) | 本项目使用者自建 | `evidence.json` 字段与「来源卡」模板的形态 |

---

## 四、工具与数据

- **模型下载**：ModelScope、Hugging Face 镜像（`hf-mirror.com`）、jsDelivr（tessdata）。
- **测试素材**：合成正弦音频、系统 TTS 生成的语音（不涉及任何真实作者作品）。
- **示例内容**：全部虚构，仅演示格式。

---

## 五、特别说明

- 本项目的 `scripts/` 是**独立实现**，没有复制上述任何项目的源码；涉及 GPL/AGPL 的项目只通过**本机接口/导出文件**交互，不打包、不链接其代码。
- 如果你是该列表里的作者，希望调整署名方式或补充链接，开个 issue 即可，我会照办。
- 如果发现我们用错了别人的东西（授权、署名、引用方式），**请直接指出**——这比功能 bug 更该修。

---

**再次感谢以上所有作者。** 开源不是"免费拿"，是"用了要说话"。

# video-to-note

![CI](https://github.com/EliasVossCat/video-to-note/actions/workflows/ci.yml/badge.svg)

把抖音、B 站、知乎导出物、网页和本地音视频整理成可回查的笔记证据包。证据包保留来源、采集方式、字幕时间轴或正文段落，以及覆盖范围。Obsidian 来源卡填写机械字段，并留出作者主张和个人判断的位置。

## 快速开始

需要 Python 3.10 或更高版本。从目录里已有的 SRT、WebVTT 或知乎导出物开始，可以直接生成证据和来源卡。

```bash
python scripts/ingest.py run 字幕.srt --out-dir evidence/demo --card
python scripts/ingest.py verify evidence/demo
python scripts/ingest.py run 知乎导出.zip --card
```

转写和在线采集建议在虚拟环境里安装依赖。激活虚拟环境后执行下列命令。

```bash
python scripts/setup.py deps
python scripts/setup.py model --name base
python scripts/doctor.py
python scripts/ingest.py run 视频.mp4 --card
```

`base` 适合试用和轻量设备。需要比较中文术语或数字识别时，可安装 `turbo`，再用 `--model turbo` 对同一材料转写。转写由 PyAV 解码，抽帧才需要独立安装 FFmpeg。安装 Chromium 可用 `python scripts/setup.py playwright`。OCR 还需要 Tesseract 和语言包，可用 `python scripts/setup.py ocr-langs` 安装语言包。

可使用 `benchmark_asr.py` 对同一批有参考文本的录音比较 base 与 turbo。 [中文评测说明](references/asr-benchmark.md)

## 不同来源怎么取证

| 输入 | 处理方式 |
| --- | --- |
| SRT / VTT | 直接导入。保留毫秒时间和重叠时间轴。用 `--source-url` 关联原作品。 |
| B 站单个视频或分 P | 通过 yt-dlp 查找匹配语言、范围合适的字幕，优先人工字幕，其次平台自动字幕，都不可用时转写音轨。可用 `--force-asr` 直接转写。 |
| 抖音作品 ID、作品链接或分享文本 | 无头浏览器打开短链并核对作品页。页面要求登录、验证或候选媒体不明确时停止，可改用已授权的原片或音轨。可用 Playwright Chromium 或系统 Edge / Chrome。 |
| 知乎 Markdown / 单篇文章 ZIP | 导入正文和所引用的本地图片，可加 `--ocr` 提取图片文字。 |
| Obsidian Web Clipper Markdown | [导入随仓库提供的模板](references/platforms.md#从-obsidian-web-clipper-导入)，保留文章来源和剪藏方式。 |
| 普通网页 | 先直连抽取正文，抽不到正文或图片时尝试 Chromium。可下载同源图片，第三方图片保留链接。 |
| 本地音视频 | 用本地 ASR 转写。工作流会记录实际模型、设备、语言和解码时长。 |

```bash
python scripts/ingest.py run "https://www.bilibili.com/video/BVxxxx?p=2" --card
python scripts/ingest.py run 视频.mp4 --source-url "https://example.com/video" --device cpu --card
python scripts/ingest.py run "https://example.com/article" --card
```

相同输入和选项会复用通过校验的结果。采集与发布分开，发布失败时可用相同命令续跑。默认输出在配置的证据根目录，终端会打印路径。需要重新处理时使用 `--refresh`。发现原网页更新或 Markdown 的引用图片内容改变时，也可使用该选项。来源卡生成后可以手工编辑。

独立脚本 `from_srt.py`、`transcribe.py`、`fetch_web.py`、`ingest_zhihu.py` 仍可单独调用。可选的猫抓、云析和浏览器提交见 [平台手册](references/platforms.md) 和 [排查手册](references/troubleshooting.md)。

## 证据与笔记

- `evidence.json` 保存稳定来源键、证据版本、覆盖状态和引用锚点。带 URL 的 B 站记录按分 P 区分。无 URL 的本地材料用文件 SHA‑256 识别。
- 视频证据包同时输出 `transcript.txt`，统一入口还会写 `transcript.srt`。已知总时长和最后一条字幕的时间分别记录。
- 图文图片使用包内相对路径。OCR 结果附在对应图片上。校验器会检查附件摘要和字幕与 JSON 的一致性。
- 有限的原材料只能支持有限的结论。覆盖待核实、术语待回听和未识别到语音在产物里均有标注。

详细字段见 [证据格式](references/evidence-schema.md)。示例使用虚构内容。 [示例](examples/)

```bash
python scripts/setup.py config --vault "/你的/Obsidian库"
python scripts/to_vault.py --card evidence/demo/来源卡-骨架.md --dir 学习/来源 --dry-run
python scripts/to_vault.py --card evidence/demo/来源卡-骨架.md --dir 学习/来源 --index
```

进库按完整来源键查重，同名文件自动递增后缀。需要更新同一张卡时，指定原文件名和 `--force`。

## 存储与离线模型

配置放在 `~/.video-to-note/config.json`，可用 `VIDEO2NOTE_HOME` 更换目录，详情见 [存储手册](references/storage.md)。

清理限于项目 `incoming/` 和 `raw/` 下已登记、文件未改变、仍有对应证据的原料。统一入口会为成功处理的平台下载自动登记。手工下载物可按 [存储手册](references/storage.md) 登记。归档生成经过校验的 ZIP 副本，原证据目录继续供笔记引用。

```bash
python scripts/storage.py plan --days 7
python scripts/storage.py gc --days 7 --apply
```

[v1.0.0 发行页](https://github.com/EliasVossCat/video-to-note/releases/tag/v1.0.0) 提供约 154 MB 的 base 包和约 1.63 GB 的 turbo 包。解压后将 `--from` 指向含 `SHA256SUMS.txt` 的目录。离线安装会校验清单和模型文件，Python 依赖与系统工具需事先准备。

```bash
python scripts/setup.py offline --from "/路径/解压后的模型包"
python scripts/doctor.py
```

## 开发与使用边界

```bash
python tests/smoke.py
python tests/regression.py
```

CI 在 Windows 和 Ubuntu 的 Python 3.11、3.13 上运行结构与回归测试。Ubuntu 还用 base 模型做本地解码和有声语音识别验证。

**来复查/审阅的**：先看 [REVIEWER-NOTES.md](REVIEWER-NOTES.md)——讲清了哪些通道依赖你机器上的第三方软件或登录态，缺条件时应判 SKIP 而不是 BUG。

请处理公开或已授权的材料。遇到付费墙、验证码或 DRM 时由用户提供可合法使用的材料。浏览器采集只在本机运行，媒体直链中的临时凭据不进入证据包。项目代码使用 MIT 许可证。 [贡献指南](CONTRIBUTING.md) · [依赖和许可证](THIRD-PARTY.md) · [致谢](ACKNOWLEDGEMENTS.md)

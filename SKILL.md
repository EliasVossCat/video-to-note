---
name: video-to-note
description: 把抖音、B 站、知乎导出物、网页、本地音视频或字幕转换为可定位的笔记证据包。用户希望转写、提取内容、生成来源卡或核验证据时使用。
metadata:
  version: 1.0.0
  license: MIT
  homepage: https://github.com/EliasVossCat/video-to-note
---

# 从材料到可核验的来源卡

## 运行

用户已经给出字幕、音视频、Markdown 或 ZIP 时，可直接把文件传入统一入口。用户给出作品链接时，保留指向具体作品或分 P 的地址。

```bash
python scripts/ingest.py run "<输入文件或链接>" --card
python scripts/ingest.py verify "<上一步输出的证据目录>"
```

本地字幕或音视频有对应作品地址时，加 `--source-url "<原作品地址>"`。B 站入口先探测适用平台字幕，再回退到音轨转写。抖音支持原作品链接和短链接，媒体候选不明确时向用户要已授权的原片或音轨。网页优先抽取正文，知乎优先使用用户提供的导出物。

当前**不支持**抖音图集/实况与批量链接；若用户提出，说明这是缺口，可建议其自行安装 DouK-Downloader（GPL-3.0）取媒体后再导入，但不要声称已验证。

依赖或模型缺失时用 `python scripts/doctor.py` 定位问题。已有字幕和知乎导出物可以先跑通基本导入。转写需要 Python 依赖和已安装模型，抖音和浏览器兜底需要 Chromium。 [安装说明](README.md)

## 引用

- 先读 `coverage.status` 和 `coverage.reason`。字幕最早和最晚的时间是已提取字幕的范围。视频完整性待核实时保持该表述。
- 视频引用标出段落 ID 和时间；图文引用使用 `block_ids`，图片文字回查 `images[].ocr_text` 对应的图片。
- 回听或看画面核对用于引用的专名、数字和公式。转写未识别到语音时，可以按需要抽帧。
- 来源卡保存作者主张、引用位置和个人判断。长段原文保存在证据目录。 [证据格式](references/evidence-schema.md)

## 失败与存储

相同输入与选项可复用已经校验的包，发布中断后可直接重试。若材料无法通过公开或已授权途径取得，请用户提供可读取的材料。遇到付费墙、验证码、地区限制或 DRM 时停止自动取证。

统一入口自动登记成功处理的平台原料。手工原料需要单独登记才能进入清理计划。使用 `storage.py plan` 预览。用户授权清理并确认范围后，才执行带 `--apply` 的命令。 [存储规则](references/storage.md)

Obsidian 写入用 `to_vault.py --card ... --dir ... --dry-run` 查看目标，再按用户授权进库。已有同来源卡时回到原卡编辑。

## 参考

- [平台手册](references/platforms.md)
- [排查手册](references/troubleshooting.md)
- [产物示例](examples/)

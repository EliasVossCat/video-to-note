# video-to-note

![CI](https://github.com/EliasVossCat/video-to-note/actions/workflows/ci.yml/badge.svg)

**把抖音 / B站 / 知乎 / 网页 / 本地视频，变成一份带时间戳的可核验笔记证据包。**

不是"AI 帮你看视频然后编一段总结"——它先把你**能引用的原文**取出来存成 `evidence.json`，再交给你（或你的 AI）写卡。没有原文，就没有结论。

MIT 协议，`scripts/` 全是可读的 Python，无二进制、无遥测。

> **定位**：这是**取证层**。它给你"能引用的原文"，写笔记/下结论的部分交给你的编辑器或 AI。
> 如果你在找"一键生成读后感"的工具，这个不是——那是它的反面。

**先看产出**：[examples/](examples/) 里有填好的 `evidence.json` 和来源卡（内容虚构，只演示格式）。

---

## 它怎么工作

```
链接/文件 ──取内容──▶ evidence.json ──写卡──▶ 来源笔记（Obsidian / Markdown）
              │              │
              │              └─ segments（逐句时间戳）或 blocks（段落）
              └─ 转写 / 字幕 / 网页正文 / 图片
```

---

## 快速开始（5 分钟）

```bash
git clone https://github.com/EliasVossCat/video-to-note
cd video-to-note

python scripts/doctor.py      # 先看缺什么
python scripts/setup.py all   # 装依赖 + 下 turbo 模型（1.6GB）+ OCR 语言包
```

然后任选一条：

```bash
# 抖音（给作品 ID 或分享链接）
python scripts/fetch_douyin.py 7705708005354298530 --out media/incoming/douyin_7705
python scripts/transcribe.py media/incoming/douyin_7705/audio.m4a --out-dir evidence/douyin_7705 --srt --simplify

# B站（不需要官方字幕，自己转）
yt-dlp -f bestaudio -o "media/incoming/%(id)s.%(ext)s" "https://www.bilibili.com/video/BVxxxx"
python scripts/transcribe.py media/incoming/BVxxxx.m4a --out-dir evidence/bili_x --srt --simplify

# 网页 / 知乎导出物
python scripts/fetch_web.py "https://example.com/post" --out-dir evidence/web_x
python scripts/ingest_zhihu.py --zip "下载/标题.zip" --out evidence/zhihu_x --card
```

产物：`evidence.json` + `transcript.srt` + （加 `--card`）`来源卡-骨架.md`。

---

## 选路优先级

**官方字幕/原文 > 自己转写（只取音轨）> 整片下载 > 人工兜底**。同一平台失败两次就换下一级，不要在同一条路上反复调参。

完整阶梯（每个平台 ①→④）见 [SKILL.md](SKILL.md#1-优先级先走哪条失败退哪条)。

## 支持的来源

| 来源 | 脚本 | 需要什么 |
| --- | --- | --- |
| 抖音 | `fetch_douyin.py` | 无（用真实浏览器截媒体请求） |
| B站 | `yt-dlp` + `transcribe.py` | `pip install yt-dlp` |
| 知乎 | `ingest_zhihu.py` | 自行安装「知乎导出器」扩展（见下方第三方） |
| 任意网页 | `fetch_web.py` | 直连可读；登录墙需 `--profile` |
| 本地文件 | `transcribe.py` | 模型已下载 |
| 已有字幕（SRT） | `from_srt.py` | 字幕文件 |
| 浏览器页面直传 | `ingest_server.py` | 配合控制台片段/油猴 |
| 猫抓扩展 | `ingest_catch.py` | 自行安装 cat-catch（GPL-3.0） |
| 云析（可选） | `submit_yunx.py` + `ingest_yunx.py` | 云析在运行（AGPL-3.0） |

---

## 离线包（不想等下载）

官方提供两个离线包，解压后一条命令装好，**不需要联网**：

| 包 | 大小 | 模型 | 适合 |
| --- | --- | --- | --- |
| `video-to-note-models-base-*.zip` | **154MB** | base | 先跑通、没独显、发给别人试 |
| `video-to-note-models-turbo-*.zip` | **1.63GB** | turbo | 正式写笔记、要引用原话/术语 |

两个包都含 **OCR 中英语言包**、`SHA256SUMS.txt`、`NOTICE.md`（许可证）。

```bash
# 解压后，指向解压出来的目录
python scripts/setup.py offline --from "D:\下载\video-to-note-models-base"

# 装完自检
python scripts/doctor.py
```

已存在的目录会跳过，所以**可以先装 base、以后再加 turbo**，两者可共存：

```bash
python scripts/setup.py offline --from "D:\下载\video-to-note-models-turbo"
python scripts/setup.py config --model turbo     # 切到 turbo
python scripts/transcribe.py x.mp4 --out-dir out --model base   # 或单次指定
```

### base 与 turbo 的差别

| | base（154MB 包） | turbo（1.63GB 包） |
| --- | --- | --- |
| CPU 转 13 分钟视频 | **42 秒** | 约 9.5 分钟 |
| GPU 转 13 分钟视频 | 更快 | **28 秒** |
| 中文错字 | 多（顺境→顺劲、神级→神积） | 少 |
| 结论 | 适合「看」 | 适合「留」 |

> **不包含** ffmpeg / tesseract / 云析 / 猫抓 / 知乎导出器：许可证与体积原因，且**转写不需要 ffmpeg**（PyAV 直接解码）。详见各包内 `NOTICE.md`。

## 配置

所有路径集中在 `~/.video-to-note/config.json`（或用 `VIDEO2NOTE_HOME` 改位置）：

```bash
python scripts/setup.py config \
  --vault "E:\你的\Obsidian库" \
  --video-root "E:\你的\视频原料" \
  --model-dir ""
```

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `model` | `turbo` | `turbo` / `large-v3` / `base` / 任意本地目录 |
| `video_root` | `~/.video-to-note/media` | 原始视频/音轨（7 天过期） |
| `evidence_root` | `~/.video-to-note/evidence` | 证据包（永久） |
| `vault` | 空 | Obsidian 库；空则 `to_vault` 只演练 |
| `yunx_db` | 自动探测 | 云析的 `Xinxi` 目录 |

**解析顺序**（后者被前者覆盖）：

```
环境变量（V2N_MODEL / VIDEO2NOTE_HOME / V2N_VIDEO_ROOT…）
    ↓ 没有就
~/.video-to-note/config.json
    ↓ 没有就
内置默认（模型 turbo；目录都在 ~/.video-to-note 下）
```

同类顺序还有两条：

| 什么 | 顺序 |
| --- | --- |
| 模型简写 `turbo` / `base` | 配置的 `model_dir` → `~/.video-to-note/models` → 原样交给 faster-whisper（让它自己下） |
| ffmpeg / tesseract | `PATH` → 配置里的绝对路径 → 常见安装位（`C:\ffmpeg\bin`、Filee 引擎目录） |

---

## 存储规则

**证据永久，原料过期。**

| 文件 | 保留 |
| --- | --- |
| 原始视频 / 音轨 | 7 天 |
| `evidence.json` / 字幕 / 卡片 | 永久 |
| 帧图 | 只留被笔记引用的 |

```bash
python scripts/storage.py status
python scripts/storage.py gc --days 7 --apply
```

---

## 转写质量与速度

| 模型 | 体积 | 中英文 | 速度（RTX 4060） |
| --- | --- | --- | --- |
| `turbo` | 1.6GB | 好（术语准确，偶出繁体，用 `--simplify` 转简） | 7–28× 实时 |
| `base` | 142MB | 一般（专名易错） | 19×（但错字多） |
| `large-v3` | 3.1GB | 最好 | 较慢 |

**默认 turbo**：13 分钟视频约 1–2 分钟出结果。

---

## 第三方组件与许可证

本仓库只包含**我们自己的代码**（MIT）。用到的外部工具/模型/应用**不打包**，由你自行安装：

| 组件 | 用途 | 许可证 |
| --- | --- | --- |
| faster-whisper / CTranslate2 | 转写引擎 | MIT |
| Whisper turbo 模型权重 | 转写模型 | MIT（OpenAI 发布） |
| trafilatura | 网页正文抽取 | Apache-2.0 |
| zhconv | 繁转简 | MIT |
| yt-dlp | B站音轨/字幕 | Unlicense |
| Playwright + Chromium | 抖音取流 | Apache-2.0 |
| FFmpeg | 抽帧/切片 | LGPL/GPL（看构建） |
| Tesseract + tessdata | 图片 OCR | Apache-2.0 |
| 知乎导出器扩展 | 知乎导出 | **未声明 LICENSE**（个人使用，勿分发） |
| 猫抓 cat-catch | 嗅探 | GPL-3.0 |
| 云析 YunX-Desktop | 多平台取流 | AGPL-3.0 |
| Filee | 格式转换/引擎 | MIT |

细节与链接见 [THIRD-PARTY.md](THIRD-PARTY.md)。

---

## 边界（重要）

- 只处理**公开可看**或**你自己有授权**的内容；不绕过付费墙、验证码、DRM。
- 实名 + 保密协议的平台：默认停，除非权利人明确允许。
- 笔记里只放锚点与短引文（建议 ≤20%），长段原文留在证据目录。
- 带 token 的直链、带登录态的截图都是活凭据，别外发。

---

## 常见问题

**Q：装不上模型？**
`python scripts/setup.py model --name turbo`；国内走 ModelScope，脚本已内置；失败会提示换源。

**Q：只装了 base，但配置里是 turbo？**
会自动回退到已装的模型，并在 stderr 给一行提示（`doctor.py` 里也会显示"实际使用"与"已装"清单）。想固定下来：`python scripts/setup.py config --model base`。

**Q：转写全是错字？**
换 `large-v3`，或确认没被降级到 `base`（`doctor.py` 会显示实际用的模型）。

**Q：抖音取不到？**
先确认浏览器方案可用（`fetch_douyin.py` 会自动重试有头模式）；连续失败就是风控，换个时间或工具。

**Q：下载 403？**
媒体有防盗链。`ingest_catch.py` 需要 `--referer`（猫抓模板里的 `${referer}` 一定要传）。

**Q：视频没有声音？**
`transcribe.py` 返回 0 段不是失败——是没人说话。需要画面就 `grab_frames.py`。

更多：[references/troubleshooting.md](references/troubleshooting.md)

---

## 致谢

这个项目站在很多人的肩膀上。完整的作者署名、许可证、以及「我们从他们那里具体学到了什么」，见 **[ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md)**。

最该感谢的几类：

- **引擎**：faster-whisper / CTranslate2 / PyAV / Whisper 模型（转写全靠它们）
- **协议与格式**：云析（桥接）、猫抓（推送与调用程序）、知乎导出器（导出格式）——读源码才写对的，没有复制代码
- **踩坑经验**：douyin-api-bypass、douyin-ai-video-downloader、MisakaNet 的教训记录
- **前身思路**：ZY-ZhichaoYu 的 shared-video-transcriber（官方字幕优先 + 本地 ASR 兜底）

如果你发现哪里用了别人的东西却没标注，**请直接开 issue**——这比功能 bug 更该修。

## 开发与贡献

```bash
pip install -r requirements.txt
python tests/smoke.py     # 不需要模型、不联网
```

CI 在 Windows + Linux × Python 3.11/3.13 上跑同一套冒烟测试。

**来复查/审阅的**：先看 [REVIEWER-NOTES.md](REVIEWER-NOTES.md)——讲清了哪些通道依赖你机器上的第三方软件或登录态，缺条件时应判 SKIP 而不是 BUG。
贡献范围与红线见 [CONTRIBUTING.md](CONTRIBUTING.md)。

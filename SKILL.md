---
name: video-to-note
description: 把抖音/B站/知乎/网页/本地视频变成可定位的笔记证据包（evidence.json + 来源卡）。用户给链接、分享口令、本地视频或导出文件；说"转成笔记/做成笔记/提取视频内容/转写"时使用。只管取证，不写结论。
metadata:
  version: 1.0.0
  license: MIT
  homepage: https://github.com/EliasVossCat/video-to-note
---

# video-to-note：从一条链接到一份可核验的笔记

你只负责一件事：**拿到可定位的内容（带时间戳/段落锚点）并产出 `evidence.json`，再说清"读到哪、没读到哪"**。写卡、下结论交给调用方。

产物长什么样先看 `examples/`（`evidence.video.json` / `evidence.article.json` / `source-card.md`）。

---

## 0. 先自检（每次新环境只做一次）

```bash
python scripts/doctor.py
```

它列出缺什么、怎么补。缺模型/依赖就：

```bash
python scripts/setup.py all        # 装 Python 依赖 + 下 turbo 模型 + 下 OCR 语言包
```

模型约 1.6GB，中国大陆走 ModelScope（脚本已内置），比 HF 快 5–20 倍。

**没网或不想下载**：用离线包 `python scripts/setup.py offline --from "<解压目录>"`。

---

## 1. 优先级：先走哪条，失败退哪条

**总原则**：越靠前越「省、准、可核验」。**不要跳级**，更不要为了省事直接上最贵的。

```
官方字幕/原文  >  自己转写（只取音轨）  >  整片下载再转  >  人工兜底
   ↑ 最准、最省        ↑ 只需音频           ↑ 流量大          ↑ 慢但绝不会错
```

### 各平台的具体阶梯

| 平台 | ① 首选 | ② 退一步 | ③ 再退 | ④ 停 |
| --- | --- | --- | --- | --- |
| **B站** | `yt-dlp` 取音轨 → `transcribe.py`（27×，术语准） | 有 UP 主原传 CC 字幕时，Bili23 导 SRT → `from_srt.py` | 用 `--cookies-from-browser` 拿 AI 字幕（**实测失败**，别指望） | 音轨也拿不到 → 请用户给录屏 |
| **抖音** | `fetch_douyin.py`（**只取音轨 19MB**） | 被风控 → 云析 `submit_yunx.py`（整片 231MB，更稳） | 都不行 → 猫抓面板合并出文件，再 `transcribe.py` | 全失败 → 请用户发原片 |
| **知乎** | 用户装导出器扩展 → `ingest_zhihu.py`（最稳） | 控制台片段 / 油猴 → `ingest_server.py` | CDP 接管日常 Edge（需先退浏览器） | 匿名一律 403，**不要试图绕** |
| **网页** | `fetch_web.py` 直连 | 登录墙 → `--profile` 带浏览器配置 | 仍不行 → 人工复制正文 | 付费墙 → 停 |
| **本地文件** | `transcribe.py`（有 GPU 走 GPU） | 显卡驱动坏 → `--device cpu` | 模型没下 → `setup.py model` | 文件损坏 → 请用户重导 |

### 运行期的自动降级（不用你操心）

- GPU 缺 cuBLAS/cuDNN → **自动降 CPU**（会变慢，但不失败）
- 猫抓推送的 URL 下载 403 → 我这边会带 `--referer` 重试一次
- 云析桥接探测不到 → 提示"先启动云析"，不重试轰炸

### 什么时候必须停（不要无限降级）

| 情况 | 动作 |
| --- | --- |
| 登录墙 / 验证码 | 停，请用户提供材料 |
| DRM / 加密内容 | 停，不碰 |
| 地区限制 / 已删除 | 停，不用缓存摘要充数 |
| 实名 + 保密协议 | 默认停，除非权利人允许 |

> **判据**：一条路失败**两次**就换下一条；换到第 ④ 级仍不行，报告阻塞。**不要在同一条路上反复调参**——那是最浪费时间的做法。

---

## 1.1 通道 → 脚本对照

| 来源 | 用什么 | 前提 |
| --- | --- | --- |
| **抖音** | `scripts/fetch_douyin.py <作品ID或链接>` | 无（用真浏览器截媒体请求） |
| **B站** | `yt-dlp` 取音轨 → `transcribe.py` | `pip install yt-dlp`；**不需要官方字幕** |
| **知乎** | 用户用「知乎导出器」扩展导出 → `ingest_zhihu.py` | 扩展由用户自装（无 LICENSE，不随包分发） |
| **任意网页** | `scripts/fetch_web.py <url>` | 直连可读；登录墙站需 `--profile` |
| **本地文件** | `scripts/transcribe.py <文件>` | 模型已下 |
| **已有字幕** | `scripts/from_srt.py 字幕.srt --source-url ...` | B站 CC / 用户自备 SRT |
| **猫抓 cat-catch** | 用户浏览器点一下 → `scripts/ingest_catch.py --url ...` | 扩展由用户自装（GPL-3.0） |
| **浏览器页面直传** | `scripts/ingest_server.py`（配合控制台片段/油猴） | 本机 8000 端口 |
| **云析 YunX**（可选） | `scripts/submit_yunx.py` + `ingest_yunx.py` | 应用需在运行（AGPL-3.0，不随包分发） |

**红线**：不绕付费墙/验证码/DRM；实名+保密协议的平台只按要求取用（默认停）。读不到就报告阻塞，**不要猜内容**。

---

## 2. 标准三条命令

```bash
# ① 抖音
python scripts/fetch_douyin.py 7705708005354298530 --out media/incoming/douyin_7705

# ② B站（先取音轨，再转写）
yt-dlp -f bestaudio -o "media/incoming/bili_%(id)s.%(ext)s" "https://www.bilibili.com/video/BVxxxx"
python scripts/transcribe.py media/incoming/bili_xxx.m4a --out-dir evidence/bili_xxx --srt --simplify

# ③ 网页 / 知乎导出物
python scripts/fetch_web.py "https://example.com/post" --out-dir evidence/web_xxx
python scripts/ingest_zhihu.py --zip "D:/down/标题.zip" --out evidence/zhihu_xxx --card
```

统一产物（都在 `--out-dir` 里）：

| 文件 | 内容 |
| --- | --- |
| `evidence.json` | `segments`（视频）或 `blocks`（图文）+ `images` + `stats` |
| `transcript.txt` / `.srt` | 逐句时间戳（视频） |
| `来源卡-骨架.md` | 机械字段已填，主张/判断留空（`--card` 才有） |

---

## 3. 写完证据要做的三件事

1. **报覆盖范围**：`00:00–mm:ss` / 全片还是部分；画面核对到哪几秒。
2. **标 `needs_review`**：专名、数字、公式的低置信段，提醒调用方回听/看画面。
3. **只给锚点**：笔记里放时间戳与短引文（≤20%），长段原文留在证据目录，**不要贴进正文**。

---

## 4. 存储

```bash
python scripts/storage.py status          # 各类占多少
python scripts/storage.py plan --days 7   # 只看不删
python scripts/storage.py gc --days 7 --apply
```

原则：**证据永久，原料过期**（原始视频/音轨 7 天；evidence 永久）。位置在 `~/.video-to-note/config.json` 里改。

---

## 5. 进 Obsidian（可选）

```bash
python scripts/setup.py config --vault "E:\你的\笔记库"
python scripts/to_vault.py --card evidence/xxx/来源卡-骨架.md --dir "学习/领域/主题" --index
```

校验 frontmatter、按 `source_key` 查重、拒绝覆盖；同 key 已存在会直接报错。

---

## 6. 详细资料（按需读）

- `references/platforms.md` —— 每个平台的具体坑（抖音 403、B站 字幕登录、知乎风控）
- `references/storage.md` —— 目录约定与清理规则
- `references/troubleshooting.md` —— 装不上/转不出/下载 403 的排查
- `references/evidence-schema.md` —— `evidence.json` 字段规范
- `assets/source-card-template.md` —— 来源卡模板

---

## 7. 失败就停（不要编）

| 情况 | 动作 |
| --- | --- |
| 登录墙/验证码 | 停；请用户提供可读材料或录屏 |
| 地区限制/已删除 | 停；不用缓存摘要写结论 |
| 纯画面无音轨 | 抽帧核对视觉内容；写"只听不到声音" |
| 转写 0 段 | 可能纯音乐/无人声，**不是失败**；如需要画面就抽帧 |
| 模型缺失 | 提示 `setup.py model`，不要静默降级到更差模型 |

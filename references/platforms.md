# 平台手册（都是实测出来的）

> 平台的接口 2–3 周就可能变；下面每条都标了验证时间。超过一个月请重新验证。
> **先看 SKILL.md 第 1 节的优先级阶梯**：那里讲「先走哪条」，这里讲「为什么」。


## 抖音

**结论：没有纯 HTTP 路径，必须"借真实浏览器"。**

| 尝试 | 结果 |
| --- | --- |
| 分享页 `_ROUTER_DATA` | 空（`videoInfoRes` 为 null） |
| `aweme/v1/web/aweme/detail/` 外部直连 | 403 `ArgusSecurityPlugin` |
| 同上，**在浏览器内由页面自己请求** | ✅ 可用 |
| `yt-dlp` | 报 `Fresh cookies (are) needed`（缺 JS 签名，喂 cookie 修不好） |

**可用做法**：`fetch_douyin.py` —— 用 Playwright 打开作品页，监听 `douyinvod.com` 的 200/206 响应，取 `media-audio` 流。

> 结论来自 [douyin-api-bypass](https://github.com/yangyanlu06/douyin-api-bypass)、[douyin-ai-video-downloader](https://github.com/Awake118/douyin-ai-video-downloader) 与本项目实测；yt-dlp 失败原因见 [MisakaNet 教训](https://github.com/Ikalus1988/MisakaNet/blob/main/lessons/contrib/douyin-share-link-defeats-automated-extractors-send-file-not-link.md)。

实测（2026-12）：29 条媒体请求 → 音轨 18.6MB（整片 231MB，**省 92%**）。

**两个坑**：
- `<video>.src` 是 `blob:`（MSE），不能直接下
- 页面若混入 related 信息流，会抓到别的视频；按 ID/时长过滤

## B站

**结论：不需要官方字幕，自己转更省。**

| 路线 | 结果 |
| --- | --- |
| `yt-dlp -f bestaudio` | ✅ 可用（实测 30s 切片、5min 音频都正常） |
| `yt-dlp --cookies-from-browser edge` 取 AI 字幕 | ❌ `Failed to decrypt with DPAPI`（新版 Chromium cookie 加密） |
| Bili23 扩展导出 SRT | ✅ 但要 GUI 手动；AI 字幕需登录态 |

**推荐**：yt-dlp 取音轨 → `transcribe.py --srt --simplify`。实测 27× 实时，术语（OTK/5DS/FTK）识别正确。

> 取流用 [yt-dlp](https://github.com/yt-dlp/yt-dlp)；字幕导出链路参考 [Bili23-Downloader](https://github.com/Bili23-Dev/Bili23-Downloader)。

## 知乎

**结论：匿名全封，必须用你自己登录的浏览器。**

实测 5 种匿名方式全部 403 `40362`：trafilatura、headless、headed、移动 UA、`api/v4`。
唯一稳的：**知乎导出器扩展**（在你自己浏览器里点导出）→ `ingest_zhihu.py`。

> 导出器：[locense/zhihu-exporter-extension](https://github.com/locense/zhihu-exporter-extension)（⚠️ 未声明 LICENSE）。

`yt-dlp`/脚本直连均不可行（内容页反爬与抖音不同，是 `__zse_ck` + 会话风控）。

## 任意网页

`fetch_web.py`：trafilatura 直抽（正文 + 图片）。
- 公开博客/公众号：一般一次成（实测 226 段 / 8059 字）
- 登录墙：加 `--profile <浏览器配置目录>` 走 Playwright
- 图文帖：图片落盘，印刷体文字走 OCR；**板书/手写/图表 OCR 会出乱码**，改用视觉模型

## 猫抓 cat-catch（可选）

> 源码：[xifangczy/cat-catch](https://github.com/xifangczy/cat-catch)（GPL-3.0）。下面几条是我们读源码确认的。

- 自动推送只在 webRequest 路径（`js/background.js:329`）→ 普通 mp4/m3u8 会推
- **MSE/blob（抖音）没有 URL 可推**，只能在面板里合并成文件
- 防盗链必须带 Referer：`ingest_catch.py --referer`
- 三条出口：`send2local` / Aria2 RPC / MQTT（默认公共 broker，别开）

## 云析 YunX（可选，AGPL-3.0）

> 源码：[tidain/YunX-Desktop](https://github.com/tidain/YunX-Desktop)。桥接协议见其 `BrowserBridgeServer`。

- 桥接：`127.0.0.1:37021–37030`，`GET /ping` **主动返回 token**
- `POST /video {platform,url,title,pageUrl}` 静默入队
- 前提：**应用正在运行**（进程被关就探测不到）
- 下载目录不在注册表/DB 里，默认落在 `D:\down`

## 合规速查

| 平台 | 边界 |
| --- | --- |
| 公开平台 | 个人学习/备份可以；不二次分发 |
| 实名 + 保密协议 | 默认停；权利人明确允许才取用 |
| 加密/DRM | 不碰 |
| 带 token 直链 | 活凭据，不外发 |

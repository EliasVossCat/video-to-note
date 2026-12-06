# 平台手册

平台能力随站点和依赖版本变化。下面的历史个案供排查时参考，日常输入可先用 `ingest.py run`。


## 抖音

当前抖音适配器用 Playwright 打开公开作品页。候选媒体不明确时，请提供可播放的原片或音轨。

| 尝试 | 结果 |
| --- | --- |
| 分享页 `_ROUTER_DATA` | 空（`videoInfoRes` 为 null） |
| `aweme/v1/web/aweme/detail/` 外部直连 | 403 `ArgusSecurityPlugin` |
| 同上，**在浏览器内由页面自己请求** | ✅ 可用 |
| `yt-dlp` | 报 `Fresh cookies (are) needed`（缺 JS 签名，喂 cookie 修不好） |

可用 `ingest.py run "<抖音分享链接>"` 自动处理。当媒体网址能和播放器核对时优先采用，否则仅选择单一候选并保留待核对状态。

短链有时先打开 `iesdouyin.com/share/video/…` 的手机分享页。统一入口优先读取公开 HTTP 跳转，确认数字作品 ID 后打开对应作品页。短链没有提供可用跳转时，由浏览器正常打开。自动运行只用无头 Chromium，遇到登录、验证或明确的拒绝响应时结束。

若系统已经安装 Edge 或 Chrome，可将环境变量 `V2N_DOUYIN_BROWSER` 设为 `msedge` 或 `chrome`，复用该浏览器的程序文件。采集仍使用独立会话。

> 结论来自 [douyin-api-bypass](https://github.com/yangyanlu06/douyin-api-bypass)、[douyin-ai-video-downloader](https://github.com/Awake118/douyin-ai-video-downloader) 与本项目实测；yt-dlp 失败原因见 [MisakaNet 教训](https://github.com/Ikalus1988/MisakaNet/blob/main/lessons/contrib/douyin-share-link-defeats-automated-extractors-send-file-not-link.md)。

实测（2026-12）：29 条媒体请求 → 音轨 18.6MB（整片 231MB，**省 92%**）。

**两个坑**：
- `<video>.src` 是 `blob:`（MSE），不能直接下
- 页面可能同时请求多个作品的媒体。失败时可改走已授权的本地文件。

## B站

B 站入口优先使用符合所选语言和时长范围的字幕，可用 `?p=2` 指定分 P。

| 路线 | 结果 |
| --- | --- |
| `yt-dlp -f bestaudio` | ✅ 可用（实测 30s 切片、5min 音频都正常） |
| `yt-dlp --cookies-from-browser edge` 取 AI 字幕 | ❌ `Failed to decrypt with DPAPI`（新版 Chromium cookie 加密） |
| Bili23 扩展导出 SRT | ✅ 但要 GUI 手动；AI 字幕需登录态 |

缺字幕时统一入口会尝试只取音轨并本地转写。已导出的平台字幕可直接输入 `ingest.py run`。

遇到 HTTP 403 时，可将已有字幕或音视频导入同一流程。附上原作品页能保留分 P 身份。

```bash
python scripts/ingest.py run 字幕.srt --source-url "https://www.bilibili.com/video/BVxxxx?p=2" --card
```

> 取流用 [yt-dlp](https://github.com/yt-dlp/yt-dlp)；字幕导出链路参考 [Bili23-Downloader](https://github.com/Bili23-Dev/Bili23-Downloader)。

## 知乎

遇到 403 时，优先使用用户已有的知乎 Markdown 或单篇文章 ZIP。

实测 5 种匿名方式全部 403 `40362`：trafilatura、headless、headed、移动 UA、`api/v4`。
唯一稳的：**知乎导出器扩展**（在你自己浏览器里点导出）→ `ingest_zhihu.py`。

> 导出器：[locense/zhihu-exporter-extension](https://github.com/locense/zhihu-exporter-extension)（⚠️ 未声明 LICENSE）。

`yt-dlp`/脚本直连均不可行（内容页反爬与抖音不同，是 `__zse_ck` + 会话风控）。

## 任意网页

`fetch_web.py`：trafilatura 直抽（正文 + 图片）。
- 公开博客/公众号：一般一次成（实测 226 段 / 8059 字）
- 已授权页面可使用专门的浏览器配置。遇到无法访问的内容时可提供导出材料。
- OCR 附在对应图片记录里。印刷体之外的内容应回看原图。

## 从浏览器提交已打开的页面

```bash
python scripts/ingest_server.py --origin "https://example.com" --port 8000
```

接收端只监听本机。客户端向 `/ingest` 提交 `application/json`，字段为 `url`、`html` 和可选的 `title`，并在 `Authorization` 中传入本次运行显示的 Bearer 令牌。`--origin` 可重复设置，用于指定允许提交的浏览器站点。接收端保留图片引用，并将请求限制在 5 MiB。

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

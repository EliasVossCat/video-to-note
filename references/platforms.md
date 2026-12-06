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

外部工具已有音轨或字幕时，直接导入文件即可。以 BiliFlow 0.9.0 和 yt-dlp 对同一公开视频 `BV1xx411c7mD` 做过匿名对照：yt-dlp 在下载音轨时返回 HTTP 403，BiliFlow 在解析阶段返回 HTTP 412。本次两个工具均未生成音轨。BiliFlow 的部分 CDN 修复适用范围见 [上游验证记录](https://github.com/itsVicOC/bilibili-downloader/blob/main/docs/ISSUE33_RANGE_VALIDATION.md)。

## 知乎

遇到 403 时，优先使用用户已有的知乎 Markdown 或单篇文章 ZIP。

此前样本的匿名访问返回 403 `40362`。对于浏览器中可正常阅读的文章，可以用知乎导出器扩展导出单篇 ZIP，或用下方 Web Clipper 模板导出 Markdown。

> 导出器：[locense/zhihu-exporter-extension](https://github.com/locense/zhihu-exporter-extension)（⚠️ 未声明 LICENSE）。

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

## 从 Obsidian Web Clipper 导入

在 Web Clipper 的模板设置中导入 [Video to Note 模板](../examples/web-clipper.json)。打开文章后选择模板，将 Markdown 保存到 `Clippings`。模板记录标题、作者、原网页地址和可识别的发布日期。也可在模板设置中调整导出目录。

```bash
python scripts/ingest.py run "Clippings/文章.md" --card
```

证据包将采集方式标为 `obsidian-web-clipper`。已在扩展中剪藏的网页可以离线导入；文件中的远程图片保留引用。如需随知乎文章保存本地图片，可使用知乎导出器的单篇文章 ZIP。

## DouK-Downloader（可选，**未验证**）

> 状态：**仅列入渠道思路，本仓库未实测、未接入**。以下内容来自读它的 README 与源码，不是运行结果。

- 项目：<https://github.com/JoeanAmier/TikTokDownloader>（GPL-3.0，约 17.9k star，2026-12 仍活跃）
- 能力：抖音/TikTok **视频、图集、实况**、最高画质、批量链接、账号作品、评论、直播
- 接入方式：它可运行 **Web API 模式**（默认 `127.0.0.1:5555`），`POST /douyin/share`、`POST /douyin/detail` 返回归一化作品数据；源码中可见 `video.play_addr.url_list`、`images`、`music.play_url` 等字段
- 许可边界：**GPL-3.0**，只能"用户自己装、我们通过 HTTP 调用"，**不要并入本仓库代码**
- 未验证项：其 API 的实际返回结构、在当前平台版本下是否可用、图集如何落到现有证据格式
- **坑**：转写必须取 `video.play_addr` 里的音轨；`music.play_url` 是背景音乐，拿它转写会得到纯 BGM
- 与现有路径的关系：抖音的"HTTP 备选腿"。默认仍是浏览器采集，只有在它已安装并运行、或需要图集/批量时才考虑

## 猫抓 cat-catch（可选）

> 源码：[xifangczy/cat-catch](https://github.com/xifangczy/cat-catch)（GPL-3.0）。下面几条是我们读源码确认的。

- 自动推送只在 webRequest 路径（`js/background.js:329`）→ 普通 mp4/m3u8 会推
- **MSE/blob（抖音）没有 URL 可推**，只能在面板里合并成文件
- 防盗链必须带 Referer：`ingest_catch.py --referer`
- 三条出口：`send2local` / Aria2 RPC / MQTT（默认公共 broker，别开）

## 云析 YunX（可选，AGPL-3.0）

> 源码：[tidain/YunX-Desktop](https://github.com/tidain/YunX-Desktop)。桥接协议见其 `BrowserBridgeServer`。

启动云析后，可提交完整 BV 作品链接。云析 1.3.4 的 B 站桥接按 BV 号解析第 1 P。短链可先在浏览器打开。需要第 2 P 或之后的分 P 时，用能选择分 P 的工具导出，再通过统一入口导入。

```bash
python scripts/submit_yunx.py "https://www.bilibili.com/video/BV1xx411c7mD" --mode audio
python scripts/ingest_yunx.py --dry-run
python scripts/ingest_yunx.py --reprocess 42 --source-url "https://www.bilibili.com/video/BV1xx411c7mD"
```

桥接回包只确认接收请求。下载完成后，用预览输出里的编号和原料路径核对你要导入的文件，再将示例中的 `42` 换成实际任务编号。批量导入按本地文件生成来源键。旧版 `--watch` 生成的编号与链接映射可能错指并发任务，核对后可用 `--reprocess` 和 `--source-url` 重建对应证据。

## 合规速查

| 平台 | 边界 |
| --- | --- |
| 公开平台 | 个人学习/备份可以；不二次分发 |
| 实名 + 保密协议 | 默认停；权利人明确允许才取用 |
| 加密/DRM | 不碰 |
| 带 token 直链 | 活凭据，不外发 |

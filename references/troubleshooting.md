# 排查手册（都是真踩过的）

## 装依赖

**`faster-whisper 1.2.1` 与 `av 19` 冲突：`TypeError: metadata_errors`**

新版 PyAV 移除了该参数，而 faster-whisper 还在传。
→ 本项目 `transcribe.py` 已自带解码（PyAV → 16k 单声道），**绕开这处冲突**，不需要降级。

**`RuntimeError: Library cublas64_12.dll is not found`**

CTranslate2 走 CUDA 需要 cuBLAS/cuDNN。注意：**load 会"成功"，encode 才炸**。
```bash
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```
`transcribe.py` 会自动把 `site-packages/nvidia/{cublas,cudnn}/bin` 加进 DLL 搜索路径，并失败自动降 CPU。

**模型下载卡住**

HF 直连可能不通；`setup.py model` 先试 ModelScope（国内 1–5MB/s），失败再试 HF 镜像。
实测同一模型：ModelScope 1.12MB/s vs HF 镜像 56KB/s。

**Tesseract 找不到语言包**

中文路径会导致 tesseract 读不到 tessdata。
→ 语言包下到 `~/.video-to-note/models/tessdata`（ASCII 路径），`doctor.py` 会显示实际路径。

## 转写

**0 段，但音频有声音**

多半是纯音乐/无人声，或 **VAD 把唱歌整段滤掉**。
→ 加 `--no-vad`；音乐/强 BGM 场景必须加。

**输出是繁体**

Whisper 中文有时出繁体。→ 加 `--simplify`（zhconv 转简）。

**术语/人名错**

换 `--model large-v3`；仍错就靠 `needs_review` 标记回看画面。

**很慢**

`doctor.py` 确认是不是走了 GPU；GPU 正常时 turbo 约 7–28× 实时，CPU 只有 1.4×。

## 取流

**抖音无法选择媒体**

先通过 `setup.py playwright` 确认 Chromium 已安装，再核对分享链接是否打开正确的作品。多个媒体候选无法区分时，可以用已授权的原片或音轨导入。

无头模式被挡时，统一入口会自动再用**有头浏览器**试一次（会短暂弹出窗口）；失败信息会写明原因：
- `浏览器未安装` → `python scripts/setup.py playwright`
- `网络被重置或不可达` → 检查代理/VPN 后重试
- `页面响应超时` → 稍后重试，或导入本地字幕与原片

**Playwright 浏览器装不上 / 卡在 0%**

默认 CDN 会 302 到常被墙的地址。用国内镜像：

```bash
PLAYWRIGHT_DOWNLOAD_HOST=https://cdn.npmmirror.com/binaries/playwright python -m playwright install chromium
```

Windows PowerShell：`$env:PLAYWRIGHT_DOWNLOAD_HOST="https://cdn.npmmirror.com/binaries/playwright"` 后执行同一条命令。

**知乎 403 `40362`**

新浏览器配置一律被拦。只能用你日常浏览器的登录态（导出器扩展/控制台片段/CDP）。

**猫抓没收到包**

1. `send2local` 开了吗（设置页「数据发送」）
2. 使用网页提交端时，可以用 `curl http://127.0.0.1:8000/health` 核对端口。
3. 页面是 MSE 播放吗（抖音桌面版）→ 它没有 URL 可推，只能在面板合并

**下载 403**

防盗链。`ingest_catch.py` 必须带 `--referer <页面地址>`；cookie 视站点需要。

**云析桥接探测不到**

应用没在运行。注意：**由脚本启动的云析会随父进程被回收**，请手动启动。

## 进库

**`to_vault` 报「库里已有同 source_key 的卡」**

这是防重复设计。确需重写加 `--force`；否则去编辑已有的那张。

**卡片没有 frontmatter 被拒**

`to_vault` 要求 `type` 字段，`source` 还要求 `source_key`。用 `assets/source-card-template.md`。

## 存储

**`gc` 没删东西**

先用 `storage.py plan` 查看符合条件的原料。只有项目原料目录里已登记、文件未修改且有对应证据的原料加入计划。 [登记与清理](storage.md)

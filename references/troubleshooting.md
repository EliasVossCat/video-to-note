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

**抖音抓不到 / 被风控**

`fetch_douyin.py` 会自动重试有头模式；仍失败就是风控，换时间或改用云析/猫抓。

**知乎 403 `40362`**

新浏览器配置一律被拦。只能用你日常浏览器的登录态（导出器扩展/控制台片段/CDP）。

**猫抓没收到包**

1. `send2local` 开了吗（设置页「数据发送」）
2. 端口被占？`curl http://127.0.0.1:8000/` 自测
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

默认 dry-run。加 `--apply`；并确认文件在 `video_root`/`yunx_download_dir` 下（`storage.py status` 会打印实际扫描的根）。

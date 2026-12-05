# evidence.json 规范

两种形态：**视频**用 `segments`（逐句），**图文**用 `blocks`（段落）+ `images`。字段名保持稳定，方便下游写卡脚本消费。

## 视频

```json
{
  "title": "如何在逆境中坚持前进",
  "author": null,
  "url": "https://www.douyin.com/video/7705...",
  "source_key": "douyin:7705708005354298530",
  "duration": 804.48,
  "language": "zh",
  "method": "catcatch+local-asr",
  "asr": {"engine": "faster-whisper", "model": "…turbo", "device": "cuda", "compute_type": "int8_float16"},
  "segments": [
    {"start": 0.0, "end": 1.6, "text": "人生不如意十有八九", "needs_review": false}
  ],
  "stats": {"chars": 3940, "segments": 459, "needs_review": 0}
}
```

## 图文

```json
{
  "title": "在UE5中完整还原鸣潮角色绯雪",
  "author": "折翼的枫叶",
  "url": "https://zhuanlan.zhihu.com/p/2043...",
  "source_key": "zhihu:article:2043901182503019512",
  "content_type": "article",
  "published_at": "2026-06-11T15:02:19.000Z",
  "method": "zhihu-exporter",
  "blocks": ["## M_Hair", "光照模型：使用 Lambert …"],
  "images": [{"src": "assets/image-001.jpg", "local": "…/image-001.jpg", "ocr_text": ""}],
  "stats": {"chars": 6148, "blocks": 116, "images": 43, "ocr_hit": 0}
}
```

## 规则

| 字段 | 约束 |
| --- | --- |
| `segments[].start` | 单调递增，不得早于上一条 `end` |
| `segments[].end` | ≤ `duration` |
| `segments[].text` | **保留原话**，不做总结 |
| `needs_review` | 专名/数字/公式/低置信 → `true`，提示回听或看画面 |
| `source_key` | `<平台>:<id>`；平台不明用 `web:<sha1(url)[:12]>` |
| `method` | `platform-subtitles` / `local-asr` / `provided-subtitles` / `zhihu-exporter` / `browser:*` |
| 位置 | 放库外或私有目录；笔记里只引用锚点与短引文 |

## 覆盖范围怎么写

```markdown
- 方法：本地 ASR（turbo / cuda）
- 读到：00:00–13:24（全片）
- 没读到：无
- 画面核对：03:12 白板三条曲线
- 质量提示：11:20 的专名低置信，已对照画面
```

只读到一部分时**必须写明**，并把结论限定在该区间。

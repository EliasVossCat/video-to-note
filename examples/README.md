# 示例产物

跑之前先看看它到底产出什么。**这里的示例内容都是虚构的**（不引用任何真实作者的作品），只演示格式。

| 文件 | 是什么 |
| --- | --- |
| `evidence.video.json` | 版本 2 视频示例，含覆盖状态、时间轴和段落锚点 |
| `evidence.article.json` | 版本 2 图文示例，含正文块锚点、图片引用和 OCR 结果 |
| `source-card.md` | 来源卡（填好的样子）：覆盖范围 / 作者主张 / 关键定位 / 判断 / 派生卡 |

## 怎么得到自己的

```bash
# 视频
python scripts/ingest.py run 你的视频.mp4 --out-dir evidence/video --card

# 图文（知乎导出器导出的 zip）
python scripts/ingest.py run 导出.zip --out-dir evidence/article --card

python scripts/ingest.py verify evidence/video
```

## 两个字段值得注意

- `needs_review: true` 表示该片段的转写结果待复核。引用专名、数字或公式时从相应时间回听或查看画面。
- `source_key` 用于进库去重，`revision` 与锚点用于回查当时的证据。

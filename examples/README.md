# 示例产物

跑之前先看看它到底产出什么。**这里的示例内容都是虚构的**（不引用任何真实作者的作品），只演示格式。

| 文件 | 是什么 |
| --- | --- |
| `evidence.video.json` | 视频证据包：逐句时间戳 + `needs_review` + 元数据 |
| `evidence.article.json` | 图文证据包：段落 `blocks` + 图片 `images` |
| `source-card.md` | 来源卡（填好的样子）：覆盖范围 / 作者主张 / 关键定位 / 判断 / 派生卡 |

## 怎么得到自己的

```bash
# 视频
python scripts/transcribe.py 你的视频.mp4 --out-dir evidence/demo --srt --simplify

# 图文（知乎导出器导出的 zip）
python scripts/ingest_zhihu.py --zip 导出.zip --out evidence/demo --card

# 来源卡骨架再手工补「主张/判断」两节
```

## 两个字段值得注意

- `needs_review: true` —— 专名/数字/公式的低置信段。**下游写卡时要回听或看画面**，别直接引用。
- `source_key` —— 去重与回填的依据。同一作品重复导入不会建第二张卡。

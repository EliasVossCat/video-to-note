# 存储与清理

**证据永久，原料过期。**

## 目录

```
~/.video-to-note/                 ← 默认根（VIDEO2NOTE_HOME 可改）
├── config.json
├── models/                       ← turbo 1.6GB + tessdata
├── media/                        ← 原料（incoming / raw / frames）
└── evidence/                     ← 证据包（永久）

<你配置的 vault>/                  ← 来源卡最终进这里
```

`config.json` 里可把 `video_root` / `evidence_root` / `model_dir` 指到别的盘。

## 四类文件

| 文件 | 大小 | 保留 |
| --- | --- | --- |
| 原始视频 | 100–300MB | **7 天** |
| 音轨 | 10–30MB | 转写完即删 |
| `evidence.json` + 字幕 + 卡片 | KB | **永久** |
| 帧图 | 0.1–1MB/张 | 只留笔记引用的 |

## 命令

```bash
python scripts/storage.py status              # 各类占多少
python scripts/storage.py plan --days 7       # 只看会删什么
python scripts/storage.py gc --days 7 --apply # 真删（写 gc-log.jsonl）
python scripts/storage.py archive --days 90   # 老证据打包成 zip
```

**默认 dry-run**：不带 `--apply` 永不删除。

## 命名

证据目录用 `<平台>-<标识>`：`douyin_7705`、`bili_BV1xx`、`zhihu_ue5`、`web_9f2c1a`。
同一 `source_key` 复用目录，不新建第二份。

## 为什么敢删原料

因为 `evidence.json` 里有：逐句时间戳、`source_key`、原文链接。需要时凭这些能重新下载或定位。
**没有证据包的视频，删了就真没了——所以顺序必须是"先出证据，再清原料"。**

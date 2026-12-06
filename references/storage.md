# 存储、清理与备份

默认项目目录为 `~/.video-to-note/`。可用 `VIDEO2NOTE_HOME` 更换整个目录，或在配置文件里单独指定 `video_root`、`evidence_root`、`model_dir` 和 `vault`。

| 位置 | 用途 |
| --- | --- |
| `<video_root>/incoming/` | 采集的原料和下载缓存 |
| `<video_root>/raw/` | 用户准备让项目管理的原料 |
| `<video_root>/frames/` | 用于核对画面的抽帧 |
| `<evidence_root>/` | 证据、字幕、图片和来源卡 |
| `<vault>/` | 用户笔记 |

## 登记和清理

只有项目原料根的 `incoming/` 和 `raw/` 能登记。证据包要位于配置的证据根，且有正文、字幕或图片。统一入口为完成的平台下载自动配对和登记。手工下载后，可把将来允许清理的素材登记到项目。

```bash
python scripts/storage.py register "/原料根/incoming/audio.m4a" --evidence "/证据根/作品/evidence.json"
python scripts/storage.py plan --days 7
python scripts/storage.py gc --days 7 --apply
```

计划会显示达到天数且登记仍有效的原料。原料修改过、证据缺失或没有登记时会保留。旧版本目录里的文件默认为未登记，个人下载目录也保持在项目清理范围之外。全局 `--root` 可临时更换本次操作的原料根，放在子命令前。

## 备份

```bash
python scripts/storage.py archive --days 90
python scripts/storage.py archive --days 90 --apply
```

归档会生成与证据目录同名的 ZIP 副本，并在发布前核验压缩包。原始目录仍可供笔记引用。

抽帧可用 `--times` 指定引用时间。重新抽帧时可加 `--clean`，新索引写出后会清理上一份索引记录的旧生成帧。

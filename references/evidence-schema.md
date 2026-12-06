# evidence.json 证据格式

新版证据包的 `schema_version` 为 `2`。视频使用 `segments`，图文使用 `blocks` 与可选 `images`。统一校验入口为 `python scripts/ingest.py verify <证据目录>`。无版本字段的旧包继续按旧格式读取并检查基础结构。

| 字段 | 含义 |
| --- | --- |
| `source_key` | 稳定作品标识。B 站保留分 P，抖音和知乎用作品 ID，普通网页用规范化 URL 的摘要。无原始链接的本地材料使用 `local:<SHA-256>`。 |
| `revision` | 证据内容、来源键、采集方式和覆盖数据的摘要。来源卡保存该版本，便于回查。 |
| `url` | 原作品页，或 `null`。省去常见跟踪参数和临时凭据。 |
| `method` | 记录来源，如 `provided-subtitles`、`platform-subtitles`、`platform-auto-subtitles`、`local-asr`。 |
| `captured_at` | 生成包时的 UTC 时间。 |
| `coverage.status` / `coverage.reason` | 覆盖状态及判定依据。状态值为 `unknown`、`partial`、`complete`、`no_speech`。 |
| `input_sha256` | 原始输入可用时记录文件摘要。 |
| `stats` | 根据该包实际产物计算的段数、字数与待复核数量。 |

## 视频证据

- `segments[].start` 和 `end` 以秒为单位，保留毫秒精度。起点按时间排序，允许重叠字幕。已知总时长时，结束点必须在总时长内。
- `duration` 为已知输入时长。字幕文件没有可独立确认的总时长时使用 `null`，最后一条字幕结束时间另存在 `transcript_end`。平台声明时长可记录在 `expected_duration`。
- 每段包含唯一 `id`。引用时保留证据版本与段落 ID，同时记录便于回听的时间。繁简转换发生时，`raw_text` 保存转写引擎原始文字。
- 字幕导入保留 `source_subtitle` 指向的原始文件。`transcript_formats` 列出本包生成的出口。
- `needs_review` 标出低置信或可能无语音的 ASR 片段。专名、数字和公式应按实际引用逐项复核。
- `no_speech` 表示转写引擎没有返回可用语音段。无音轨的输入会收到解码错误，可以改走画面取证。

## 图文证据

- `blocks` 保留抽取的正文块。并列的 `block_ids` 提供每段的引用锚点。
- `images[].src` 记录原引用，`local` 指向包内附件或为 `null`。本地附件提供完整 `sha256`。OCR 文字保存在该图片的 `ocr_text` 中。
- HTML 和导出物的可见内容可以少于原页面。来源卡会在无法确认时明确标为范围待核实。

笔记优先保留短引文和时间锚点，完整证据留在私人目录。 [产物示例](../examples/)

通过统一入口刷新已有证据时，旧版本保存在包内的 `.revisions/<revision>/`。来源卡记录的版本可用于找到原引用。

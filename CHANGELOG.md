# 更新日志

## 1.1.0 — 2026-12-06

### 新增

- 统一入口 `ingest.py run`（链接/音视频/字幕/网页/ZIP 自动识别）与 `ingest.py verify`
- 证据格式 **schema v2**：`input_sha256`、`coverage`、`revision`、`transcript_formats`
- 显式登记的存储模型：`storage.py register / plan / gc / archive`
- 离线包安装强制校验 `SHA256SUMS.txt`（可用 `--allow-unverified` 跳过）
- `benchmark_asr.py`：同一批人工参考文本上比较已安装模型
- `tests/regression.py`：25+ 条回归（幂等、并发、失败不丢、字幕优先级等）

### 修复

- 统一入口不再写死 `--headless-only`，恢复"无头失败 → 有头重试"
- 抖音失败信息保留原始异常并分类（浏览器未安装 / 网络重置 / 超时）
- 只装 base、配置为 turbo 时自动回退并提示（回归覆盖）
- `doctor.py` 增加 Playwright 浏览器可用性检查
- `storage.py register` 报错时给出应为 `evidence.json` 的完整路径

### 兼容

- 旧证据包（无 `schema_version`）仍可通过 `verify`，按 legacy 处理
- `config.json` 旧键（`video_root` / `evidence_root` / `model_dir`）继续有效

## 1.0.0 — 初始发布

- 抖音/B站/知乎/网页/本地文件 → `evidence.json` + 来源卡
- 离线模型包（base 154MB / turbo 1.63GB）

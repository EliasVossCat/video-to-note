# 给复查者的说明：哪些"测不通"是环境问题，不是代码问题

> 写这份文件的原因：复查时按通道逐个测，容易把"我机器上没装那个软件/没登录态"判成"这条路径没实现"。下面把每条通道的**前置条件**和**缺条件时的正确判定**写清楚。

## 一句话

本仓库有 8 条通道，其中 **5 条依赖你机器上已安装的第三方 GUI 应用**或**你自己浏览器的登录态**。代码层只做"接口适配"；缺环境时应判 **SKIP（不适用）**，不是 **FAIL（缺陷）**。

## 通道矩阵

| 通道 | 代码完整？ | 跑通需要什么 | 没有条件时 |
| --- | --- | --- | --- |
| 本地文件转写 | ✅ | 装好模型 | **必须能跑**（这是基线） |
| 网页正文抽取 | ✅ | 网络能到目标站 | 目标站反爬 → SKIP |
| 抖音直连取流 | ✅ | 真实浏览器 + 通过风控 | 被风控 → SKIP（**不是 bug**） |
| B站在线取流 | ✅ | `yt-dlp` + 网络可达 | 地区/会员限制 → SKIP |
| 知乎导出物解析 | ✅ | 用户用导出器导出的 ZIP | 没有 ZIP → SKIP；**匿名抓取必 403** |
| 已有字幕导入 | ✅ | 一个 SRT 文件 | 没有 SRT → SKIP |
| 猫抓推送 | ✅ | 扩展装在你**日常浏览器**、`send2local` 指到本机 | 没装/没配 → SKIP |
| 云析桥接 | ✅ | 云析**正在运行** + 任务库里有完成记录 | 没运行 → SKIP（端口 37021–37030 无响应是预期） |

## 两条直连路线为什么"尚未复测"

不是没做，是**有意这么做**：

- 项目**不实现平台签名**（抖音 `a_bogus`、B站 WBI）。签名算法几天一变，自己维护等于挖坑。
- 抖音：用 Playwright 打开真实页面、截媒体请求（`fetch_douyin.py`）。
- B站：用 `yt-dlp` 取音轨（`references/platforms.md` 有实测记录）。
- 所以这两条能否跑通，取决于**平台当下的行为 + 你的网络/浏览器**，不取决于仓库代码。

**请不要再尝试**：补签名算法、加 cookie 池、加代理池、加设备指纹伪造。
这几类 PR 在 `CONTRIBUTING.md` 里明确不接受——不是能力问题，是可持续性和合规问题。

## 没有任何外部条件下，你能验的东西（建议重点看这些）

```bash
git clone https://github.com/EliasVossCat/video-to-note
cd video-to-note
python scripts/doctor.py          # 应能运行（缺模型只是提示，退出码 0）
python tests/smoke.py             # 结构冒烟：15 个 --help + schema + 干净环境回归
```

有模型后（base 142MB 或离线包）：

```bash
python scripts/setup.py model --name base
python tests/inference_smoke.py --model base --device cpu   # 真加载、真解码
```

这几条不依赖任何第三方 GUI 应用、不需要登录态、不联网抓平台内容。

## 判定表：看到这个报错，先归因

| 现象 | 归属 | 处理 |
| --- | --- | --- |
| `ModuleNotFoundError` | 环境 | `pip install -r requirements.txt` |
| `模型 xxx 未找到` | 环境 | `setup.py model --name xxx` 或离线包 |
| 只装 base 却报 turbo 未找到 | 已修复 | 会自动回退并提示（commit `29a663e`） |
| 猫抓收到 0 个包 | 环境 | 扩展没加载/没配 `send2local`/页面是 MSE 无 URL → SKIP |
| 云析端口无响应 | 环境 | 应用没运行 → SKIP |
| 知乎 403 `40362` | 平台 | 匿名访问被拦，正常 → SKIP |
| 抖音空页面 / 403 | 平台 | 风控 → SKIP |
| `ffmpeg` 找不到 | 环境 | **只有抽帧需要**；转写用 PyAV，不需要 ffmpeg |
| Windows 打印中文崩 | 缺陷（已修） | 已切 UTF-8，并有回归测试 |

## 请不要做的三件事

1. **不要为了"跑通"去加 cookie / 代理 / 签名实现**——会被拒，且把维护成本转嫁给下一个维护者。
2. **不要"顺手优化"模型解析与编码逻辑**——`paths.resolve_model` 有回退语义（配置缺失时用已装模型），`tests/smoke.py` 有干净环境回归，改动请先跑测试。
3. **不要把自己的环境缺失写成"仓库缺陷"**——请在意见里区分 `SKIP:` 与 `BUG:`，前者写清缺什么条件。

## 已知的、可以提的真实改进项

这些是维护者自己也认的短板，欢迎往这些方向提意见：

| 项 | 现状 |
| --- | --- |
| Linux 安装段 | README 只有 Windows 的 ffmpeg 安装命令 |
| 英文 README | 只有中文 |
| CHANGELOG / Issue 模板 | 暂无 |
| CI 只测 base 模型 | turbo/large-v3 太重，未纳入 |
| 帧图引用扫描 | 现在按时间清理，没扫笔记里的 `![]()` |
| 自动清理计划任务 | 只提供手动命令 |

## 现有证据（供你核对，不用重跑）

| 项 | 位置 |
| --- | --- |
| CI 全绿（5 job） | https://github.com/EliasVossCat/video-to-note/actions |
| 陌生人验收记录 | 本文件的"通道矩阵"与 release 说明 |
| 离线包校验和 | 每个包内 `SHA256SUMS.txt`（已与 GitHub 附件字节比对一致） |
| 实测数据 | `references/platforms.md`、`references/troubleshooting.md` |

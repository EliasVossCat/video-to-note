# 贡献指南

先说清楚这个项目**欢迎什么、不接受什么**，省得双方浪费时间。

## 欢迎的

- **新平台支持**：带一个真实链接和实测结果，能跑通就合。
- **平台失效的修复**：抖音/B站/知乎的反爬几乎每几周变一次，这类 PR 价值最高。
- **文档改进**：尤其是"我按 README 做卡在哪"的具体记录。
- **许可证合规问题**：发现我们引用了不该引用的东西，请直接指出。

## 不接受的

- 绕过 DRM / 付费墙 / 验证码的功能。
- 批量爬取、账号池、代理池这类"规模化抓取"能力。
- 把第三方**无 LICENSE** 或 **GPL/AGPL** 的代码/二进制打包进本仓库。
- 引入不必要的依赖（能 stdlib 解决就别加包）。

---

> 如果你是来**复查/审阅**这个项目的：先读 [REVIEWER-NOTES.md](REVIEWER-NOTES.md)——它把「环境缺失」和「代码缺陷」分开列了，能省掉大半无效排查。

## 开发环境

```bash
git clone https://github.com/EliasVossCat/video-to-note
cd video-to-note
python -m pip install -r requirements.txt
python scripts/doctor.py          # 应该能跑，缺模型不算失败
python tests/smoke.py             # 不下载模型也能过的冒烟测试
python tests/regression.py        # 用临时材料验证导入、重跑和文件操作
```

模型（1.6GB）只在真正转写时需要：

```bash
python scripts/setup.py model --name turbo
```

---

## 代码约定

| 项 | 要求 |
| --- | --- |
| Python | 3.10+，只用 stdlib + `requirements.txt` 里的包 |
| 入口 | 每个脚本都能 `--help`，参数用 argparse |
| 路径 | **不写死任何本机路径**，统一走 `scripts/paths.py` |
| 失败 | 出错要打印「怎么办」，不能只抛 traceback |
| 退出码 | 0 成功；非 0 表示失败（脚本可被上游判断） |
| 注释 | 说明"为什么这么写"（尤其是踩过的坑），不写"这行在干什么" |

---

## 提交 PR

1. **一个 PR 一件事**。平台修复和文档改写请分开。
2. **附证据**：改了平台适配，请给出
   - 测试链接（公开的，或你自己的作品）
   - 实测日期
   - 命令与实际输出（截取关键几行）
3. **说明影响面**：会不会改变 `evidence.json` 字段？会不会让老用户配置失效？
4. CI 必须绿（`tests/smoke.py` 在两个系统上过）。

### 平台接口变了怎么办

先开 issue，标题写 `[platform] 抖音: detail 接口 403`，附：

- 症状（HTTP 状态码 / 报错原文）
- 你试过哪几条路（附源码或文档依据）
- 哪天测的

**不要**为了"能跑"去加随机 UA、代理池、重试轰炸——那只是把问题推给下一个维护者。

---

## 许可证

- 本仓库代码是 **MIT**。提交即表示你同意以 MIT 发布你的贡献。
- 引用第三方代码/片段前，确认**其许可证与 MIT 兼容**，并在 `THIRD-PARTY.md` 里登记。
- 不接收把 GPL/AGPL 项目代码并进来的 PR（会传染整个仓库）。

---

## 报告安全问题

不要在公开 issue 里贴：cookie、token、带签名的播放直链、账号截图。
用仓库的 Security 页面私信，或发邮件给维护者（见仓库 profile）。

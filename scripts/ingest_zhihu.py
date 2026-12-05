"""知乎导出物 -> evidence.json

输入是【知乎导出器】扩展的产物：单篇 .md，或 图片ZIP（<标题>/<标题>.md + assets/*.jpg）。
输出对齐 source-acquire 的 evidence.json：blocks + images + OCR。

用法：
    python zhihu_export_to_evidence.py --md "D:/down/xxx.md" --out research/证据/zhihu_xxx
    python zhihu_export_to_evidence.py --zip "D:/down/xxx.zip" --out research/证据/zhihu_xxx
"""
# 出处与致谢：导出物格式来自 locense/zhihu-exporter-extension（未声明 LICENSE）；本项目只解析其导出文件。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

TESS_EXE = None  # 运行期由 paths 解析
IMG_MD = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def tessdata_dir():
    return paths.tessdata()


def parse_frontmatter(text):
    """解析扩展写的 YAML 头（形如 key: "value"）。"""
    meta, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            head = text[3:end]
            body = text[end + 4 :].lstrip("\n")
            for line in head.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def split_blocks(body):
    blocks = []
    for para in re.split(r"\n\s*\n", body):
        para = para.strip()
        if not para:
            continue
        # 去掉纯图片引用行（图片单独进 images）
        if IMG_MD.fullmatch(para.replace("\n", "")):
            continue
        blocks.append(para)
    return blocks


def ocr(paths, lang="chi_sim+eng"):
    exe = paths.tesseract()
    data = tessdata_dir()
    if not exe or data is None:
        print("[ocr] 缺 tesseract 或语言包，跳过")
        return {}
    env = dict(os.environ, TESSDATA_PREFIX=str(data))
    out = {}
    for p in paths:
        try:
            r = subprocess.run([str(paths.tesseract()), str(p), "stdout", "-l", lang, "--psm", "6"],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env, timeout=180)
            text = " ".join((r.stdout or "").split())
            if len(text) >= 8:          # 太短的（logo、水印）不要
                out[str(p)] = text
        except Exception as error:
            print(f"[ocr] fail {Path(p).name} {type(error).__name__}")
    return out


def card_skeleton(ev, section_count):
    """生成「来源卡-骨架.md」：机械字段填好，判断类留空给人。"""
    st = ev["stats"]
    url = ev.get("url") or ""
    art_id = ""
    m = re.search(r"/p/(\d+)", url)
    if m:
        art_id = m.group(1)
    source_key = f"zhihu:article:{art_id}" if art_id else f"web:{hash(url) & 0xFFFFFFFF:012x}"
    date = (ev.get("published_at") or "")[:10]
    today = time.strftime("%Y-%m-%d")
    return f"""---
type: source
source_key: "{source_key}"
title: "{ev['title']}"
author: "{ev.get('author') or ''}"
url: "{url}"
source_type: article
date: {date}
created: {today}
last_used: {today}
status: seed
confidence: unverified
topics: []
---

# {ev['title']}

## 覆盖范围

- 取证方法：知乎导出器扩展（Markdown + 图片 ZIP）→ 本地转 evidence.json
- 实际读到：全文 —— {st['blocks']} 段 / {st['chars']:,} 字，{section_count} 个小节
- 没读到：无（正文完整）
- 画面核对：{st['images']} 张图已本地化；OCR 命中 {st['ocr_hit']} 张（仅印刷体可信，节点/照片类会出噪声）
- 证据文件：`evidence.json`（库外）

## 作者主张（作者的，不是我的）

1.
2.
3.

## 关键定位

| 位置 | 内容 | 触发类型 |
| --- | --- | --- |
| | | 反常识 / 可行动 / 可连接 |

## 我的判断

- 同意：
- 不同意：
- 存疑：

## 由此产生的命题卡

- [[]]
"""


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--md")
    g.add_argument("--zip")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ocr", action="store_true",
                    help="对图片跑 OCR（默认关：节点图/照片会产出大量噪声，实测会把字数从 6k 抬到 14k）")
    ap.add_argument("--card", action="store_true", help="同时生成「来源卡-骨架.md」（机械字段填好，判断留空）")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    md_path, img_dir = None, None

    if args.zip:
        with zipfile.ZipFile(args.zip) as z:
            z.extractall(out / "_raw")
        mds = list((out / "_raw").rglob("*.md"))
        if not mds:
            raise SystemExit("ZIP 里没有 .md")
        md_path = mds[0]
        candidates = list((out / "_raw").rglob("assets"))
        img_dir = candidates[0] if candidates else md_path.parent
    else:
        md_path = Path(args.md)
        img_dir = md_path.parent / "assets"

    meta, body = parse_frontmatter(md_path.read_text(encoding="utf-8", errors="replace"))
    blocks = split_blocks(body)

    # 收集正文引用的本地图片
    images = []
    for ref in dict.fromkeys(IMG_MD.findall(body)):
        if ref.startswith("http"):
            images.append({"src": ref, "local": None, "ocr_text": ""})
            continue
        p = (img_dir / Path(ref).name)
        if not p.exists():
            p = md_path.parent / ref
        images.append({"src": ref, "local": str(p) if p.exists() else None, "ocr_text": ""})

    if args.ocr:
        local = [i["local"] for i in images if i["local"]]
        hits = ocr(local)
        for i in images:
            if i["local"] and i["local"] in hits:
                i["ocr_text"] = hits[i["local"]]
        for i in images:
            if i["ocr_text"]:
                blocks.append(f"[图片文字] {i['ocr_text']}")
        print(f"[ocr] 命中 {sum(1 for i in images if i['ocr_text'])}/{len(images)} 张")

    evidence = {
        "title": meta.get("title") or md_path.stem,
        "author": meta.get("author"),
        "url": meta.get("source"),
        "published_at": meta.get("published_at"),
        "content_type": meta.get("content_type", "article"),
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "method": "zhihu-exporter",
        "blocks": blocks,
        "images": images,
        "stats": {
            "chars": sum(len(b) for b in blocks),
            "blocks": len(blocks),
            "images": len(images),
            "ocr_hit": sum(1 for i in images if i["ocr_text"]),
        },
    }
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
    s = evidence["stats"]
    print(f"[done] {evidence['title'][:30]}")
    print(f"       blocks={s['blocks']} chars={s['chars']} images={s['images']} ocr={s['ocr_hit']}")
    print(f"       -> {out / 'evidence.json'}")

    if args.card:
        sections = sum(1 for line in body.splitlines() if line.startswith("## "))
        card = out / "来源卡-骨架.md"
        card.write_text(card_skeleton(evidence, sections), encoding="utf-8")
        print(f"       -> {card}（主张/定位/判断留空，等人填）")


if __name__ == "__main__":
    main()

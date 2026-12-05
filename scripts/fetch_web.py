"""图文帖取证：URL -> evidence.json（正文段落 + 图片 + 图片内文字）

对应"视频之外的第二类来源"：推特/知乎/博客/公众号等 **文字 + 图片** 的帖子。

设计要点：
1. 正文抽取用 trafilatura（实测 54KB 页面 -> 8514 字正文 + 图片链接）。
2. 直连拿不到（知乎 403、X 超时、需要登录）时，用 Playwright 带你的浏览器配置抓渲染后 DOM。
3. 图片落盘 + sha256 去重，可选 tesseract OCR（图内文字进 blocks，图表型图靠 VLM 另做）。
4. 产物结构对齐 source-acquire 的 evidence.json，只是把 segments 换成 blocks/images。

用法：
    python scripts/fetch_web.py <url> --out-dir out [--profile <浏览器配置目录>] [--no-images] [--no-ocr]
"""
# 出处与致谢：正文抽取使用 adbar/trafilatura（Apache-2.0）。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urljoin

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

IMG_MD = re.compile(r"!\[[^\]]*\]\((https?://[^)\s]+)\)")


def tesseract_path():
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Filee/engines/tesseract/tesseract.exe"
    return base if base.exists() else shutil.which("tesseract")


def tessdata_dir():
    """语言包位置：由 paths 统一解析（config > ~/.video-to-note/models/tessdata）。"""
    return paths.tessdata()


def fetch_html(url, profile=None, timeout_ms=30000):
    """先直连抽，失败再上真浏览器。返回 (html, method)。"""
    import trafilatura

    try:
        html = trafilatura.fetch_url(url)
        if html and len(html) > 2000:
            return html, "http"
    except Exception:
        pass

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        if profile:
            ctx = p.chromium.launch_persistent_context(profile, headless=True)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
        else:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(locale="zh-CN")
            page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(2500)  # 等懒加载
        html = page.content()
        title = page.title()
        ctx.close()
    return html, f"playwright:{title[:40]}"


def download_images(md_text, out_dir):
    """把 markdown 里的图片下到本地，返回 [(原URL, 本地路径)]。"""
    import urllib.request

    out_dir.mkdir(parents=True, exist_ok=True)
    got = []
    for url in dict.fromkeys(IMG_MD.findall(md_text)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = resp.read()
            ext = os.path.splitext(url.split("?")[0])[1].lower() or ".jpg"
            if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                ext = ".jpg"
            name = hashlib.sha256(url.encode()).hexdigest()[:16] + ext
            path = out_dir / name
            path.write_bytes(data)
            got.append((url, str(path)))
        except Exception as error:
            print(f"[img] fail {url[:70]} {type(error).__name__}")
    return got


def ocr_images(pairs, lang="chi_sim+eng"):
    exe = tesseract_path()
    tessdata = tessdata_dir()
    if not exe:
        return {}
    if tessdata is None or not (Path(tessdata) / "chi_sim.traineddata").exists():
        print("[ocr] 缺 chi_sim.traineddata，跳过 OCR")
        return {}
    env = dict(os.environ, TESSDATA_PREFIX=str(tessdata))
    result = {}
    for _, path in pairs:
        try:
            out = subprocess.run(
                [str(exe), str(path), "stdout", "-l", lang, "--psm", "6"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=env, timeout=120,
            )
            text = " ".join((out.stdout or "").split())
            if text:
                result[path] = text
        except Exception as error:
            print(f"[ocr] fail {Path(path).name} {type(error).__name__}")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--profile", help="浏览器用户配置目录（登录墙站点用）")
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--no-ocr", action="store_true")
    args = ap.parse_args()

    import trafilatura

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    html, method = fetch_html(args.url, args.profile)
    md = trafilatura.extract(
        html, include_images=True, include_links=False, output_format="markdown"
    ) or ""
    blocks = [p.strip() for p in md.split("\n\n") if p.strip()]
    title = (re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I) or [None, ""])[1].strip()

    pairs = [] if args.no_images else download_images(md, out / "images")
    ocr = {} if (args.no_ocr or not pairs) else ocr_images(pairs)

    for path, text in ocr.items():
        blocks.append(f"[图片文字] {text}")

    evidence = {
        "title": re.sub(r"\s+", " ", title)[:120],
        "url": args.url,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "method": method,
        "blocks": blocks,
        "images": [
            {"src": src, "local": path, "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16],
             "ocr_text": ocr.get(path, "")}
            for src, path in pairs
        ],
        "stats": {"chars": sum(len(b) for b in blocks), "blocks": len(blocks), "images": len(pairs),
                  "ocr_hit": len(ocr)},
    }
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
    s = evidence["stats"]
    print(f"[done] method={method} blocks={s['blocks']} chars={s['chars']} "
          f"images={s['images']} ocr_hit={s['ocr_hit']}")


if __name__ == "__main__":
    main()

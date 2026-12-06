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
import os
import re
import subprocess
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import evidence
import paths
from source_card import write_card

IMG_MD = re.compile(r"!\[[^\]]*\]\(<?([^)>\s]+)>?(?:\s+\"[^\"]*\")?\)")
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
               "image/bmp": ".bmp", "image/avif": ".avif"}
MAX_IMAGE = 10 << 20


def tessdata_dir():
    """语言包位置：由 paths 统一解析（config > ~/.video-to-note/models/tessdata）。"""
    return paths.tessdata()


def extract_article(html, url):
    import trafilatura

    md = trafilatura.extract(html, url=url, include_images=True, include_links=False,
                             output_format="markdown") or ""
    blocks = [text for block in md.split("\n\n") if (text := IMG_MD.sub("", block).strip())]
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    title = " ".join(unescape(match[1]).split())[:160] if match else ""
    images = []
    for ref in IMG_MD.findall(md):
        resolved = urljoin(url, ref)
        if urlsplit(resolved).scheme in {"http", "https"} and resolved not in images:
            images.append(resolved)
        if len(images) == 50:
            break
    return title, blocks, images


def fetch_article(url, profile=None, timeout_ms=30000):
    """Try the browser when the direct response yields no extractable article."""
    import trafilatura

    try:
        html = trafilatura.fetch_url(url)
        if html:
            article = extract_article(html, url)
            if article[1] or article[2]:
                return article, "http", url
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
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if response is not None and response.status >= 400:
                raise ValueError(f"页面返回 HTTP {response.status}")
            html, resolved = page.content(), page.url
            article = extract_article(html, resolved)
        finally:
            ctx.close()
    return article, "playwright", resolved


def image_records(urls, directory, *, origin=None, run_ocr=False):
    """Always retain public references. Only download same-origin assets when requested."""
    import hashlib
    import urllib.request

    def authority(url):
        parts = urlsplit(url)
        return parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)

    class SameOrigin(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, msg, headers, newurl):
            if authority(newurl) != authority(origin):
                return None
            return super().redirect_request(request, fp, code, msg, headers, newurl)

    opener = urllib.request.build_opener(SameOrigin()) if origin else None
    images = []
    pairs = []
    total = 0
    for url in urls:
        try:
            ref = evidence.source_url(url)
            item = {"src": ref, "local": None, "ocr_text": ""}
            images.append(item)
            if opener is None or authority(url) != authority(origin) or total >= 50 << 20:
                continue
            req = urllib.request.Request(url, headers={"User-Agent": "video-to-note"})
            with opener.open(req, timeout=15) as response:
                extension = IMAGE_TYPES.get(response.headers.get_content_type())
                data = response.read(MAX_IMAGE + 1) if extension else b""
            if not data or len(data) > MAX_IMAGE or total + len(data) > 50 << 20:
                continue
            total += len(data)
            digest = hashlib.sha256(data).hexdigest()
            relative = f"images/{digest}{extension}"
            path = directory / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            item.update(local=relative, sha256=digest)
            pairs.append((url, str(path)))
        except Exception as error:
            print(f"[img] 图片仅保留引用：{type(error).__name__}")
    if run_ocr and pairs:
        results = ocr_images(pairs)
        for item in images:
            if item["local"]:
                item["ocr_text"] = results.get(str(directory / item["local"]), "")
    return images


def ocr_images(pairs, lang="chi_sim+eng"):
    exe = paths.tesseract()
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
            if out.returncode == 0 and text:
                result[path] = text
        except Exception as error:
            print(f"[ocr] fail {Path(path).name} {type(error).__name__}")
    return result


def ingest(url, directory, *, profile=None, no_images=False, no_ocr=False, title=None):
    evidence.source_url(url)
    (page_title, blocks, refs), method, resolved = fetch_article(url, profile)
    if not blocks and (no_images or not refs):
        raise ValueError("未抽取到正文或图片，请提供已授权的 Markdown / ZIP 导出物")
    images = [] if no_images else image_records(refs, directory, origin=resolved, run_ocr=not no_ocr)
    return evidence.publish(directory, {
        "title": title or page_title,
        "url": resolved,
        "method": method,
        "coverage": {"status": "unknown", "reason": "网页抽取结果可能受到页面结构或访问状态影响"},
        "blocks": blocks,
        "images": images,
    })


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--profile", help="浏览器用户配置目录（登录墙站点用）")
    ap.add_argument("--no-images", action="store_true")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--card", action="store_true")
    args = ap.parse_args()

    out = Path(args.out_dir)
    try:
        result = ingest(args.url, out, profile=args.profile, no_images=args.no_images, no_ocr=args.no_ocr)
        if args.card:
            write_card(out, result)
    except Exception as error:
        ap.exit(1, f"网页导入失败（{type(error).__name__}）。请检查页面访问状态，或导入已授权的导出物。\n")
    print(f"[done] {result['stats']['blocks']} 个正文块 → {out / 'evidence.json'}")


if __name__ == "__main__":
    main()

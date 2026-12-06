"""抖音取流：给作品 ID 或分享链接 -> 拿到音频文件（优先音轨，省 92% 流量）

原理：抖音没有纯 HTTP 路径（SSR 已空、detail 接口浏览器外 403），但播放器自己
必须去 CDN 下载媒体。用真浏览器打开页面，监听 `douyinvod.com` 的 200/206 响应，
把那条 URL 截下来，再带 Referer/UA 重放下载。

用法：
    python douyin_capture.py 7705708005354298530 --out research/证据/douyin_7705
    python douyin_capture.py "https://v.douyin.com/xxxx/" --out out
    python douyin_capture.py <id> --headed        # 无头被拦时用有头再试一次

产物：<out>/audio.m4a（或 video.mp4）+ <out>/capture.json
退出码：0 成功；2 取流失败（风控/作品不可见）
"""
# 出处与致谢：方案参考 yangyanlu06/douyin-api-bypass、Awake118/douyin-ai-video-downloader；失败症状见 Ikalus1988/MisakaNet 的教训记录。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import evidence
from file_ops import write_json

# Windows 控制台默认不是 UTF-8，打印 ✓/✗ 会崩；统一切成 UTF-8（不改变管道输出）
import sys as _sys
for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")
MEDIA_HINT = ("douyinvod.com", "zjcdn.com", "douyinpic.com")


def parse_id(text: str) -> str:
    m = re.fullmatch(r"(\d{15,25})", text.strip()) or re.fullmatch(r"/video/(\d{15,25})/?", urlsplit(text).path)
    if not m:
        raise ValueError("找不到抖音作品 ID")
    return m.group(1)


def work_url(text):
    if re.fullmatch(r"\d{15,25}", text.strip()):
        return f"https://www.douyin.com/video/{parse_id(text)}"
    match = re.search(r"https?://[^\s<>\"'，。；！）】]+", text)
    if match is None:
        raise ValueError("请提供抖音作品 ID、作品链接或分享文本")
    url = match[0].rstrip(").,!")
    host = urlsplit(url).hostname
    if host == "v.douyin.com":
        evidence.source_url(url)
        return url
    if host not in {"www.douyin.com", "douyin.com"}:
        raise ValueError("请提供抖音官方作品链接")
    evidence.source_url(url)
    return f"https://www.douyin.com/video/{parse_id(url)}"


def capture(url: str, headless=True, wait_ms=12000):
    from playwright.sync_api import sync_playwright

    hits, title = [], ""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(locale="zh-CN", user_agent=UA,
                                  viewport={"width": 1440, "height": 900})
        page = ctx.new_page()

        def on_response(resp):
            u = resp.url
            host = urlsplit(u).hostname or ""
            if any(host == h or host.endswith("." + h) for h in MEDIA_HINT) and resp.status in (200, 206):
                if u not in hits:
                    hits.append(u)

        page.on("response", on_response)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(wait_ms)
        title = (page.title() or "")[:120]
        resolved = page.url
        player = page.locator("video").evaluate_all(
            "items => items.length === 1 ? {url: items[0].currentSrc, duration: Number.isFinite(items[0].duration) ? items[0].duration : null} : {}")
        browser.close()
    return hits, title, resolved, player


def pick(hits, player_url=""):
    candidates = {"audio": {}, "video": {}}
    player = urlsplit(player_url or "")
    for url in hits:
        parts = urlsplit(url)
        if player.scheme in {"http", "https"} and parts._replace(fragment="") == player._replace(fragment=""):
            return url, "video", "player_url"
        hint = parts.path + "?" + parts.query
        kind = "audio" if "media-audio" in hint else "video" if ("media-video" in hint or "avc1" in hint) else None
        if kind:
            candidates[kind][parts._replace(fragment="")] = url
    for kind in ("audio", "video"):
        matches = candidates[kind]
        if len(matches) == 1:
            return next(iter(matches.values())), kind, "single_candidate"
        if matches:
            break
    return None, None, None


def download(url: str, dest: Path, referer="https://www.douyin.com/"):
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": referer})
    partial = dest.with_suffix(".part")
    try:
        with urllib.request.urlopen(req, timeout=120) as r, partial.open("wb") as fh:
            received = r.headers.get("Content-Length")
            if r.headers.get_content_type().startswith("text/") or r.headers.get_content_type() == "application/json":
                raise ValueError("返回内容不是媒体")
            if r.status == 206:
                interval = re.fullmatch(r"bytes 0-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
                if interval is None or int(interval[1]) + 1 != int(interval[2]):
                    raise ValueError("服务器只返回了媒体的一部分")
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        size = partial.stat().st_size
        if size == 0 or (received is not None and size != int(received)):
            raise ValueError("下载大小与声明不符")
        partial.replace(dest)
        return size
    finally:
        partial.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="作品 ID 或分享链接")
    ap.add_argument("--out", required=True)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--wait-ms", type=int, default=12000)
    args = ap.parse_args()

    try:
        url = work_url(args.target)
    except ValueError as error:
        ap.exit(2, f"抖音链接无效：{error}\n")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for headless in ([False] if args.headed else [True, False]):
        print(f"[open] {url} headless={headless}", flush=True)
        try:
            hits, title, resolved, player = capture(url, headless=headless, wait_ms=args.wait_ms)
            canonical = work_url(resolved)
            aweme_id = parse_id(canonical)
            if urlsplit(url).hostname != "v.douyin.com" and parse_id(url) != aweme_id:
                raise ValueError("打开的页面与请求作品不一致")
        except Exception as error:
            print(f"[open] 失败 {type(error).__name__}，请检查作品链接或运行 setup.py playwright", flush=True)
            continue
        print(f"[hits] {len(hits)} 条媒体请求 | 标题: {title[:40]}", flush=True)
        target, kind, match = pick(hits, player.get("url"))
        if not target:
            print("[hits] 无法可靠选择媒体，可能有多个作品请求", flush=True)
            continue
        suffix = ".m4a" if kind == "audio" else ".mp4"
        dest = out / (f"audio{suffix}" if kind == "audio" else f"video{suffix}")
        try:
            size = download(target, dest)
        except Exception as error:
            print(f"[download] 失败 {type(error).__name__}，请提供可播放的原片或音轨", flush=True)
            continue
        meta = {"aweme_id": aweme_id, "page": canonical, "title": title, "kind": kind,
                "file": dest.name, "bytes": size, "media_match": match,
                "expected_duration": player.get("duration"),
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        write_json(out / "capture.json", meta)
        print(f"[done] {kind} -> {dest} ({size/1048576:.1f}MB)", flush=True)
        return 0

    print("[fail] 没截到可下载的媒体（风控/作品不可见/异地限制）", flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())

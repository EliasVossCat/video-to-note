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
import json
import re
import sys
import time
from pathlib import Path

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
    m = re.search(r"/video/(\d{15,25})", text) or re.search(r"(\d{15,25})", text)
    if not m:
        raise SystemExit(f"认不出版本 ID：{text}")
    return m.group(1)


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
            if any(h in u for h in MEDIA_HINT) and resp.status in (200, 206):
                if u not in hits:
                    hits.append(u)

        page.on("response", on_response)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(wait_ms)
        title = (page.title() or "")[:120]
        # 混入 related 流：只保留页面主视频附近的（用时长/标题无法区分时，取最早出现的 audio）
        browser.close()
    return hits, title


def pick(hits):
    audio = [u for u in hits if "media-audio" in u]
    video = [u for u in hits if "media-video" in u or "avc1" in u]
    return (audio[0] if audio else (video[0] if video else None),
            "audio" if audio else ("video" if video else None))


def download(url: str, dest: Path, referer="https://www.douyin.com/"):
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": referer})
    with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
    return dest.stat().st_size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="作品 ID 或分享链接")
    ap.add_argument("--out", required=True)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--wait-ms", type=int, default=12000)
    args = ap.parse_args()

    aweme_id = parse_id(args.target)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    url = f"https://www.douyin.com/video/{aweme_id}"

    for headless in ([False] if args.headed else [True, False]):
        print(f"[open] {url} headless={headless}", flush=True)
        try:
            hits, title = capture(url, headless=headless, wait_ms=args.wait_ms)
        except Exception as error:
            print(f"[open] 失败 {type(error).__name__}: {error}", flush=True)
            continue
        print(f"[hits] {len(hits)} 条媒体请求 | 标题: {title[:40]}", flush=True)
        target, kind = pick(hits)
        if not target:
            continue
        suffix = ".m4a" if kind == "audio" else ".mp4"
        dest = out / (f"audio{suffix}" if kind == "audio" else f"video{suffix}")
        try:
            size = download(target, dest)
        except Exception as error:
            print(f"[download] 失败 {type(error).__name__}: {error}（签名可能已过期）", flush=True)
            continue
        meta = {"aweme_id": aweme_id, "page": url, "title": title, "kind": kind,
                "file": str(dest), "bytes": size, "url": target,
                "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        (out / "capture.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[done] {kind} -> {dest} ({size/1048576:.1f}MB)", flush=True)
        return 0

    print("[fail] 没截到可下载的媒体（风控/作品不可见/异地限制）", flush=True)
    return 2


if __name__ == "__main__":
    sys.exit(main())

"""从公开抖音作品页或分享链接采集播放器提供的媒体。"""
# 出处与致谢：方案参考 yangyanlu06/douyin-api-bypass、Awake118/douyin-ai-video-downloader；失败症状见 Ikalus1988/MisakaNet 的教训记录。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import evidence
from file_ops import write_json

# Windows 控制台默认不是 UTF-8，打印 ✓/✗ 会崩；统一切成 UTF-8（不改变管道输出）
import sys as _sys
for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MEDIA_HINT = ("douyinvod.com", "zjcdn.com", "douyinpic.com")
SHORT_HOST = "v.douyin.com"
WORK_HOSTS = {"douyin.com", "www.douyin.com", "iesdouyin.com", "www.iesdouyin.com"}
URL_PATTERN = re.compile(r"https?://[^\s<>\"'，。；！）】]+")
WORK_ID = re.compile(r"/(?:share/)?video/(\d{15,25})/?")
BROWSER_CHANNELS = ("msedge", "chrome")


class AccessUnavailable(ValueError):
    """A public page or media response requires access we do not have."""


def parse_id(text: str) -> str:
    m = re.fullmatch(r"(\d{15,25})", text.strip()) or WORK_ID.fullmatch(urlsplit(text).path)
    if not m:
        raise ValueError("找不到抖音作品 ID")
    return m.group(1)


def share_url(text):
    for match in URL_PATTERN.finditer(text):
        url = match[0].rstrip(").,!")
        if urlsplit(url).hostname in WORK_HOSTS | {SHORT_HOST}:
            return url
    return None


def work_url(text):
    if re.fullmatch(r"\d{15,25}", text.strip()):
        return f"https://www.douyin.com/video/{parse_id(text)}"
    url = share_url(text)
    if url is None:
        raise ValueError("请提供抖音作品 ID、作品链接或分享文本")
    evidence.source_url(url)
    parts = urlsplit(url)
    if parts.hostname == SHORT_HOST:
        if not re.fullmatch(r"/[A-Za-z0-9_-]+/?", parts.path):
            raise ValueError("分享短链缺少有效路径")
        return f"https://{SHORT_HOST}{parts.path}"
    return f"https://www.douyin.com/video/{parse_id(url)}"


def resolve_share_redirect(url):
    """Read the first public redirect and keep browser navigation as a fallback."""
    if urlsplit(url).hostname != SHORT_HOST:
        return None

    class FirstResponse(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    try:
        with urllib.request.build_opener(FirstResponse()).open(url, timeout=8):
            return None
    except urllib.error.HTTPError as response:
        try:
            if response.code in {401, 403, 429}:
                raise AccessUnavailable(f"短链返回 HTTP {response.code}") from response
            location = response.headers.get("Location")
            if not 300 <= response.code < 400 or not location:
                return None
            target = urljoin(url, location)
            if urlsplit(target).hostname not in WORK_HOSTS | {SHORT_HOST}:
                raise AccessUnavailable("短链未指向抖音官方作品页")
            try:
                canonical = work_url(target)
            except ValueError:
                return None
            return canonical if urlsplit(canonical).hostname != SHORT_HOST else None
        finally:
            response.close()
    except (urllib.error.URLError, TimeoutError):
        return None


def load_work(page, url, hits):
    def open_page(target):
        # A canonical link can be checked as soon as its document response commits.
        # Short links may still need their normal page scripts to resolve the work.
        stage = "domcontentloaded" if urlsplit(target).hostname == SHORT_HOST else "commit"
        response = page.goto(target, wait_until=stage, timeout=45000)
        if response is not None and response.status >= 400:
            raise AccessUnavailable(f"公开作品页返回 HTTP {response.status}")
        try:
            return parse_id(work_url(page.url))
        except ValueError as error:
            raise AccessUnavailable("链接未打开可确认的公开作品页") from error

    work_id = open_page(url)
    if urlsplit(url).hostname != SHORT_HOST and parse_id(url) != work_id:
        raise AccessUnavailable("打开的页面与请求作品不一致")
    page_url = urlsplit(page.url)
    canonical = f"https://www.douyin.com/video/{work_id}"
    if page_url.hostname != "www.douyin.com" or page_url.path.rstrip("/") != f"/video/{work_id}":
        # Mobile share pages can load their own preview media.
        hits.clear()
        if open_page(canonical) != work_id:
            raise AccessUnavailable("作品跳转后无法确认身份")
    return canonical


def describe_open_error(error):
    """把 Playwright/网络异常翻译成可执行的提示（不要把真实原因吞掉）。"""
    name = type(error).__name__
    detail = str(error).strip().splitlines()[0][:160] if str(error).strip() else ""
    text = f"{name}: {detail}" if detail else name
    lowered = f"{name} {detail}".lower()
    if "executable doesn't exist" in lowered or "just installed" in lowered or "install" in lowered and "browser" in lowered:
        return f"{text} → 浏览器未安装，运行 python scripts/setup.py playwright"
    if "net::err_" in lowered or "err_connection" in lowered or "err_name" in lowered or "err_proxy" in lowered:
        return f"{text} → 网络被重置或不可达，检查代理/VPN 后重试"
    if "timeout" in lowered:
        return f"{text} → 页面响应超时，可稍后重试或导入本地字幕与原片"
    return f"{text} → 检查作品链接，并确认浏览器可用（setup.py playwright）"


def capture(url: str, headless=True, wait_ms=12000, channel=None):
    from playwright.sync_api import TimeoutError as BrowserTimeout
    from playwright.sync_api import sync_playwright

    url = resolve_share_redirect(url) or url
    hits, title = [], ""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, channel=channel)
        ctx = browser.new_context(locale="zh-CN", viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        media_urls = set()

        def is_candidate(resp):
            host = urlsplit(resp.url).hostname or ""
            return resp.status in (200, 206) and any(host == h or host.endswith("." + h) for h in MEDIA_HINT)

        def looks_like_media(resp):
            if not is_candidate(resp):
                return False
            content_type = resp.headers.get("content-type", "").lower()
            return content_type.startswith(("audio/", "video/")) or any(
                marker in resp.url for marker in ("media-audio", "media-video", "avc1"))

        def on_response(resp):
            if not is_candidate(resp) or resp.url in hits:
                return
            hits.append(resp.url)
            if looks_like_media(resp):
                media_urls.add(resp.url)

        try:
            page.on("response", on_response)
            canonical = load_work(page, url, hits)
            if not media_urls.intersection(hits):
                try:
                    page.wait_for_event("response", predicate=looks_like_media, timeout=45000)
                except BrowserTimeout:
                    pass
            page.wait_for_timeout(wait_ms)
            if work_url(page.url) != canonical:
                raise AccessUnavailable("播放前页面已离开目标作品")
            title = (page.title() or "")[:120]
            gate_title = re.sub(r"\s*[-|｜]\s*抖音$", "", title).strip()
            if gate_title in {"请完成安全验证", "安全验证", "访问验证", "登录抖音", "抖音登录"}:
                raise AccessUnavailable("作品页要求登录或验证")
            player = page.locator("video").evaluate_all(
                "items => items.length === 1 ? {url: items[0].currentSrc, duration: Number.isFinite(items[0].duration) ? items[0].duration : null} : {}")
            user_agent = page.evaluate("navigator.userAgent")
        finally:
            browser.close()
    return hits, title, canonical, player, user_agent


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


def download(url: str, dest: Path, *, referer, user_agent):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Referer": referer})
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
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--headed", action="store_true", help="仅使用有窗口浏览器")
    mode.add_argument("--headless-only", action="store_true", help="仅使用无头浏览器")
    ap.add_argument("--browser-channel", choices=BROWSER_CHANNELS, default=os.environ.get("V2N_DOUYIN_BROWSER"),
                    help="使用系统已安装的 Edge / Chrome")
    ap.add_argument("--wait-ms", type=int, default=12000)
    args = ap.parse_args()
    if args.browser_channel is not None and args.browser_channel not in BROWSER_CHANNELS:
        ap.error("V2N_DOUYIN_BROWSER 须为 msedge 或 chrome")

    try:
        url = work_url(args.target)
    except ValueError as error:
        ap.exit(2, f"抖音链接无效：{error}\n")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    modes = (False,) if args.headed else (True,) if args.headless_only else (True, False)
    for headless in modes:
        print(f"[open] {url} headless={headless}", flush=True)
        try:
            hits, title, canonical, player, user_agent = capture(
                url, headless=headless, wait_ms=args.wait_ms, channel=args.browser_channel)
            aweme_id = parse_id(canonical)
        except AccessUnavailable as error:
            ap.exit(2, f"[抖音] {error}。可改用已授权的字幕或原片。\n")
        except Exception as error:
            print(f"[open] 失败 {describe_open_error(error)}", flush=True)
            continue
        print(f"[作品] {canonical} | {title[:40]}", flush=True)
        target, kind, match = pick(hits, player.get("url"))
        if not target:
            reason = "页面未返回可识别的媒体请求" if not hits else "无法将候选媒体可靠关联到作品"
            print(f"[hits] {reason}", flush=True)
            continue
        suffix = ".m4a" if kind == "audio" else ".mp4"
        dest = out / (f"audio{suffix}" if kind == "audio" else f"video{suffix}")
        try:
            size = download(target, dest, referer=canonical, user_agent=user_agent)
        except urllib.error.HTTPError as error:
            if error.code in {401, 403, 429}:
                ap.exit(2, f"[抖音] 媒体返回 HTTP {error.code}。可改用已授权的字幕或原片。\n")
            print(f"[download] 媒体返回 HTTP {error.code}", flush=True)
            continue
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

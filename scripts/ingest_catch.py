"""猫抓 -> 本地流水线：一条命令把抓到的媒体 URL 变成证据包

猫抓的「调用程序 / 自定义协议」（`invokeText`）可以把 `${url}` `${referer}` `${cookie}`
交给任意本地命令。本脚本就是那个命令。

用法（手工）：
    python catcatch_ingest.py --url "https://.../a.mp4" --referer "https://..." --out research/证据/cc-xxx

猫抓设置里的 invokeText 模板：
    pipeline:"python D:\\AI\\DSH工作区\\tools\\catcatch_ingest.py --url \"${url}\" --referer \"${referer}\" --cookie \"${cookie}\" --out D:\\AI\\DSH工作区\\research\\证据\\cc-${now}"

为什么需要 Referer/Cookie：很多站的媒体有防盗链，裸请求 403（实测 w3schools 就是）。
"""
# 出处与致谢：配置项与推送协议读自 xifangczy/cat-catch（GPL-3.0）；本项目只消费其输出，未复制代码。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import evidence

BASE = Path(__file__).resolve().parent
TRANSCRIBE = Path(__file__).resolve().parent / "transcribe.py"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")
MEDIA_EXT = (".mp4", ".m4a", ".mkv", ".webm", ".mov", ".mp3", ".wav", ".aac", ".ts", ".flv")


def guess_ext(url: str) -> str:
    path = url.split("?")[0].lower()
    for e in MEDIA_EXT:
        if path.endswith(e):
            return e
    return ".mp4"


def download(url: str, dest: Path, referer: str = "", cookie: str = "") -> int:
    evidence.source_url(url)
    headers = {"User-Agent": UA, "Accept": "*/*", "Range": "bytes=0-"}
    req = urllib.request.Request(url, headers=headers)
    if referer:
        req.add_unredirected_header("Referer", referer)
    if cookie:
        req.add_unredirected_header("Cookie", cookie)
    partial = dest.with_suffix(".part")
    try:
        with urllib.request.urlopen(req, timeout=120) as r, partial.open("wb") as fh:
            ctype = r.headers.get_content_type()
            expected = r.headers.get("Content-Length")
            if ctype.startswith("text/") or ctype == "application/json":
                raise ValueError(f"返回的不是媒体（{ctype}）")
            if r.status == 206:
                interval = re.fullmatch(r"bytes 0-(\d+)/(\d+)", r.headers.get("Content-Range", ""))
                if interval is None or int(interval[1]) + 1 != int(interval[2]):
                    raise ValueError("服务器只返回了媒体的一部分")
            while chunk := r.read(1 << 20):
                fh.write(chunk)
        size = partial.stat().st_size
        if not size or (expected is not None and size != int(expected)):
            raise ValueError("媒体下载不完整")
        partial.replace(dest)
        return size
    finally:
        partial.unlink(missing_ok=True)


def transcribe(media: Path, out: Path, model, *, title, url):
    cmd = [sys.executable, str(TRANSCRIBE), str(media), "--out-dir", str(out),
           "--device", "auto", "--srt", "--simplify", "--method", "catcatch+local-asr"]
    if model:
        cmd.extend(["--model", model])
    if title:
        cmd.extend(["--title", title])
    if url:
        cmd.extend(["--source-url", url])
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "")[-400:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--referer", default="")
    ap.add_argument("--cookie", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--source-url", help="原始作品页面，可用于生成稳定的来源键")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model")
    ap.add_argument("--no-transcribe", action="store_true", help="只下载，不转写")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    media = out / f"media{guess_ext(args.url)}"

    print("[get ] 下载所选媒体", flush=True)
    try:
        size = download(args.url, media, args.referer, args.cookie)
    except urllib.error.HTTPError as e:
        print(f"[fail] HTTP {e.code}（多半是缺 Referer/Cookie 的防盗链）")
        return 2
    except (OSError, ValueError) as error:
        print(f"[fail] {type(error).__name__}：请检查媒体响应与导出文件", file=sys.stderr)
        return 2
    if size < 10_000:
        print(f"[warn] 只有 {size}B，可能是错误页或防盗链，继续前先确认")
    print(f"[ok  ] {media.name} {size/1048576:.1f}MB", flush=True)

    if args.no_transcribe:
        return 0

    try:
        transcribe(media, out, args.model, title=args.title, url=args.source_url)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        ap.exit(1, f"媒体已保存，转写失败：{error}\n")
    print(f"[done] {out / 'evidence.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

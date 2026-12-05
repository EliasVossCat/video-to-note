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
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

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


def source_key(url: str) -> str:
    m = re.search(r"/video/(\d{15,25})", url)
    if m:
        return f"douyin:{m.group(1)}"
    m = re.search(r"(BV[0-9A-Za-z]{10})", url)
    if m:
        return f"bilibili:{m.group(1)}:p1"
    return f"web:{hashlib.sha1(url.encode()).hexdigest()[:12]}"


def download(url: str, dest: Path, referer: str = "", cookie: str = "") -> int:
    headers = {"User-Agent": UA, "Accept": "*/*", "Range": "bytes=0-"}
    if referer:
        headers["Referer"] = referer
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as r, dest.open("wb") as fh:
        ctype = (r.headers.get("Content-Type") or "").lower()
        if ctype.startswith(("text/", "application/json")) or "html" in ctype:
            raise ValueError(f"返回的不是媒体（Content-Type={ctype}），可能是防盗链/错误页")
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
    return dest.stat().st_size


def transcribe(media: Path, out: Path, model: str) -> dict:
    cmd = [sys.executable, str(TRANSCRIBE), str(media), "--out-dir", str(out),
           "--model", model, "--device", "auto", "--srt", "--simplify"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "")[-400:])
    return json.loads((out / "evidence.json").read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--referer", default="")
    ap.add_argument("--cookie", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="turbo")
    ap.add_argument("--no-transcribe", action="store_true", help="只下载，不转写")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    media = out / f"media{guess_ext(args.url)}"

    print(f"[get ] {args.url[:110]}", flush=True)
    try:
        size = download(args.url, media, args.referer, args.cookie)
    except urllib.error.HTTPError as e:
        print(f"[fail] HTTP {e.code}（多半是缺 Referer/Cookie 的防盗链）")
        return 2
    except Exception as e:
        print(f"[fail] {type(e).__name__}: {e}")
        return 2
    if size < 10_000:
        print(f"[warn] 只有 {size}B，可能是错误页或防盗链，继续前先确认")
    print(f"[ok  ] {media.name} {size/1048576:.1f}MB", flush=True)

    if args.no_transcribe:
        return 0

    ev = transcribe(media, out, args.model)
    ev.update({
        "title": args.title or ev.get("title") or media.stem,
        "url": args.url,
        "referer": args.referer,
        "method": "catcatch+local-asr",
        "source_key": source_key(args.url),
        "source": "cat-catch",
    })
    (out / "evidence.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    n = len(ev["segments"])
    print(f"[done] {ev['title'][:30]} | {n} 段 | source_key={ev['source_key']}")
    if n == 0:
        print("[warn] 0 段：这段媒体里没有语音（纯音乐/无人声），不是失败")
        print("       要画面就抽帧：python tools/grab_frames.py", media)
    return 0


if __name__ == "__main__":
    sys.exit(main())

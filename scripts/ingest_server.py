"""本地接收端：浏览器里抛过来的「页面 HTML」-> evidence.json

用途：让运行在你已登录浏览器里的脚本（油猴 / 控制台片段）把当前页面交出来，
由本机完成抽正文、下图片、OCR，避免在页面里做重活，也避免把 cookie 交出去。

启动：
    python ingest_server.py --port 8000 --root research/证据

接口：
    POST /ingest
    body: {"url": "...", "title": "...", "html": "<html>...", "note": "可选"}
    resp: {"ok": true, "dir": "...", "stats": {...}}

    GET  /health  -> {"ok": true}
"""
import argparse
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import trafilatura

from fetch_web import download_images, ocr_images  # 复用同一套逻辑

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

ROOT = paths.evidence_root()


def slug(text, fallback="page"):
    text = re.sub(r"[^\w\u4e00-\u9fa5-]+", "-", (text or ""))[:60].strip("-")
    return text or fallback


def process(payload: dict) -> dict:
    url = payload.get("url") or ""
    title = (payload.get("title") or "").strip()
    html = payload.get("html") or ""
    if len(html) < 500:
        raise ValueError("html 太短，可能没取到正文")

    md = trafilatura.extract(html, include_images=True, include_links=False, output_format="markdown") or ""
    blocks = [b.strip() for b in md.split("\n\n") if b.strip()]

    out = ROOT / f"{time.strftime('%Y%m%d-%H%M%S')}-{slug(title)}"
    out.mkdir(parents=True, exist_ok=True)
    pairs = download_images(md, out / "images")
    ocr = ocr_images(pairs)

    for path, text in ocr.items():
        blocks.append(f"[图片文字] {text}")

    evidence = {
        "title": title,
        "url": url,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "method": f"browser:{payload.get('note') or 'userscript'}",
        "blocks": blocks,
        "images": [
            {"src": src, "local": str(path), "ocr_text": ocr.get(path, "")}
            for src, path in pairs
        ],
        "stats": {"chars": sum(len(b) for b in blocks), "blocks": len(blocks),
                  "images": len(pairs), "ocr_hit": len(ocr)},
    }
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"dir": str(out), **evidence["stats"]}


class Handler(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.end_headers()

    def do_GET(self):
        self._json(200, {"ok": True, "hint": "POST /ingest with {url,title,html}"})

    def do_POST(self):
        if not self.path.startswith("/ingest"):
            self._json(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            result = process(payload)
            print(f"[ingest] {result}", flush=True)
            self._json(200, {"ok": True, **result})
        except Exception as error:
            print(f"[ingest] fail {type(error).__name__}: {error}", flush=True)
            self._json(400, {"ok": False, "error": f"{type(error).__name__}: {error}"})


def main():
    global ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--root", default=str(paths.evidence_root()))
    args = ap.parse_args()
    ROOT = Path(args.root)
    ROOT.mkdir(parents=True, exist_ok=True)
    print(f"listening http://{args.host}:{args.port}/ingest -> {ROOT}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()

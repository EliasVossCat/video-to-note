"""Receive an explicitly selected page from the browser on a loopback port."""

import argparse
import hmac
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import evidence
import paths
from fetch_web import extract_article, image_records

MAX_PAYLOAD = 5 << 20


def process(payload, root):
    if not isinstance(payload, dict):
        raise ValueError("请求须为 JSON 对象")
    url = payload.get("url")
    html = payload.get("html")
    title = payload.get("title", "")
    if not isinstance(url, str) or not evidence.source_url(url) or not isinstance(html, str) or not isinstance(title, str):
        raise ValueError("请提供 URL、HTML 和可选标题")
    page_title, blocks, refs = extract_article(html, url)
    if not blocks and not refs:
        raise ValueError("未抽取到正文或图片")
    key = paths.key_for_url(evidence.source_url(url))
    out = root / f"browser-{evidence.digest([key, blocks, refs])[:24]}"
    data = evidence.publish(out, {
        "title": title.strip() or page_title,
        "url": url,
        "method": "browser:html",
        "coverage": {"status": "unknown", "reason": "页面由浏览器提交，抽取范围待核对"},
        "blocks": blocks,
        "images": image_records(refs, out),
    })
    return {"dir": str(out), **data["stats"]}


class Handler(BaseHTTPRequestHandler):
    def cors(self):
        origin = self.headers.get("Origin")
        if origin and origin in self.server.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

    def respond(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if self.path != "/ingest" or self.headers.get("Origin") not in self.server.origins:
            self.respond(403, {"ok": False})
            return
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        code = 200 if self.path == "/health" else 404
        self.respond(code, {"ok": code == 200})

    def do_POST(self):
        if self.path != "/ingest":
            self.respond(404, {"ok": False})
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.server.origins:
            self.respond(403, {"ok": False, "error": "来源站点未授权"})
            return
        supplied = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(supplied, f"Bearer {self.server.token}".encode()):
            self.respond(401, {"ok": False, "error": "缺少接收令牌"})
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"ok": False, "error": "请发送 application/json"})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_PAYLOAD:
                self.respond(413, {"ok": False, "error": "请求须小于 5 MiB"})
                return
            self.connection.settimeout(15)
            payload = json.loads(self.rfile.read(size))
            result = process(payload, self.server.root)
        except (ValueError, OSError) as error:
            self.respond(400, {"ok": False, "error": f"导入失败：{type(error).__name__}"})
            return
        except ImportError:
            self.respond(503, {"ok": False, "error": "请先安装网页抽取依赖"})
            return
        self.respond(200, {"ok": True, **result})


def allowed_origin(value):
    base = urlsplit(value)
    if base.scheme not in {"http", "https"} or not base.hostname or base.username or base.path or base.query or base.fragment:
        raise argparse.ArgumentTypeError("--origin 需要完整站点源（小写协议和域名，可带端口）")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", choices=("127.0.0.1",))
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--origin", action="append", default=[], type=allowed_origin)
    args = parser.parse_args()
    root = args.root or paths.evidence_root()
    root.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("V2N_INGEST_TOKEN") or secrets.token_urlsafe(32)
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        server.root, server.origins, server.token = root, set(args.origin), token
        print(f"接收端：http://{args.host}:{server.server_port}/ingest → {root}", flush=True)
        if not os.environ.get("V2N_INGEST_TOKEN"):
            print(f"本次会话的 Bearer 令牌：{token}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())

"""通过已启动的云析桥接提交下载。下载后用 ingest_yunx.py 导入选定任务。"""
# 出处与致谢：桥接协议读自 tidain/YunX-Desktop（AGPL-3.0）；本项目只调用其本机接口，未复制或链接其代码。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlsplit

import evidence
import paths

PORTS = range(37021, 37031)
UA = "Mozilla/5.0"  # 桥接不校验 UA，仅避免某些代理拦截


def http_json(url, payload=None, token=None, timeout=8):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json", "User-Agent": UA}
    if token:
        headers["X-YunX-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode() or "{}")


def discover():
    """扫描端口区间，返回 (port, token)。"""
    for p in PORTS:
        try:
            status, body = http_json(f"http://127.0.0.1:{p}/ping", timeout=2)
            if status == 200 and body.get("token"):
                return p, body["token"]
        except Exception:
            continue
    return None, None


def bridge_request(url, platform, title, qn, mode):
    page = evidence.source_url(url)
    if not page:
        raise ValueError("请提供作品页面地址")
    host = urlsplit(page).hostname
    if host == "b23.tv" or host == "bilibili.com" or host.endswith(".bilibili.com") or platform == "bilibili":
        key = paths.key_for_url(page).split(":")
        if key[0] != "bilibili" or not key[1].lower().startswith("bv"):
            raise ValueError("云析桥接需要完整的 B 站 BV 作品链接。请先在浏览器打开短链或 AV 链接")
        pages = parse_qs(urlsplit(url).query, keep_blank_values=True).get("p", ["1"])
        if pages != ["1"]:
            raise ValueError("云析桥接只处理第 1 P。请用支持分 P 的工具导出所选分 P，再用 ingest.py 导入")
        bvid = "BV" + key[1][2:]
        return "/bili", {"bvid": bvid, "pageUrl": f"https://www.bilibili.com/video/{bvid}",
                         "qn": qn, "mode": mode, "title": title}
    return "/video", {"platform": platform, "url": page, "title": title, "pageUrl": page}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--platform", default="", help="douyin / bilibili / weibo / acfun / xhs …（留空让它自己判）")
    ap.add_argument("--title", default="")
    ap.add_argument("--qn", type=int, default=0, help="B站清晰度（80=1080P）")
    ap.add_argument("--mode", default="merge")
    ap.add_argument("--db", help=argparse.SUPPRESS)
    ap.add_argument("--watch", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--timeout", type=int, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.watch or args.db is not None or args.timeout is not None:
        ap.error("云析桥接的应答只有接收状态。请直接提交，再用 ingest_yunx.py --dry-run 核对已完成任务")
    try:
        path, payload = bridge_request(args.url, args.platform, args.title, args.qn, args.mode)
    except ValueError as error:
        ap.error(str(error))

    port, token = discover()
    if not port:
        print("[fail] 没探到云析桥接（37021-37030）。请先启动云析，并确认它正在运行。")
        return 2
    print(f"[bridge] 127.0.0.1:{port} {path}", flush=True)
    try:
        status, body = http_json(f"http://127.0.0.1:{port}{path}", payload, token=token, timeout=30)
    except urllib.error.HTTPError as e:
        print(f"[fail] HTTP {e.code}：{e.read().decode(errors='replace')[:200]}")
        return 1
    except Exception as e:
        print(f"[fail] {type(e).__name__}: {e}")
        return 1
    if status != 200 or not isinstance(body, dict) or body.get("ok") is not True:
        print("[fail] 云析未确认接收，请检查应用中的下载队列")
        return 1
    print("[accepted] 云析已接收请求。下载完成后运行 python scripts/ingest_yunx.py --dry-run 查找任务")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""云析桥接提交：扫端口拿 token -> 直接让它解析并下载（无需点 GUI）

依据它的开源实现（AGPL-3.0，桌面端官方仓库 tidain/YunX-Desktop）：
- 桥接服务监听 127.0.0.1:37021–37030（BrowserBridgeServer.PORT_START/PORT_END）
- `GET /ping` 返回本次进程的随机 token
- 带 `X-YunX-Token` 头 `POST /video {platform,url,title,pageUrl}` 静默入队（不弹窗）
- B站用 `/bili {bvid,pageUrl,qn,mode,title}`

所以「云析只能手动」是不成立的：只要它**正在运行**，任何本地脚本都能提交任务。

用法：
    python yunx_submit.py "https://www.douyin.com/video/7705708005354298530" --platform douyin
    python yunx_submit.py "https://www.bilibili.com/video/BV1xx411c7mD" --platform bilibili --qn 80
    python yunx_submit.py <url> --watch          # 提交后等它下载完成，打印落盘路径

前提：云析已启动（没有运行时会提示"未检测到桥接"）。
"""
# 出处与致谢：桥接协议读自 tidain/YunX-Desktop（AGPL-3.0）；本项目只调用其本机接口，未复制或链接其代码。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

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


def db_snapshot(db_dir: Path):
    tmp = Path(tempfile.mkdtemp(prefix="yunx-submit-"))
    for name in ("yunx.db", "yunx.db-wal", "yunx.db-shm"):
        src = db_dir / name
        if src.exists():
            shutil.copy2(src, tmp / name)
    conn = sqlite3.connect(tmp / "yunx.db")
    return conn


def watch(db_dir: Path, since_id: int, timeout=180):
    """等新任务下完（status=3 且大小齐）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            conn = db_snapshot(db_dir)
            row = conn.execute(
                "select id,status,fileName,savePath,totalSize,downloadedSize "
                "from download_task where id > ? order by id desc limit 1", (since_id,)
            ).fetchone()
        except Exception:
            row = None
        if row:
            tid, status, fname, save, total, done = row
            if status == 3 and total and done and total == done:
                return {"id": tid, "file": save, "bytes": total, "title": fname}
            print(f"  … id={tid} status={status} {done or 0}/{total or 0}", flush=True)
        time.sleep(3)
    return None


SUBMISSIONS = Path(__file__).resolve().parent / "yunx_submissions.json"


def remember(task_id, url, platform):
    """把 task_id -> 原始链接记下来，供摄入时回填 source_key。"""
    data = {}
    if SUBMISSIONS.exists():
        try:
            data = json.loads(SUBMISSIONS.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[str(task_id)] = {"url": url, "platform": platform,
                          "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    SUBMISSIONS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--platform", default="", help="douyin / bilibili / weibo / acfun / xhs …（留空让它自己判）")
    ap.add_argument("--title", default="")
    ap.add_argument("--qn", type=int, default=0, help="B站清晰度（80=1080P）")
    ap.add_argument("--mode", default="merge")
    ap.add_argument("--db", default=None, help="云析 Xinxi 目录；缺省自动探测")
    ap.add_argument("--watch", action="store_true", help="等下载完成并打印路径")
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()

    port, token = discover()
    if not port:
        print("[fail] 没探到云析桥接（37021-37030）。请先启动云析，并确认它正在运行。")
        return 2
    print(f"[bridge] 127.0.0.1:{port} token={token[:8]}…", flush=True)

    db_dir = Path(args.db) if args.db else (paths.yunx_db() or Path(""))
    since = 0
    try:
        conn = db_snapshot(db_dir)
        since = conn.execute("select coalesce(max(id),0) from download_task").fetchone()[0]
    except Exception as error:
        print(f"[warn] 读库失败（--watch 会不可用）：{error}")

    is_bili = "bilibili.com" in args.url or "b23.tv" in args.url
    if is_bili:
        path, payload = "/bili", {"bvid": "", "pageUrl": args.url, "qn": args.qn,
                                  "mode": args.mode, "title": args.title}
    else:
        path, payload = "/video", {"platform": args.platform, "url": args.url,
                                   "title": args.title, "pageUrl": args.url}

    print(f"[post] {path} {json.dumps(payload, ensure_ascii=False)[:160]}", flush=True)
    try:
        status, body = http_json(f"http://127.0.0.1:{port}{path}", payload, token=token, timeout=30)
    except urllib.error.HTTPError as e:
        print(f"[fail] HTTP {e.code}：{e.read().decode(errors='replace')[:200]}")
        return 1
    except Exception as e:
        print(f"[fail] {type(e).__name__}: {e}")
        return 1
    print(f"[resp] {status} {body}", flush=True)
    if not body.get("ok", True):
        return 1

    if args.watch:
        print("[watch] 等下载完成…", flush=True)
        got = watch(db_dir, since, timeout=args.timeout)
        if got:
            print(f"[done] #{got['id']} {got['bytes']/1048576:.1f}MB -> {got['file']}")
            remember(got["id"], args.url, args.platform)
            print(f"       下一步：python tools/yunx_ingest.py")
        else:
            print("[timeout] 没等到完成状态，去看云析下载页")
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

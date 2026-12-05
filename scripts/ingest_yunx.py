"""云析任务摄入：轮询它的 SQLite 任务库，把新下好的视频喂给本地 ASR

背景：云析（YunX-Desktop）是 GUI，无法命令它下载；但它把每个任务写进
`Xinxi\\yunx.db` 的 `download_task` 表。所以反过来：它下完，我们轮询取走。

设计要点：
1. 运行中的 SQLite 不能直连 → 连同 `-wal`/`-shm` 复制到临时目录再读。
2. `status=3` 才是完成（本机 4 条完成记录均为此值）。
3. **DB 有记录 ≠ 文件还在**（实测 id=62 的文件已被清理）→ 必须校验存在性。
4. 游标记在 JSON 里，已处理过的任务不重复跑；跳过项单独记账。

用法：
    python yunx_ingest.py --dry-run                 # 只看会处理哪些
    python yunx_ingest.py                           # 真跑（下载目录 → evidence）
    python yunx_ingest.py --db D:/tmp/yunx-test     # 指定另一份库（测试用）
"""
# 出处与致谢：桥接与数据库结构读自 tidain/YunX-Desktop（AGPL-3.0）；未复制其代码。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

BASE = Path(__file__).resolve().parent
TRANSCRIBE = Path(__file__).resolve().parent / "transcribe.py"
DEFAULT_DB = None  # 运行期由 paths 探测
SUBMISSIONS = BASE / "yunx_submissions.json"
QUERY = """
SELECT id, platform, fileName, savePath, totalSize, createTime
FROM download_task
WHERE platform LIKE 'video_%' AND status = 3
  AND totalSize = downloadedSize AND id > ?
ORDER BY id
"""


def load_db(db_dir: Path, workdir: Path) -> sqlite3.Connection:
    """复制 db + wal + shm 到临时目录再打开，避免锁库。"""
    got = False
    for name in ("yunx.db", "yunx.db-wal", "yunx.db-shm"):
        src = db_dir / name
        if src.exists():
            shutil.copy2(src, workdir / name)
            got = got or name == "yunx.db"
    if not got:
        raise SystemExit(f"没找到 yunx.db：{db_dir}")
    return sqlite3.connect(workdir / "yunx.db")


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"cursor": 0, "done": [], "skipped": []}


def save_state(path: Path, state: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def load_submissions() -> dict:
    if SUBMISSIONS.exists():
        try:
            return json.loads(SUBMISSIONS.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def source_key_for(url: str) -> str:
    """有原始链接就按库规范生成 source_key，否则退回弱键。"""
    import hashlib
    import re as _re
    m = _re.search(r"/video/(\d{15,25})", url or "")
    if m:
        return f"douyin:{m.group(1)}"
    m = _re.search(r"(BV[0-9A-Za-z]{10})", url or "")
    if m:
        return f"bilibili:{m.group(1)}:p1"
    m = _re.search(r"/p/(\d+)", url or "")
    if m:
        return f"zhihu:article:{m.group(1)}"
    return f"web:{hashlib.sha1((url or '').encode()).hexdigest()[:12]}"


def transcribe(media: Path, out_dir: Path, model: str) -> dict:
    cmd = [sys.executable, str(TRANSCRIBE), str(media), "--out-dir", str(out_dir),
           "--model", model, "--device", "auto"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "")[-500:])
    return json.loads((out_dir / "evidence.json").read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="云析 Xinxi 目录；缺省自动探测")
    ap.add_argument("--out-root", default=str(paths.evidence_root()))
    ap.add_argument("--state", default=str(paths.HOME / "yunx_state.json"))
    ap.add_argument("--model", default="turbo")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--reprocess", type=int, help="重跑指定任务 id（忽略游标）")
    args = ap.parse_args()

    db_dir = Path(args.db) if args.db else (paths.yunx_db() or Path(""))
    state_path = Path(args.state)
    state = load_state(state_path)
    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    tmp = Path(tempfile.mkdtemp(prefix="yunx-ingest-"))
    try:
        conn = load_db(db_dir, tmp)
        if args.reprocess:
            rows = conn.execute(QUERY.replace("id > ?", "id = ?"), (args.reprocess,)).fetchall()
        else:
            rows = conn.execute(QUERY, (state["cursor"],)).fetchall()[: args.limit]
        submissions = load_submissions()
    finally:
        pass

    print(f"[db] {db_dir} | 游标 {state['cursor']} | 待处理 {len(rows)}", flush=True)
    if not rows:
        print("[done] 没有新任务")
        return 0

    ok = skip = fail = 0
    for row in rows:
        tid, platform, fname, save_path, size, _ = row
        path = Path(save_path) if save_path else None
        tag = f"#{tid} {platform} {(fname or '')[:36]}"

        if not path or not path.exists():
            print(f"[skip] {tag} —— 文件不在：{save_path}", flush=True)
            state["skipped"].append({"id": tid, "reason": "file_missing", "path": str(save_path)})
            state["cursor"] = max(state["cursor"], tid)
            skip += 1
            continue

        out_dir = out_root / f"yunx-{tid}"
        print(f"[run ] {tag} -> {out_dir}", flush=True)
        if args.dry_run:
            ok += 1
            continue
        try:
            ev = transcribe(path, out_dir, args.model)
        except Exception as error:
            print(f"[fail] {tag}: {error}", flush=True)
            fail += 1
            continue

        sub = submissions.get(str(tid)) or {}
        url = sub.get("url", "")
        ev.update({
            "title": Path(fname).stem if fname else path.stem,
            "url": url,
            "method": "yunx-db+local-asr",
            "source_key": source_key_for(url) if url else f"yunx:task:{tid}",
            "needs_source_key": not bool(url),
            "yunx": {"task_id": tid, "platform": platform, "save_path": str(path), "bytes": size},
        })
        (out_dir / "evidence.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
        state["done"].append({"id": tid, "out": str(out_dir)})
        state["cursor"] = max(state["cursor"], tid)
        print(f"[ok  ] {tag} -> {ev['stats'] if 'stats' in ev else (len(ev['segments']), 'segments')}", flush=True)
        ok += 1

    if not args.dry_run:
        save_state(state_path, state)
        print(f"[state] {state_path}")
    print(f"[done] 成功 {ok} / 跳过 {skip} / 失败 {fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

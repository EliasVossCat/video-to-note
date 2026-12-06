"""Import completed YunX downloads, keeping failed tasks eligible for retry."""

import argparse
import json
import sqlite3
import subprocess
import sys
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path

import evidence
import paths
from file_ops import locked, write_json

SCRIPTS = Path(__file__).resolve().parent
QUERY = """
SELECT id, platform, fileName, savePath
FROM download_task
WHERE platform LIKE 'video_%' AND status = 3
  AND totalSize = downloadedSize
ORDER BY id
"""


def load_state(path):
    if not path.exists():
        return {}
    saved = json.loads(path.read_text(encoding="utf-8"))
    if "tasks" in saved:
        if not isinstance(saved["tasks"], dict):
            raise ValueError("云析任务状态格式无效")
        return saved["tasks"]
    # Earlier versions advanced a cursor across failures. Only import successful IDs.
    return {str(row["id"]): {"status": "done", "out": row["out"]} for row in saved.get("done", [])}


def read_jobs(db_dir):
    file = (db_dir / "yunx.db").resolve(strict=True)
    uri = f"{file.as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as con:
        return con.execute(QUERY).fetchall()


def completed(state, job, out):
    entry = state.get(str(job[0]), {})
    if entry.get("status") != "done":
        return False
    try:
        file = out / f"yunx-{job[0]}" / "evidence.json"
        data = json.loads(file.read_text(encoding="utf-8"))
        return not evidence.validate(data, legacy=True)
    except (OSError, ValueError):
        return False


def transcribe(media, out, args, *, title, url):
    cmd = [sys.executable, str(SCRIPTS / "transcribe.py"), str(media), "--out-dir", str(out),
           "--device", "auto", "--method", "yunx-db+local-asr", "--title", title, "--srt"]
    if args.model:
        cmd += ["--model", args.model]
    if url:
        cmd += ["--source-url", url]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "转写失败")[-500:].strip())


def process(args, db_dir, out):
    state = load_state(args.state)
    rows = read_jobs(db_dir)
    if args.reprocess is not None:
        rows = [row for row in rows if row[0] == args.reprocess]
        if not rows:
            raise ValueError("未找到指定的已下载任务")
    else:
        rows = [row for row in rows if not completed(state, row, out)]
        rows.sort(key=lambda row: (state.get(str(row[0]), {}).get("attempted_at", ""), row[0]))
        rows = rows[:args.limit]
    print(f"[云析] 待处理 {len(rows)} 项")
    errors = 0
    for tid, platform, filename, save_path in rows:
        path = Path(save_path) if save_path else None
        target = out / f"yunx-{tid}"
        print(f"[{'预览' if args.dry_run else '处理'}] #{tid} {platform} → {target}")
        if args.dry_run:
            print(f"       原料：{save_path or filename or '路径缺失'}")
            continue
        record = {"attempted_at": datetime.now(timezone.utc).isoformat(), "out": str(target)}
        try:
            if not path or not path.is_file():
                raise FileNotFoundError("原料文件缺失，请检查云析下载目录")
            transcribe(path, target, args, title=Path(filename).stem if filename else path.stem, url=args.source_url)
            record["status"] = "done"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            print(f"[失败] #{tid}：{error}", file=sys.stderr)
            record["status"] = "failed"
            errors += 1
        state[str(tid)] = record
        write_json(args.state, {"version": 2, "tasks": state})
    return int(bool(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="云析 Xinxi 目录")
    parser.add_argument("--out-root", type=Path)
    parser.add_argument("--state", default=paths.HOME / "yunx_state.json", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", default=20, type=int)
    parser.add_argument("--reprocess", help="重跑指定任务", type=int)
    parser.add_argument("--source-url", help="和 --reprocess 同用，为已核对的任务指定原作品地址")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit 须为正整数")
    if args.source_url is not None:
        if args.reprocess is None:
            parser.error("--source-url 须和 --reprocess 同时使用")
        try:
            args.source_url = evidence.source_url(args.source_url)
        except ValueError as error:
            parser.error(str(error))
        if not args.source_url:
            parser.error("--source-url 须为原作品地址")
    db_dir = args.db or paths.yunx_db()
    if db_dir is None:
        parser.error("找不到云析任务库，请启动云析或用 --db 指定 Xinxi 目录")
    try:
        out = args.out_root or (Path(paths.get("evidence_root") or paths.HOME / "evidence"))
        if not args.dry_run:
            args.state.parent.mkdir(parents=True, exist_ok=True)
        with (nullcontext() if args.dry_run else locked(args.state.parent, args.state.name + ".lock")):
            return process(args, db_dir, out)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"云析导入失败：{error}\n")


if __name__ == "__main__":
    sys.exit(main())

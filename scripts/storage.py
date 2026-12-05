"""存储管理：视频/音频/证据的生命周期

存储位置**可配置**：
  1. 优先读 `tools/storage_config.json`（{"video_root": "...", "evidence_root": "..."}）
  2. 其次环境变量 `NOTE_VIDEO_ROOT` / `NOTE_EVIDENCE_ROOT`
  3. 都没有就用默认：`E:\\学习\\笔记\\视频`

目录约定（默认布局）：
    <video_root>/incoming/   下载落地（临时，7 天）
    <video_root>/raw/        原始视频/音轨（7 天）
    <video_root>/frames/     帧图（按引用保留）
    research/证据/<name>/    证据包（永久，90 天后打包）

用法：
    python storage.py status
    python storage.py plan --days 7
    python storage.py gc --days 7 --apply
    python storage.py archive --days 90
    python storage.py init                 # 建目录
    python storage.py status --root D:/x   # 临时换根

规则见 docs：research/存储与清理设计-v1.md
"""
import argparse
import json
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

BASE = Path(__file__).resolve().parent
CONFIG_FILE = paths.CONFIG_FILE
DEFAULT_VIDEO_ROOT = ""
RAW_EXT = {".mp4", ".mkv", ".webm", ".mov", ".flv", ".ts", ".m4a", ".mp3", ".wav", ".flac"}

# 云析的下载目录：配置为空时沿用它的实际落点 D:\down
YUNX_FALLBACK = Path.home() / "Downloads"
LEGACY_DIRS = [Path.home() / "Downloads"]


def yunx_dir(cfg) -> Path:
    """云析下载目录：配置了就用配置，留空沿用 D:\\down（实测落点）。"""
    raw = (cfg.get("yunx_download_dir") or "").strip()
    if raw:
        return Path(raw)
    yx = paths.get("yunx_download_dir") or ""
    return Path(yx) if yx else YUNX_FALLBACK


def load_config(cli_root: str | None = None) -> dict:
    cfg = paths.load()
    if os.environ.get("NOTE_VIDEO_ROOT"):
        cfg["video_root"] = os.environ["NOTE_VIDEO_ROOT"]
    if os.environ.get("NOTE_EVIDENCE_ROOT"):
        cfg["evidence_root"] = os.environ["NOTE_EVIDENCE_ROOT"]
    if cli_root:
        cfg["video_root"] = cli_root
    return cfg


def video_root(cfg) -> Path:
    return paths.video_root()


def evidence_root(cfg) -> Path:
    return paths.evidence_root()


def raw_dirs(cfg):
    vr = video_root(cfg)
    return [vr / "incoming", vr / "raw", yunx_dir(cfg), *LEGACY_DIRS]


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def scan_raw(cfg, days: float):
    now = time.time()
    rows = []
    for root in raw_dirs(cfg):
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in RAW_EXT:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            age = (now - st.st_mtime) / 86400
            rows.append({"path": p, "size": st.st_size, "age_days": age, "expired": age >= days})
    return rows


def scan_evidence(cfg):
    er = evidence_root(cfg)
    rows = []
    if not er.exists():
        return rows
    for d in sorted(er.iterdir()):
        if not d.is_dir():
            continue
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        rows.append({"dir": d, "size": size, "evidence": (d / "evidence.json").exists(),
                     "age_days": (time.time() - d.stat().st_mtime) / 86400})
    return rows


def cmd_init(args):
    cfg = load_config(args.root)
    vr = video_root(cfg)
    for sub in ("incoming", "raw", "frames"):
        (vr / sub).mkdir(parents=True, exist_ok=True)
        print(f"[ok] {vr / sub}")
    evidence_root(cfg).mkdir(parents=True, exist_ok=True)
    print(f"[ok] {evidence_root(cfg)}")
    return 0


def cmd_status(args):
    cfg = load_config(args.root)
    raw = scan_raw(cfg, 7)
    ev = scan_evidence(cfg)
    rt = sum(r["size"] for r in raw)
    et = sum(r["size"] for r in ev)
    yd = yunx_dir(cfg)
    ysrc = "配置" if (cfg.get("yunx_download_dir") or "").strip() else "留空→沿用默认"
    print(f"存储根：{video_root(cfg)}")
    print(f"证据根：{evidence_root(cfg)}")
    print(f"云析下载目录：{yd}（{ysrc}）\n")
    print(f"原始媒体：{len(raw)} 个文件，{human(rt)}")
    for r in sorted(raw, key=lambda x: -x["size"])[:5]:
        print(f"  {human(r['size']):>8}  {r['age_days']:5.1f}天  {r['path']}")
    print(f"\n证据包：{len(ev)} 个目录，{human(et)}")
    for r in sorted(ev, key=lambda x: -x["size"])[:5]:
        flag = "" if r["evidence"] else "  ⚠️ 缺 evidence.json"
        print(f"  {human(r['size']):>8}  {r['age_days']:5.1f}天  {r['dir'].name}{flag}")
    print(f"\n合计：{human(rt + et)}")
    return 0


def cmd_plan(args):
    cfg = load_config(args.root)
    raw = [r for r in scan_raw(cfg, args.days) if r["expired"]]
    if not raw:
        print(f"没有超过 {args.days} 天的原始媒体")
        return 0
    total = sum(r["size"] for r in raw)
    print(f"可清理 {len(raw)} 个，释放 {human(total)}：")
    for r in sorted(raw, key=lambda x: -x["size"]):
        print(f"  {human(r['size']):>8}  {r['age_days']:5.1f}天  {r['path']}")
    print("\n（默认只看不删；确认后加 --apply）")
    return 0


def cmd_gc(args):
    cfg = load_config(args.root)
    raw = [r for r in scan_raw(cfg, args.days) if r["expired"]]
    if not raw:
        print(f"没有超过 {args.days} 天的原始媒体")
        return 0
    total = sum(r["size"] for r in raw)
    if not args.apply:
        print(f"[dry-run] 会删 {len(raw)} 个，释放 {human(total)}；加 --apply 执行")
        for r in sorted(raw, key=lambda x: -x["size"])[:10]:
            print(f"  {human(r['size']):>8}  {r['path']}")
        return 0
    freed = failed = 0
    log = []
    for r in raw:
        try:
            r["path"].unlink()
            freed += r["size"]
            log.append({"deleted": str(r["path"]), "bytes": r["size"],
                        "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        except OSError:
            failed += 1
    er = evidence_root(cfg)
    er.mkdir(parents=True, exist_ok=True)
    with (er / "gc-log.jsonl").open("a", encoding="utf-8") as fh:
        for row in log:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"[done] 删除 {len(log)} 个，释放 {human(freed)}，失败 {failed}")
    return 0


def cmd_archive(args):
    cfg = load_config(args.root)
    old = [r for r in scan_evidence(cfg) if r["age_days"] >= args.days and r["evidence"]
           and not (r["dir"].parent / (r["dir"].name + ".zip")).exists()]
    if not old:
        print(f"没有超过 {args.days} 天、且未打包的证据目录")
        return 0
    for r in old:
        zp = r["dir"].parent / (r["dir"].name + ".zip")
        if not args.apply:
            print(f"[dry-run] 会打包 {r['dir'].name} -> {zp.name}（{human(r['size'])}）")
            continue
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for f in r["dir"].rglob("*"):
                if f.is_file():
                    z.write(f, f.relative_to(r["dir"]))
        shutil.rmtree(r["dir"])
        print(f"[ok] {r['dir'].name} -> {zp.name}")
    return 0


def main():
    ap = argparse.ArgumentParser(
        epilog="示例：storage.py status | storage.py gc --days 7 --apply | storage.py archive --days 90")
    ap.add_argument("--root", help="临时覆盖视频根目录")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    p_plan = sub.add_parser("plan"); p_plan.add_argument("--days", type=float, default=7); p_plan.set_defaults(fn=cmd_plan)
    p_gc = sub.add_parser("gc"); p_gc.add_argument("--days", type=float, default=7); p_gc.add_argument("--apply", action="store_true"); p_gc.set_defaults(fn=cmd_gc)
    p_ar = sub.add_parser("archive"); p_ar.add_argument("--days", type=float, default=90); p_ar.add_argument("--apply", action="store_true"); p_ar.set_defaults(fn=cmd_archive)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

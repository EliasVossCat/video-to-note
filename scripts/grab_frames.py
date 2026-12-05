"""抽帧：从视频里按「每秒 N 帧」或「指定时间点」导出画面，供笔记核对

用的 ffmpeg 来自 Filee 引擎库（本机唯一完整的 ffmpeg 9.0.2），不需要 PATH。

用法：
    # 每秒 1 帧（13 分钟约 800 张，适合粗看）
    python grab_frames.py 视频.mp4 --out-dir research/证据/xxx/frames

    # 每 5 秒 1 帧（省空间）
    python grab_frames.py 视频.mp4 --out-dir out --every 5

    # 只抽关键时间点（推荐，笔记只需要几个锚点）
    python grab_frames.py 视频.mp4 --out-dir out --times 00:03:12 00:07:45 00:13:20

产物：jpg + index.json（每张对应的时间戳，便于喂笔记）
"""
# 出处与致谢：抽帧调用 FFmpeg（LGPL/GPL，按构建）。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

FFMPEG = None  # 运行期由 paths 解析
PROBE = None


def duration(media: Path) -> float:
    probe = paths.ffprobe()
    if not probe:
        return 0.0
    out = subprocess.run([str(probe), "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(media)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "")[-400:])
    return proc


def mmss(sec: float) -> str:
    return f"{int(sec)//60:02d}:{int(sec)%60:02d}"


def parse_time(text: str) -> float:
    parts = [int(p) for p in re.split(r"[:.]", text) if p.isdigit()]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return float(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--every", type=float, default=1.0, help="每 N 秒 1 帧（默认 1）")
    ap.add_argument("--times", nargs="*", help="只抽这些时间点，如 00:03:12")
    ap.add_argument("--max", type=int, default=400, help="最多导出多少张（防爆量）")
    ap.add_argument("--clean", action="store_true", help="先清空输出目录")
    args = ap.parse_args()

    ffmpeg = paths.ffmpeg()
    if not ffmpeg:
        raise SystemExit("找不到 ffmpeg：winget install Gyan.FFmpeg，或 python scripts/setup.py 后重试")
    media = Path(args.media)
    if not media.exists():
        raise SystemExit(f"媒体不存在：{media}")
    out = Path(args.out_dir)
    if args.clean and out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    total = duration(media)
    index = []

    if args.times:
        for t in args.times:
            sec = parse_time(t)
            name = f"shot_{mmss(sec).replace(':','-')}.jpg"
            dest = out / name
            run([str(paths.ffmpeg()), "-y", "-loglevel", "error", "-ss", f"{sec:.2f}", "-i", str(media),
                 "-frames:v", "1", "-q:v", "3", str(dest)])
            if dest.exists():
                index.append({"file": name, "t": round(sec, 2), "mmss": mmss(sec),
                              "bytes": dest.stat().st_size})
        mode = f"times×{len(args.times)}"
    else:
        fps = 1.0 / max(args.every, 0.1)
        before = {p.name for p in out.glob("frame_*.jpg")}
        run([str(paths.ffmpeg()), "-y", "-loglevel", "error", "-i", str(media),
             "-vf", f"fps={fps}", "-q:v", "3", str(out / "frame_%04d.jpg")])
        files = sorted(p for p in out.glob("frame_*.jpg") if p.name not in before)
        if len(files) > args.max:
            for extra in files[args.max:]:
                extra.unlink()
            files = files[: args.max]
        step = args.every
        for i, p in enumerate(files):
            sec = i * step
            index.append({"file": p.name, "t": round(sec, 2), "mmss": mmss(sec),
                          "bytes": p.stat().st_size})
        mode = f"every {args.every}s"

    meta = {"media": str(media), "duration": round(total, 2), "mode": mode,
            "count": len(index), "frames": index}
    (out / "index.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    size = sum(f["bytes"] for f in index) / 1048576
    print(f"[done] {mode} | 时长 {mmss(total)} | {len(index)} 张 | {size:.1f}MB -> {out}")
    if total and not args.times and total / args.every > args.max:
        print(f"[warn] 按 {args.every}s 应有约 {int(total/args.every)} 张，已截断到 {args.max}；"
              f"建议用 --every 5 或 --times 只抽锚点")
    return 0


if __name__ == "__main__":
    sys.exit(main())

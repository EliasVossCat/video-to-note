"""Save selected frames and an index with their requested timestamps."""

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import evidence
import paths
from file_ops import locked, write_json

OWNED_FRAME = re.compile(r"v2n-[a-f0-9]{12}-[0-9]+\.jpg")


def duration(media):
    probe = paths.ffprobe()
    if probe:
        cmd = [str(probe), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(media)]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        try:
            value = float(result.stdout.strip())
            if result.returncode == 0 and evidence.number(value) and value:
                return value
        except ValueError:
            pass
    return None


def parse_time(text):
    if ":" in text:
        match = re.fullmatch(r"(?:(\d+):)?(\d+):([0-5]\d(?:\.\d+)?)", text)
        if not match or (match[1] is not None and int(match[2]) >= 60):
            raise ValueError(f"无效的时间点：{text}")
        value = int(match[1] or 0) * 3600 + int(match[2]) * 60 + float(match[3])
    else:
        value = float(text)
    if not evidence.number(value):
        raise ValueError("时间点须为非负有限秒数")
    return round(value, 3)


def run(ffmpeg, *args):
    command = [str(ffmpeg), "-nostdin", "-y", "-loglevel", "error", *map(str, args)]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-300:] or "FFmpeg 抽帧失败")


def export(media, out, args, ffmpeg):
    total = duration(media)
    if args.times is not None:
        times = sorted(set(parse_time(text) for text in args.times))
        if len(times) > args.max:
            raise ValueError("指定时间点超过 --max，请减少时间点或调整上限")
        if total is not None and times[-1] >= total:
            raise ValueError("指定时间点超出视频总时长")
        step = None
    else:
        times = None
        step = args.every if total is None else max(args.every, total / args.max)
    stat = media.stat()
    series = evidence.digest([str(media), stat.st_mtime_ns, stat.st_size, times, step, args.max])[:12]
    old = []
    index = out / "index.json"
    if args.clean and index.is_file() and not index.is_symlink():
        previous = json.loads(index.read_text(encoding="utf-8"))
        old = [row["file"] for row in previous.get("frames", []) if OWNED_FRAME.fullmatch(row.get("file", ""))]
    frames = []
    with tempfile.TemporaryDirectory(dir=out, prefix=".frames-") as staging:
        tmp = Path(staging)
        if times is None:
            run(ffmpeg, "-i", media, "-vf", f"fps=1/{step:.9f}:start_time=0",
                "-frames:v", args.max, "-q:v", 3, tmp / "%09d.jpg")
            pairs = [(file, i * step) for i, file in enumerate(sorted(tmp.glob("*.jpg")))]
        else:
            pairs = []
            for i, timestamp in enumerate(times, 1):
                file = tmp / f"{i:09d}.jpg"
                run(ffmpeg, "-ss", f"{timestamp:.3f}", "-i", media, "-frames:v", 1, "-q:v", 3, file)
                if not file.is_file():
                    raise ValueError(f"{evidence.stamp(timestamp)} 无可用画面")
                pairs.append((file, timestamp))
        if not pairs:
            raise ValueError("该媒体没有可用画面")
        for i, (file, timestamp) in enumerate(pairs, 1):
            name = f"v2n-{series}-{i:04d}.jpg"
            target = out / name
            if target.is_symlink():
                raise ValueError(f"抽帧目标不可使用链接：{name}")
            file.replace(target)
            frames.append({"file": name, "t": round(timestamp, 3), "mmss": f"{int(timestamp)//60:02d}:{int(timestamp)%60:02d}",
                           "bytes": target.stat().st_size})
    write_json(index, {"media": str(media), "duration": total, "mode": "times" if times is not None else "interval",
                       "timestamp_basis": "requested_time", "step_seconds": step, "count": len(frames), "frames": frames})
    current = {frame["file"] for frame in frames}
    for name in set(old) - current:
        previous_frame = out / name
        if previous_frame.is_file() and not previous_frame.is_symlink():
            previous_frame.unlink()
    return len(frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--every", type=float, default=1.0, help="抽帧间隔秒数，长视频按上限拉大")
    mode.add_argument("--times", nargs="+", help="指定时间，如 00:03:12.500 或 192.5")
    parser.add_argument("--max", type=int, default=400)
    parser.add_argument("--clean", action="store_true", help="成功后清理上一份索引中本工具生成的旧帧")
    args = parser.parse_args()
    if args.max < 1 or not math.isfinite(args.every) or args.every < 0.1:
        parser.error("--max 须为正数，--every 须至少为 0.1 秒")
    ffmpeg = paths.ffmpeg()
    if not ffmpeg:
        parser.error("找不到 FFmpeg，请安装或用 setup.py config --ffmpeg 指定路径")
    try:
        media = args.media.resolve(strict=True)
        out = args.out_dir.absolute()
        if out.resolve() != out:
            raise ValueError("请使用实际输出目录")
        out.mkdir(parents=True, exist_ok=True)
        with locked(out):
            count = export(media, out, args, ffmpeg)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"抽帧失败：{error}\n")
    print(f"[完成] {count} 张 → {out / 'index.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""SRT / WebVTT 字幕 -> evidence.json（平台字幕或用户自备字幕）

有些来源拿不到音轨、只有字幕文件：
- B站 UP 主上传的 CC 字幕（用 Bili23 导出 SRT）
- 网友/课程提供的 SRT
- 别的工具已经转好的字幕

用法：
    python scripts/from_srt.py 字幕.srt --source-url "https://..." --out-dir evidence/bili_x
    python scripts/from_srt.py 字幕.srt --out-dir out --title "课程第 3 讲"
"""
import argparse
import hashlib
import re
from pathlib import Path

import evidence
from file_ops import write_bytes

STAMP = r"(?:(\d+):)?([0-5]\d):([0-5]\d)[,.](\d{3})"


def to_sec(h, m, s, ms):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_srt(text: str):
    rows = []
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    is_vtt = text.startswith(("WEBVTT\n", "WEBVTT ", "WEBVTT\t"))
    if is_vtt:
        _, _, text = text.partition("\n\n")
    for block in re.split(r"\n[ \t]*\n", text.strip()):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        if is_vtt and re.match(r"^(?:STYLE|REGION|NOTE)(?:\s|$)", lines[0]):
            continue
        if lines[0].strip().isdigit() or (is_vtt and "-->" not in lines[0]):
            lines = lines[1:]
        if not lines:
            continue
        m = re.fullmatch(rf"{STAMP}\s*-->\s*{STAMP}(?:\s+.*)?", lines[0].strip())
        if not m:
            raise ValueError(f"无法解析时间轴：{lines[0][:60]}")
        start = to_sec(*m.group(1, 2, 3, 4))
        end = to_sec(*m.group(5, 6, 7, 8))
        if end < start:
            raise ValueError("字幕结束早于开始")
        content = "\n".join(lines[1:]).strip()
        if content:
            rows.append({"start": round(start, 3), "end": round(end, 3),
                         "text": content, "needs_review": False})
    return rows


def ingest(src, directory, *, url=None, title=None, language="zh", duration=None,
           method="provided-subtitles", subtitles=False):
    with src.open("rb") as stream:
        raw = stream.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        raise ValueError("字幕超过 10 MiB，请分割后导入")
    content = raw.decode("utf-8-sig")
    rows = parse_srt(content)
    if not rows:
        raise ValueError("字幕里没有可用文本")
    ext = ".vtt" if content.startswith("WEBVTT") else ".srt"
    sha = hashlib.sha256(raw).hexdigest()
    name = f"source-{sha[:16]}{ext}"
    directory.mkdir(parents=True, exist_ok=True)
    write_bytes(directory / name, raw)
    return evidence.publish(directory, {
        "title": title or src.stem,
        "part_title": None,
        "author": None,
        "url": url,
        "duration": duration,
        "language": language,
        "method": method,
        "input_sha256": sha,
        "source_subtitle": name,
        "segments": rows,
        "coverage": {"status": "unknown", "reason": "字幕只记录可见字幕区间，无法确认全部内容已覆盖"},
    }, input_path=src, subtitles=subtitles)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("subtitle")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--source-url", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--language", default="zh")
    ap.add_argument("--duration", type=float, help="已知媒体总时长（秒），缺省为未知")
    ap.add_argument("--srt", action="store_true", help="同时保存标准 SRT")
    args = ap.parse_args()

    try:
        result = ingest(Path(args.subtitle), Path(args.out_dir), url=args.source_url, title=args.title,
                        language=args.language, duration=args.duration, subtitles=args.srt)
    except (OSError, ValueError) as error:
        ap.exit(1, f"字幕导入失败：{error}\n")
    print(f"[done] {result['stats']['segments']} 段 / 末条 {result['transcript_end']:.3f}s")
    print(f"       -> {Path(args.out_dir) / 'evidence.json'}")


if __name__ == "__main__":
    main()

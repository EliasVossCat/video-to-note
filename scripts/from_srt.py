"""SRT 字幕 -> evidence.json（平台字幕或用户自备字幕）

有些来源拿不到音轨、只有字幕文件：
- B站 UP 主上传的 CC 字幕（用 Bili23 导出 SRT）
- 网友/课程提供的 SRT
- 别的工具已经转好的字幕

用法：
    python scripts/from_srt.py 字幕.srt --source-url "https://..." --out-dir evidence/bili_x
    python scripts/from_srt.py 字幕.srt --out-dir out --title "课程第 3 讲"
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

STAMP = r"(\d+):(\d{2}):(\d{2})[,.](\d{3})"


def to_sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def parse_srt(text: str):
    rows = []
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        if lines[0].strip().isdigit():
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
        content = " ".join(lines[1:]).strip()
        if content:
            rows.append({"start": round(start, 2), "end": round(end, 2),
                         "text": content, "needs_review": False})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("srt")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--source-url", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--language", default="zh")
    args = ap.parse_args()

    src = Path(args.srt)
    if not src.exists():
        raise SystemExit(f"字幕不存在：{src}")
    rows = parse_srt(src.read_text(encoding="utf-8", errors="replace"))
    if not rows:
        raise SystemExit("字幕里没有可用文本（检查编码是否 UTF-8）")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    duration = rows[-1]["end"]
    url = args.source_url
    key = paths.key_for_url(url) if url else f"web:{abs(hash(str(src))) % 10**12:012x}"

    evidence = {
        "title": args.title or src.stem,
        "part_title": None,
        "author": None,
        "url": url or None,
        "source_key": key,
        "duration": duration,
        "language": args.language,
        "method": "provided-subtitles",
        "segments": rows,
        "stats": {"segments": len(rows),
                  "chars": sum(len(r["text"]) for r in rows),
                  "needs_review": sum(1 for r in rows if r["needs_review"])},
    }
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "transcript.txt").write_text(
        "".join(f"[{r['start']:7.2f}-{r['end']:7.2f}] {r['text']}\n" for r in rows), encoding="utf-8")
    print(f"[done] {len(rows)} 段 / {evidence['stats']['chars']} 字 / 末条 {duration:.1f}s")
    print(f"       -> {out / 'evidence.json'}")


if __name__ == "__main__":
    main()

"""Generate a source note from verified package fields."""

import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import evidence
from file_ops import write_text

CARD_NAME = "来源卡-骨架.md"


def playback_url(url, key, seconds):
    if not url or not key.startswith("bilibili:"):
        return None
    source = urlsplit(url)
    query = urlencode([*parse_qsl(source.query), ("t", int(seconds))])
    return urlunsplit(source._replace(query=query))


def write_card(directory: Path, data, *, refresh=False):
    errors = evidence.validate(data)
    if errors:
        raise ValueError("来源卡需要通过校验的证据包：" + "；".join(errors[:3]))
    path = directory / CARD_NAME
    if path.exists() and not refresh:
        return path

    def field(value):
        return json.dumps(value or "", ensure_ascii=False)

    title = " ".join(data["title"].split())
    label = re.sub(r"([\\\[\]`*_<>|])", r"\\\1", title)
    today = date.today().isoformat()
    video = "segments" in data
    status = {"unknown": "范围待核实", "partial": "部分", "complete": "已确认", "no_speech": "未识别到语音"}
    coverage = data["coverage"]
    lines = [
        "---", "type: source", f"source_key: {field(data['source_key'])}",
        f"evidence_revision: {field(data['revision'])}", f"title: {field(title)}",
        f"author: {field(data.get('author'))}", f"url: {field(data.get('url'))}",
        f"source_type: {'video' if video else 'article'}", f"date: {field(data.get('published_at'))}",
        f"created: {today}", f"last_used: {today}", "status: seed",
        "confidence: unverified", "topics: []", "---", "", f"# {label}", "",
        "## 覆盖范围", "",
        f"- 取证方法：{data['method']}",
        f"- 覆盖状态：{status[coverage['status']]}。{coverage['reason']}",
        "- 证据文件：`evidence.json`。在证据包中按下方锚点查找。", "",
        "## 关键定位", "",
    ]
    if video:
        rows = data["segments"]
        if rows:
            lines.append(f"- 已提取 {len(rows)} 段，字幕范围为 {evidence.stamp(rows[0]['start'])} 至 {evidence.stamp(data['transcript_end'])}。")
        review = [row for row in rows if row["needs_review"]]
        if review:
            lines.append(f"- 标记待回听 {len(review)} 段。")
        for row in (review or rows)[:8]:
            time = evidence.stamp(row["start"]).replace(",", ".")
            url = playback_url(data.get("url"), data["source_key"], row["start"])
            location = f"[{time}]({url})" if url else time
            lines.append(f"- {location} · `{row['id']}`")
    else:
        stats = data["stats"]
        lines.append(f"- 已导入 {stats['blocks']} 个正文块、{stats['images']} 个图片引用。")
        for i, anchor in enumerate(data["block_ids"][:8], 1):
            lines.append(f"- 第 {i} 段 · `{anchor}`")
    lines.extend(["", "## 作者主张", "", "## 我的判断", "", "## 由此产生的命题卡", ""])
    write_text(path, "\n".join(lines))
    return path

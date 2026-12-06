"""Shared evidence package format, validation and export."""

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import paths
from file_ops import write_json, write_text

SCHEMA_VERSION = 2
COVERAGE = {"unknown", "partial", "complete", "no_speech"}
TRACKING = {"spm_id_from", "vd_source", "share_source", "share_medium", "from", "fbclid", "gclid"}
SENSITIVE = {"token", "access_token", "auth", "authorization", "cookie", "signature", "sig", "ticket", "key", "session", "password"}


def source_url(url):
    """Persist a shareable page reference without common tracking or credential fields."""
    if not url:
        return None
    value = url.strip()
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("来源 URL 须为不含凭据的 HTTP(S) 页面地址")
    key = paths.key_for_url(value)
    if key.startswith("bilibili:"):
        _, video, part = key.split(":")
        query = "" if part == "p1" else f"?p={part[1:]}"
        return f"https://www.bilibili.com/video/{video}{query}"
    if key.startswith("douyin:"):
        return f"https://www.douyin.com/video/{key.split(':')[1]}"
    if key.startswith("zhihu:article:"):
        return f"https://zhuanlan.zhihu.com/p/{key.split(':')[2]}"
    params = parse_qsl(parts.query, keep_blank_values=True)
    filtered = [(k, v) for k, v in params
                if k.casefold() not in SENSITIVE and k.casefold() not in TRACKING
                and not k.casefold().startswith(("utm_", "x-amz_", "x-oss_"))]
    query = parts.query if filtered == params else urlencode(filtered)
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", query, ""))


def sha256_file(path):
    with Path(path).open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
        return digest.hexdigest()


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def validate(data, *, legacy=False):
    errors = []
    if not isinstance(data, dict):
        return ["证据包须为 JSON 对象"]
    version = data.get("schema_version")
    if not (legacy and version is None) and version != SCHEMA_VERSION:
        errors.append("无法识别的 schema_version")
    if version == SCHEMA_VERSION:
        for name in ("source_key", "revision", "title", "method", "captured_at"):
            if not isinstance(data.get(name), str) or not data[name].strip():
                errors.append(f"缺少有效的 {name}")
        coverage = data.get("coverage")
        if not isinstance(coverage, dict) or not isinstance(coverage.get("status"), str) or coverage["status"] not in COVERAGE:
            errors.append("缺少有效的 coverage.status")
        elif not isinstance(coverage.get("reason"), str) or not coverage["reason"]:
            errors.append("缺少有效的 coverage.reason")
        source_subtitle = data.get("source_subtitle")
        if source_subtitle is not None and (
            not isinstance(source_subtitle, str)
            or not re.fullmatch(r"source-[a-f0-9]{16}\.(?:srt|vtt)", source_subtitle)
            or not re.fullmatch(r"[a-f0-9]{64}", str(data.get("input_sha256", "")))
        ):
            errors.append("来源字幕文件名或摘要无效")
    shape = [name for name in ("segments", "blocks") if name in data]
    if len(shape) != 1:
        errors.append("须包含 segments 或 blocks 其中之一")
        return errors
    kind = shape[0]
    entries = data[kind]
    if not isinstance(entries, list):
        return errors + [f"{kind} 须为列表"]
    if kind == "segments":
        duration = data.get("duration")
        if version == SCHEMA_VERSION and data.get("transcript_formats") not in (["txt"], ["txt", "srt"]):
            errors.append("缺少有效的 transcript_formats")
        if duration is not None and not number(duration):
            errors.append("duration 须为非负秒数或 null")
        previous = -1
        ids = set()
        for index, row in enumerate(entries):
            if not isinstance(row, dict):
                errors.append(f"segments[{index}] 须为对象")
                continue
            start, end = row.get("start"), row.get("end")
            if not number(start) or not number(end) or end < start:
                errors.append(f"segments[{index}] 时间范围无效")
            else:
                if start < previous:
                    errors.append(f"segments[{index}] 起点倒序")
                if number(duration) and end > duration + 0.001:
                    errors.append(f"segments[{index}] 超过已知总时长")
                previous = start
            if not isinstance(row.get("text"), str) or not row["text"].strip():
                errors.append(f"segments[{index}] 缺少文本")
            if version == SCHEMA_VERSION:
                anchor = row.get("id")
                if not isinstance(anchor, str) or not anchor.startswith("seg-") or anchor in ids:
                    errors.append(f"segments[{index}] 缺少唯一锚点")
                else:
                    ids.add(anchor)
        if version == SCHEMA_VERSION and not entries and isinstance(coverage, dict) and coverage.get("status") != "no_speech":
            errors.append("空字幕须明确标为 no_speech")
    if kind == "blocks":
        images = data.get("images", [])
        if not isinstance(images, list) or not all(isinstance(item, dict) for item in images):
            errors.append("images 须为图片对象列表")
            images = []
        if version == SCHEMA_VERSION:
            for item in images:
                local = item.get("local")
                if local is not None and (not isinstance(local, str) or not local
                                           or not re.fullmatch(r"[a-f0-9]{64}", str(item.get("sha256", "")))):
                    errors.append("本地图片须有相对路径和完整 SHA256")
        if not all(isinstance(block, str) and block.strip() for block in entries):
            errors.append("blocks 须为非空文本块列表")
        if not entries and not images:
            errors.append("缺少正文和图片")
        if version == SCHEMA_VERSION:
            anchors = data.get("block_ids")
            if not isinstance(anchors, list) or len(anchors) != len(entries) or not all(
                isinstance(anchor, str) and anchor.startswith("blk-") for anchor in anchors
            ) or len(set(anchors)) != len(entries):
                errors.append("block_ids 须为每个正文块提供唯一锚点")
    return errors


def revision_for(data):
    content = data.get("segments")
    if content is None:
        content = [data["blocks"], [[item.get(k) for k in ("src", "sha256", "ocr_text")]
                                    for item in data.get("images", [])]]
    return digest([data["source_key"], data.get("url"), data.get("title"), data["method"], data.get("language"),
                   data.get("input_sha256"), data.get("duration"), data.get("expected_duration"), data["coverage"],
                   data.get("transcript_formats"), data.get("source_subtitle"), data.get("asr"), content])


def package_files(data):
    if data.get("source_subtitle"):
        yield data["source_subtitle"], data.get("input_sha256")
    for item in data.get("images", []):
        local = item.get("local")
        if local:
            yield local, item.get("sha256")


def verify(directory, *, legacy=False):
    data = json.loads((directory / "evidence.json").read_text(encoding="utf-8"))
    errors = validate(data, legacy=legacy)
    if errors:
        raise ValueError("；".join(errors[:8]))
    if data.get("schema_version") == SCHEMA_VERSION:
        if revision_for(data) != data["revision"]:
            raise ValueError("证据版本与内容不匹配")
        root = directory.resolve()
        for name, sha in package_files(data):
            relative = Path(name)
            file = (root / relative).resolve(strict=True)
            if relative.anchor or not file.is_relative_to(root) or sha256_file(file) != sha:
                raise ValueError(f"图片缺失或校验失败：{name}")
        if "segments" in data:
            actual = (directory / "transcript.txt").read_text(encoding="utf-8")
            if actual != transcript(data["segments"]):
                raise ValueError("transcript.txt 与证据包不一致")
            srt = directory / "transcript.srt"
            if "srt" in data["transcript_formats"] and srt.read_text(encoding="utf-8") != srt_text(data["segments"]):
                raise ValueError("transcript.srt 与证据包不一致")
    return data


def anchors(prefix, entries):
    counts = Counter()
    ids = []
    for entry in entries:
        identifier = f"{prefix}-{digest(entry)[:16]}"
        counts[identifier] += 1
        ids.append(f"{identifier}-{counts[identifier]}")
    return ids


def publish(directory, data, *, input_path=None, subtitles=False):
    """Validate a package, write derivatives, then publish the canonical JSON."""
    data = dict(data)
    data.update(schema_version=SCHEMA_VERSION, url=source_url(data.get("url")))
    data["title"] = (data.get("title") or (Path(input_path).stem if input_path else "") or data["url"] or "未命名来源").strip()
    if input_path and "input_sha256" not in data:
        data["input_sha256"] = sha256_file(input_path)
    if not data.get("source_key"):
        if data["url"]:
            data["source_key"] = paths.key_for_url(data["url"])
        elif data.get("input_sha256"):
            data["source_key"] = f"local:{data['input_sha256']}"
        else:
            raise ValueError("证据须有来源 URL、稳定来源键或原始文件")
    data.setdefault("captured_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    data.setdefault("coverage", {"status": "unknown", "reason": "采集入口无法独立确认覆盖范围"})

    if "segments" in data:
        data["transcript_formats"] = ["txt", "srt"] if subtitles else ["txt"]
        rows = sorted((dict(row) for row in data["segments"]), key=lambda row: (row["start"], row["end"]))
        ids = anchors("seg", [[r["start"], r["end"], r.get("raw_text", r["text"])] for r in rows])
        for row, anchor in zip(rows, ids):
            row["id"] = anchor
            row.setdefault("needs_review", False)
        data["segments"] = rows
        data["stats"] = {"segments": len(rows), "chars": sum(len(row["text"]) for row in rows),
                         "needs_review": sum(bool(row["needs_review"]) for row in rows)}
        data["transcript_end"] = max((row["end"] for row in rows), default=None)
        if data["transcript_end"] is not None:
            data["coverage"] = {**data["coverage"], "first_segment_start": rows[0]["start"],
                                "last_segment_end": data["transcript_end"]}
    else:
        blocks, images = data.get("blocks", []), data.get("images", [])
        data["block_ids"] = anchors("blk", blocks)
        data["stats"] = {"blocks": len(blocks), "chars": sum(len(block) for block in blocks),
                         "images": len(images), "ocr_hit": sum(bool(image.get("ocr_text")) for image in images)}
    data["revision"] = revision_for(data)
    errors = validate(data)
    if errors:
        raise ValueError("证据校验失败：" + "；".join(errors[:5]))
    directory.mkdir(parents=True, exist_ok=True)
    if "segments" in data:
        write_text(directory / "transcript.txt", transcript(data["segments"]))
        if subtitles:
            write_text(directory / "transcript.srt", srt_text(data["segments"]))
    write_json(directory / "evidence.json", data)
    return data


def stamp(seconds):
    millis = round(seconds * 1000)
    secs, ms = divmod(millis, 1000)
    minutes, sec = divmod(secs, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02d}:{minute:02d}:{sec:02d},{ms:03d}"


def transcript(rows):
    return "".join(f"[{row['start']:7.2f}-{row['end']:7.2f}] {row['text']}\n" for row in rows)


def srt_text(rows):
    return "".join(f"{i}\n{stamp(row['start'])} --> {stamp(row['end'])}\n{row['text']}\n\n"
                   for i, row in enumerate(rows, 1))

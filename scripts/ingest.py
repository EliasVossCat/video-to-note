"""Ingest one source into a reusable evidence package, or verify an existing package."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import evidence
import fetch_douyin
import fetch_web
import from_srt
import ingest_zhihu
import paths
import storage
from file_ops import locked, write_json, write_text
from source_card import write_card

SCRIPTS = Path(__file__).resolve().parent
MEDIA_EXT = storage.RAW_EXT | {".mpg", ".mpeg", ".m4v", ".opus", ".mka"}


def identify(value):
    file = Path(value)
    if file.is_file():
        suffix = file.suffix.lower()
        if suffix in {".srt", ".vtt"}:
            return "subtitle", file.resolve()
        if suffix in {".md", ".zip"}:
            return "article", file.resolve()
        if suffix in MEDIA_EXT:
            return "media", file.resolve()
        raise ValueError(f"不支持的文件类型：{suffix}")
    if re.fullmatch(r"\d{15,25}", value.strip()) or fetch_douyin.share_url(value):
        return "douyin", fetch_douyin.work_url(value)
    url = evidence.source_url(value)
    if not url:
        raise ValueError("请提供 URL 或现有文件路径")
    host = urlsplit(url).hostname
    if host == "b23.tv" or (host.endswith("bilibili.com") and paths.key_for_url(url).startswith("bilibili:")):
        return "bilibili", url
    return "web", value


def module(script, *args):
    result = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)])
    if result.returncode:
        raise RuntimeError(f"{script} 处理失败，已保留可用的原料与阶段产物")


def transcribe(media, directory, args, *, url=None, title=None, duration=None, method="local-asr"):
    options = ["--out-dir", directory, "--device", args.device, "--language", args.language,
               "--srt", "--simplify", "--method", method]
    for option, value in (("--model", args.model), ("--title", args.title or title),
                          ("--source-url", url), ("--expected-duration", duration)):
        if value is not None and value != "":
            options.extend([option, value])
    module("transcribe.py", media, *options)


def subtitle_options(info, language):
    tracks = []
    for group in ("subtitles", "automatic_captions"):
        for code, variants in (info.get(group) or {}).items():
            tag = code.casefold().replace("_", "-")
            if tag == "danmaku":
                continue
            auto = group == "automatic_captions" or tag.startswith("ai-")
            clean = tag.removeprefix("ai-")
            requested = language.casefold().replace("_", "-")
            if requested != "auto" and clean.split("-")[0] != requested.split("-")[0]:
                continue
            for variant in variants:
                ext = variant.get("ext")
                text = variant.get("data")
                if ext in {"srt", "vtt"} and isinstance(text, str) and 0 < len(text) <= 5_000_000:
                    method = "platform-auto-subtitles" if auto else "platform-subtitles"
                    tracks.append((int(auto), int(clean != requested), clean, ext, text, method))
    return sorted(tracks, key=lambda track: track[:3])


def usable_track(text, duration):
    try:
        rows = sorted(from_srt.parse_srt(text), key=lambda r: r["start"])
    except ValueError:
        return False
    if not rows:
        return False
    if not duration:
        return True
    margin = min(90, max(20, duration * .05))
    end = max(r["end"] for r in rows)
    return rows[0]["start"] <= margin and max(0, duration - margin) <= end <= duration + .001


def bili_identity(info, url):
    match = re.fullmatch(r"(BV[0-9A-Za-z]{10})(?:_p([1-9][0-9]*))?", str(info.get("id", "")))
    if info.get("_type") in {"playlist", "multi_video"}:
        raise ValueError("当前链接返回合集、互动视频或分段媒体。请指定普通分 P，或导入字幕或本地原料")
    if not match:
        raise ValueError("无法确认 B 站返回的作品 ID，请核对链接后重试")
    video, part = match[1], match[2] or "1"
    actual = f"https://www.bilibili.com/video/{video}" + (f"?p={part}" if part != "1" else "")
    expected = paths.key_for_url(url)
    if expected.startswith("bilibili:") and (
        expected.rsplit(":", 1)[-1] != f"p{part}"
        or (expected.startswith("bilibili:BV") and paths.key_for_url(actual) != expected)
    ):
        raise ValueError("B 站返回的作品或分 P 与输入不一致")
    return actual


def load_media(cache):
    try:
        data = json.loads((cache / "media.json").read_text(encoding="utf-8"))
        file = cache / data["file"]
        if (file.parent == cache and file.resolve() == file.absolute() and file.is_file()
                and evidence.sha256_file(file) == data["sha256"]):
            return file, data
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def remember_media(cache, file, data):
    data = {**data, "file": file.name, "sha256": evidence.sha256_file(file)}
    write_json(cache / "media.json", data)
    return file, data


def bili_download(source, cache, work, args):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    options = {
        "noplaylist": True, "format": "bestaudio", "outtmpl": str(cache / "audio.%(ext)s"),
        "cachedir": False, "quiet": True, "noprogress": True, "retries": 2, "socket_timeout": 20,
        "ignoreconfig": True, "overwrites": True,
    }
    actual, phase = source, "读取作品和字幕"
    try:
        with YoutubeDL({**options, "ignore_no_formats_error": True, "writesubtitles": True,
                        "writeautomaticsub": True}) as ydl:
            info = ydl.extract_info(source, download=False)
        actual = bili_identity(info, source)
        duration = info.get("duration")
        duration = duration if evidence.number(duration) and duration else None
        title = args.title or info.get("title")
        if not args.force_asr:
            for _, _, lang, extension, text, method in subtitle_options(info, args.language):
                if usable_track(text, duration):
                    subtitles = work / f"platform.{extension}"
                    write_text(subtitles, text)
                    from_srt.ingest(subtitles, work, url=actual, title=title, duration=duration,
                                    language=lang, method=method, subtitles=True)
                    return None
        print("[B站] 暂无覆盖范围合适的所选语言字幕，改用音轨转写")
        phase = "下载音轨"
        with YoutubeDL(options) as ydl:
            media_info = ydl.extract_info(actual, download=True)
            bili_identity(media_info, actual)
            file = Path(ydl.prepare_filename(media_info))
        return remember_media(cache, file, {"url": actual, "title": title,
                                            "duration": duration, "method": "bilibili-audio+local-asr"})
    except DownloadError as error:
        denied = re.search(r"\bHTTP(?: Error)? (401|403|429)\b", str(error))
        detail = f"（HTTP {denied[1]}）" if denied else ""
        raise ValueError(f"B 站{phase}失败{detail}。可导入已有字幕或有权使用的本地文件，"
                         f"并使用 --source-url \"{actual}\" 保留作品和分 P。") from error


def douyin_download(source, cache):
    module("fetch_douyin.py", source, "--out", cache)
    data = json.loads((cache / "capture.json").read_text(encoding="utf-8"))
    filename = data["file"]
    if filename not in {"audio.m4a", "video.mp4"}:
        raise ValueError("抖音采集清单中的媒体文件名无效")
    file = cache / filename
    if file.stat().st_size != data["bytes"]:
        raise ValueError("抖音下载的文件与采集清单不一致")
    duration = data.get("expected_duration")
    return remember_media(cache, file, {
        "url": data["page"], "title": data["title"],
        "duration": duration if evidence.number(duration) and duration else None,
        "method": "douyin-capture+local-asr",
    })


def acquire(kind, source, stage, cache, args):
    if kind == "subtitle":
        from_srt.ingest(source, stage, url=args.source_url, title=args.title, language=args.language, subtitles=True)
    elif kind == "article":
        ingest_zhihu.ingest(source, stage, run_ocr=args.ocr)
    elif kind == "media":
        transcribe(source, stage, args, url=args.source_url, title=args.title)
    elif kind == "web":
        fetch_web.ingest(source, stage, title=args.title, no_ocr=not args.ocr)
    else:
        cache.mkdir(parents=True, exist_ok=True)
        with locked(cache):
            downloaded = load_media(cache)
            if downloaded is None:
                downloaded = bili_download(source, cache, stage, args) if kind == "bilibili" else douyin_download(source, cache)
            if downloaded:
                file, data = downloaded
                transcribe(file, stage, args, url=data["url"], title=data["title"], duration=data["duration"],
                           method=data["method"])


def atomic_copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".publish-", dir=destination.parent) as tmp:
        copy = Path(tmp) / destination.name
        shutil.copyfile(source, copy)
        copy.replace(destination)


def install(stage, directory, data):
    for file, _ in evidence.package_files(data):
        target = directory / file
        if target.resolve() != target.absolute():
            raise ValueError("证据附件目标不可使用链接")
        atomic_copy(stage / file, target)
    if "segments" in data:
        for extension in data["transcript_formats"]:
            name = f"transcript.{extension}"
            atomic_copy(stage / name, directory / name)
    atomic_copy(stage / "evidence.json", directory / "evidence.json")


def retain_revision(directory, new):
    try:
        previous = evidence.verify(directory)
    except (OSError, ValueError):
        return
    if previous["revision"] == new["revision"]:
        return
    history = directory / ".revisions" / previous["revision"]
    if history.resolve() != history:
        raise ValueError("证据历史目录不可使用链接")
    if not (history / "evidence.json").exists():
        install(directory, history, previous)


def reuse(directory, fingerprint):
    try:
        state = json.loads((directory / ".job.json").read_text(encoding="utf-8"))
        if state["input"] == fingerprint:
            data = evidence.verify(directory)
            if state.get("revision") == data["revision"]:
                return data
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def produce(args):
    kind, source = identify(args.source)
    if args.source_url and kind not in {"media", "subtitle"}:
        raise ValueError("--source-url 用于本地字幕或音视频")
    if args.force_asr and kind != "bilibili":
        raise ValueError("--force-asr 用于 B 站的字幕选路")
    if args.title and kind == "article":
        raise ValueError("文章标题由 Markdown 的 title 或文件名提供")
    local = isinstance(source, Path)
    identity = evidence.sha256_file(source) if local else evidence.source_url(source)
    # Output paths remain stable for the same input and acquisition options.
    recipe = [kind, identity, evidence.source_url(args.source_url), args.title, args.language,
              args.model or paths.get("model"), args.device, args.ocr, args.force_asr]
    fingerprint = evidence.digest(recipe)
    root = paths.evidence_root().resolve()
    directory = args.out_dir.resolve() if args.out_dir else root / f"{kind}-{fingerprint[:20]}"
    directory.mkdir(parents=True, exist_ok=True)
    cache = paths.incoming_dir().resolve() / f"ingest-{fingerprint[:24]}" if kind in {"bilibili", "douyin"} else None
    with locked(directory):
        existing = None if args.refresh else reuse(directory, fingerprint)
        if existing:
            data = existing
            print(f"[复用] {directory / 'evidence.json'}")
        else:
            job = directory / ".job.json"
            if (directory / "evidence.json").exists() and not args.refresh:
                try:
                    saved = json.loads(job.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    saved = {}
                if saved.get("input") != fingerprint:
                    raise ValueError("输出目录已有其他证据，请使用另一目录或明确指定 --refresh")
            stage = directory / f".pending-{fingerprint[:24]}"
            if stage.resolve() != stage:
                raise ValueError("暂存目录不可使用链接")
            stage.mkdir(exist_ok=True)
            write_json(job, {"input": fingerprint})
            try:
                data = evidence.verify(stage)
            except (OSError, ValueError):
                acquire(kind, source, stage, cache, args)
                data = evidence.verify(stage)
            retain_revision(directory, data)
            install(stage, directory, data)
            data = evidence.verify(directory)
            write_json(job, {"input": fingerprint, "revision": data["revision"]})
            shutil.rmtree(stage)
            print(f"[完成] {directory / 'evidence.json'}")
        if args.card:
            print(f"[来源卡] {write_card(directory, data)}")
        if cache and directory.is_relative_to(root):
            downloaded = load_media(cache)
            if downloaded:
                try:
                    storage.register(paths.video_root().absolute(), root, downloaded[0], directory / "evidence.json")
                except (OSError, ValueError) as error:
                    print(f"[原料未登记] {error}", file=sys.stderr)
    print(f"[来源] {data['source_key']} · {data['method']} · {data['coverage']['status']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="导入链接或本地文件")
    run.add_argument("source")
    run.add_argument("--out-dir", type=Path)
    run.add_argument("--source-url")
    run.add_argument("--title")
    run.add_argument("--language", default=paths.get("language", "zh"))
    run.add_argument("--model")
    run.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    run.add_argument("--card", action="store_true")
    run.add_argument("--ocr", action="store_true")
    run.add_argument("--force-asr", action="store_true")
    run.add_argument("--refresh", action="store_true", help="重新处理已完成的证据包")
    verify = sub.add_parser("verify", help="校验证据及其附件")
    verify.add_argument("package", type=Path)
    args = parser.parse_args()
    try:
        if args.cmd == "run":
            produce(args)
        else:
            directory = args.package.parent if args.package.name == "evidence.json" else args.package
            data = evidence.verify(directory, legacy=True)
            print("[通过] " + (data["source_key"] if data.get("schema_version") else "旧版证据包，已检查基础结构"))
    except (OSError, ValueError, RuntimeError, ImportError, zipfile.BadZipFile) as error:
        parser.exit(1, f"操作失败：{error}\n")


if __name__ == "__main__":
    main()

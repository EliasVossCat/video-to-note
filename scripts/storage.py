"""Manage media explicitly registered for cleanup and back up evidence packages."""

import argparse
import json
import math
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import paths
import evidence
from file_ops import locked, write_json

RAW_EXT = {".mp4", ".mkv", ".webm", ".mov", ".flv", ".ts", ".m4a", ".mp3", ".wav", ".flac", ".aac", ".ogg"}
MANIFEST = ".cleanup.json"


def roots(root=None):
    cfg = paths.load()
    media = root or os.getenv("NOTE_VIDEO_ROOT") or cfg["video_root"] or paths.HOME / "media"
    evidence = os.getenv("NOTE_EVIDENCE_ROOT") or cfg["evidence_root"] or paths.HOME / "evidence"
    return Path(os.path.abspath(Path(media).expanduser())), Path(os.path.abspath(Path(evidence).expanduser()))


def managed_media(root, path):
    """Resolve a regular file without traversing links inside the managed tree."""
    path = Path(os.path.abspath(path))
    rel = path.relative_to(root)
    if len(rel.parts) < 2 or rel.parts[0] not in {"incoming", "raw"} or path.suffix.lower() not in RAW_EXT:
        raise ValueError(f"原料须位于项目的 incoming/ 或 raw/：{path}")
    if root.resolve() != root or path.resolve() != path or path.is_symlink() or not path.is_file():
        raise ValueError(f"原料不存在或路径包含链接：{path}")
    return path, rel.as_posix()


def fingerprint(path):
    stat = path.stat()
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]


def evidence_file(root, path):
    path = path.resolve(strict=True)
    if path.name != "evidence.json":
        if path.is_dir():
            raise ValueError(f"请指定证据根下的 evidence.json 文件：{path / 'evidence.json'}")
        raise ValueError(f"文件名必须是 evidence.json：{path}")
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"证据包必须位于证据根 {root.resolve()} 内：{path}")
    data = evidence.verify(path.parent, legacy=True)
    if not (data.get("segments") or data.get("blocks") or data.get("images")):
        raise ValueError(f"证据中没有可复核的内容：{path}")
    return path


def read_manifest(root):
    manifest = root / MANIFEST
    if manifest.is_symlink():
        raise ValueError(f"登记清单不可使用链接：{manifest}")
    if not manifest.exists():
        return {}
    records = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(records, dict):
        raise ValueError(f"登记清单损坏：{manifest}")
    return records


def expired(timestamp, days, now):
    # A zero-day run includes new files even when clock resolutions differ.
    return max(0.0, now - timestamp) >= days * 86400


def register(media_root, evidence_root, media, proof):
    if media_root.resolve() != media_root:
        raise ValueError("原料根不能是链接，请传实际目录")
    with locked(media_root):
        path, rel = managed_media(media_root, media)
        proof = evidence_file(evidence_root, proof)
        records = read_manifest(media_root)
        records[rel] = {"file": fingerprint(path), "evidence": str(proof),
                        "evidence_sha256": evidence.sha256_file(proof)}
        write_json(media_root / MANIFEST, records)
    print(f"[登记] {path} → {proof}")


def candidates(media_root, evidence_root, records, days):
    now = time.time()
    for rel, entry in records.items():
        try:
            path, _ = managed_media(media_root, media_root / rel)
            actual = fingerprint(path)
            if actual != entry["file"] or not expired(actual[3] / 1e9, days, now):
                continue
            path_to_evidence = evidence_file(evidence_root, Path(entry["evidence"]))
            if evidence.sha256_file(path_to_evidence) != entry["evidence_sha256"]:
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        yield rel, path, actual


def cleanup(media_root, evidence_root, args):
    apply = args.cmd == "gc" and args.apply
    if apply and media_root.exists():
        if media_root.resolve() != media_root:
            raise ValueError("原料根不能是链接，请传实际目录")
        with locked(media_root):
            records = read_manifest(media_root)
            failed = 0
            removed = []
            for rel, path, snapshot in list(candidates(media_root, evidence_root, records, args.days)):
                try:
                    managed_media(media_root, path)
                    if fingerprint(path) != snapshot:
                        continue
                    proof = evidence_file(evidence_root, Path(records[rel]["evidence"]))
                    if evidence.sha256_file(proof) != records[rel]["evidence_sha256"]:
                        continue
                    path.unlink()
                except (OSError, ValueError) as error:
                    print(f"[失败] {path}：{error}", file=sys.stderr)
                    failed += 1
                    continue
                del records[rel]
                removed.append({"deleted": str(path), "bytes": snapshot[2], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            if removed:
                write_json(media_root / MANIFEST, records)
                evidence_root.mkdir(parents=True, exist_ok=True)
                with (evidence_root / "gc-log.jsonl").open("a", encoding="utf-8") as log:
                    for row in removed:
                        print(json.dumps(row, ensure_ascii=False), file=log)
            print(f"[清理] 删除 {len(removed)} 个已登记原料，失败 {failed} 个")
            return int(bool(failed))
    rows = list(candidates(media_root, evidence_root, read_manifest(media_root), args.days))
    print(f"[预览] {len(rows)} 个已登记原料可清理")
    for _, path, _ in rows:
        print(f"  {path}")
    return 0


def archive(root, days, apply):
    if not root.is_dir():
        return
    for directory in sorted(root.iterdir()):
        if directory.is_symlink() or directory.resolve() != directory.absolute() or not directory.is_dir():
            continue
        if not (directory / "evidence.json").is_file() or not expired(directory.stat().st_mtime, days, time.time()):
            continue
        target = directory.with_name(f"{directory.name}.zip")
        if target.exists():
            continue
        print(f"[{'备份' if apply else '预览'}] {directory.name} → {target.name}")
        if not apply:
            continue
        with locked(root):
            if target.exists():
                continue
            with tempfile.TemporaryDirectory(dir=root, prefix=".archive-") as tmp:
                draft = Path(tmp) / target.name
                with zipfile.ZipFile(draft, "w", zipfile.ZIP_DEFLATED) as bundle:
                    for file in directory.rglob("*"):
                        if file.is_file() and file.resolve() == file.absolute():
                            bundle.write(file, file.relative_to(directory))
                with zipfile.ZipFile(draft) as bundle:
                    if "evidence.json" not in bundle.namelist() or bundle.testzip() is not None:
                        raise ValueError(f"归档校验失败：{target}")
                draft.replace(target)


def nonnegative(text):
    value = float(text)
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError("天数须为非负有限数")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", help="临时覆盖原料根目录")
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("init")
    commands.add_parser("status")
    reg = commands.add_parser("register", help="登记可清理的原料及对应证据包")
    reg.add_argument("media", type=Path)
    reg.add_argument("--evidence", required=True, type=Path)
    for command, days in (("plan", 7), ("gc", 7), ("archive", 90)):
        sub = commands.add_parser(command)
        sub.add_argument("--days", type=nonnegative, default=days)
        if command != "plan":
            sub.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    media, evidence = roots(args.root)
    try:
        if args.cmd == "init":
            for directory in (media / "incoming", media / "raw", media / "frames", evidence):
                directory.mkdir(parents=True, exist_ok=True)
                print(f"[目录] {directory}")
        elif args.cmd == "status":
            print(f"原料根：{media}\n证据根：{evidence}\n已登记原料：{len(read_manifest(media))}")
        elif args.cmd == "register":
            register(media, evidence, args.media, args.evidence)
        elif args.cmd == "archive":
            archive(evidence, args.days, args.apply)
        else:
            return cleanup(media, evidence, args)
    except (OSError, ValueError) as error:
        parser.exit(1, f"存储操作失败：{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Import an article from Markdown or a single-article export ZIP."""

import argparse
import hashlib
import re
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import evidence
import paths
from fetch_web import ocr_images
from source_card import write_card
from to_vault import parse_frontmatter

IMG_MD = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif"}
MAX_MD = 10 << 20
MAX_IMAGE = 20 << 20
MAX_IMAGES = 100
MAX_ASSETS = 100 << 20


def local_reference(ref):
    value = unquote(ref.strip().strip("<>")).replace("\\", "/")
    parts = PurePosixPath(value)
    if not value or parts.is_absolute() or ".." in parts.parts or ":" in value:
        return None
    if parts.suffix.lower() not in IMAGE_TYPES:
        return None
    return parts


def collect(raw, root, read_image, out, *, run_ocr=False):
    metadata, body = parse_frontmatter(raw.decode("utf-8-sig"))
    metadata = metadata or {}
    blocks = [part.strip() for part in re.split(r"\n\s*\n", body)
              if part.strip() and not IMG_MD.fullmatch(part.strip())]
    images = []
    pairs = []
    total_bytes = 0
    for ref in list(dict.fromkeys(IMG_MD.findall(body)))[:MAX_IMAGES]:
        if urlsplit(ref).scheme in {"http", "https"}:
            try:
                images.append({"src": evidence.source_url(ref), "local": None, "ocr_text": ""})
            except ValueError:
                pass
            continue
        rel = local_reference(ref)
        if rel is None:
            continue
        read = read_image(root / rel)
        if read is None and len(rel.parts) == 1:
            read = read_image(root / "assets" / rel)
        item = {"src": rel.as_posix(), "local": None, "ocr_text": ""}
        if read and total_bytes + len(read) <= MAX_ASSETS:
            total_bytes += len(read)
            digest = hashlib.sha256(read).hexdigest()
            name = f"images/{digest}{rel.suffix.lower()}"
            target = out / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(read)
            item.update(local=name, sha256=digest)
            pairs.append((ref, str(target)))
        images.append(item)

    if run_ocr and pairs:
        found = ocr_images(pairs)
        for item in images:
            if item["local"]:
                item["ocr_text"] = found.get(str(out / item["local"]), "")
    return metadata, blocks, images


def ingest(path: Path, out: Path, *, run_ocr=False, card=False):
    zipped = path.suffix.lower() == ".zip"
    if zipped:
        with zipfile.ZipFile(path) as bundle:
            items = bundle.infolist()
            markdown = [item for item in items if not item.is_dir() and item.filename.lower().endswith(".md")
                        and "__MACOSX" not in PurePosixPath(item.filename).parts]
            if len(markdown) != 1:
                raise ValueError("ZIP 须包含一篇 Markdown；请解压后用 --md 选择要导入的文章")
            entry = markdown[0]
            if entry.file_size > MAX_MD:
                raise ValueError("Markdown 超过 10 MiB")

            def read_image(name):
                try:
                    item = bundle.getinfo(name.as_posix())
                except KeyError:
                    return None
                return bundle.read(item) if not item.is_dir() and item.file_size <= MAX_IMAGE else None

            metadata, blocks, images = collect(bundle.read(entry), PurePosixPath(entry.filename).parent,
                                                read_image, out, run_ocr=run_ocr)
            title = PurePosixPath(entry.filename).stem
    else:
        root = path.resolve().parent
        if path.stat().st_size > MAX_MD:
            raise ValueError("Markdown 超过 10 MiB")

        def read_image(name):
            name = name.resolve()
            if name.is_relative_to(root) and name.is_file() and name.stat().st_size <= MAX_IMAGE:
                return name.read_bytes()
            return None

        metadata, blocks, images = collect(path.read_bytes(), root, read_image, out, run_ocr=run_ocr)
        title = path.stem
    url = evidence.source_url(metadata.get("source") or metadata.get("url"))
    if metadata.get("capture_method") == "obsidian-web-clipper":
        if not url:
            raise ValueError("Web Clipper 导出缺少 source 原网页地址")
        method = "obsidian-web-clipper"
    elif zipped or paths.key_for_url(url).startswith("zhihu:"):
        method = "zhihu-exporter"
    else:
        method = "markdown-file"

    result = evidence.publish(out, {
        "title": metadata.get("title") or title,
        "author": metadata.get("author"),
        "url": url,
        "published_at": metadata.get("published_at"),
        "content_type": metadata.get("content_type", "article"),
        "method": method,
        "coverage": {"status": "unknown", "reason": "记录已导入内容，原页面的完整性待核对"},
        "blocks": blocks,
        "images": images,
    }, input_path=path)
    if card:
        write_card(out, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--md", type=Path)
    mode.add_argument("--zip", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ocr", action="store_true", help="识别图片文字，单独记录到对应图片")
    parser.add_argument("--card", action="store_true")
    args = parser.parse_args()
    try:
        result = ingest(args.md or args.zip, args.out, run_ocr=args.ocr, card=args.card)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f"知乎导入失败：{error}\n")
    print(f"[done] {result['stats']['blocks']} 个正文块 → {args.out / 'evidence.json'}")


if __name__ == "__main__":
    main()

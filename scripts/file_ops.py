"""Atomic writes and process locks for local project files."""

import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def write_text(path: Path, text: str) -> None:
    """Keep the previous file readable if writing the replacement fails."""
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_json(path: Path, data) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def write_bytes(path: Path, data: bytes) -> None:
    with tempfile.TemporaryDirectory(prefix=".write-", dir=path.parent) as directory:
        draft = Path(directory) / path.name
        draft.write_bytes(data)
        draft.replace(path)


@contextmanager
def locked(directory: Path, name=".video-to-note.lock"):
    """An OS lock is released even if the process exits during a write."""
    lock = directory / name
    if lock.resolve().parent != directory.resolve() or lock.is_symlink():
        raise OSError(f"无效的锁路径：{lock}")
    with lock.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream, fcntl.LOCK_UN)

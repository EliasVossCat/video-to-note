"""一键部署：依赖 / 模型 / OCR 语言包 / 配置

    python scripts/setup.py all                 # 依赖 + turbo 模型 + OCR 语言包
    python scripts/setup.py deps
    python scripts/setup.py model --name turbo  # 或 large-v3 / base
    python scripts/setup.py ocr-langs
    python scripts/setup.py playwright
    python scripts/setup.py config --vault "E:\\学习\\笔记\\Any" --video-root "E:\\学习\\笔记\\视频"

设计：只下自己需要的，全部落在 ~/.video-to-note（或 VIDEO2NOTE_HOME），不污染系统目录。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
from evidence import sha256_file
from file_ops import locked

MODELS = {
    # 名字: (ModelScope 仓库, HF 仓库)
    "turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"),
    "large-v3": ("pengzhendong/faster-whisper-large-v3", "Systran/faster-whisper-large-v3"),
    "base": ("", "Systran/faster-whisper-base"),
}
FILES_REQUIRED = list(paths.MODEL_FILES)
FILES_OPTIONAL = ["preprocessor_config.json", "vocabulary.json", "vocabulary.txt"]
MODELSCOPE = "https://www.modelscope.cn/models/{repo}/resolve/master/{file}"
HF = "https://huggingface.co/{repo}/resolve/main/{file}"
HFMIRROR = "https://hf-mirror.com/{repo}/resolve/main/{file}"
TESS = "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/{lang}.traineddata"


def dl(url: str, dest: Path, retries=3):
    if dest.exists() and dest.stat().st_size > 0:
        print(f"   跳过 {dest.name}（已存在 {dest.stat().st_size/1e6:.1f}MB）")
        return True
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "video-to-note/1.0"})
            with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".download-") as directory:
                tmp = Path(directory) / dest.name
                with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as fh:
                    total = int(r.headers.get("Content-Length") or 0)
                    done = 0
                    while chunk := r.read(1 << 20):
                        fh.write(chunk)
                        done += len(chunk)
                        if total:
                            pct = done * 100 // total
                            print(f"\r   {dest.name} {done/1e6:6.1f}/{total/1e6:.1f}MB {pct:3d}%", end="", flush=True)
                print()
                if not done or (total and total != done):
                    raise OSError("下载不完整")
                tmp.replace(dest)
            return True
        except urllib.error.HTTPError as e:
            if e.code in {404, 410}:
                return False
            print(f"\n   重试 {i+1}/{retries}：HTTP {e.code}")
            if i + 1 < retries:
                time.sleep(2)
        except (OSError, ValueError) as e:
            print(f"\n   重试 {i+1}/{retries}：{type(e).__name__} {e}")
            if i + 1 < retries:
                time.sleep(2)
    return False


def cmd_deps(_args):
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    print(f"[deps] pip install -r {req}")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(req)])
    if r.returncode == 0:
        print("[deps] 完成")
    else:
        print("[deps] 失败，可手动逐个装：", " ".join(
            ["faster-whisper", "trafilatura", "zhconv", "yt-dlp"]))
    return r.returncode


def cmd_model(args):
    name = args.name
    target = paths.models_dir() / paths.ALIASES.get(name, name)
    scope, hf = MODELS.get(name, ("", name))
    print(f"[model] {name} -> {target}")
    with locked(target.parent):
        target.mkdir(parents=True, exist_ok=True)
        for f in FILES_REQUIRED + FILES_OPTIONAL:
            sources = [(MODELSCOPE, scope), (HF, hf), (HFMIRROR, hf)]
            ok = any(dl(url.format(repo=repo, file=f), target / f) for url, repo in sources if repo)
            if not ok and f in FILES_REQUIRED:
                print(f"[model] 关键文件 {f} 下载失败；请重试或用已解压的离线包安装")
                return 1
    print(f"[model] 完成 -> {target}")
    return 0


def cmd_ocr(_args):
    td = paths.models_dir() / "tessdata"
    td.mkdir(parents=True, exist_ok=True)
    ok = True
    for lang in ("chi_sim", "eng"):
        ok = dl(TESS.format(lang=lang), td / f"{lang}.traineddata") and ok
    print(f"[ocr] 语言包在 {td}" + ("" if ok else "（有失败，可重跑）"))
    return 0 if ok else 1


def cmd_playwright(_args):
    print("[playwright] 安装 chromium（抓抖音等页面用）")
    r = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
    return r.returncode


def manifest(directory, allow_unverified):
    checksum = directory / "SHA256SUMS.txt"
    if not checksum.is_file():
        if allow_unverified:
            return None
        raise ValueError("缺 SHA256SUMS.txt。请指定发行包解压根目录")
    files = {}
    for line in checksum.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"([A-Fa-f0-9]{64})\s+\*?(.+)", line.strip())
        if not match:
            raise ValueError("SHA256SUMS.txt 中存在无法识别的记录")
        relative = Path(match[2].replace("\\", "/"))
        if relative.anchor or ".." in relative.parts:
            raise ValueError("校验清单中的路径超出解压目录")
        path = (directory / relative).resolve(strict=True)
        if not path.is_relative_to(directory) or path in files:
            raise ValueError("校验清单含重复项或包外文件")
        if sha256_file(path) != match[1].lower():
            raise ValueError(f"SHA256 校验失败：{relative}")
        files[path] = match[1].lower()
    if not files:
        raise ValueError("SHA256SUMS.txt 未列出文件")
    return files


def cmd_offline(args):
    """从离线包安装模型（不联网）：把解压出来的 models/ 拷进配置目录。"""
    src = Path(args.src).expanduser().resolve(strict=True)
    root = src / "models" if (src / "models").is_dir() else src
    dst = paths.models_dir()
    checksums = manifest(src, args.allow_unverified)
    candidates = []
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.resolve().parent != root.resolve():
            continue
        is_model = (d / "model.bin").is_file()
        names = FILES_REQUIRED if is_model else ["chi_sim.traineddata", "eng.traineddata"]
        if not is_model and d.name != "tessdata":
            continue
        files = [d / name for name in names]
        if is_model:
            files += [d / name for name in FILES_OPTIONAL if (d / name).is_file()]
        for file in files:
            if file.resolve() != file or not file.is_file() or file.stat().st_size == 0:
                raise ValueError(f"离线包缺有效文件：{file.relative_to(src)}")
            if checksums is not None and file not in checksums:
                raise ValueError(f"校验清单未覆盖 {file.relative_to(src)}")
        candidates.append((d.name, files))
    if not any(name != "tessdata" for name, _ in candidates):
        raise ValueError("离线包未找到完整的 ASR 模型")
    with locked(dst):
        for name, files in candidates:
            target = dst / name
            if target.resolve() != target.absolute():
                raise ValueError(f"模型安装目标不可使用链接：{target}")
            if target.exists():
                if all((target / file.name).is_file()
                       and sha256_file(target / file.name) == (checksums[file] if checksums else sha256_file(file))
                       for file in files):
                    print(f"  [已校验] {name}")
                    continue
                raise ValueError(f"已有目录 {target} 的文件不匹配，请将旧目录移出后重试")
            with tempfile.TemporaryDirectory(dir=dst, prefix=".offline-") as tmp:
                stage = Path(tmp) / name
                stage.mkdir()
                for file in files:
                    shutil.copy2(file, stage / file.name)
                    if checksums and sha256_file(stage / file.name) != checksums[file]:
                        raise ValueError(f"安装时校验失败：{file.name}")
                stage.replace(target)
            print(f"  [已安装] {target}")
    print("可运行 python scripts/doctor.py 检查运行依赖")
    return 0


def cmd_config(args):
    cfg = paths.load()
    for key in ("vault", "video_root", "evidence_root", "yunx_db", "model_dir", "ffmpeg", "tesseract", "tessdata"):
        val = getattr(args, key, None)
        if val is not None:
            cfg[key] = val
    if args.model:
        cfg["model"] = args.model
    p = paths.save(cfg)
    print(f"[config] 写入 {p}")
    print(json.dumps(cfg, ensure_ascii=False, indent=1))
    return 0


def main():
    ap = argparse.ArgumentParser(
        epilog="示例：setup.py all | setup.py offline --from <解压目录> | "
               "setup.py model --name turbo | setup.py config --vault <Obsidian库>")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("deps").set_defaults(fn=cmd_deps)
    p_m = sub.add_parser("model"); p_m.add_argument("--name", default="turbo", choices=list(MODELS)); p_m.set_defaults(fn=cmd_model)
    sub.add_parser("ocr-langs").set_defaults(fn=cmd_ocr)
    sub.add_parser("playwright").set_defaults(fn=cmd_playwright)
    p_o = sub.add_parser("offline", help="从离线包安装模型（不联网）")
    p_o.add_argument("--from", dest="src", default=".", help="离线包解压后的目录")
    p_o.add_argument("--allow-unverified", action="store_true", help="允许安装没有校验清单的自备模型")
    p_o.set_defaults(fn=cmd_offline)
    p_c = sub.add_parser("config")
    for k in ("vault", "video_root", "evidence_root", "yunx_db", "model", "model_dir", "ffmpeg", "tesseract", "tessdata"):
        p_c.add_argument(f"--{k.replace('_', '-')}", dest=k)
    p_c.set_defaults(fn=cmd_config)
    p_all = sub.add_parser("all"); p_all.add_argument("--name", default="turbo", choices=list(MODELS)); p_all.set_defaults(fn=None)
    p_all.add_argument("--browser", action="store_true", help="同时安装 Playwright Chromium")
    args = ap.parse_args()

    if args.cmd == "all":
        tasks = [cmd_deps, cmd_model, cmd_ocr] + ([cmd_playwright] if args.browser else [])
    else:
        tasks = [args.fn]
    try:
        for task in tasks:
            result = task(args)
            if result:
                return result
    except (OSError, ValueError) as error:
        ap.exit(1, f"安装或配置失败：{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

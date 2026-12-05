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
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

MODELS = {
    # 名字: (ModelScope 仓库, HF 仓库)
    "turbo": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"),
    "large-v3": ("pengzhendong/faster-whisper-large-v3", "Systran/faster-whisper-large-v3"),
    "base": ("", "Systran/faster-whisper-base"),
}
FILES_REQUIRED = ["config.json", "model.bin"]
FILES_OPTIONAL = ["preprocessor_config.json", "tokenizer.json", "vocabulary.json", "vocabulary.txt"]
MODELSCOPE = "https://www.modelscope.cn/models/{repo}/resolve/master/{file}"
HFMIRROR = "https://hf-mirror.com/{repo}/resolve/main/{file}"
TESS = "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/{lang}.traineddata"


def dl(url: str, dest: Path, retries=3):
    if dest.exists() and dest.stat().st_size > 0:
        print(f"   跳过 {dest.name}（已存在 {dest.stat().st_size/1e6:.1f}MB）")
        return True
    tmp = dest.with_suffix(dest.suffix + ".part")
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "video-to-note/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as fh:
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = done * 100 // total
                        print(f"\r   {dest.name} {done/1e6:6.1f}/{total/1e6:.1f}MB {pct:3d}%", end="", flush=True)
            print()
            tmp.replace(dest)
            return True
        except Exception as e:
            print(f"\n   重试 {i+1}/{retries}：{type(e).__name__} {e}")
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
    target.mkdir(parents=True, exist_ok=True)
    scope, hf = MODELS.get(name, ("", name))
    print(f"[model] {name} -> {target}")
    for f in FILES_REQUIRED + FILES_OPTIONAL:
        ok = False
        if scope:
            ok = dl(MODELSCOPE.format(repo=scope, file=f), target / f)
        if not ok and hf:
            ok = dl(HFMIRROR.format(repo=hf, file=f), target / f)
        if not ok and f in FILES_REQUIRED:
            print(f"[model] 关键文件 {f} 下载失败；换个网络或手动放到 {target}")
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


def cmd_offline(args):
    """从离线包安装模型（不联网）：把解压出来的 models/ 拷进配置目录。"""
    src = Path(args.src).expanduser()
    if not src.exists():
        raise SystemExit(f"离线包目录不存在：{src}")
    root = src / "models" if (src / "models").is_dir() else src
    dst = paths.models_dir()
    dst.mkdir(parents=True, exist_ok=True)
    installed = skipped = 0
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        # 只接受模型目录，避免把无关文件夹复制进来
        looks_like_model = (d / "model.bin").exists() or any(d.glob("*.traineddata"))
        if not looks_like_model:
            print(f"  跳过 {d.name}（不像模型目录）")
            skipped += 1
            continue
        target = dst / d.name
        if target.exists() and any(target.iterdir()):
            print(f"  跳过 {d.name}（已存在）")
            skipped += 1
            continue
        print(f"  复制 {d.name} -> {target}")
        shutil.copytree(d, target, dirs_exist_ok=True)
        installed += 1

    turbo = dst / "faster-whisper-large-v3-turbo" / "model.bin"
    base = dst / "faster-whisper-base" / "model.bin"
    tess = dst / "tessdata" / "chi_sim.traineddata"
    print()
    for label, p_, need in (("turbo", turbo, False), ("base", base, False),
                            ("OCR 语言包", tess, False)):
        if p_.exists():
            print(f"  ✓ {label:10s} {p_.stat().st_size/1e6:8.1f}MB  {p_}")
        else:
            print(f"  · {label:10s} 缺失（可选，至少装一个模型即可）")
    if not turbo.exists() and not base.exists():
        print("\n没装成任何模型：确认解压的是 offline 包，且 --from 指向解压后的目录")
        return 1
    print(f"\n完成：新增 {installed} 项，跳过 {skipped} 项。下一步 python scripts/doctor.py")
    return 0


def cmd_config(args):
    cfg = paths.load()
    for key in ("vault", "video_root", "evidence_root", "yunx_db"):
        val = getattr(args, key, None)
        if val:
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
    p_o.set_defaults(fn=cmd_offline)
    p_c = sub.add_parser("config")
    for k in ("vault", "video_root", "evidence_root", "yunx_db", "model"):
        p_c.add_argument(f"--{k.replace('_', '-')}", dest=k)
    p_c.set_defaults(fn=cmd_config)
    p_all = sub.add_parser("all"); p_all.add_argument("--name", default="turbo", choices=list(MODELS)); p_all.set_defaults(fn=None)
    args = ap.parse_args()

    if args.cmd == "all":
        rc = cmd_deps(args)
        rc |= cmd_model(args)
        rc |= cmd_ocr(args)
        print("\n[all] 完成。下一步：python scripts/doctor.py 自检；python scripts/transcribe.py 试用")
        return rc
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

"""环境自检：告诉你缺什么、怎么补（不改任何东西）

用法：python scripts/doctor.py
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

OK, BAD, WARN = "✓", "✗", "!"


def line(mark, name, detail, fix=""):
    print(f"  {mark} {name:22s} {detail}")
    if fix and mark != OK:
        print(f"      → {fix}")


def have_module(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:
        return False




def playwright_browsers():
    """Playwright 浏览器缓存目录（跨平台）。"""
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env:
        return Path(env)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches/ms-playwright"
    return Path.home() / ".cache/ms-playwright"


def chromium_ready() -> bool:
    root = playwright_browsers()
    if not root.exists():
        return False
    return any(d.is_dir() and d.name.startswith("chromium") for d in root.iterdir())


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print("用法：python scripts/doctor.py\n\n检查 Python 依赖 / ffmpeg / 模型 / OCR / 可选应用，并给出补装命令。")
        return
    cfg = paths.load()
    print(f"\n配置目录：{paths.HOME}")
    print(f"配置文件：{paths.CONFIG_FILE}（不存在则用默认值）\n")

    print("[基础]")
    py_ok = sys.version_info >= (3, 10)
    line(OK if py_ok else BAD, "Python", sys.version.split()[0],
         "需要 3.10+：https://www.python.org/downloads/")

    print("\n[Python 依赖]")
    deps = [("faster_whisper", "pip install faster-whisper", True),
            ("trafilatura", "pip install trafilatura", True),
            ("zhconv", "pip install zhconv", True),
            ("yt_dlp", "pip install yt-dlp", False),
            ("playwright", "pip install playwright", False)]
    for mod, fix, required in deps:
        ok = have_module(mod)
        line(OK if ok else (BAD if required else WARN), mod, "已安装" if ok else "未安装", fix)

    print("\n[媒体工具]")
    ff = paths.ffmpeg()
    line(OK if ff else WARN, "ffmpeg", str(ff) if ff else "未找到（抽帧/切片用）",
         "Windows: winget install Gyan.FFmpeg ；或下载 https://www.gyan.dev/ffmpeg/builds/")
    ts = paths.tesseract()
    td = paths.tessdata()
    line(OK if ts else WARN, "tesseract", str(ts) if ts else "未找到（图片 OCR 用）",
         "https://github.com/UB-Mannheim/tesseract/wiki 安装后执行 python scripts/setup.py ocr-langs")
    line(OK if td else WARN, "tessdata", str(td) if td else "缺 chi_sim 语言包",
         "python scripts/setup.py ocr-langs")

    print("\n[浏览器]")
    if chromium_ready():
        line(OK, "Playwright Chromium", "已安装")
    else:
        edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        hint = "python scripts/setup.py playwright"
        detail = "未安装（抖音取流与浏览器兜底需要）"
        if edge.exists():
            detail += "；也可用 V2N_DOUYIN_BROWSER=msedge 复用系统 Edge"
        line(WARN, "Playwright Chromium", detail, hint)

    print("\n[模型]")
    try:
        model = paths.resolve_model()
        is_dir = paths.model_ready(Path(model))
    except ValueError as error:
        model, is_dir = str(error), False
    line(OK if is_dir else BAD, "ASR 模型（实际使用）", Path(model).name if is_dir else f"{model}（未找到）",
         "python scripts/setup.py offline --from <离线包>  或  setup.py model --name turbo")
    installed = [d.name for d in paths.available_models()]
    if installed:
        print(f"      已装：{', '.join(installed)}")
    want = (paths.load().get("model") or "turbo")
    if is_dir and want not in str(model) and want not in Path(model).name:
        print(f"      · 配置里是 {want}，实际回退到 {Path(model).name}；"
              f"要改：setup.py config --model {Path(model).name.split('-')[-1]}")

    print("\n[目录]")
    for name, p in (("media", paths.video_root()), ("evidence", paths.evidence_root())):
        line(OK, name, str(p))

    print("\n[可选：现成软件]")
    yx = paths.yunx_db()
    line(OK if yx else WARN, "云析", str(yx) if yx else "未检测到（可选：多平台取流/下载）",
         "https://github.com/tidain/YunX-Desktop （AGPL-3.0，只引用不打包）")
    bili = (shutil.which("Bili23 Downloader")
            or Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Bili23 Downloader"
            or Path(r"D:\Apps\Bili23 Downloader"))
    line(OK if Path(bili).exists() else WARN, "Bili23", str(bili) if Path(bili).exists() else "未检测到（可选：B站字幕导出）",
         "https://github.com/Bili23-Dev/Bili23-Downloader")
    vault = (cfg.get("vault") or "").strip()
    line(OK if vault and Path(vault).exists() else WARN, "Obsidian 库", vault or "未配置（to_vault 只演练）",
         "python scripts/setup.py config --vault \"E:\\你的\\笔记库\"")

    print("\n下一步：")
    print("  python scripts/setup.py all          # 装依赖 + 下模型 + 下 OCR 语言包")
    print("  python scripts/transcribe.py <音视频> --out-dir out --srt --simplify")
    print()


if __name__ == "__main__":
    main()

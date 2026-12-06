"""统一配置与路径解析（skill 内共享）

所有脚本都从这里拿路径，不再写死任何本机地址。
配置优先级：环境变量 > ~/.video-to-note/config.json > 内置默认。
"""
# 出处与致谢：可执行文件探测顺序参考 KnifeLemon/Filee（MIT）的引擎目录布局。
# 完整列表见 ACKNOWLEDGEMENTS.md
import json
import os
import shutil
import sys

# Windows 控制台默认不是 UTF-8，打印 ✓/✗ 会崩；统一切成 UTF-8（不改变管道输出）
import sys as _sys
for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from pathlib import Path
from file_ops import locked, write_json

HOME = Path(os.path.abspath(Path(os.environ.get("VIDEO2NOTE_HOME") or (Path.home() / ".video-to-note")).expanduser()))
CONFIG_FILE = HOME / "config.json"

DEFAULTS = {
    "model": "turbo",            # turbo | large-v3 | base | 任意本地目录
    "model_dir": "",             # 留空 → HOME/models
    "ffmpeg": "",                # 留空 → 自动找（PATH / Filee 引擎目录）
    "tesseract": "",             # 留空 → 自动找
    "tessdata": "",              # 留空 → 自动找（含 chi_sim 的目录）
    "video_root": "",            # 留空 → HOME/media
    "evidence_root": "",         # 留空 → HOME/evidence
    "vault": "",                 # Obsidian 库；留空则 to_vault 只演练
    "yunx_db": "",               # 云析 Xinxi 目录；留空 → 自动探测
    "yunx_download_dir": "",     # 云析下载落点；留空 → 自动探测
    "language": "zh",
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    for key, env in (("model", "V2N_MODEL"), ("video_root", "V2N_VIDEO_ROOT"),
                     ("evidence_root", "V2N_EVIDENCE_ROOT"), ("vault", "V2N_VAULT")):
        if os.environ.get(env):
            cfg[key] = os.environ[env]
    return cfg


def save(cfg: dict) -> Path:
    HOME.mkdir(parents=True, exist_ok=True)
    with locked(HOME):
        write_json(CONFIG_FILE, cfg)
    return CONFIG_FILE


def get(key: str, default=None):
    return load().get(key, default)


def path_of(key: str, fallback_sub: str) -> Path:
    raw = (load().get(key) or "").strip()
    p = Path(os.path.abspath(Path(raw).expanduser())) if raw else HOME / fallback_sub
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------- 目录 ----------
def models_dir() -> Path:
    return path_of("model_dir", "models")


def video_root() -> Path:
    return path_of("video_root", "media")


def incoming_dir() -> Path:
    p = video_root() / "incoming"
    p.mkdir(parents=True, exist_ok=True)
    return p


def evidence_root() -> Path:
    return path_of("evidence_root", "evidence")


# ---------- 可执行文件 ----------
def _which(names, extra=()):
    for n in names:
        p = shutil.which(n)
        if p:
            return Path(p)
    for cand in extra:
        if cand and Path(cand).exists():
            return Path(cand)
    return None


def ffmpeg() -> Path | None:
    cfg = load().get("ffmpeg") or ""
    return _which(["ffmpeg", "ffmpeg.exe"], [
        cfg,
        Path(os.environ.get("LOCALAPPDATA", "")) / "Filee/engines/ffmpeg/bin/ffmpeg.exe",
        Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
    ])


def ffprobe() -> Path | None:
    f = ffmpeg()
    if f and (f.parent / "ffprobe.exe").exists():
        return f.parent / "ffprobe.exe"
    return _which(["ffprobe", "ffprobe.exe"], [Path(r"C:\ffmpeg\bin\ffprobe.exe")])


def tesseract() -> Path | None:
    cfg = load().get("tesseract") or ""
    return _which(["tesseract", "tesseract.exe"], [
        cfg,
        Path(os.environ.get("LOCALAPPDATA", "")) / "Filee/engines/tesseract/tesseract.exe",
    ])


def tessdata() -> Path | None:
    cfg = load().get("tessdata") or ""
    for cand in (Path(cfg) if cfg else None,
                 models_dir() / "tessdata",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Filee/engines/tesseract/tessdata"):
        if cand and (cand / "chi_sim.traineddata").exists():
            return cand
    return None


# ---------- 模型 ----------
ALIASES = {"turbo": "faster-whisper-large-v3-turbo",
           "large-v3": "faster-whisper-large-v3",
           "base": "faster-whisper-base"}
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")


def model_ready(directory: Path) -> bool:
    try:
        return directory.is_dir() and all((directory / name).stat().st_size > 0 for name in MODEL_FILES)
    except OSError:
        return False


def available_models() -> list:
    """已安装的模型目录（含 model.bin 的）。"""
    base = models_dir()
    if not base.exists():
        return []
    return sorted(d for d in base.iterdir() if model_ready(d))


def resolve_model(name: str | None = None) -> str:
    """把 turbo/base 之类简写解析成模型目录；找不到就原样交给 faster-whisper。"""
    name = (name or load().get("model") or "turbo").strip()
    cand = models_dir() / ALIASES.get(name, name)
    if model_ready(cand):
        return str(cand)
    if model_ready(Path(name)):
        return str(Path(name))
    if Path(name).is_absolute() or name.startswith(("./", ".\\", "../", "..\\")):
        raise ValueError(f"本地模型目录缺少必要文件：{name}")
    # 配置的模型没装 → 退到已装的（turbo 优先），并明确告知
    avail = available_models()
    if avail:
        pick = next((d for d in avail if "turbo" in d.name.lower()), avail[0])
        import sys as _s
        print(f"[warn] 配置的 {name} 未安装，改用 {pick.name}（已装：{', '.join(d.name for d in avail)}）",
              file=_s.stderr, flush=True)
        return str(pick)
    return name


def key_for_url(url: str) -> str:
    """Use platform identity where available, including Bilibili's part number."""
    import hashlib
    import re
    from urllib.parse import parse_qs, urlsplit

    url = (url or "").strip()
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host == "douyin.com" or host.endswith(".douyin.com"):
        match = re.match(r"/video/(\d{15,25})(?:/|$)", parts.path)
        if match:
            return f"douyin:{match[1]}"
    if host == "bilibili.com" or host.endswith(".bilibili.com"):
        match = re.match(r"/video/(BV[0-9A-Za-z]{10}|av\d+)(?:/|$)", parts.path, re.I)
        if match:
            part = parse_qs(parts.query).get("p", ["1"])[0]
            if not re.fullmatch(r"[1-9][0-9]{0,8}", part):
                part = "1"
            return f"bilibili:{match[1]}:p{part}"
    if host == "zhihu.com" or host.endswith(".zhihu.com"):
        match = re.match(r"/p/(\d+)(?:/|$)", parts.path)
        if match:
            return f"zhihu:article:{match[1]}"
    return f"web:{hashlib.sha1(url.encode()).hexdigest()[:12]}"


# ---------- 第三方应用（可选） ----------
def yunx_db() -> Path | None:
    cfg = (load().get("yunx_db") or "").strip()
    cands = [Path(cfg)] if cfg else []
    cands += [
        Path(r"D:\Apps\YunX-Desktop\Xinxi"),   # 便携版常见位置
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/YunX-Desktop/Xinxi",
        Path(os.environ.get("LOCALAPPDATA", "")) / "YunX-Desktop/Xinxi",
    ]
    for c in cands:
        if (c / "yunx.db").exists():
            return c
    return None


def main():  # 方便命令行查看
    cfg = load()
    print(f"配置：{CONFIG_FILE}")
    for k, v in cfg.items():
        print(f"  {k:20s} {v or '(默认)'}")
    print(f"模型：{resolve_model()}")
    print(f"ffmpeg：{ffmpeg()}")
    print(f"tesseract：{tesseract()}")


if __name__ == "__main__":
    main()

"""冒烟测试：不需要模型、不联网也能跑

    python tests/smoke.py

检查三件事：
1. 所有脚本能 `--help`（说明 import 与参数定义没坏）
2. 配置解析函数可用（paths 模块）
3. evidence.json 规范校验（用 fixtures 里的样本）

CI 会跑两份：Windows + Linux。任何一条失败就退出码非 0。
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

fails = []


def check(name, ok, detail=""):
    print(f"  {'✓' if ok else '✗'} {name}{(' — ' + detail) if detail and not ok else ''}")
    if not ok:
        fails.append(name)


def test_helps():
    print("\n[1] 脚本 --help")
    scripts = sorted(p for p in SCRIPTS.glob("*.py") if p.name != "paths.py")
    scripts.append(SCRIPTS / "paths.py")
    for p in scripts:
        r = subprocess.run([sys.executable, str(p), "--help"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        check(p.name, r.returncode == 0, (r.stderr or r.stdout or "")[-200:])


def test_paths():
    print("\n[2] 配置解析")
    import paths
    check("import paths", True)
    check("resolve_model 返回字符串", isinstance(paths.resolve_model(), str))
    cfg = paths.load()
    check("load() 有 model 键", "model" in cfg)
    check("HOME 是 Path", isinstance(paths.HOME, Path))


def validate_evidence(ev: dict) -> list:
    errs = []
    if "segments" in ev:
        segs = ev["segments"]
        if not isinstance(segs, list) or not segs:
            errs.append("segments 为空")
        last_end = -1
        for i, s in enumerate(segs):
            for k in ("start", "end", "text"):
                if k not in s:
                    errs.append(f"segments[{i}] 缺 {k}")
            if s.get("start", 0) < last_end - 0.001:
                errs.append(f"segments[{i}] 时间倒退")
            if s.get("end", 0) < s.get("start", 0):
                errs.append(f"segments[{i}] end < start")
            last_end = s.get("end", last_end)
        if ev.get("duration") and last_end > ev["duration"] + 1:
            errs.append("末段超过 duration")
    if "blocks" in ev:
        if not isinstance(ev["blocks"], list) or not ev["blocks"]:
            errs.append("blocks 为空")
    for k in ("title", "source_key"):
        if not ev.get(k):
            errs.append(f"缺 {k}")
    return errs


def test_evidence_schema():
    print("\n[3] evidence.json 规范")
    fix = Path(__file__).resolve().parent / "fixtures"
    for name in ("evidence.video.json", "evidence.post.json"):
        p = fix / name
        if not p.exists():
            check(name, False, "fixture 缺失")
            continue
        ev = json.loads(p.read_text(encoding="utf-8"))
        errs = validate_evidence(ev)
        check(name, not errs, "; ".join(errs[:3]))

    # 反例：时间倒退必须被抓到
    bad = {"title": "x", "source_key": "web:1",
           "segments": [{"start": 5, "end": 6, "text": "a"}, {"start": 1, "end": 2, "text": "b"}]}
    check("能识别时间倒退", bool(validate_evidence(bad)))


def test_clean_env():
    """不带 PYTHONIOENCODING/PYTHONUTF8 也要能跑（Windows 中文控制台的坑）"""
    print("\n[4] 干净环境（无编码变量）")
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "PYTHONLEGACYWINDOWSSTDIO")}
    r = subprocess.run([sys.executable, str(SCRIPTS / "doctor.py")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180, env=env)
    check("doctor.py 在默认编码下可运行", r.returncode == 0,
          (r.stderr or "")[-300:])


def main():
    print(f"video-to-note 冒烟测试（{sys.platform} / Python {sys.version.split()[0]}）")
    test_helps()
    test_paths()
    test_evidence_schema()
    test_clean_env()
    print()
    if fails:
        print(f"失败 {len(fails)} 项：{', '.join(fails)}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())

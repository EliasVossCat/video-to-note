"""推理冒烟测试：真的跑一次转写，确认引擎没坏

和 smoke.py 的区别：smoke.py 只测结构（--help / schema），这个会
真正加载模型、解码音频、走一遍 encode——能抓住「依赖升级把推理搞坏」
这类问题（比如 faster-whisper 与 av 的版本冲突）。

用法：
    python tests/inference_smoke.py                # 用配置里的模型
    python tests/inference_smoke.py --model base   # 指定小模型（CI 用这个，142MB）

不需要网络（模型要事先装好）；生成的是一段合成音频，不涉任何版权内容。
"""
import argparse
import json
import math
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import sys as _sys
for _s in (_sys.stdout, _sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIBE = ROOT / "scripts" / "transcribe.py"
sys.path.insert(0, str(ROOT / "scripts"))


def make_wav(path: Path, seconds: float = 2.0, rate: int = 16000):
    """合成一段 440Hz 正弦（带淡入淡出），保证不是纯静音。"""
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        buf = bytearray()
        for i in range(frames):
            t = i / rate
            env = min(1.0, t / 0.1, (seconds - t) / 0.1)
            v = int(12000 * env * math.sin(2 * math.pi * 440 * t))
            buf += struct.pack("<h", v)
        w.writeframes(bytes(buf))
    return path, seconds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="缺省用配置里的模型")
    ap.add_argument("--device", default="cpu", help="CI 上用 cpu 最稳")
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="v2n-infer-"))
    wav, secs = make_wav(tmp / "tone.wav")
    print(f"[1/3] 合成音频 {wav.name}（{secs}s，440Hz）")

    cmd = [sys.executable, str(TRANSCRIBE), str(wav), "--out-dir", str(tmp / "out"),
           "--device", args.device]
    if args.model:
        cmd += ["--model", args.model]
    print(f"[2/3] 转写：{' '.join(cmd[-6:])}")
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=1800)
    if r.returncode != 0:
        print(r.stdout[-1500:])
        print(r.stderr[-1500:])
        print("✗ 转写进程失败（大概率是引擎/依赖问题）")
        return 1

    ev_path = tmp / "out" / "evidence.json"
    print(f"[3/3] 校验产物 {ev_path}")
    if not ev_path.exists():
        print("✗ 没生成 evidence.json")
        return 1
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    problems = []
    if not isinstance(ev.get("segments"), list):
        problems.append("segments 不是列表")
    if "duration" not in ev:
        problems.append("缺 duration")
    # 合成音没有语音，0 段是正常结果；这里只要求「能跑完且产物合法」
    print(f"   segments={len(ev.get('segments', []))} duration={ev.get('duration')} "
          f"model={ev.get('asr', {}).get('model')} device={ev.get('asr', {}).get('device')}")
    if problems:
        print("✗", "; ".join(problems))
        return 1
    print("✓ 推理链路正常（能加载、能解码、能出证据）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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
import math
import re
import shutil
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
import evidence  # noqa: E402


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
    ap.add_argument("--speech", action="store_true", help="用 espeak-ng 合成英语并检查关键词")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="v2n-infer-") as work:
        return run_test(Path(work), args)


def run_test(tmp, args):
    wav = tmp / "fixture.wav"
    if args.speech:
        engine = shutil.which("espeak-ng") or shutil.which("espeak")
        if not engine:
            raise SystemExit("语音测试需要 espeak-ng")
        subprocess.run([engine, "-v", "en-us", "-s", "140", "-w", str(wav),
                        "The sky is blue. The grass is green."], check=True, timeout=30)
    else:
        make_wav(wav)
    out = tmp / "out"
    cmd = [sys.executable, str(TRANSCRIBE), str(wav), "--out-dir", str(out),
           "--device", args.device, "--language", "en", "--srt", "--no-vad"]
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

    try:
        ev = evidence.verify(out)
    except (OSError, ValueError) as error:
        print(f"✗ 证据包校验失败：{error}")
        return 1
    if args.speech:
        words = set(re.findall(r"[a-z]+", " ".join(s["text"] for s in ev["segments"]).lower()))
        if len(words & {"sky", "blue", "grass", "green"}) < 2:
            print(f"✗ 合成语音未识别到预期关键词：{sorted(words)}")
            return 1
    print(f"   segments={len(ev.get('segments', []))} duration={ev.get('duration')} "
          f"model={ev.get('asr', {}).get('model')} device={ev.get('asr', {}).get('device')}")
    print("✓ 推理链路与证据校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())

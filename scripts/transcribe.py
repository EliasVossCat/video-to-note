"""本地转写：把一个媒体文件（mp4/m4a/mp3）转成可定位的 evidence.json。

对应报告第五章第 4 步。不依赖系统 ffmpeg（PyAV 自带解码），
Windows 上没装 ffmpeg 也能直接读 .mp4/.m4a。

两个已踩的坑，脚本里都处理了：
1. faster-whisper 1.2.1 的 audio.py 调 av.open(..., metadata_errors="ignore")，
   而 PyAV 14+ 已移除该参数（本机 av 19.0.2 直接 TypeError）。
   → 这里自己用 PyAV 解成 16k 单声道 float32 再喂模型，绕开这处版本冲突。
2. CTranslate2 走 CUDA 需要 cuBLAS/cuDNN 运行库；缺 cublas64_12.dll 时
   load 会「成功」、encode 才炸。
   → 因此把 load 和 transcribe 放在同一层 try 里，失败自动降级到 CPU。

用法：
    python transcribe_local.py <媒体文件> --out-dir <输出目录> [--model large-v3] [--device cpu]
"""
# 出处与致谢：转写引擎为 SYSTRAN/faster-whisper（MIT），解码用 PyAV（BSD-3-Clause）。
# 完整列表见 ACKNOWLEDGEMENTS.md
import argparse
import json
import os
import sys
import time
from pathlib import Path

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

SAMPLE_RATE = 16000

# 模型简写：只写名字就用 D 盘统一模型目录，省得每次打全路径
MODEL_ALIASES = {}  # 由 paths.resolve_model 统一解析


def resolve_model(name: str) -> str:
    return paths.resolve_model(name)


def _enable_cuda_dlls():
    """把 pip 装的 cuBLAS/cuDNN DLL 目录接进来，省得手动设 PATH。

    CTranslate2 走 CUDA 时要在 PATH 里找 cublas64_12.dll / cudnn64_9.dll。
    `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` 会把它们放在
    <site-packages>/nvidia/{cublas,cudnn}/bin/，但不会自动进 PATH。
    """
    try:
        import sysconfig

        purelib = Path(sysconfig.get_paths()["purelib"])
        for sub in ("cublas/bin", "cudnn/bin"):
            d = purelib / "nvidia" / sub
            if d.exists():
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def decode_to_float32(path, rate=SAMPLE_RATE):
    """用 PyAV 解码任意容器 -> 16k 单声道 float32 ndarray。"""
    import av
    import numpy as np

    chunks = []
    with av.open(str(path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise ValueError(f"没有音频流: {path}")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(np.asarray(out.to_ndarray()).reshape(-1))
        for out in resampler.resample(None):  # flush
            chunks.append(np.asarray(out.to_ndarray()).reshape(-1))
    if not chunks:
        raise ValueError(f"解码为空: {path}")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def candidates(prefer="auto"):
    if prefer == "cpu":
        return [("cpu", "int8")]
    try:
        import ctranslate2

        if prefer == "cuda" or ctranslate2.get_cuda_device_count() > 0:
            return [("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8")]
    except Exception:
        pass
    return [("cpu", "int8")]


def write_srt(rows, path):
    """把 segments 写成 SRT（HH:MM:SS,mmm）。"""
    def ts(sec):
        h = int(sec // 3600); m = int(sec % 3600 // 60); s2 = sec % 60
        return f"{h:02d}:{m:02d}:{s2:06.3f}".replace(".", ",")
    with open(path, "w", encoding="utf-8") as fh:
        for i, r in enumerate(rows, 1):
            fh.write(f"{i}\n{ts(r['start'])} --> {ts(r['end'])}\n{r['text']}\n\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--model", default=None, help="模型简写/目录；缺省取配置 model（默认 turbo）")
    ap.add_argument("--language", default="zh")
    ap.add_argument("--review-logprob", type=float, default=-1.0)
    ap.add_argument("--no-vad", action="store_true")
    ap.add_argument("--simplify", action="store_true", help="繁转简（whisper 中文有时输出繁体）")
    ap.add_argument("--srt", action="store_true", help="同时导出 .srt（自己出字幕，不必依赖平台官方字幕）")
    ap.add_argument(
        "--device",
        default="auto",
        choices=["auto", "cuda", "cpu"],
        help="auto=有 GPU 就先试（缺 cuBLAS/cuDNN 会自动降级），cpu=强制 CPU",
    )
    args = ap.parse_args()

    _enable_cuda_dlls()
    from faster_whisper import WhisperModel

    media = Path(args.media)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    t_dec = time.time()
    audio = decode_to_float32(media)
    duration = len(audio) / SAMPLE_RATE
    print(f"[decode] {duration:.2f}s audio in {time.time() - t_dec:.1f}s", flush=True)

    rows = None
    info = None
    elapsed = 0.0
    device = compute = None
    model_ref = resolve_model(args.model)
    print(f"[model] {args.model} -> {model_ref}", flush=True)
    last_error = None
    for device, compute in candidates(args.device):
        try:
            print(f"[load] model={model_ref} device={device} compute={compute}", flush=True)
            t_load = time.time()
            model = WhisperModel(model_ref, device=device, compute_type=compute)
            print(f"[load] ok in {time.time() - t_load:.1f}s", flush=True)

            t0 = time.time()
            segments, info = model.transcribe(
                audio,
                language=args.language,
                vad_filter=not args.no_vad,
                beam_size=5,
                condition_on_previous_text=False,
            )
            rows = []
            for seg in segments:  # 生成器在这里才真正跑推理，异常也会在这里抛
                text = seg.text.strip()
                if not text:
                    continue
                rows.append(
                    {
                        "start": round(seg.start, 2),
                        "end": round(seg.end, 2),
                        "text": text,
                        "needs_review": bool(
                            seg.avg_logprob < args.review_logprob or seg.no_speech_prob > 0.6
                        ),
                    }
                )
            elapsed = max(time.time() - t0, 1e-6)
            break
        except Exception as error:  # 显存不足 / 缺 CUDA 运行库 / 其它后端错误 → 降级
            last_error = error
            rows = None
            print(f"[run] failed {device}/{compute}: {type(error).__name__}: {error}", flush=True)
    if rows is None:
        raise SystemExit(f"转写全部失败: {type(last_error).__name__}: {last_error}")

    if args.simplify:
        import zhconv

        for r in rows:
            r["text"] = zhconv.convert(r["text"], "zh-cn")

    evidence = {
        "title": None,
        "part_title": None,
        "author": None,
        "duration": round(float(duration), 2),
        "language": info.language,
        "url": None,
        "method": "local-asr",
        "asr": {
            "engine": "faster-whisper",
            "model": model_ref,
            "device": device,
            "compute_type": compute,
        },
        "segments": rows,
    }
    (out / "evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out / "transcript.txt").write_text(
        "".join(f"[{r['start']:7.2f}-{r['end']:7.2f}] {r['text']}\n" for r in rows),
        encoding="utf-8",
    )

    if args.srt:
        write_srt(rows, out / "transcript.srt")

    chars = sum(len(r["text"]) for r in rows)
    print(
        f"[done] segments={len(rows)} chars={chars} audio={duration:.1f}s "
        f"asr_time={elapsed:.1f}s speed={duration / elapsed:.1f}x realtime "
        f"chars_per_sec={chars / duration:.2f} "
        f"needs_review={sum(r['needs_review'] for r in rows)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

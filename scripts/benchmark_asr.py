"""以同一批有人工参考文本的中文音频比较已安装的转写模型。"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

import evidence
import paths
from file_ops import write_json

TRANSCRIBE = Path(__file__).with_name("transcribe.py")


def normalize(text, simplify):
    normalized = simplify(unicodedata.normalize("NFKC", text).casefold())
    return "".join(char for char in normalized if char.isalnum())


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for index, expected in enumerate(reference, 1):
        row = [index]
        for position, actual in enumerate(hypothesis, 1):
            row.append(min(row[-1] + 1, previous[position] + 1, previous[position - 1] + (expected != actual)))
        previous = row
    return previous[-1]


def manifest_rows(manifest):
    samples = set()
    for number, line in enumerate(manifest.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key].strip()
                                                for key in ("id", "audio", "text")):
            raise ValueError(f"清单第 {number} 行需要非空的 id、audio、text")
        if row["id"] in samples:
            raise ValueError(f"样本 ID 重复：{row['id']}")
        samples.add(row["id"])
        audio = (manifest.parent / row["audio"]).resolve(strict=True)
        if not audio.is_file():
            raise ValueError(f"样本不是音频文件：{audio}")
        yield row["id"], audio, row["text"]


def installed_model(value):
    if value in paths.ALIASES:
        model = paths.models_dir() / paths.ALIASES[value]
    else:
        model = Path(value).expanduser()
    model = model.resolve()
    if not paths.model_ready(model):
        raise ValueError(f"模型未安装或文件不完整：{model}")
    return model


def recognize(audio, model, args, result_dir):
    command = [sys.executable, str(TRANSCRIBE), str(audio), "--out-dir", str(result_dir),
               "--model", str(model), "--device", args.device, "--language", "zh", "--simplify"]
    if args.no_vad:
        command.append("--no-vad")
    start = time.perf_counter()
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=args.timeout)
    elapsed = time.perf_counter() - start
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "转写失败").strip()[-600:])
    return evidence.verify(result_dir), elapsed


def evaluate(samples, model, args, simplify):
    rows = []
    for sample_id, audio, expected in samples:
        reference = normalize(expected, simplify)
        if not reference:
            raise ValueError(f"{sample_id} 的空白参考文本无法计分")
        with tempfile.TemporaryDirectory(prefix="v2n-benchmark-") as tmp:
            print(f"[评估] {model.name} · {sample_id}", flush=True)
            data, elapsed = recognize(audio, model, args, Path(tmp))
        hypothesis = normalize("".join(row["text"] for row in data["segments"]), simplify)
        runtime = data["asr"]
        rows.append({"id": sample_id, "audio_sha256": data["input_sha256"], "characters": len(reference),
                     "recognized_characters": len(hypothesis), "edits": edit_distance(reference, hypothesis),
                     "audio_seconds": data["duration"], "wall_seconds": elapsed,
                     "device": runtime["device"], "compute_type": runtime["compute_type"]})
    edits = sum(row["edits"] for row in rows)
    characters = sum(row["characters"] for row in rows)
    seconds = sum(row["audio_seconds"] for row in rows)
    wall = sum(row["wall_seconds"] for row in rows)
    return {"model": model.name, "samples": len(rows), "characters": characters, "edits": edits,
            "cer": edits / characters, "empty_hypotheses": sum(not row["recognized_characters"] for row in rows),
            "audio_seconds": seconds, "wall_seconds": wall, "real_time_factor": wall / seconds, "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="UTF-8 JSONL，每行包含 id、audio、text")
    parser.add_argument("--model", action="append", required=True, help="已安装的模型简写或目录，可重复")
    parser.add_argument("--device", choices=("cpu", "cuda", "auto"), default="cpu")
    parser.add_argument("--timeout", type=int, default=600, help="单条样本超时（秒）")
    parser.add_argument("--no-vad", action="store_true")
    parser.add_argument("--report", type=Path, help="可选 JSON 结果文件")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout 须为正整数")
    try:
        from zhconv import convert

        samples = list(manifest_rows(args.manifest.resolve(strict=True)))
        if not samples:
            raise ValueError("样本清单为空")
        models = [installed_model(value) for value in args.model]
        results = [evaluate(samples, model, args, lambda text: convert(text, "zh-cn")) for model in models]
        for row in results:
            print(f"{row['model']}  CER {row['cer']:.2%} ({row['edits']}/{row['characters']})  "
                  f"空输出 {row['empty_hypotheses']}/{row['samples']}  RTF {row['real_time_factor']:.2f}")
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.report, {"language": "zh", "vad": not args.no_vad, "requested_device": args.device,
                                     "normalization": "NFKC + casefold + zh-cn + letters/numbers", "models": results})
    except (OSError, ValueError, ImportError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"评估失败：{error}\n")


if __name__ == "__main__":
    main()

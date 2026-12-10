"""Estimate Korean character error rate from saved WAVs with local Whisper."""

import argparse
import json
from pathlib import Path
import unicodedata

import soundfile as sf
import torch
from torchaudio.functional import resample
from transformers import AutoProcessor, WhisperForConditionalGeneration

from aihub542 import inside_lab, write_json
from train_v1 import file_hash


def normalized(text):
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold() if char.isalnum())


def distance(expected, observed):
    previous = list(range(len(observed) + 1))
    for i, char in enumerate(expected, 1):
        current = [i]
        for j, other in enumerate(observed, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (char != other)))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    directory, report_path, output = map(inside_lab, (args.model, args.report, args.output))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if output.exists() or report["status"] != "generated":
        raise ValueError("Use a completed evaluation and a new score output path")
    torch.set_num_threads(4)
    processor = AutoProcessor.from_pretrained(directory, local_files_only=True)
    model = WhisperForConditionalGeneration.from_pretrained(directory, local_files_only=True).eval()

    rows = []
    groups = ["recorded"] + (["V0"] if report.get("baseline_included", True) else []) + list(report["checkpoints"])
    with torch.inference_mode():
        for case in report["cases"]:
            case_dir = report_path.parent / case["case"]
            paths = [case_dir / "recorded-target.wav"]
            paths.extend(report_path.parent / case["results"][version]["path"] for version in groups[1:])
            audio = []
            for path in paths:
                if path.resolve(strict=True).parent != case_dir.resolve(strict=True):
                    raise ValueError(f"Unexpected WAV path: {path}")
                signal, rate = sf.read(path, dtype="float32", always_2d=True)
                audio.append(resample(torch.from_numpy(signal.mean(axis=1)), rate, 16000).numpy())
            features = processor(audio, sampling_rate=16000, return_tensors="pt", return_attention_mask=True)
            tokens = model.generate(input_features=features.input_features, attention_mask=features.attention_mask,
                                    language="ko", task="transcribe", do_sample=False, max_new_tokens=96)
            transcripts = processor.batch_decode(tokens, skip_special_tokens=True)
            expected = normalized(case["target_text"])
            if not expected:
                raise ValueError(f"No expected Korean text: {case['case']}")
            for version, observed in zip(groups, transcripts, strict=True):
                rows.append({"case": case["case"], "version": version, "transcript": observed,
                             "target_chars": len(expected), "errors": distance(expected, normalized(observed))})
            print(case["case"], flush=True)
    summary = {}
    for version in groups:
        group = [row for row in rows if row["version"] == version]
        chars, errors = (sum(row[key] for row in group) for key in ("target_chars", "errors"))
        summary[version] = {"cases": len(group), "target_chars": chars, "errors": errors, "cer": errors / chars}
    write_json(output, {"report_sha256": file_hash(report_path),
                       "recognizer_sha256": file_hash(directory / "model.safetensors"),
                       "summary": summary, "cases": rows})
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

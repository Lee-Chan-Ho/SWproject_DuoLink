"""Score saved validation audio locally with the WeSpeaker ResNet34-LM verifier."""

import argparse
import json
from pathlib import Path
from statistics import mean

import numpy as np
import onnxruntime as ort
import soundfile as sf
import torch
from torchaudio.compliance import kaldi
from torchaudio.functional import resample

from aihub542 import inside_lab, write_json
from train_v1 import file_hash


VERIFIER_SHA256 = "7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068"


def score_report(path, embed):
    report = json.loads(path.read_text(encoding="utf-8"))
    cases = report["cases"]
    if report["status"] != "generated" or report["split"] not in ("validation", "test") or not cases:
        raise ValueError(f"Expected a completed validation or test evaluation: {path}")
    versions = (["V0"] if report.get("baseline_included", True) else []) + list(report["checkpoints"])
    rows, real_pairs = [], []
    for case in cases:
        target = embed(path.parent / case["case"] / "recorded-target.wav")
        reference = embed(path.parent / case["case"] / "reference.wav")
        real_pairs.append((case["speaker"], target, reference))
        for version in versions:
            sample = case["results"][version]
            audio = (path.parent / sample["path"]).resolve(strict=True)
            if audio.parent != path.parent / case["case"]:
                raise ValueError(f"Unexpected audio path: {audio}")
            rows.append({
                "case": case["case"], "speaker": case["speaker"], "version": version,
                "cosine": float(target @ embed(audio)),
                "near_token_limit": sample["near_token_limit"],
            })
    summaries = {}
    for version in versions:
        group = [row for row in rows if row["version"] == version]
        scores = [row["cosine"] for row in group]
        summaries[version] = {
            "cases": len(scores), "mean_cosine": mean(scores),
            "min_cosine": min(scores), "max_cosine": max(scores),
            "near_token_limit": sum(row["near_token_limit"] for row in group),
        }
    different = [float(target @ ref) for speaker, target, _ in real_pairs
                 for other, _, ref in real_pairs if speaker != other]
    return {
        "report": path.parent.name, "run": report["run"], "checkpoints": report["checkpoints"],
        "source_sha256": file_hash(path),
        "recorded_same_speaker_mean": mean(float(target @ ref) for _, target, ref in real_pairs),
        "recorded_different_speaker_mean": mean(different) if different else None,
        "summary": summaries, "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path, action="append")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    model, output = inside_lab(args.model), inside_lab(args.output)
    if file_hash(model) != VERIFIER_SHA256:
        raise ValueError("The verifier must be the pinned official WeSpeaker ResNet34-LM ONNX model")
    if output.exists():
        raise FileExistsError(output)

    torch.set_num_threads(1)
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])

    def embed(path):
        audio, rate = sf.read(path, dtype="float32", always_2d=True)
        waveform = resample(torch.from_numpy(audio.mean(axis=1)).unsqueeze(0), rate, 16000)
        fbank = kaldi.fbank(
            waveform * 32768, sample_frequency=16000, num_mel_bins=80,
            frame_length=25, frame_shift=10, dither=0, window_type="hamming", use_energy=False,
        )
        features = (fbank - fbank.mean(dim=0)).unsqueeze(0).numpy()
        vector = session.run(["embs"], {"feats": features})[0].astype(np.float64).reshape(-1)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm <= 0:
            raise ValueError(f"Invalid speaker embedding: {path}")
        return vector / norm

    results = [score_report(inside_lab(path), embed) for path in args.report]
    write_json(output, {"verifier_sha256": VERIFIER_SHA256, "audio_comparison": "whole-wav vs recorded target",
                        "device": "CPU", "results": results})
    for result in results:
        print(result["report"], json.dumps(result["summary"]))


if __name__ == "__main__":
    main()

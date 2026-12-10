"""Prepare AI Hub 542 WAV/JSON pairs and stage an offline Qwen Base smoke check."""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import unicodedata
import wave


LAB_ROOT = Path(__file__).resolve().parents[1] / ".local" / "voice-lab"
RUNNER = Path(__file__).with_name("qwen_runner.py")
RATE = 24_000


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def inside_lab(path):
    resolved = path.resolve()
    if not resolved.is_relative_to(LAB_ROOT.resolve()) or resolved == LAB_ROOT.resolve():
        raise ValueError(f"Use a run directory under {LAB_ROOT}")
    return resolved


def source_index(root, suffix):
    files = {}
    for path in sorted(root.rglob("*"), key=lambda item: str(item).casefold()):
        if not path.is_file() or path.suffix.lower() != suffix:
            continue
        key = path.stem.casefold()
        if key in files:
            raise ValueError(f"Duplicate {suffix} stem: {path.stem}")
        if not path.resolve().is_relative_to(root):
            raise ValueError("Source link points outside the input directory")
        files[key] = path
    return files


def read_label(path, stem):
    return parse_label(json.loads(path.read_text(encoding="utf-8-sig")), stem)


def parse_label(label, stem):
    speaker = label["화자정보"]["SpeakerName"].strip()
    transcript = label["전사정보"]
    filename = label["파일정보"]["FileName"]
    if not speaker or Path(filename).stem.casefold() != stem:
        raise ValueError("Invalid speaker label or WAV filename")
    for field in ("RefinedLabelText", "TransLabelText", "OrgLabelText"):
        text = " ".join(unicodedata.normalize("NFC", transcript.get(field, "")).split())
        if text:
            return speaker, text, field
    raise ValueError("Empty transcript")


def normalize_audio(source, destination):
    return normalize_wave(str(source), str(destination))


def normalize_wave(source, destination):
    import numpy as np
    from scipy.signal import resample_poly

    with wave.open(source, "rb") as stream:
        channels, width, rate, frames, _, _ = stream.getparams()
        if channels not in (1, 2) or width != 2 or not 8_000 <= rate <= 96_000:
            raise ValueError("unsupported_pcm")
        if not rate * 0.5 <= frames <= rate * 60:
            raise ValueError("duration_out_of_range")
        raw = stream.readframes(frames)
        if len(raw) != frames * channels * width:
            raise ValueError("truncated_pcm")
    samples = np.frombuffer(raw, dtype="<i2").reshape(-1, channels).astype(np.float64)
    if np.mean(np.abs(samples) >= 32700) > 0.05:
        raise ValueError("clipped")
    mono = samples.mean(axis=1)
    if np.sqrt(np.mean(mono ** 2)) < 0.003 * 32768:
        raise ValueError("low_signal")
    if rate != RATE:
        divisor = math.gcd(rate, RATE)
        mono = resample_poly(mono, RATE // divisor, rate // divisor, padtype="line")
    pcm = np.clip(np.rint(mono), -32768, 32767).astype("<i2")
    with wave.open(destination, "wb") as stream:
        stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        payload = pcm.tobytes()
        stream.writeframes(payload)
    return len(pcm), rate, hashlib.sha256(payload).hexdigest()


def prepare(args):
    source = args.source.resolve(strict=True)
    output = inside_lab(args.output)
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError("Input and output must use separate directories")
    wavs = source_index(source, ".wav")
    labels = source_index(source, ".json")
    paired = sorted(wavs.keys() & labels.keys())
    if not paired:
        raise ValueError("No WAV/JSON pairs found; extract both archives first")
    output.mkdir(parents=True)
    (output / "audio").mkdir()
    speakers = {}
    rows = []
    rejected = []
    for index, key in enumerate(paired, 1):
        try:
            speaker, transcript, field = read_label(labels[key], key)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            rejected.append({"stem": key, "reason": "invalid_label", "detail": str(error)})
            continue
        sample_id = f"utt_{index:06d}"
        audio = f"audio/{sample_id}.wav"
        try:
            frames, source_rate, digest = normalize_audio(wavs[key], output / audio)
        except (ValueError, wave.Error, EOFError) as error:
            rejected.append({"stem": key, "reason": str(error)})
            continue
        speaker_id = speakers.setdefault(speaker, f"spk_{len(speakers) + 1:04d}")
        rows.append({
            "sample_id": sample_id, "speaker_id": speaker_id, "audio": audio,
            "text": transcript, "transcript_field": field, "frames": frames,
            "sample_rate": RATE, "duration_seconds": frames / RATE,
            "source_rate": source_rate, "pcm_sha256": digest,
            "source_stem": key,
        })
    with (output / "manifest.jsonl").open("x", encoding="utf-8") as manifest:
        for row in rows:
            manifest.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_json(output / "rejected.json", {
        "wav_without_label": sorted(wavs.keys() - labels.keys()),
        "label_without_wav": sorted(labels.keys() - wavs.keys()),
        "rejected_pairs": rejected,
    })
    summary = {
        "paired": len(paired), "accepted": len(rows), "rejected_pairs": len(rejected),
        "unpaired_wav": len(wavs.keys() - labels.keys()),
        "unpaired_json": len(labels.keys() - wavs.keys()),
        "clips_by_speaker": dict(Counter(row["speaker_id"] for row in rows)),
        "duration_seconds": sum(row["frames"] for row in rows) / RATE,
        "transcript_fields": dict(Counter(row["transcript_field"] for row in rows)),
    }
    write_json(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    if not rows:
        raise ValueError("Every pair was rejected; inspect rejected.json")


def stage_smoke(args):
    manifest = inside_lab(args.prepared) / "manifest.jsonl"
    rows = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    selected = [row for row in rows if row["speaker_id"] == args.speaker]
    reference = next((row for row in selected if 5 <= row["duration_seconds"] <= 12), None)
    if reference is None:
        raise ValueError("No reference clip between 5 and 12 seconds for this speaker")
    text = args.text.strip()
    if not 1 <= len(text) <= 2000 or text == reference["text"]:
        raise ValueError("Provide a different target sentence of 1–2000 characters")
    model = args.model.resolve(strict=True)
    config = json.loads((model / "config.json").read_text(encoding="utf-8"))
    if config.get("tts_model_type") != "base":
        raise ValueError("The voice clone runner requires a Base model")
    reference_path = inside_lab(manifest.parent / reference["audio"])
    if not reference_path.is_file():
        raise ValueError("Prepared reference WAV is missing")
    output = inside_lab(args.output)
    output.mkdir(parents=True)
    write_json(output / "request.json", {
        "model": str(model), "reference": str(reference_path),
        "reference_text": reference["text"], "text": text,
        "output": str(output / "generated.wav"), "report": str(output / "metrics.json"),
    })
    write_json(output / "case.json", {
        "speaker_id": args.speaker,
        "reference_sample_id": reference["sample_id"],
        "reference_seconds": reference["duration_seconds"],
    })
    print(f"Staged {output / 'request.json'}")


def run_smoke(args):
    run = inside_lab(args.staged)
    request_path = run / "request.json"
    request = json.loads(request_path.read_text(encoding="utf-8"))
    for key, name in (("output", "generated.wav"), ("report", "metrics.json")):
        expected = run / name
        if Path(request[key]).resolve() != expected or expected.exists():
            raise ValueError("Use a fresh staged run with the original output paths")
    with (run / "runner.log").open("x", encoding="utf-8") as log:
        subprocess.run(
            [sys.executable, str(RUNNER), "--request", str(request_path)],
            stdout=log, stderr=subprocess.STDOUT, timeout=180, check=True,
        )
    with wave.open(str(run / "generated.wav"), "rb") as stream:
        if stream.getnframes() == 0 or stream.getframerate() != RATE or stream.getnchannels() != 1:
            raise ValueError("Invalid generated WAV")
        seconds = stream.getnframes() / stream.getframerate()
    metrics = json.loads((run / "metrics.json").read_text(encoding="utf-8"))
    print(json.dumps({"generated_seconds": seconds, **metrics}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--source", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    prep.set_defaults(action=prepare)
    stage = commands.add_parser("stage-smoke")
    stage.add_argument("--prepared", type=Path, required=True)
    stage.add_argument("--output", type=Path, required=True)
    stage.add_argument("--model", type=Path, required=True)
    stage.add_argument("--speaker", default="spk_0001")
    stage.add_argument("--text", required=True)
    stage.set_defaults(action=stage_smoke)
    run = commands.add_parser("run-smoke")
    run.add_argument("--staged", type=Path, required=True)
    run.add_argument("--run-gpu", required=True, action="store_true")
    run.set_defaults(action=run_smoke)
    args = parser.parse_args()
    try:
        args.action(args)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()

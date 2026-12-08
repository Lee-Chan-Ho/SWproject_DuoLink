"""Normalize selected AI Hub audio straight from ZIPs into sharded WAV bundles."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import io
import json
import math
from pathlib import Path
import re
import shutil
import wave
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from aihub542 import RATE, inside_lab, normalize_wave, parse_label, write_json
from select_aihub542_zip import index


def prepare_shard(job):
    source, output, stems, shard = job
    audio_path = source / f"{source.name[:4].upper()}-age20.zip"
    label_path = source / f"TL{source.name[2:4]}-age20.zip"
    output_zip = output / f"{shard}.zip"
    manifest = output / f"{shard}.jsonl"
    rejected_path = output / f"{shard}.rejected.jsonl"
    speakers = Counter()
    hours = Counter()
    rates = Counter()
    rejected = Counter()
    pcm_bytes = 0
    with (
        ZipFile(audio_path) as audio, ZipFile(label_path) as labels,
        ZipFile(output_zip, "x", ZIP_STORED) as normalized,
        manifest.open("x", encoding="utf-8") as accepted,
        rejected_path.open("x", encoding="utf-8") as rejected_file,
    ):
        wanted = set(stems)
        audio_index = {key: i for i in audio.infolist()
                       if (key := i.filename.rsplit("/", 1)[-1].rsplit(".", 1)[0].casefold()) in wanted}
        label_index = {key: i for i in labels.infolist()
                       if (key := i.filename.rsplit("/", 1)[-1].rsplit(".", 1)[0].casefold()) in wanted}
        for position, stem in enumerate(stems, 1):
            wav_member = audio_index[stem]
            label_member = label_index[stem]
            stage = "label"
            try:
                label = json.loads(labels.read(label_member))
                _, transcript, field = parse_label(label, stem)
                speaker = str(label["기본정보"]["NumberOfSpeaker"]).strip()
                if not re.fullmatch(r"\d+", speaker):
                    raise ValueError("invalid_speaker_code")
                if label["화자정보"]["Age"] != "20~29":
                    raise ValueError("unexpected_age")
                stage = "audio"
                if wav_member.file_size > 24_000_000:
                    raise ValueError("oversized_wav")
                destination = io.BytesIO()
                frames, rate, digest = normalize_wave(io.BytesIO(audio.read(wav_member)), destination)
            except (ValueError, TypeError, KeyError, AttributeError, BadZipFile, wave.Error, EOFError) as error:
                reason = str(error) if isinstance(error, ValueError) and type(error) is ValueError else type(error).__name__
                reason = f"{stage}:{reason}"
                rejected[reason] += 1
                rejected_file.write(json.dumps({"source_stem": stem, "reason": reason}) + "\n")
                continue
            member = f"audio/{shard}_{position:05d}.wav"
            data = destination.getvalue()
            normalized.writestr(member, data)
            pcm_bytes += len(data)
            speaker_id = f"aihub542_{speaker}"
            speakers[speaker_id] += 1
            hours[speaker_id] += frames
            rates[rate] += 1
            accepted.write(json.dumps({
                "sample_id": f"{shard}_{position:05d}", "speaker_id": speaker_id,
                "age_band": "20~29", "gender": label["화자정보"]["Gender"],
                "archive": output_zip.name, "audio": member, "text": transcript,
                "transcript_field": field, "frames": frames, "duration_seconds": frames / RATE,
                "source_rate": rate, "sample_rate": RATE, "pcm_sha256": digest,
                "source_audio_zip": audio_path.name, "source_wav_member": wav_member.filename,
                "source_label_zip": label_path.name, "source_label_member": label_member.filename,
            }, ensure_ascii=False) + "\n")
    with ZipFile(output_zip) as normalized:
        if len(normalized.infolist()) != sum(speakers.values()):
            raise ValueError(f"Output member count mismatch for {shard}")
        if bad := normalized.testzip():
            raise ValueError(f"Failed CRC check in {output_zip}: {bad}")
    summary = {
        "shard": shard, "source": source.name, "input": len(stems),
        "accepted": sum(speakers.values()), "rejected": dict(rejected),
        "speaker_counts": dict(speakers), "speaker_frames": dict(hours),
        "source_rates": dict(rates), "wav_bytes": pcm_bytes, "output_zip_bytes": output_zip.stat().st_size,
    }
    write_json(output / f"{shard}.verified.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8, choices=range(1, 13))
    parser.add_argument("--shard-size", type=int, default=8000)
    args = parser.parse_args()
    if not 100 <= args.shard_size <= 20_000:
        parser.error("Shard size must be between 100 and 20,000")
    output = inside_lab(args.output)
    jobs = []
    estimate = 0
    for source in map(inside_lab, args.source):
        if not re.fullmatch(r"ts\d{2}-age20-original", source.name):
            parser.error(f"Unexpected source directory structure: {source}")
        prefix = source.name[:4]
        with ZipFile(source / f"{prefix.upper()}-age20.zip") as audio, ZipFile(
            source / f"TL{prefix[2:]}-age20.zip"
        ) as labels:
            wavs = index(audio, ".wav")
            if wavs.keys() != index(labels, ".json").keys():
                raise ValueError("Source WAV and JSON member sets differ")
            stems = list(wavs)
            estimate += sum(i.file_size for i in wavs.values()) * 24 / 44.1 + len(stems) * 512
        for start in range(0, len(stems), args.shard_size):
            jobs.append((source, output, stems[start:start + args.shard_size],
                         f"{prefix}-{start // args.shard_size + 1:03d}"))
    if shutil.disk_usage(output.parent).free < estimate + 1_000_000_000:
        raise ValueError(f"Allow at least {math.ceil(estimate / 1e9) + 1} GB for this output")
    output.mkdir()
    results = []
    print(f"Queued {sum(len(job[2]) for job in jobs)} pairs across {len(jobs)} shards", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        waiting = [pool.submit(prepare_shard, job) for job in jobs]
        for job in as_completed(waiting):
            result = job.result()
            results.append(result)
            print(f"{len(results)}/{len(jobs)} {result['shard']}: {result['accepted']} accepted", flush=True)
    aggregate = {}
    with (output / "manifest.jsonl").open("x", encoding="utf-8") as manifest:
        for result in sorted(results, key=lambda item: item["shard"]):
            with (output / f"{result['shard']}.jsonl").open(encoding="utf-8") as part:
                shutil.copyfileobj(part, manifest)
    for source in sorted({result["source"] for result in results}):
        matching = [result for result in results if result["source"] == source]
        speaker_frames = Counter()
        reasons = Counter()
        for result in matching:
            speaker_frames.update(result["speaker_frames"])
            reasons.update(result["rejected"])
        aggregate[source] = {
            "input": sum(result["input"] for result in matching),
            "accepted": sum(result["accepted"] for result in matching),
            "speakers": len(speaker_frames), "rejected": dict(reasons),
            "seconds": round(sum(speaker_frames.values()) / RATE, 6),
            "wav_bytes": sum(result["wav_bytes"] for result in matching),
            "output_zip_bytes": sum(result["output_zip_bytes"] for result in matching),
        }
    write_json(output / "summary.json", {"inputs": aggregate, "shards": len(results)})
    print(json.dumps(aggregate, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

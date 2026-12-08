"""Scan AI Hub 542 label ZIPs in place and rank candidate audio archives."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import json
import math
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile


LAB_ROOT = Path(__file__).resolve().parents[1] / ".local" / "voice-lab"
LABEL_ZIP = re.compile(r"([TV])L(\d+)\.zip", re.IGNORECASE)
AGE_BAND = re.compile(r"(\d{2})\s*[~～∼–-]\s*(\d{2})")


def scan_archive(path):
    groups = defaultdict(lambda: [0, 0.0])
    ages = Counter()
    errors = Counter()
    entries = 0
    with ZipFile(path) as archive:
        for entry in archive.infolist():
            if not entry.filename.lower().endswith(".json") or entry.is_dir():
                continue
            entries += 1
            try:
                if entry.file_size > 256 * 1024:
                    errors["oversized_json"] += 1
                    continue
                label = json.loads(archive.read(entry))
                speaker = label["화자정보"]
                file_info = label["파일정보"]
                band = re.sub(r"\s+", "", str(speaker["Age"]))
                match = AGE_BAND.fullmatch(band)
                if match:
                    band = f"{match[1]}~{match[2]}"
                code = str(label["기본정보"]["NumberOfSpeaker"]).strip()
                name = str(file_info["FileName"])
                wav_dir = str(file_info["DirectoryPath"]).replace("\\", "/").strip("/")
                label_path = PurePosixPath(entry.filename.replace("\\", "/"))
                if (
                    not code or not wav_dir or ".." in PurePosixPath(wav_dir).parts
                    or not name.lower().endswith(".wav")
                    or Path(name).stem.casefold() != label_path.stem.casefold()
                ):
                    errors["invalid_wav_mapping"] += 1
                    continue
                seconds = float(file_info["FileLength"])
                if not math.isfinite(seconds) or seconds <= 0:
                    errors["invalid_duration"] += 1
                    continue
                ages[band] += 1
                key = (code, band, str(speaker["Gender"]), wav_dir, label_path.parent.name)
                groups[key][0] += 1
                groups[key][1] += seconds
            except (ValueError, KeyError, TypeError) as error:
                errors[type(error).__name__] += 1
    kind, number = LABEL_ZIP.fullmatch(path.name).groups()
    return {
        "label_zip": path.name,
        "candidate_audio_zip": f"{kind.upper()}S{number}.zip",
        "label_zip_bytes": path.stat().st_size,
        "entries": entries,
        "ages": dict(ages),
        "errors": dict(errors),
        "groups": [
            [*key, count, round(seconds, 3)]
            for key, (count, seconds) in sorted(groups.items())
        ],
    }


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        writer.writerows(rows)


def export(output, results):
    speaker_ages = defaultdict(set)
    for result in results:
        for code, band, *_ in result["groups"]:
            speaker_ages[code].add(band)
    conflicts = {code for code, bands in speaker_ages.items() if "20~29" in bands and len(bands) > 1}
    archives, speakers = [], []
    all_ages, errors = Counter(), Counter()
    training, validation = set(), set()
    for result in results:
        label_zip = result["label_zip"]
        audio_zip = result["candidate_audio_zip"]
        split = "Training" if label_zip.upper().startswith("T") else "Validation"
        all_ages.update(result["ages"])
        errors.update(result["errors"])
        eligible = [row for row in result["groups"] if row[1] == "20~29" and row[0] not in conflicts]
        codes = {row[0] for row in eligible}
        (training if split == "Training" else validation).update(codes)
        clips = sum(row[5] for row in eligible)
        hours = round(sum(row[6] for row in eligible) / 3600, 3)
        pct = round(100 * clips / result["entries"], 2) if result["entries"] else 0
        archives.append([split, label_zip, audio_zip, result["entries"], clips, len(codes), hours, pct])
        for code, _, gender, wav_dir, folder, count, seconds in eligible:
            speakers.append([split, label_zip, audio_zip, code, gender, wav_dir, folder, count, seconds])
    archives.sort(key=lambda row: (row[0], -row[7], -row[5], row[1]))
    write_csv(output / "archives_20s.csv", (
        "split", "label_zip", "candidate_audio_zip", "scanned_labels", "eligible_clips",
        "eligible_speakers", "eligible_hours", "eligible_clip_percent",
    ), archives)
    write_csv(output / "speaker_folders_20s.csv", (
        "split", "label_zip", "candidate_audio_zip", "speaker_code", "gender",
        "wav_directory_from_label", "speaker_folder_in_label_zip", "clips", "seconds",
    ), sorted(speakers))
    summary = {
        "archives": len(results),
        "label_zip_bytes": sum(r["label_zip_bytes"] for r in results),
        "labels_scanned": sum(r["entries"] for r in results),
        "label_age_counts": dict(sorted(all_ages.items())),
        "eligible_labels": sum(row[4] for row in archives),
        "eligible_speakers": len(training | validation),
        "training_speakers": len(training),
        "validation_speakers": len(validation),
        "speakers_in_both_splits": len(training & validation),
        "age_conflict_speakers_excluded": len(conflicts),
        "errors": dict(errors),
        "archives_with_eligible_clips": sum(row[4] > 0 for row in archives),
        "archives_with_only_eligible_clips": sum(row[4] == row[3] > 0 for row in archives),
        "shortlist_by_share": {
            split: [row[1:] for row in archives if row[0] == split and row[4]][:5]
            for split in ("Training", "Validation")
        },
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    output = args.output.resolve()
    if output == LAB_ROOT.resolve() or not output.is_relative_to(LAB_ROOT.resolve()):
        parser.error(f"Use a fresh output directory under {LAB_ROOT}")
    paths = sorted(p for p in source.rglob("*.zip") if LABEL_ZIP.fullmatch(p.name))
    if not paths or len({p.name.casefold() for p in paths}) != len(paths):
        parser.error("Expected one copy of each TL/VL label archive")
    output.mkdir(parents=True)
    results = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(scan_archive, path): path for path in paths}
        with (output / "archive_inventory.jsonl").open("x", encoding="utf-8") as inventory:
            for job in as_completed(jobs):
                result = job.result()
                results.append(result)
                inventory.write(json.dumps(result, ensure_ascii=False) + "\n")
                inventory.flush()
                print(f"{len(results)}/{len(paths)} {jobs[job].name}", flush=True)
    export(output, results)


if __name__ == "__main__":
    main()

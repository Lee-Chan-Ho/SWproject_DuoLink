"""Copy a speaker-disjoint pilot subset from matching AI Hub 542 ZIPs."""

import argparse
from collections import defaultdict
import json
from pathlib import Path, PurePosixPath
import random
import shutil
import unicodedata
from zipfile import ZipFile

from aihub542 import inside_lab, read_label, write_json


def index(archive, suffix):
    entries = {}
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename)
        if entry.is_dir() or path.suffix.lower() != suffix:
            continue
        stem = path.stem.casefold()
        if stem in entries:
            raise ValueError(f"Duplicate member stem: {stem}")
        entries[stem] = entry
    return entries


def select(audio_path, label_path, inventory_path, output, seed):
    inventory = next(
        (json.loads(line) for line in inventory_path.read_text(encoding="utf-8").splitlines()
         if json.loads(line)["label_zip"] == label_path.name), None,
    )
    if inventory is None or inventory["candidate_audio_zip"] != audio_path.name:
        raise ValueError("Label inventory does not match the ZIP pair")
    folders = {row[4] for row in inventory["groups"] if row[1] == "20~29"}
    rng = random.Random(seed)
    with ZipFile(audio_path) as audio, ZipFile(label_path) as labels:
        wav_index, label_index = index(audio, ".wav"), index(labels, ".json")
        if wav_index.keys() != label_index.keys():
            raise ValueError("WAV and label ZIP member sets differ")
        by_folder = defaultdict(list)
        for stem, entry in label_index.items():
            folder = PurePosixPath(entry.filename).parent.name
            if folder in folders:
                by_folder[folder].append(stem)
        chosen = rng.sample(sorted(by_folder), 8)
        output.mkdir(parents=True)
        pairs = output / "pairs"
        pairs.mkdir()
        rows = []
        seen_text = set()
        selected_members = []
        for i, folder in enumerate(chosen):
            split = "test" if i == 0 else "validation" if i == 1 else "train"
            stems = sorted(by_folder[folder])
            rng.shuffle(stems)
            duration = 0
            for stem in stems:
                entry = label_index[stem]
                raw_label = labels.read(entry)
                label = json.loads(raw_label)
                seconds = float(label["파일정보"]["FileLength"])
                if label["화자정보"]["Age"] != "20~29" or not 3 <= seconds <= 8:
                    continue
                info = label["전사정보"]
                text = next((" ".join(info.get(key, "").split()) for key in
                             ("RefinedLabelText", "TransLabelText", "OrgLabelText")
                             if info.get(key, "").strip()), "")
                text = unicodedata.normalize("NFC", text)
                if not text or text in seen_text or wav_index[stem].file_size > 4_000_000:
                    continue
                name = PurePosixPath(wav_index[stem].filename).name
                label_file = pairs / Path(name).with_suffix(".json").name
                label_file.write_bytes(raw_label)
                read_label(label_file, stem)
                seen_text.add(text)
                selected_members.append((wav_index[stem], name))
                rows.append({
                    "source_stem": stem, "split": split, "label_seconds": seconds,
                    "wav_member": wav_index[stem].filename, "label_member": entry.filename,
                })
                duration += seconds
                if duration >= 360:
                    break
            if duration < 360:
                raise ValueError(f"Insufficient usable utterances in speaker folder {folder}")
        print(f"Copying {len(selected_members)} selected WAV members", flush=True)
        for member, name in sorted(selected_members, key=lambda item: item[0].header_offset):
            with audio.open(member) as source, (pairs / name).open("xb") as destination:
                shutil.copyfileobj(source, destination)
        write_json(output / "selection.json", {
            "seed": seed, "audio_zip": audio_path.name, "label_zip": label_path.name,
            "audio_zip_bytes": audio_path.stat().st_size,
            "wav_members": len(wav_index),
            "wav_uncompressed_bytes": sum(x.file_size for x in wav_index.values()),
            "pairs": rows,
        })
        print(f"{len(rows)} pairs selected, {sum(row['label_seconds'] for row in rows) / 60:.2f} minutes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("audio", "label", "inventory", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=54216)
    args = parser.parse_args()
    select(args.audio, args.label, args.inventory, inside_lab(args.output), args.seed)


if __name__ == "__main__":
    main()

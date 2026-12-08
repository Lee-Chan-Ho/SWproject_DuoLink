"""Build reproducible speaker-disjoint V1 manifests and reserve V2 candidates."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import unicodedata

from aihub542 import RATE, inside_lab, write_json


SPLITS = ("train", "validation", "test")
WEIGHTS = {"train": 80, "validation": 10, "test": 10}


def text_key(text):
    return "".join(ch for ch in unicodedata.normalize("NFC", text).casefold() if ch.isalnum())


def bucket(text, seed):
    raw = hashlib.sha256(f"{seed}:{text}".encode("utf-8")).digest()
    return int.from_bytes(raw[:8], "big")


def assign_speakers(rows, seed):
    frames = Counter()
    genders = {}
    for row in rows:
        speaker = row["speaker_id"]
        if genders.setdefault(speaker, row["gender"]) != row["gender"]:
            raise ValueError(f"Conflicting gender for {speaker}")
        frames[speaker] += row["frames"]
    male = sorted(k for k, gender in genders.items() if gender == "Male")
    female = sorted(k for k, gender in genders.items() if gender == "Female")
    if len(male) != 14 or len(female) != 55 or len(genders) != 69:
        raise ValueError("Expected the verified TS16/TS26 pool of 14 male and 55 female speakers")
    reserve = set(sorted(female, key=lambda k: (-frames[k], k))[:3])
    female = [speaker for speaker in female if speaker not in reserve]
    rng = random.Random(seed)
    rng.shuffle(male)
    rng.shuffle(female)
    groups = (male[:-4] + female[:-10], male[-4:-2] + female[-10:-5], male[-2:] + female[-5:])
    assignments = {speaker: split for split, group in zip(SPLITS, groups, strict=True) for speaker in group}
    return assignments, reserve


def choose_text_splits(rows, assignments, reserve, seed):
    options = defaultdict(set)
    reserve_texts = set()
    for row in rows:
        speaker = row["speaker_id"]
        key = row["transcript_key"]
        if not key:
            continue
        if speaker in reserve:
            reserve_texts.add(key)
        else:
            options[key].add(assignments[speaker])
    selected = {}
    for key, available in options.items():
        if key in reserve_texts and bucket(key, seed + 1) % 100 < 15:
            continue  # Keep this text available for future V2 held-out evaluation.
        number = bucket(key, seed) % sum(WEIGHTS[split] for split in available)
        for split in SPLITS:
            if split in available:
                number -= WEIGHTS[split]
                if number < 0:
                    selected[key] = split
                    break
    return selected


def json_line(row):
    return json.dumps(row, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=542)
    args = parser.parse_args()
    pool = inside_lab(args.pool)
    output = inside_lab(args.output)
    rows = []
    source_hash = hashlib.sha256()
    with (pool / "manifest.jsonl").open("rb") as source:
        for line in source:
            source_hash.update(line)
            row = json.loads(line)
            row["transcript_key"] = text_key(row["text"])
            rows.append(row)
    if len(rows) != len({r["sample_id"] for r in rows}):
        raise ValueError("Duplicate sample IDs in the source pool")
    assignments, reserve = assign_speakers(rows, args.seed)
    chosen = choose_text_splits(rows, assignments, reserve, args.seed)
    output.mkdir(parents=True)
    by_split = defaultdict(list)
    counts = Counter()
    pcm_splits = {}
    retained_texts = set()
    for row in rows:
        speaker = row["speaker_id"]
        if speaker in reserve:
            continue
        split = assignments[speaker]
        key = row["transcript_key"]
        if not key:
            counts["empty_normalized_text"] += 1
        elif key not in chosen:
            counts["reserved_v2_text"] += 1
        elif chosen[key] != split:
            counts["text_shared_between_v1_splits"] += 1
        elif pcm_splits.setdefault(row["pcm_sha256"], split) != split:
            counts["identical_pcm_in_another_split"] += 1
        else:
            by_split[split].append(row)
            retained_texts.add(key)
    summary = {
        "seed": args.seed, "input_manifest_sha256": source_hash.hexdigest(),
        "audio_pool": "../" + pool.name, "input_rows": len(rows),
        "excluded_from_v1": dict(counts), "splits": {},
    }
    for split in SPLITS:
        selected = by_split[split]
        speakers = {r["speaker_id"]: r["gender"] for r in selected}
        if set(speakers) != {k for k, value in assignments.items() if value == split}:
            raise ValueError(f"A speaker has no usable rows in {split}")
        with (output / f"{split}.jsonl").open("x", encoding="utf-8") as manifest:
            for row in selected:
                manifest.write(json_line({**row, "split": split}))
        summary["splits"][split] = {
            "clips": len(selected), "speakers": len(speakers),
            "speakers_by_gender": dict(Counter(speakers.values())),
            "hours": round(sum(row["frames"] for row in selected) / RATE / 3600, 4),
        }
    candidates = defaultdict(lambda: Counter(clips=0, frames=0, eligible_holdout_clips=0, eligible_holdout_frames=0))
    with (output / "v2-reserve.jsonl").open("x", encoding="utf-8") as manifest:
        for row in rows:
            speaker = row["speaker_id"]
            if speaker not in reserve:
                continue
            key = row["transcript_key"]
            eligible = bool(key) and key not in retained_texts and row["pcm_sha256"] not in pcm_splits
            info = candidates[speaker]
            info.update(clips=1, frames=row["frames"])
            if eligible:
                info.update(eligible_holdout_clips=1, eligible_holdout_frames=row["frames"])
            manifest.write(json_line({**row, "split": "v2_reserve", "eligible_for_v2_holdout": eligible}))
    summary["v2_candidates"] = {key: dict(value) for key, value in sorted(candidates.items())}
    if sum(counts.values()) + sum(len(v) for v in by_split.values()) + sum(
        v["clips"] for v in candidates.values()
    ) != len(rows):
        raise ValueError("Split counts do not account for the full pool")
    write_json(output / "speaker-assignment.json", {**dict(sorted(assignments.items())), **dict.fromkeys(sorted(reserve), "v2_reserve")})
    write_json(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""Create independent, provisional within-speaker splits for each reserved V2 voice."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random

from aihub542 import RATE, inside_lab, write_json


def groups_by_content(rows):
    parent = list(range(len(rows)))
    known = {}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, row in enumerate(rows):
        for field in ("transcript_key", "pcm_sha256"):
            key = row[field]
            if key:
                previous = known.setdefault((field, key), i)
                parent[root(i)] = root(previous)
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[root(i)].append(row)
    return list(groups.values())


def split_candidate(rows, seed):
    parts = {"train": [], "validation": [], "test": []}
    evaluation_groups = []
    for group in groups_by_content(rows):
        if all(row["eligible_for_v2_holdout"] for row in group):
            evaluation_groups.append(group)
        else:
            parts["train"].extend(group)
    random.Random(seed).shuffle(evaluation_groups)
    frames = dict.fromkeys(("validation", "test"), 0)
    for group in evaluation_groups:
        split = min(frames, key=frames.get)
        parts[split].extend(group)
        frames[split] += sum(row["frames"] for row in group)
    if any(not part for part in parts.values()):
        raise ValueError("Candidate cannot form three populated content-disjoint splits")
    return parts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v1-splits", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=542)
    args = parser.parse_args()
    source, output = map(inside_lab, (args.v1_splits, args.output))
    speakers = defaultdict(list)
    with (source / "v2-reserve.jsonl").open(encoding="utf-8") as manifest:
        for line in manifest:
            row = json.loads(line)
            sid = row["speaker_id"]
            if not sid.startswith("aihub542_") or not sid.removeprefix("aihub542_").isdigit():
                raise ValueError("Invalid candidate ID")
            speakers[sid].append(row)
    if len(speakers) != 3:
        raise ValueError("The V1 reserve must contain the three recorded V2 candidates")
    output.mkdir(parents=True)
    report = {"seed": args.seed, "session_disjoint_verified": False, "candidates": {}}
    for sid, rows in sorted(speakers.items()):
        destination = output / sid
        destination.mkdir()
        report["candidates"][sid] = {}
        for split, selected in split_candidate(rows, args.seed).items():
            with (destination / f"{split}.jsonl").open("x", encoding="utf-8") as manifest:
                for row in selected:
                    manifest.write(json.dumps({**row, "split": split}, ensure_ascii=False) + "\n")
            report["candidates"][sid][split] = {
                "clips": len(selected), "minutes": round(sum(r["frames"] for r in selected) / RATE / 60, 3),
            }
    write_json(output / "summary.json", report)
    print(json.dumps(report))


if __name__ == "__main__":
    main()

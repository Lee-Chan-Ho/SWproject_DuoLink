"""Freeze paired general V1 synthesis inputs before the formal training grid."""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

from aihub542 import inside_lab, write_json
from compare_v1_audio import prepare_cases
from evaluate_voice_adapters import holdout_pairs, limit_by_speaker
from train_v1 import file_hash


def rows(path):
    with path.open(encoding="utf-8") as source:
        yield from (json.loads(line) for line in source)


def frozen_pairs(manifest, excluded):
    groups = defaultdict(list)
    for row in rows(manifest):
        if row["sample_id"] not in excluded and 2 <= row["duration_seconds"] <= 8:
            groups[row["speaker_id"]].append(row)
    pairs, used_text, used_pcm = [], set(), set()
    for speaker, group in sorted(groups.items()):
        available = [row for row in group if row["transcript_key"] not in used_text and row["pcm_sha256"] not in used_pcm]
        ref = min((row for row in available if row["duration_seconds"] >= 5),
                  key=lambda row: (abs(row["duration_seconds"] - 5.5), row["sample_id"]))
        used_text.add(ref["transcript_key"])
        used_pcm.add(ref["pcm_sha256"])
        group.sort(key=lambda row: hashlib.sha256(f"542:{manifest.stem}:{row['sample_id']}".encode()).digest())
        count = 0
        for target in group:
            if target["transcript_key"] in used_text or target["pcm_sha256"] in used_pcm:
                continue
            pairs.append((ref, target))
            used_text.add(target["transcript_key"])
            used_pcm.add(target["pcm_sha256"])
            count += 1
            if count == 8:
                break
        if count != 8:
            raise ValueError(f"Insufficient eligible targets for {speaker} in {manifest.name}")
    if len(groups) != 7 or len(pairs) != 56:
        raise ValueError(f"Expected 56 pairs across seven speakers in {manifest.name}")
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pool", "splits", "prior-test", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    pool, splits, prior, output = map(inside_lab, (args.pool, args.splits, args.prior_test, args.output))
    manifests = {split: splits / f"{split}.jsonl" for split in ("validation", "test")}
    prior_report = json.loads(prior.read_text(encoding="utf-8"))
    if (prior_report["split"] != "test" or prior_report["status"] != "generated"
            or prior_report["manifests"] != {str(manifests["test"]): file_hash(manifests["test"])}
            or prior_report["loss_pairs"] != 56):
        raise ValueError("Unexpected prior general test inputs")
    old = {row[key] for row in prior_report["cases"] for key in ("target_id", "reference_id")}
    prior_pairs = limit_by_speaker(holdout_pairs(manifests["test"], None, "test", prior_report["seed"] + 1), 8)
    old.update(row["sample_id"] for pair in prior_pairs for row in pair)
    report_rows = list(rows(manifests["test"]))
    old_text = {row["transcript_key"] for row in report_rows if row["sample_id"] in old}
    old_pcm = {row["pcm_sha256"] for row in report_rows if row["sample_id"] in old}
    if not old.issubset({row["sample_id"] for row in report_rows}):
        raise ValueError("Previously scored utterance is missing from the test manifest")
    excluded = {row["sample_id"] for row in report_rows
                if row["transcript_key"] in old_text or row["pcm_sha256"] in old_pcm}

    selections = {split: frozen_pairs(manifest, excluded if split == "test" else set())
                  for split, manifest in manifests.items()}
    keys = {split: ({row["transcript_key"] for pair in pairs for row in pair},
                    {row["pcm_sha256"] for pair in pairs for row in pair})
            for split, pairs in selections.items()}
    dev_text, dev_pcm = keys["validation"]
    test_text, test_pcm = keys["test"]
    if dev_text & test_text or dev_pcm & test_pcm:
        raise ValueError("Synthesis validation and test overlap")
    all_text, all_pcm = dev_text | test_text, dev_pcm | test_pcm
    if any(row["transcript_key"] in all_text or row["pcm_sha256"] in all_pcm for row in rows(splits / "train.jsonl")):
        raise ValueError("Synthesis evaluation overlaps the training split")
    for pairs in selections.values():
        prepare_cases(pool, pairs)

    output.mkdir(parents=True)
    summary = {"seed": 542, "max_new_tokens": 128, "past_test_sha256": file_hash(prior),
               "excluded_test_ids": len(excluded), "test_scope": "fresh utterances from existing held-out speakers",
               "session_disjoint_verified": False, "splits": {}}
    for split, pairs in selections.items():
        path = output / f"{split}-pairs.json"
        write_json(path, {"split": split, "pairs": pairs})
        summary["splits"][split] = {"pairs": len(pairs), "speakers": len({ref["speaker_id"] for ref, _ in pairs}),
                                     "gender_counts": dict(Counter(ref["gender"] for ref, _ in pairs)),
                                     "sha256": file_hash(path), "manifest_sha256": file_hash(manifests[split])}
    write_json(output / "frozen.json", summary)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()

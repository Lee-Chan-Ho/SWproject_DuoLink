"""Pin balanced V2 enrollment, development and fresh specialized test pairs."""

import argparse
import hashlib
from pathlib import Path

from aihub542 import inside_lab, write_json
from compare_v1_audio import prepare_cases
from evaluate_voice_adapters import holdout_pairs, limit_by_speaker
from prepare_v1_formal_eval import rows
from summarize_v1_formal_grid import read
from train_v1 import file_hash


SPEAKERS = ("aihub542_0841", "aihub542_0874", "aihub542_0902")


def old_specialized_targets(prior, test, train):
    by_id = {row["sample_id"]: row for row in rows(test)}
    used_text, used_pcm = set(), set()
    sources = {}
    for name in ("speaker-test", "speaker-test-lr1e-5"):
        path = prior / name / "comparison.json"
        report = read(path)
        if report["status"] != "generated" or report["split"] != "test" or report["loss_pairs"] != 32:
            raise ValueError("Unexpected prior specialized test report")
        population = holdout_pairs(test, train, "test", report["seed"] + 1)
        population = [(ref, target) for ref, target in population
                      if target["transcript_key"] not in used_text and target["pcm_sha256"] not in used_pcm]
        scored = [target for _, target in limit_by_speaker(population, 32)]
        ids = {row["target_id"] for row in report["cases"]} | {row["sample_id"] for row in scored}
        used_text.update(by_id[key]["transcript_key"] for key in ids)
        used_pcm.update(by_id[key]["pcm_sha256"] for key in ids)
        sources[name] = file_hash(path)
    return used_text, used_pcm, sources


def choose(manifest, reference, count, excluded_text=(), excluded_pcm=()):
    seen_text, seen_pcm = set(excluded_text), set(excluded_pcm)
    seen_text.add(reference["transcript_key"])
    seen_pcm.add(reference["pcm_sha256"])
    eligible = sorted(rows(manifest), key=lambda row: hashlib.sha256(f"615:{manifest.name}:{row['sample_id']}".encode()).digest())
    selected = []
    for row in eligible:
        if not 2 <= row["duration_seconds"] <= 8 or row["transcript_key"] in seen_text or row["pcm_sha256"] in seen_pcm:
            continue
        selected.append((reference, row))
        seen_text.add(row["transcript_key"])
        seen_pcm.add(row["pcm_sha256"])
        if len(selected) == count:
            return selected
    raise ValueError(f"Not enough unused targets for {manifest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("pool", "prior", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    pool, prior, output = map(inside_lab, (args.pool, args.prior, args.output))
    cohorts, candidate_pairs = {}, []
    for speaker in SPEAKERS:
        data = prior / "data" / speaker
        train, validation, test = (data / f"{split}.jsonl" for split in ("train", "validation", "test"))
        training = list(rows(train))
        reference = min((row for row in training if 5 <= row["duration_seconds"] <= 8),
                        key=lambda row: (abs(row["duration_seconds"] - 5.5), row["sample_id"]))
        texts, pcm, previous = old_specialized_targets(prior, test, train) if speaker == SPEAKERS[-1] else (set(), set(), {})
        development = choose(validation, reference, 24)
        independent = choose(test, reference, 40, texts, pcm)
        train_text = {row["transcript_key"] for row in training}
        train_pcm = {row["pcm_sha256"] for row in training}
        test_keys = {row["transcript_key"] for _, row in independent}
        test_pcm = {row["pcm_sha256"] for _, row in independent}
        if (test_keys & (train_text | {row["transcript_key"] for _, row in development})
                or test_pcm & (train_pcm | {row["pcm_sha256"] for _, row in development})):
            raise ValueError(f"Specialized held-out content overlaps for {speaker}")
        prepare_cases(pool, development)
        prepare_cases(pool, independent)
        cohorts[speaker] = (reference, development, independent, previous)
        candidate_pairs.extend(development[:12])

    output.mkdir(parents=True)
    candidate_path = output / "candidate-validation.json"
    write_json(candidate_path, {"split": "validation", "pairs": candidate_pairs})
    summary = {"seed": 542, "max_new_tokens": 128, "session_disjoint_verified": False,
               "candidate_validation": {"pairs": len(candidate_pairs), "sha256": file_hash(candidate_path)}, "speakers": {}}
    for speaker, (reference, development, independent, previous) in cohorts.items():
        data = {"reference_id": reference["sample_id"], "reference_seconds": reference["duration_seconds"],
                "previous_test_reports": previous}
        for split, pairs in (("validation", development), ("test", independent)):
            path = output / f"{speaker}-{split}.json"
            write_json(path, {"split": split, "pairs": pairs})
            data[split] = {"pairs": len(pairs), "sha256": file_hash(path)}
        summary["speakers"][speaker] = data
    write_json(output / "frozen.json", summary)
    print(f"Pinned {len(candidate_pairs)} candidate development pairs, plus 24 validation and 40 test pairs per speaker.")


if __name__ == "__main__":
    main()

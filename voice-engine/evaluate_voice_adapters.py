"""Compare LoRA checkpoints on fixed general or single-speaker voice holdouts."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from aihub542 import inside_lab, write_json
from compare_v1_audio import prepare_cases, run, select_cases, verify_adapter
from train_v1 import choose_pairs, file_hash
from voice_objective import ALIGNED_OBJECTIVE


def holdout_pairs(manifest, reference_manifest, split, seed):
    _, pairs = choose_pairs(manifest, 0, 8, seed)
    if any(target["split"] != split for _, target in pairs):
        raise ValueError(f"Unexpected split labels in {manifest}")
    if reference_manifest is not None:
        refs, _ = choose_pairs(reference_manifest, 1, 8, seed)
        if any(row["split"] != "train" for row in refs.values()):
            raise ValueError("Specialized evaluation references must come from training")
        pairs = [(refs[target["speaker_id"]], target) for _, target in pairs]
    return [(ref, target) for ref, target in pairs
            if ref["pcm_sha256"] != target["pcm_sha256"] and ref["transcript_key"] != target["transcript_key"]]


def limit_by_speaker(pairs, count, minimum_seconds=1):
    seen = Counter()
    selected = []
    for ref, target in pairs:
        speaker = ref["speaker_id"]
        if target["duration_seconds"] >= minimum_seconds and seen[speaker] < count:
            selected.append((ref, target))
            seen[speaker] += 1
    if not selected or seen.keys() != {ref["speaker_id"] for ref, _ in pairs} or min(seen.values()) != count:
        raise ValueError("Not enough eligible utterances for every selected speaker")
    return selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "pool", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, action="append", required=True)
    parser.add_argument("--train-reference", type=Path, action="append")
    parser.add_argument("--split", required=True, choices=("validation", "test"))
    parser.add_argument("--adapter", nargs=2, metavar=("LABEL", "FILE"), action="append", default=[])
    parser.add_argument("--frozen-pairs", type=Path, help="Use the exact saved synthesis pairs for this split.")
    parser.add_argument("--loss-on-frozen-pairs", action="store_true",
                        help="Compute codec loss on the same fixed pairs used for synthesis.")
    parser.add_argument("--per-speaker", type=int, default=1)
    parser.add_argument("--loss-per-speaker", type=int, default=8)
    parser.add_argument("--max-new-tokens", type=int, default=128)
    parser.add_argument("--seed", type=int, default=542)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--skip-base", action="store_true", help="Score only the named adapters.")
    parser.add_argument("--canonical-v1-validation", action="store_true",
                        help="Use the seven original general development utterances for synthesis.")
    parser.add_argument("--exclude-synthesis-report", type=Path,
                        help="Reserve new utterances for a follow-up test after an earlier test.")
    args = parser.parse_args()
    if args.per_speaker < 1 or args.loss_per_speaker < 0 or args.max_new_tokens < 3:
        parser.error("Invalid evaluation sizes")
    if args.train_reference and len(args.train_reference) != len(args.manifest):
        parser.error("Supply one training manifest per evaluation manifest")
    if args.skip_base and not args.adapter:
        parser.error("Specify an adapter or include Base")
    if args.loss_on_frozen_pairs and not args.frozen_pairs:
        parser.error("--loss-on-frozen-pairs requires --frozen-pairs")

    model = args.model.resolve(strict=True)
    pool, output = map(inside_lab, (args.pool, args.output))
    manifests = list(map(inside_lab, args.manifest))
    references = list(map(inside_lab, args.train_reference)) if args.train_reference else [None] * len(manifests)
    if args.canonical_v1_validation and (args.split != "validation" or len(manifests) != 1
                                         or args.train_reference or args.per_speaker != 1):
        parser.error("Original V1 synthesis selection requires one general validation manifest")
    pairs = [pair for manifest, reference in zip(manifests, references, strict=True)
             for pair in holdout_pairs(manifest, reference, args.split, args.seed + 1)]
    previous_path = None
    if args.exclude_synthesis_report:
        if args.split != "test":
            parser.error("Prior synthesis exclusions apply only to a follow-up test")
        previous_path = inside_lab(args.exclude_synthesis_report)
        previous = json.loads(previous_path.read_text(encoding="utf-8"))
        if previous["status"] != "generated" or previous["split"] != "test":
            raise ValueError("The prior report must describe a completed test")
        if (previous["seed"] != args.seed
                or previous["manifests"] != {str(path): file_hash(path) for path in manifests}
                or previous["reference_manifests"] != {
                    str(path): file_hash(path) for path in references if path is not None
                }):
            raise ValueError("Prior test exclusions require the same data, references and selection seed")
        old_ids = {row["target_id"] for row in previous["cases"]}
        if previous["loss_pairs"]:
            per_speaker, remainder = divmod(previous["loss_pairs"], len({ref["speaker_id"] for ref, _ in pairs}))
            if remainder or per_speaker < 1:
                raise ValueError("Invalid prior loss sample size")
            old_ids.update(target["sample_id"] for _, target in limit_by_speaker(pairs, per_speaker))
        previous_targets = [target for _, target in pairs if target["sample_id"] in old_ids]
        if {row["sample_id"] for row in previous_targets} != old_ids:
            raise ValueError("The prior test used a different holdout manifest")
        old_text = {row["transcript_key"] for row in previous_targets}
        old_pcm = {row["pcm_sha256"] for row in previous_targets}
        pairs = [(ref, target) for ref, target in pairs
                 if target["transcript_key"] not in old_text and target["pcm_sha256"] not in old_pcm]
    checkpoints, metadata = [], {}
    for label, name in args.adapter:
        if not re.fullmatch(r"[A-Z0-9-]+", label) or label == "V0" or label in metadata:
            parser.error(f"Invalid or repeated adapter label: {label}")
        checkpoint = inside_lab(Path(name))
        verify_adapter(checkpoint, model, 8)
        checkpoints.append((label, checkpoint))
        metadata[label] = {"path": str(checkpoint), "sha256": file_hash(checkpoint)}
    frozen_path = None
    if args.frozen_pairs is not None:
        if args.canonical_v1_validation or previous_path:
            parser.error("Frozen synthesis pairs cannot use selection overrides")
        frozen_path = inside_lab(args.frozen_pairs)
        frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
        indexed_targets, indexed_refs = {}, {}
        for manifest, reference in zip(manifests, references, strict=True):
            with manifest.open(encoding="utf-8") as source:
                indexed_targets.update((row["sample_id"], row) for row in map(json.loads, source))
            with (reference or manifest).open(encoding="utf-8") as source:
                indexed_refs.update((row["sample_id"], row) for row in map(json.loads, source))
        synthesis = frozen["pairs"]
        if (frozen["split"] != args.split or not synthesis
                or any(indexed_refs.get(ref["sample_id"]) != ref or indexed_targets.get(target["sample_id"]) != target
                       for ref, target in synthesis)):
            raise ValueError("Frozen pairs do not belong to the chosen split manifest")
    else:
        synthesis = (select_cases(manifests[0], args.seed) if args.canonical_v1_validation
                     else limit_by_speaker(pairs, args.per_speaker, minimum_seconds=2))
    cases, rows = prepare_cases(pool, synthesis)
    scoring = synthesis if args.loss_on_frozen_pairs else (
        limit_by_speaker(pairs, args.loss_per_speaker) if args.loss_per_speaker else []
    )
    output.mkdir(parents=True)
    args.aligned_subcodes = True
    report = {
        "status": "prepared", "split": args.split, "run": output.name, "checkpoints": metadata,
        "manifests": {str(manifest): file_hash(manifest) for manifest in manifests},
        "reference_manifests": {str(path): file_hash(path) for path in references if path is not None},
        "loss_objective": ALIGNED_OBJECTIVE, "loss_pairs": len(scoring), "cases": rows,
        "baseline_included": not args.skip_base,
        "seed": args.seed, "generation": {"max_new_tokens": args.max_new_tokens, "language": "Korean",
          "model_defaults": json.loads((model / "generation_config.json").read_text(encoding="utf-8"))},
    }
    if previous_path:
        report["excluded_prior_test_sha256"] = file_hash(previous_path)
    if frozen_path:
        report["frozen_pairs_sha256"] = file_hash(frozen_path)
    write_json(output / "comparison.json", report)
    print(f"Prepared {len(cases)} {args.split} cases and {len(scoring)} loss pairs", flush=True)
    if not args.prepare_only:
        run(args, model, checkpoints, output, report, cases, pool, scoring)


if __name__ == "__main__":
    main()

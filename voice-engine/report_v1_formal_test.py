"""Verify the pinned Base/V1 test, report paired uncertainty, and save its candidate."""

import argparse
from collections import defaultdict
from pathlib import Path
import random
import shutil
from statistics import mean

from aihub542 import inside_lab
from summarize_v1_formal_grid import passes, read
from train_v1 import atomic_json, file_hash


def paired_intervals(synthesis, voice, transcripts):
    version_rows = {}
    for name, rows in (("speaker", voice), ("cer", transcripts)):
        version_rows[name] = {(row["case"], row["version"]): row for row in rows}
    clusters = defaultdict(list)
    for case in synthesis["cases"]:
        case_id = case["case"]
        base, candidate = (version_rows["speaker"][case_id, version] for version in ("V0", "V1"))
        old, new = (version_rows["cer"][case_id, version] for version in ("V0", "V1"))
        if old["target_chars"] != new["target_chars"]:
            raise ValueError("Target text changed between models")
        clusters[case["speaker"]].append((candidate["cosine"] - base["cosine"],
                                          new["errors"] - old["errors"], old["target_chars"]))
    speaker_rows = [(mean(row[0] for row in group), sum(row[1] for row in group), sum(row[2] for row in group))
                    for group in clusters.values()]
    if len(speaker_rows) != 7:
        raise ValueError("Expected seven held-out speaker clusters")
    rng = random.Random(542)
    voice_draws, cer_draws = [], []
    for _ in range(10000):
        draw = rng.choices(speaker_rows, k=len(speaker_rows))
        voice_draws.append(mean(row[0] for row in draw))
        cer_draws.append(sum(row[1] for row in draw) / sum(row[2] for row in draw))
    return {name: [sorted(draws)[i] for i in (249, 9749)]
            for name, draws in (("speaker_similarity", voice_draws), ("cer", cer_draws))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    args = parser.parse_args()
    root = inside_lab(args.grid)
    test = root / "independent-test"
    selection = read(root / "final-selection.json")["selected"]
    frozen = read(root / "evaluation-inputs" / "frozen.json")
    comparison_path = test / "comparison.json"
    comparison = read(comparison_path)
    speaker_result = read(test / "speaker-similarity.json")["results"][0]
    transcript_result = read(test / "cer.json")
    adapter = inside_lab(Path(selection["adapter"]))
    if (comparison["status"] != "generated" or comparison["split"] != "test" or len(comparison["cases"]) != 56
            or comparison["frozen_pairs_sha256"] != frozen["splits"]["test"]["sha256"]
            or not file_hash(adapter) == selection["sha256"] == comparison["checkpoints"]["V1"]["sha256"]
            or not file_hash(comparison_path) == speaker_result["source_sha256"] == transcript_result["report_sha256"]):
        raise ValueError("Final evaluation inputs or score provenance differ from the pinned test")
    metrics = {tag: {"speaker_similarity": speaker_result["summary"][tag]["mean_cosine"],
                     "cer": transcript_result["summary"][tag]["cer"],
                     "cer_errors": transcript_result["summary"][tag]["errors"],
                     "target_chars": transcript_result["summary"][tag]["target_chars"],
                     "generation_cap_hits": speaker_result["summary"][tag]["near_token_limit"],
                     "codec_loss": comparison["validation_losses"][tag]["total"]}
               for tag in ("V0", "V1")}
    eligible = passes(metrics["V1"], metrics["V0"])
    report = {"status": "passes-independent-point-criteria" if eligible else "candidate-only",
              "test_pairs": 56, "speakers": 7, "selected": selection, "test": metrics,
              "paired_95_percent_intervals": paired_intervals(comparison, speaker_result["cases"], transcript_result["cases"]),
              "scope": frozen["test_scope"], "session_disjoint_verified": frozen["session_disjoint_verified"]}
    atomic_json(root / "formal-result.json", report)
    if eligible:
        output = root / "final-model"
        output.mkdir(exist_ok=True)
        destination = output / "adapter.safetensors"
        if not destination.exists():
            shutil.copyfile(adapter, destination)
        if file_hash(destination) != selection["sha256"]:
            raise ValueError("Final adapter digest mismatch")
        plan = read(adapter.parent / "plan.json")
        atomic_json(output / "model.json", {"model": "DUOLINK V1 formal", "base": plan["model"],
                    "base_sha256": plan["model_sha256"], "tokenizer_sha256": plan["tokenizer_sha256"],
                    "adapter": destination.name, "adapter_sha256": selection["sha256"], "lr": plan["lr"],
                    "effective_batch_size": plan.get("effective_batch_size", 1), "epoch": selection["epoch"],
                    "training_seed": 542, "source": str(adapter), "evaluation": "../formal-result.json"})
    print(f"V1 test status: {report['status']}")


if __name__ == "__main__":
    main()

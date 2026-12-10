"""Summarize the paired V1 grid and mark candidates meeting validation criteria."""

import argparse
import json
from pathlib import Path

from aihub542 import inside_lab
from train_v1 import atomic_json, file_hash


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def metrics(directory, tag, digest, adapter=None):
    comparison_path = directory / "comparison.json"
    comparison = read(comparison_path)
    if (comparison["status"] != "generated" or comparison["split"] != "validation"
            or comparison["frozen_pairs_sha256"] != digest
            or len(comparison["cases"]) != 56):
        raise ValueError(f"Unexpected validation inputs at {directory}")
    if adapter and comparison["checkpoints"][tag]["sha256"] != file_hash(adapter):
        raise ValueError(f"Validation adapter mismatch at {directory}")
    scores = read(directory / "speaker-similarity.json")["results"][0]
    cer = read(directory / "cer.json")
    if scores["source_sha256"] != file_hash(comparison_path) or cer["report_sha256"] != scores["source_sha256"]:
        raise ValueError(f"Validation scores do not match the synthesis report at {directory}")
    voice = scores["summary"][tag]
    text = cer["summary"][tag]
    if voice["cases"] != 56 or text["cases"] != 56:
        raise ValueError(f"Expected 56 scored utterances at {directory}")
    return {"speaker_similarity": voice["mean_cosine"], "cer": text["cer"],
            "cer_errors": text["errors"], "target_chars": text["target_chars"],
            "generation_cap_hits": voice["near_token_limit"]}


def passes(row, base):
    return (row["generation_cap_hits"] <= base["generation_cap_hits"]
            and row["cer"] <= base["cer"] + 0.02
            and row["speaker_similarity"] >= base["speaker_similarity"] - 0.03)


def rank(row):
    return (-row["speaker_similarity"], row["cer"], row["validation_loss"], row["training_seconds"])


def supports_extension(rounds):
    previous = [row for row in rounds[:-2] if row.get("eligible")]
    recent = rounds[-2:]
    if not previous or len(recent) != 2 or not all(row.get("eligible") for row in recent):
        return False
    reference = min(previous, key=rank)
    if max(row["generation_cap_hits"] for row in recent) > reference["generation_cap_hits"]:
        return False
    similarity_delta = sum(row["speaker_similarity"] for row in recent) / 2 - reference["speaker_similarity"]
    cer_delta = sum(row["cer"] for row in recent) / 2 - reference["cer"]
    return ((similarity_delta >= 0.01 and cer_delta <= 0.01)
            or (cer_delta <= -0.01 and similarity_delta >= -0.01))


def summarize_supplemental(root, trial, digest, base):
    original = inside_lab(Path(trial["output"]))
    run = trial["run"]
    supplement = root / "supplemental-15"
    directory = supplement / run
    progress = read(directory / "progress.json")
    source_hash = (directory / "source-state.sha256").read_text(encoding="utf-8").strip()
    old_checkpoint = original / "epoch-010.safetensors"
    if (progress["status"] != "completed" or progress["epoch"] != 15
            or source_hash != file_hash(original / "latest-state.pt")
            or file_hash(directory / old_checkpoint.name) != file_hash(old_checkpoint)):
        raise ValueError("The V1 continuation or its epoch-10 source does not match")
    rows = []
    for record in progress["history"][9:]:
        epoch = record["epoch"]
        tag = f"{run}-epoch-{epoch:03d}"
        reports = root if epoch == 10 else supplement
        checkpoint = directory / f"epoch-{epoch:03d}.safetensors"
        row = {"epoch": epoch, "train_loss": record["train"]["total"],
               "validation_loss": record["validation"]["total"],
               "training_seconds": record["run_segment_seconds"],
               "optimizer_updates": record["optimizer_updates"], "checkpoint": str(checkpoint),
               **metrics(reports / "validation" / tag, "V1", digest, adapter=checkpoint)}
        row["eligible"] = passes(row, base)
        rows.append(row)
    if [row["epoch"] for row in rows] != list(range(10, 16)):
        raise ValueError("Missing epochs in the supplemental validation series")
    best = min((row for row in rows if row["eligible"]), key=rank, default=None)
    result = {"run": run, "source_epoch": 10, "source_adapter_sha256": file_hash(old_checkpoint),
              "source_state_sha256": source_hash, "validation_pairs_sha256": digest,
              "epochs": rows, "best_observed": best,
              "extension_training_seconds": sum(row["training_seconds"] for row in rows[1:])}
    atomic_json(supplement / f"{run}-result.json", result)
    print(f"Supplemental V1 validation complete. Best observed epoch: {best['epoch'] if best else 'none'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--supplemental", help="Summarize one supplemental continuation without modifying the grid results.")
    args = parser.parse_args()
    root = inside_lab(args.grid)
    assessment = root / "validation"
    digest = read(root / "evaluation-inputs" / "frozen.json")["splits"]["validation"]["sha256"]
    plan = read(root / "preflight.json")
    base = metrics(assessment / "base", "V0", digest)
    if args.supplemental:
        trial = next((spec for spec in plan["runs"] if spec["run"] == args.supplemental), None)
        if trial is None:
            parser.error("The supplemental run must be an existing grid combination")
        summarize_supplemental(root, trial, digest, base)
        return
    runs = []
    for spec in plan["runs"]:
        name = spec["run"]
        directory = inside_lab(Path(spec["output"]))
        logs = read(directory / "progress.json")["history"]
        rounds, elapsed = [], 0.0
        for epoch in logs:
            number = epoch["epoch"]
            checkpoint = directory / f"epoch-{number:03d}.safetensors"
            score_path = assessment / f"{name}-epoch-{number:03d}"
            elapsed += epoch["run_segment_seconds"]
            row = {"epoch": number, "train_loss": epoch["train"]["total"],
                   "validation_loss": epoch["validation"]["total"], "training_seconds": elapsed,
                   "optimizer_updates": epoch["optimizer_updates"], "checkpoint": str(checkpoint)}
            if (score_path / "cer.json").is_file():
                row.update(metrics(score_path, "V1", digest, adapter=checkpoint))
                row["eligible"] = passes(row, base)
            rounds.append(row)
        common = rounds[:plan["common_epochs"]]
        extra = rounds[plan["common_epochs"]:]
        shortlist = [row for row in common if row.get("eligible")]
        all_eligible = [row for row in rounds if row.get("eligible")]
        complete_window = len(rounds) in (10, 15, 20) and all("eligible" in row for row in rounds)
        runs.append({"run": name, "learning_rate": spec["plan"]["lr"],
                     "effective_batch": spec["plan"].get("effective_batch_size", 1), "epochs": common,
                     "extension_epochs": extra,
                     "best_eligible": min(shortlist, key=rank) if shortlist else None,
                     "best_after_extension": min(all_eligible, key=rank) if all_eligible else None,
                     "supports_extension": complete_window and len(rounds) < 20 and supports_extension(rounds)})
    expected = plan["common_epochs"] * len(plan["runs"])
    scored = sum("eligible" in row for run in runs for row in run["epochs"])
    shortlist = sorted((run for run in runs if run["best_eligible"]), key=lambda run: rank(run["best_eligible"]))
    final_order = sorted((run for run in runs if run["best_after_extension"]),
                         key=lambda run: rank(run["best_after_extension"]))
    summary = {"base": base, "expected_checkpoints": expected, "scored_checkpoints": scored,
               "extension_candidates": [run["run"] for run in runs if run["supports_extension"]],
               "runs": runs, "eligible_run_order": [run["run"] for run in shortlist],
               "eligible_after_extension_order": [run["run"] for run in final_order]}
    atomic_json(root / "common-validation-summary.json", summary)
    print(json.dumps({"scored": scored, "expected": expected, "eligible_run_order": summary["eligible_run_order"]}))


if __name__ == "__main__":
    main()

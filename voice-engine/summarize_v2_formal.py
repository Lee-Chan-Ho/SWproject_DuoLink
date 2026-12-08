"""Keep V2 decisions on the pinned development sets until final testing."""

import argparse
from pathlib import Path
from statistics import mean

from aihub542 import inside_lab
from summarize_v1_formal_grid import read
from train_v1 import atomic_json, file_hash


def scores(directory, tag, digest, n):
    path = directory / "comparison.json"
    comparison = read(path)
    speakers = read(directory / "speaker-similarity.json")["results"][0]
    text = read(directory / "cer.json")
    if (comparison["frozen_pairs_sha256"] != digest or comparison["status"] != "generated"
            or len(comparison["cases"]) != n
            or not file_hash(path) == speakers["source_sha256"] == text["report_sha256"]):
        raise ValueError(f"Unexpected evaluation data at {directory}")
    voice, errors = speakers["summary"][tag], text["summary"][tag]
    return {"similarity": voice["mean_cosine"], "cer": errors["cer"], "cap_hits": voice["near_token_limit"]}


def rank(row):
    return (-row["similarity"], row["cer"], row.get("loss", 0))


def eligible(item, baseline):
    return item["cap_hits"] <= baseline["cap_hits"] and item["cer"] <= baseline["cer"] + 0.02


def assess_candidates(root, frozen):
    directory = root / "candidate-validation"
    scores(directory, "V1", frozen["candidate_validation"]["sha256"], 36)
    voice = read(directory / "speaker-similarity.json")["results"][0]["cases"]
    text = read(directory / "cer.json")["cases"]
    table = []
    for speaker in frozen["speakers"]:
        selected = [row for row in voice if row["speaker"] == speaker and row["version"] == "V1"]
        assert len(selected) == 12
        ids = {row["case"] for row in selected}
        readings = [row for row in text if row["case"] in ids and row["version"] == "V1"]
        table.append({"speaker": speaker, "count": len(selected), "similarity": mean(row["cosine"] for row in selected),
                      "cap_hits": sum(row["near_token_limit"] for row in selected),
                      "cer": sum(row["errors"] for row in readings) / sum(row["target_chars"] for row in readings)})
    chosen = min(table, key=lambda row: (row["cap_hits"], *rank(row)))
    atomic_json(root / "speaker-selection.json", {"speaker": chosen["speaker"], "candidates": table})
    print(chosen["speaker"])


def summarize_training(root, digest, baseline, through):
    outputs = []
    for directory in sorted((root / "training").iterdir()):
        history = read(directory / "progress.json")["history"]
        plan = read(directory / "plan.json")
        epochs = []
        for record in history[:through]:
            epoch = record["epoch"]
            label = f"epoch-{epoch:03d}"
            raw = scores(root / "validation" / f"{directory.name}-{label}", "V2", digest, 24)
            epochs.append({**raw, "run": directory.name, "epoch": epoch, "loss": record["validation"]["total"],
                           "train_loss": record["train"]["total"], "seconds": record["run_segment_seconds"],
                           "adapter": str(directory / f"{label}.safetensors"),
                           "learning_rate": plan["lr"], "effective_batch": plan.get("effective_batch_size", 1),
                           "eligible": eligible(raw, baseline)})
        outputs.append({"run": directory.name, "epochs": epochs})
    if len(outputs) != 6 or any(len(row["epochs"]) < 2 for row in outputs):
        raise ValueError("Six complete common configurations are required")
    ranked = sorted((min(viable, key=rank) for item in outputs
                     if (viable := [row for row in item["epochs"] if row["eligible"]])), key=rank)
    return outputs, ranked


def summarize_reproduction(root, digest, baseline):
    pinned = read(root / "reproduction-selection.json")
    results = []
    for candidate in pinned["candidates"]:
        run, epoch = candidate["run"], candidate["epoch"]
        label = f"epoch-{epoch:03d}"
        directory = root / "training" / run
        adapter = directory / f"{label}.safetensors"
        if file_hash(adapter) != candidate["sha256"]:
            raise ValueError("The selected candidate changed")
        trial_scores = [{"seed": 542, "loss": candidate["loss"], **scores(root / "validation" / f"{run}-{label}", "V2", digest, 24)}]
        for seed in (543, 544):
            name = f"{run}-seed{seed}"
            repeat = root / "reproduction" / name
            repeat_plan = read(repeat / "plan.json")
            if repeat_plan["training_seed"] != seed:
                raise ValueError("Reproduction seed mismatch")
            for filename in ("train-selection.jsonl", "validation-selection.jsonl"):
                if file_hash(repeat / filename) != file_hash(directory / filename):
                    raise ValueError("Reproduction changed the selected audio")
            progress = read(repeat / "progress.json")
            loss = progress["history"][-1]["validation"]["total"]
            trial_scores.append({"seed": seed, "loss": loss,
                                 **scores(root / "validation" / f"{name}-{label}", "V2", digest, 24)})
        average = {key: mean(row[key] for row in trial_scores) for key in ("similarity", "cer", "loss")}
        average["cap_hits"] = max(row["cap_hits"] for row in trial_scores)
        results.append({**candidate, "seeds": trial_scores, "average": average, "eligible": eligible(average, baseline)})
    qualified = [row for row in results if row["eligible"]]
    selected = min(qualified, key=lambda row: rank(row["average"])) if qualified else None
    atomic_json(root / "final-selection.json", {"candidate_results": results, "selected": selected})
    print(f"Selected {selected['run']} epoch {selected['epoch']}" if selected else "No V2 candidate passed validation reproduction")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--stage", choices=("speaker", "common", "extended", "reproduction", "select-single-seed"), required=True)
    args = parser.parse_args()
    root = inside_lab(args.root)
    frozen = read(root / "evaluation-inputs" / "frozen.json")
    if args.stage == "speaker":
        assess_candidates(root, frozen)
        return
    speaker = read(root / "speaker-selection.json")["speaker"]
    digest = frozen["speakers"][speaker]["validation"]["sha256"]
    baseline = scores(root / "validation" / "v1", "V1", digest, 24)
    if args.stage == "reproduction":
        summarize_reproduction(root, digest, baseline)
        return
    if args.stage == "select-single-seed":
        finalists = read(root / "reproduction-selection.json")["candidates"]
        if not finalists:
            raise ValueError("No eligible V2 checkpoint was found in validation")
        selected = finalists[0]
        if file_hash(inside_lab(Path(selected["adapter"]))) != selected["sha256"]:
            raise ValueError("The selected checkpoint changed")
        target = root / "final-selection.json"
        if target.exists():
            raise FileExistsError(target)
        atomic_json(target, {"selection_method": "single-seed-validation", "seed": 542,
                             "candidate_results": finalists, "selected": selected})
        print(f"Frozen for independent evaluation: {selected['run']} epoch {selected['epoch']} (seed 542)")
        return
    outputs, ranked = summarize_training(root, digest, baseline, 2 if args.stage == "common" else 5)
    if args.stage == "common":
        shortlist = ranked[:2]
        if ranked and len(shortlist) > 1 and shortlist[0]["effective_batch"] == shortlist[1]["effective_batch"]:
            other = next((row for row in ranked if row["effective_batch"] != shortlist[0]["effective_batch"]), None)
            if other is not None and shortlist[0]["similarity"] - other["similarity"] <= 0.01:
                shortlist[1] = other
        atomic_json(root / "common-summary.json", {"baseline": baseline, "runs": outputs, "ranked": ranked,
                                                  "shortlist": [row["run"] for row in shortlist]})
    else:
        finalists = [{**row, "sha256": file_hash(Path(row["adapter"]))} for row in ranked[:2]]
        atomic_json(root / "extended-summary.json", {"baseline": baseline, "runs": outputs, "ranked": ranked})
        atomic_json(root / "reproduction-selection.json", {"candidates": finalists, "seeds": [543, 544]})
    print(ranked[:2])


if __name__ == "__main__":
    main()

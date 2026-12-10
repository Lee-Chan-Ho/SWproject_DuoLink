"""Choose the V1 checkpoint using fixed validation and three training seeds."""

import argparse
from pathlib import Path
from statistics import mean

from aihub542 import inside_lab
from summarize_v1_formal_grid import metrics, passes, read
from train_v1 import atomic_json, file_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", required=True, type=Path)
    args = parser.parse_args()
    root = inside_lab(args.grid)
    selection = read(root / "reproduction-selection.json")
    summary_path = root / "common-validation-summary.json"
    summary = read(summary_path)
    if file_hash(summary_path) != selection["source_sha256"] or summary["scored_checkpoints"] != 60:
        raise ValueError("Unexpected common validation results")
    digest = read(root / "evaluation-inputs" / "frozen.json")["splits"]["validation"]["sha256"]
    result = []
    for candidate in selection["candidates"]:
        run, epoch = candidate["run"], candidate["epoch"]
        initial = next(item["best_after_extension"] for item in summary["runs"] if item["run"] == run)
        adapter = inside_lab(Path(initial["checkpoint"]))
        if initial["epoch"] != epoch or file_hash(adapter) != candidate["checkpoint_sha256"]:
            raise ValueError(f"Unpinned initial seed checkpoint for {run}")
        score = {"seed": 542, **{key: initial[key] for key in
                 ("speaker_similarity", "cer", "generation_cap_hits", "validation_loss")}}
        scores = [score]
        for seed in selection["training_seeds"]:
            repeat = root / "reproduction" / f"{run}-seed{seed}"
            plan = read(repeat / "plan.json")
            progress = read(repeat / "progress.json")
            if plan["training_seed"] != seed or progress["status"] != "completed" or progress["epoch"] != epoch:
                raise ValueError(f"Incomplete reproduction at {repeat}")
            for name in ("train-selection.jsonl", "validation-selection.jsonl"):
                if file_hash(repeat / name) != file_hash(adapter.parent / name):
                    raise ValueError(f"Selected examples changed at {repeat}")
            measured = metrics(repeat / "validation", "V1", digest,
                               adapter=repeat / f"epoch-{epoch:03d}.safetensors")
            scores.append({"seed": seed, **measured, "validation_loss": progress["history"][-1]["validation"]["total"]})
        average = {key: mean(item[key] for item in scores) for key in ("speaker_similarity", "cer", "validation_loss")}
        average["generation_cap_hits"] = max(item["generation_cap_hits"] for item in scores)
        result.append({"run": run, "epoch": epoch, "adapter": str(adapter), "sha256": candidate["checkpoint_sha256"],
                       "seeds": scores, "aggregate": average, "eligible": passes(average, summary["base"])})
    eligible = sorted((row for row in result if row["eligible"]), key=lambda row: (
        -row["aggregate"]["speaker_similarity"], row["aggregate"]["cer"], row["aggregate"]["validation_loss"]))
    selected = eligible[0] if eligible else None
    atomic_json(root / "final-selection.json", {"candidates": result, "selected": selected})
    print(f"Selected {selected['run']} epoch {selected['epoch']}" if selected else "No candidate passed reproduction")


if __name__ == "__main__":
    main()

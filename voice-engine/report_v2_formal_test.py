"""Report paired Base/V1/V2 test results and package the tested V2 adapter."""

import argparse
from pathlib import Path
import random
import shutil
from statistics import mean

from aihub542 import inside_lab
from summarize_v1_formal_grid import read
from train_v1 import atomic_json, file_hash


def test_data(folder, digest, versions, count):
    path = folder / "comparison.json"
    comparison = read(path)
    voice = read(folder / "speaker-similarity.json")["results"][0]
    cer = read(folder / "cer.json")
    if (comparison["status"] != "generated" or comparison["split"] != "test"
            or comparison["frozen_pairs_sha256"] != digest or len(comparison["cases"]) != count
            or not file_hash(path) == voice["source_sha256"] == cer["report_sha256"]):
        raise ValueError(f"Invalid independent test at {folder}")
    metrics = {}
    for version in versions:
        sv, text = voice["summary"][version], cer["summary"][version]
        if sv["cases"] != count or text["cases"] != count:
            raise ValueError(f"Incomplete scores for {version}")
        loss = comparison.get("validation_losses", {}).get(version, {}).get("total")
        metrics[version] = {"similarity": sv["mean_cosine"], "cer": text["cer"], "errors": text["errors"],
                            "chars": text["target_chars"], "cap_hits": sv["near_token_limit"], "codec_loss": loss}
    return comparison, metrics, voice["cases"], cer["cases"]


def changes(metrics):
    result = {}
    for old, new in (("V0", "V1"), ("V0", "V2"), ("V1", "V2")):
        a, b = metrics[old], metrics[new]
        rel = {}
        for key, direction in (("similarity", 1), ("cer", -1), ("codec_loss", -1)):
            rel[key] = 100 * direction * (b[key] - a[key]) / a[key] if a[key] and b[key] is not None else None
        result[f"{new}_vs_{old}"] = {"relative_improvement_percent": rel,
                                    "similarity_delta": b["similarity"] - a["similarity"],
                                    "cer_delta_percentage_points": 100 * (b["cer"] - a["cer"]),
                                    "cap_hit_delta": b["cap_hits"] - a["cap_hits"]}
    return result


def specialized_intervals(comparison, voice, cer, baseline):
    scores = {(row["case"], row["version"]): row["cosine"] for row in voice}
    edits = {(row["case"], row["version"]): row for row in cer}
    paired = []
    for meta in comparison["cases"]:
        case = meta["case"]
        a, b = edits[case, baseline], edits[case, "V2"]
        if a["target_chars"] != b["target_chars"]:
            raise ValueError("Different target transcripts")
        paired.append((scores[case, "V2"] - scores[case, baseline], b["errors"] - a["errors"], a["target_chars"]))
    rng = random.Random(542)
    samples = {"similarity": [], "cer": []}
    for _ in range(10000):
        draw = rng.choices(paired, k=len(paired))
        samples["similarity"].append(mean(row[0] for row in draw))
        samples["cer"].append(sum(row[1] for row in draw) / sum(row[2] for row in draw))
    return {key: [sorted(values)[index] for index in (249, 9749)] for key, values in samples.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--v1-root", required=True, type=Path)
    args = parser.parse_args()
    root, v1 = map(inside_lab, (args.root, args.v1_root))
    selection = read(root / "final-selection.json")
    selected = selection["selected"]
    selection_method = selection.get("selection_method", "validation-across-seeds")
    speaker = read(root / "speaker-selection.json")["speaker"]
    frozen = read(root / "evaluation-inputs" / "frozen.json")["speakers"][speaker]
    model = read(v1 / "final-model" / "model.json")
    adapter = inside_lab(Path(selected["adapter"]))
    source = root / "speaker-test"
    comparison, metrics, voice, cer = test_data(source, frozen["test"]["sha256"], ("V0", "V1", "V2"), 40)
    if (not file_hash(adapter) == selected["sha256"] == comparison["checkpoints"]["V2"]["sha256"]
            or comparison["checkpoints"]["V1"]["sha256"] != model["adapter_sha256"]):
        raise ValueError("Test adapter provenance mismatch")

    dig = read(v1 / "evaluation-inputs" / "frozen.json")["splits"]["test"]["sha256"]
    earlier, general, _, _ = test_data(v1 / "independent-test", dig, ("V0", "V1"), 56)
    reg, regression_scores, _, _ = test_data(root / "general-test", dig, ("V2",), 56)
    if (earlier["seed"] != reg["seed"] or earlier["generation"] != reg["generation"]
            or reg["checkpoints"]["V2"]["sha256"] != selected["sha256"]):
        raise ValueError("General benchmark generation differs")
    general.update(regression_scores)
    intervals = {tag: specialized_intervals(comparison, voice, cer, tag) for tag in ("V0", "V1")}
    deltas = changes(metrics)
    v1_delta = deltas["V2_vs_V1"]
    passed = (v1_delta["similarity_delta"] >= 0.02 and intervals["V1"]["similarity"][0] > 0
              and v1_delta["cer_delta_percentage_points"] <= 2.0 and v1_delta["cap_hit_delta"] <= 0)
    status = "passes-specialization-criteria" if passed else "tested-candidate"
    atomic_json(root / "formal-result.json", {"status": status, "speaker": speaker, "selected": selected,
                "selection_method": selection_method,
                "specialized": {"cases": 40, "metrics": metrics, "changes": deltas, "paired_95_percent_intervals": intervals,
                                "interval_unit": "paired utterance; recording session could not be verified"},
                "general": {"cases": 56, "metrics": general, "changes": changes(general)}})

    output = root / ("final-model" if passed else "tested-model")
    output.mkdir(exist_ok=True)
    target = output / "adapter.safetensors"
    if not target.exists():
        shutil.copyfile(adapter, target)
    if file_hash(target) != selected["sha256"]:
        raise ValueError("Packaged V2 adapter digest mismatch")
    case = comparison["cases"][0]
    reference = source / case["case"] / "reference.wav"
    shutil.copyfile(reference, output / "reference.wav")
    atomic_json(output / "model.json", {"status": status, "speaker": speaker, "base": model["base"],
                "selection_method": selection_method,
                "base_sha256": model["base_sha256"], "tokenizer_sha256": model["tokenizer_sha256"],
                "parent_adapter_sha256": model["adapter_sha256"],
                "adapter": target.name, "adapter_sha256": selected["sha256"], "lr": selected["learning_rate"],
                "effective_batch_size": selected["effective_batch"], "epoch": selected["epoch"],
                "reference": "reference.wav", "reference_sha256": file_hash(reference),
                "reference_id": case["reference_id"], "reference_text": case["reference_text"], "evaluation": "../formal-result.json"})
    print(f"V2 independent test: {status}")


if __name__ == "__main__":
    main()

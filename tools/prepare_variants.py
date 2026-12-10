"""Prepare reproducible img2img cases from a completed local portrait run."""
import argparse
import json
from pathlib import Path

from comfy_benchmark import save_json


def prepare(source: Path, output: Path) -> None:
    record = json.loads((source / "result.json").read_text(encoding="utf-8"))
    history = json.loads((source / "history.json").read_text(encoding="utf-8"))
    if record["status"] != "REVIEW_PENDING" or record["case"].get("reference_image"):
        raise ValueError("Use a completed base portrait run, not an existing variant")
    image = history["outputs"]["10"]["images"][0]
    reference = image["subfolder"] + "/" + image["filename"] + " [output]"
    base = record["case"]
    variants = [
        ("smile", "calm friendly expression", "warm broad smile with visible teeth", 0.5),
        ("pose", "both arms resting naturally beside her body, both hands visible",
         "her right hand raised beside her shoulder in a gentle wave, left arm resting beside her body, both hands visible", 0.85),
        ("outfit", "ivory cardigan over navy blouse", "light blue cardigan over a white blouse", 0.85),
    ]
    cases = []
    for name, original, changed, denoise in variants:
        if original not in base["prompt"]:
            raise ValueError(f"Base prompt does not contain expected {name} wording")
        cases.append({**base, "id": f"reference_{name}", "reference_image": reference,
                      "source_run_id": record["run_id"], "denoise": denoise,
                      "prompt": base["prompt"].replace(original, changed)})
    save_json(output, {"model": record["model"], "cases": cases})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-run", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    prepare(arguments.source_run, arguments.output)
    print(arguments.output)

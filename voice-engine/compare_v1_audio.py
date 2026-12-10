"""Generate paired V0/V1 Korean audio on the fixed V1 validation speakers."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import time
from zipfile import ZipFile

from aihub542 import RATE, inside_lab, write_json
from train_v1 import add_loss, choose_pairs, file_hash, mean_loss, restore_adapters
from v1_training_smoke import add_adapters, encode_case, losses, read_wave
from voice_objective import ALIGNED_OBJECTIVE, align_subcodebook_loss


def select_cases(path, seed):
    speakers = defaultdict(list)
    with path.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            if row["split"] != "validation":
                raise ValueError("Use the V1 validation manifest for development comparisons")
            speakers[row["speaker_id"]].append(row)
    if len(speakers) != 7:
        raise ValueError("Expected the seven fixed V1 validation speakers")
    result = []
    for speaker, rows in sorted(speakers.items()):
        ref = min(rows, key=lambda row: (abs(row["duration_seconds"] - 4), row["sample_id"]))
        eligible = [row for row in rows if 2 <= row["duration_seconds"] <= 8
                    and row["transcript_key"] != ref["transcript_key"]
                    and row["pcm_sha256"] != ref["pcm_sha256"]]
        if not eligible:
            raise ValueError(f"No distinct target for validation speaker {speaker}")
        target = min(eligible, key=lambda row: hashlib.sha256(
            f"{seed}:{row['sample_id']}".encode()).digest())
        result.append((ref, target))
    return result


def verify_adapter(checkpoint, model, rank):
    from safetensors import safe_open

    with safe_open(checkpoint, framework="np") as adapter, safe_open(
        model / "model.safetensors", framework="np"
    ) as base:
        keys = set(adapter.keys())
        projections = {key.rsplit(".", 1)[0] for key in keys}
        if len(keys) != 8 or len(projections) != 4:
            raise ValueError("Unexpected V1 adapter layout")
        for projection in projections:
            width_out, width_in = base.get_slice(f"talker.{projection}.weight").get_shape()
            if (adapter.get_slice(projection + ".a").get_shape() != [rank, width_in]
                    or adapter.get_slice(projection + ".b").get_shape() != [width_out, rank]):
                raise ValueError(f"Adapter shape mismatch: {projection}")


def score_validation(sdk, torch, pool, pairs, refs, codes):
    totals = Counter()
    by_speaker = defaultdict(Counter)
    with ExitStack() as stack, torch.no_grad():
        archives = {}

        def load_wave(row):
            name = row["archive"]
            if Path(name).name != name:
                raise ValueError("Unexpected audio bundle path")
            if name not in archives:
                archives[name] = stack.enter_context(ZipFile(pool / name))
            return read_wave(pool, row, archives[name])

        for pair in pairs:
            encoded = encode_case(sdk, pool, pair, torch, wave_reader=load_wave,
                                  reference_cache=refs, target_cache=codes)
            _, values = losses(sdk.model.talker, encoded, torch)
            add_loss(totals, values, len(encoded[1]))
            add_loss(by_speaker[pair[1]["speaker_id"]], values, len(encoded[1]))
    return {"pairs": len(pairs), **mean_loss(totals),
            "speakers": {sid: mean_loss(values) for sid, values in by_speaker.items()}}


def prepare_cases(pool, pairs):
    cases, report_rows = [], []
    with ExitStack() as stack:
        archives = {}
        for index, (ref, target) in enumerate(pairs, 1):
            waves = []
            for row in (ref, target):
                filename = row["archive"]
                if Path(filename).name != filename:
                    raise ValueError("Unexpected bundle path")
                if filename not in archives:
                    archives[filename] = stack.enter_context(ZipFile(pool / filename))
                waves.append(read_wave(pool, row, archives[filename]))
            cases.append(waves)
            report_rows.append({
                "case": f"case-{index:02d}", "speaker": ref["speaker_id"], "gender": ref["gender"],
                "reference_id": ref["sample_id"], "target_id": target["sample_id"],
                "reference_text": ref["text"], "target_text": target["text"],
                "recorded_seconds": len(waves[1]) / RATE,
            })
    return cases, report_rows


def run(args, model, checkpoints, output, report, cases, pool, scoring_pairs):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    from safetensors.torch import load_file

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("CUDA with BF16 support is required")
    sdk = Qwen3TTSModel.from_pretrained(str(model), device_map="cuda:0",
        dtype=torch.bfloat16, attn_implementation="eager", local_files_only=True)
    sdk.model.eval().requires_grad_(False)
    if getattr(args, "aligned_subcodes", False):
        align_subcodebook_loss(sdk.model.talker)
    for metadata, (reference_wave, target_wave) in zip(report["cases"], cases, strict=True):
        case_dir = output / metadata["case"]
        case_dir.mkdir()
        sf.write(case_dir / "reference.wav", reference_wave, RATE, subtype="PCM_16")
        sf.write(case_dir / "recorded-target.wav", target_wave, RATE, subtype="PCM_16")
    parameters = None
    refs, codes = {}, {}
    versions = checkpoints if getattr(args, "skip_base", False) else [("V0", None), *checkpoints]
    for version, checkpoint in versions:
        if checkpoint is not None:
            if parameters is None:
                parameters = add_adapters(sdk.model.talker, torch)
            restore_adapters(parameters, load_file(checkpoint), torch)
            sdk.model.eval()
        if scoring_pairs:
            scores = score_validation(sdk, torch, pool, scoring_pairs, refs, codes)
            report.setdefault("validation_losses", {})[version] = scores
            write_json(output / "comparison.json", report)
            print(f"{version}: fixed validation loss {scores['total']:.6f}", flush=True)
        for index, (metadata, (reference_wave, target_wave)) in enumerate(zip(report["cases"], cases, strict=True)):
            torch.manual_seed(args.seed + index)
            torch.cuda.synchronize()
            started = time.perf_counter()
            with torch.inference_mode():
                wavs, rate = sdk.generate_voice_clone(
                    text=metadata["target_text"], language="Korean",
                    ref_audio=(reference_wave, RATE), ref_text=metadata["reference_text"],
                    x_vector_only_mode=False, max_new_tokens=args.max_new_tokens,
                )
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - started
            if not len(wavs[0]) or rate <= 0:
                raise ValueError(f"No audio generated for {version} {metadata['case']}")
            destination = output / metadata["case"] / f"{version.lower()}.wav"
            sf.write(destination, wavs[0], rate, subtype="PCM_16")
            seconds = len(wavs[0]) / rate
            metadata.setdefault("results", {})[version] = {
                "path": str(destination.relative_to(output)),
                "seconds": seconds,
                "duration_ratio": seconds / (len(target_wave) / RATE),
                "near_token_limit": seconds >= (args.max_new_tokens - 2) * 0.08,
                "synthesis_seconds": elapsed,
            }
            write_json(output / "comparison.json", report)
            print(f"{version} {metadata['case']}: {elapsed:.2f}s", flush=True)
    report["status"] = "generated"
    write_json(output / "comparison.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "pool", "splits", "run", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--run-gpu", action="store_true")
    parser.add_argument("--seed", type=int, default=542)
    parser.add_argument("--epoch", type=int, action="append",
                        help="Compare a saved epoch. Repeat to compare multiple epochs against V0.")
    parser.add_argument("--score-validation", action="store_true",
                        help="Also score the exact validation pairs used by the training run.")
    parser.add_argument("--max-new-tokens", type=int, default=128,
                        help="Cap synthesis length without changing the model's sampling defaults.")
    args = parser.parse_args()
    if args.max_new_tokens < 3:
        parser.error("--max-new-tokens must be at least 3")
    model = args.model.resolve(strict=True)
    pool, splits, trained, output = map(inside_lab, (args.pool, args.splits, args.run, args.output))
    plan = json.loads((trained / "plan.json").read_text(encoding="utf-8"))
    args.aligned_subcodes = plan.get("objective") == ALIGNED_OBJECTIVE
    best = json.loads((trained / "best.json").read_text(encoding="utf-8"))
    best_name = best["adapter"]
    if best_name != f"epoch-{best['epoch']:03d}.safetensors" or not math.isfinite(best["validation"]["total"]):
        raise ValueError("Unexpected best checkpoint record")
    history = {r["epoch"]: r for r in json.loads((trained / "progress.json").read_text(encoding="utf-8"))["history"]}
    epochs = args.epoch or [best["epoch"]]
    if len(set(epochs)) != len(epochs) or any(epoch not in history for epoch in epochs):
        raise ValueError("Specify distinct completed checkpoint epochs")
    checkpoints = [
        ("V1" if len(epochs) == 1 else f"V1-e{epoch:03d}", trained / f"epoch-{epoch:03d}.safetensors")
        for epoch in epochs
    ]
    manifest = splits / "validation.jsonl"
    if (str(model) != plan["model"] or str(pool) != plan["pool"]
            or file_hash(manifest) != plan["validation_sha256"]
            or file_hash(model / "model.safetensors") != plan["model_sha256"]
            or file_hash(model / "speech_tokenizer" / "model.safetensors") != plan["tokenizer_sha256"]
            or (plan["rank"], plan["alpha"]) != (8, 16)):
        raise ValueError("Model, tokenizer or validation data differs from the training run")
    for _, checkpoint in checkpoints:
        verify_adapter(checkpoint, model, plan["rank"])
    scoring_pairs = []
    if args.score_validation:
        _, scoring_pairs = choose_pairs(manifest, plan["validation_per_speaker"],
                                       plan["max_target_seconds"], plan["seed"] + 1)
        selection = trained / "validation-selection.jsonl"
        recorded = [json.loads(line) for line in selection.read_text(encoding="utf-8").splitlines()]
        if [(ref["sample_id"], target["sample_id"]) for ref, target in scoring_pairs] != [
            (row["reference_id"], row["target_id"]) for row in recorded
        ]:
            raise ValueError("Scoring pairs differ from the saved training validation selection")
    cases, report_rows = prepare_cases(pool, select_cases(manifest, args.seed))
    output.mkdir(parents=True)
    report = {
        "status": "prepared", "split": "validation", "run": trained.name,
        "checkpoints": {
            version: {"filename": checkpoint.name, "sha256": file_hash(checkpoint),
                      "epoch": epoch, "learning_rate": history[epoch]["lr"]}
            for epoch, (version, checkpoint) in zip(epochs, checkpoints, strict=True)
        },
        "validation_manifest_sha256": plan["validation_sha256"],
        "fixed_validation_pairs": len(scoring_pairs),
        "loss_objective": plan.get("objective", "legacy-shifted"),
        "seed": args.seed, "cases": report_rows,
        "generation": {
            "language": "Korean", "x_vector_only_mode": False, "max_new_tokens": args.max_new_tokens,
            "model_defaults": json.loads((model / "generation_config.json").read_text(encoding="utf-8")),
        },
    }
    write_json(output / "comparison.json", report)
    print(f"Prepared {len(cases)} validation pairs for V0 and {trained.name} epochs {epochs}", flush=True)
    if args.run_gpu:
        run(args, model, checkpoints, output, report, cases, pool, scoring_pairs)


if __name__ == "__main__":
    main()

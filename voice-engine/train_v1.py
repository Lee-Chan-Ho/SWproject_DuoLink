"""Train the local Qwen3-TTS Base LoRA adapter on the prepared V1 dataset."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import time
from zipfile import ZipFile

from aihub542 import RATE, inside_lab
from v1_training_smoke import add_adapters, encode_case, losses, read_wave
from voice_objective import ALIGNED_OBJECTIVE, align_subcodebook_loss


# This revision changes interruption/output handling, not training or data selection.
COMPATIBLE_TRAINER_HASHES = {
    "8e77da801d33127d4d9993448914bd7a116ffedc1bfd01400087beac222e28f0",
    "37d62d72e2005be90ad51352892d93994d4f78d4ad09d291b5f22fefd4ed4b42",
    "bfca1276a2fa360fdf7f748848b69b195effa1ba1971115b41a0e54d6491b846",
    "c6677d70304de1020856c33ec1ffc946497fd63bcb1db65d92bc368a67083715",
    "12e5d37930239ec443037a1c5a68e04a76a2375941c0b35a51ae1ea2381e22ad",
    "e3f0a5a08c0cef043383c00a1b94789d5c051de66b33987256f98ef0b6d97eef",
}


class StopRequest:
    def __init__(self):
        self.requested = False
        self.keyboard = None
        self.extended_key = False
        if os.name == "nt" and sys.stdin.isatty():
            import msvcrt
            self.keyboard = msvcrt

    def poll(self):
        while not self.requested and self.keyboard is not None and self.keyboard.kbhit():
            key = self.keyboard.getwch()
            if self.extended_key:
                self.extended_key = False
            elif key in ("\x00", "\xe0"):
                self.extended_key = True
            elif key.lower() == "q":
                self.requested = True
        return self.requested


def resume_plan(current, recorded):
    if recorded == current:
        return recorded
    old_hash = recorded.get("training_code_sha256")
    if old_hash in COMPATIBLE_TRAINER_HASHES and {
        **recorded, "training_code_sha256": current["training_code_sha256"],
    } == current:
        return recorded
    raise ValueError("Resume settings do not match the recorded run")


def file_hash(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def choose_pairs(path, limit, max_seconds, seed, *, reference_id=None):
    groups = defaultdict(list)
    with path.open(encoding="utf-8") as manifest:
        for line in manifest:
            row = json.loads(line)
            if 1 <= row["duration_seconds"] <= max_seconds:
                groups[row["speaker_id"]].append(row)
    rng = random.Random(seed)
    references, pairs = {}, []
    if reference_id is not None and len(groups) != 1:
        raise ValueError("A fixed reference ID requires exactly one speaker")
    for speaker, rows in sorted(groups.items()):
        if reference_id is None:
            reference = min(rows, key=lambda row: (abs(row["duration_seconds"] - 3.5), row["sample_id"]))
        else:
            reference = next((row for row in rows if row["sample_id"] == reference_id), None)
            if reference is None:
                raise ValueError("Fixed reference ID is not eligible in the training manifest")
        candidates = [r for r in rows if r["transcript_key"] != reference["transcript_key"]
                      and r["pcm_sha256"] != reference["pcm_sha256"]]
        if not candidates:
            raise ValueError(f"No target distinct from the reference in {path.name}: {speaker}")
        rng.shuffle(candidates)
        references[speaker] = reference
        pairs.extend((reference, target) for target in (candidates[:limit] if limit else candidates))
    if not pairs:
        raise ValueError(f"No eligible pairs: {path}")
    return references, pairs


def describe(refs, pairs):
    return {
        "speakers": len(refs),
        "speakers_by_gender": dict(Counter(r["gender"] for r in refs.values())),
        "targets": len(pairs),
        "target_hours": round(sum(target["frames"] for _, target in pairs) / RATE / 3600, 4),
    }


def atomic_json(path, data):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def write_selection(path, pairs):
    with path.open("x", encoding="utf-8") as file:
        for reference, target in pairs:
            file.write(json.dumps({"speaker_id": reference["speaker_id"],
                                   "reference_id": reference["sample_id"],
                                   "target_id": target["sample_id"]}) + "\n")


def add_loss(totals, report, frames):
    totals["first_codec_sum"] += report["first_codec"] * (frames + 1)
    totals["first_codec_targets"] += frames + 1
    totals["remaining_codec_sum"] += report["remaining_codecs"] * frames
    totals["remaining_codec_frames"] += frames
    totals["pairs"] += 1


def mean_loss(totals):
    first = totals["first_codec_sum"] / totals["first_codec_targets"]
    remaining = totals["remaining_codec_sum"] / totals["remaining_codec_frames"]
    return {"first_codec": first, "remaining_codecs": remaining, "total": first + 0.3 * remaining}


def restore_adapters(adapters, state, torch):
    if set(adapters) != set(state):
        raise ValueError("Checkpoint adapter keys differ")
    with torch.no_grad():
        for name, param in adapters.items():
            value = state[name]
            if param.shape != value.shape or not torch.isfinite(value).all():
                raise ValueError(f"Invalid adapter checkpoint tensor {name}")
            param.copy_(value)


def run(args, model_path, pool, output, plan, training, validation, stop):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    from psutil import Process
    from qwen_tts import Qwen3TTSModel
    from safetensors.torch import save_file

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("CUDA with BF16 support is required")
    training_seed = plan.get("training_seed", args.seed)
    torch.manual_seed(training_seed)
    torch.cuda.reset_peak_memory_stats()
    print(f"Loading local Base on {torch.cuda.get_device_name(0)}", flush=True)
    sdk = Qwen3TTSModel.from_pretrained(
        str(model_path), device_map="cuda:0", dtype=torch.bfloat16,
        attn_implementation="eager", local_files_only=True,
    )
    sdk.model.eval().requires_grad_(False)
    talker = sdk.model.talker
    if plan.get("objective") == ALIGNED_OBJECTIVE:
        align_subcodebook_loss(talker)
    adapters = add_adapters(talker, torch)
    if not args.resume and args.init_adapter:
        from safetensors.torch import load_file

        restore_adapters(adapters, load_file(args.init_adapter), torch)
    optimizer = torch.optim.AdamW(adapters.values(), lr=args.lr)
    process = Process()
    progress = {"epoch": 0, "next_pair": 0, "steps": 0, "train_totals": {}, "history": []}
    state_path = output / "latest-state.pt"
    accumulation = plan.get("gradient_accumulation_steps", 1)
    if args.resume:
        state = torch.load(state_path, map_location="cpu", weights_only=True)
        if state["plan"] != plan:
            raise ValueError("Training checkpoint belongs to a different data or model configuration")
        restore_adapters(adapters, state["adapters"], torch)
        optimizer.load_state_dict(state["optimizer"])
        torch.set_rng_state(state["cpu_rng"])
        torch.cuda.set_rng_state(state["cuda_rng"])
        progress = state["progress"]
        pair_count = len(training)
        if (not 0 <= progress["next_pair"] <= pair_count
                or progress["steps"] != progress["epoch"] * pair_count + progress["next_pair"]
                or len(progress["history"]) != progress["epoch"]
                or (progress["next_pair"] != pair_count and progress["next_pair"] % accumulation)
                or bool(progress["train_totals"]) != bool(progress["next_pair"])
                or progress["next_pair"] and progress["train_totals"].get("pairs") != progress["next_pair"]):
            raise ValueError("Checkpoint progress is inconsistent")
        if progress["epoch"] >= args.epochs:
            print(f"Already completed {progress['epoch']} epochs. Increase --epochs to continue.", flush=True)
            return
        print(f"Loaded checkpoint after {progress['steps']:,} completed steps.", flush=True)

    def adapter_state():
        return {name: param.detach().cpu() for name, param in adapters.items()}

    def save_state(status="running"):
        temporary = output / "latest-state.pt.tmp"
        torch.save({
            "plan": plan, "progress": progress, "adapters": adapter_state(),
            "optimizer": optimizer.state_dict(), "cpu_rng": torch.get_rng_state(),
            "cuda_rng": torch.cuda.get_rng_state(),
        }, temporary)
        os.replace(temporary, state_path)
        working_set = process.memory_info()
        atomic_json(output / "progress.json", {
            **progress, "status": status, "runner_code_sha256": file_hash(Path(__file__)),
            "peak_vram_allocated_bytes": torch.cuda.max_memory_allocated(),
            "peak_vram_reserved_bytes": torch.cuda.max_memory_reserved(),
            "process_rss_bytes": working_set.rss,
            "process_peak_working_set_bytes": getattr(working_set, "peak_wset", None),
        })

    def stop_if_requested():
        if not stop.poll():
            return False
        save_state("interrupted")
        print(f"Paused after {progress['steps']:,} completed steps. "
              f"Saved {state_path.name}; rerun with --resume to continue.", flush=True)
        return True

    with ExitStack() as opened:
        archives = {}
        references, codes = {}, {}

        def load_wave(row):
            name = row["archive"]
            if Path(name).name != name:
                raise ValueError("Unexpected audio bundle path")
            if name not in archives:
                archives[name] = opened.enter_context(ZipFile(pool / name))
            return read_wave(pool, row, archives[name])

        def get_case(pair):
            return encode_case(sdk, pool, pair, torch, wave_reader=load_wave,
                               reference_cache=references, target_cache=codes)

        # Save the initial state too so a failure before the first interval is recoverable.
        if not args.resume:
            save_state()
        if stop_if_requested():
            return
        for epoch in range(progress["epoch"], args.epochs):
            order = list(range(len(training)))
            random.Random(training_seed + epoch).shuffle(order)
            totals = Counter(progress["train_totals"])
            started = time.monotonic()
            for start in range(progress["next_pair"], len(order), accumulation):
                if stop_if_requested():
                    return
                end = min(start + accumulation, len(order))
                optimizer.zero_grad(set_to_none=True)
                for position in range(start, end):
                    encoded = get_case(training[order[position]])
                    loss, report = losses(talker, encoded, torch)
                    (loss / (end - start)).backward()
                    add_loss(totals, report, len(encoded[1]))
                torch.nn.utils.clip_grad_norm_(adapters.values(), 1.0, error_if_nonfinite=True)
                optimizer.step()
                progress["steps"] += end - start
                progress["next_pair"] = end
                progress["train_totals"] = dict(totals)
                if start == 0 or end // 25 > start // 25:
                    print(f"Epoch {epoch + 1} | {end:,}/{len(order):,} pairs "
                          f"({100 * end / len(order):.2f}%) | "
                          f"train loss {mean_loss(totals)['total']:.5f}", flush=True)
                if stop_if_requested():
                    return
                if end // args.save_every > start // args.save_every:
                    save_state()

            # Persist finished train steps before the validation pass.
            save_state()
            validation_totals = Counter()
            with torch.no_grad():
                for pair in validation:
                    if stop_if_requested():
                        return
                    encoded = get_case(pair)
                    _, report = losses(talker, encoded, torch)
                    add_loss(validation_totals, report, len(encoded[1]))
            if stop_if_requested():
                return
            scores = {
                "epoch": epoch + 1, "global_step": progress["steps"], "lr": args.lr,
                "train": mean_loss(totals), "validation": mean_loss(validation_totals),
                "run_segment_seconds": round(time.monotonic() - started, 2),
                "optimizer_updates": (epoch + 1) * math.ceil(len(training) / accumulation),
            }
            current = scores["validation"]["total"]
            best = min((r["validation"]["total"] for r in progress["history"]), default=float("inf"))
            adapter_path = output / f"epoch-{epoch + 1:03d}.safetensors"
            temporary = adapter_path.with_suffix(".safetensors.tmp")
            save_file(adapter_state(), str(temporary))
            os.replace(temporary, adapter_path)
            if current < best:
                atomic_json(output / "best.json", {"adapter": adapter_path.name, **scores})
            progress["history"].append(scores)
            progress.update(epoch=epoch + 1, next_pair=0, train_totals={})
            save_state("completed" if epoch + 1 == args.epochs else "running")
            print(json.dumps(scores, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "pool", "splits", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--train-per-speaker", type=int, default=128)
    parser.add_argument("--validation-per-speaker", type=int, default=8)
    parser.add_argument("--max-seconds", type=float, default=8)
    parser.add_argument("--seed", type=int, default=542)
    parser.add_argument("--training-seed", type=int, help="Override initialization and shuffle while keeping data selection fixed.")
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--save-every", type=int, default=50)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=1,
                        help="Number of one-pair gradients averaged per optimizer update.")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--profile", choices=("v1", "v2"), default="v1")
    parser.add_argument("--init-adapter", type=Path, help="Initialize V2 from a selected V1 adapter.")
    parser.add_argument("--training-reference-id", help="Use a fixed enrollment utterance from the V2 training split.")
    args = parser.parse_args()
    if (args.epochs < 1 or args.train_per_speaker < 0 or args.validation_per_speaker < 1
            or args.save_every < 1 or args.gradient_accumulation_steps < 1 or not 2 <= args.max_seconds <= 12
            or not math.isfinite(args.lr) or args.lr <= 0 or args.plan_only and args.resume):
        parser.error("Invalid count, duration, learning rate, or resume option")
    model = args.model.resolve(strict=True)
    pool, splits, output = map(inside_lab, (args.pool, args.splits, args.output))
    old = json.loads((output / "plan.json").read_text(encoding="utf-8")) if args.resume else None
    if args.init_adapter:
        args.init_adapter = inside_lab(args.init_adapter)
    if (args.profile == "v2") != bool(args.init_adapter):
        parser.error("V2 requires a V1 adapter, and V1 starts from Base")
    if args.training_reference_id and args.profile != "v2":
        parser.error("A fixed training reference is only supported in the V2 profile")
    if json.loads((model / "config.json").read_text(encoding="utf-8")).get("tts_model_type") != "base":
        raise ValueError("Expected a Base checkpoint")
    train_file, validation_file = (splits / f"{name}.jsonl" for name in ("train", "validation"))
    train_refs, training = choose_pairs(train_file, args.train_per_speaker, args.max_seconds, args.seed,
                                        reference_id=args.training_reference_id)
    val_refs, validation = choose_pairs(validation_file, args.validation_per_speaker, args.max_seconds, args.seed + 1)
    if args.profile == "v2":
        if len(train_refs) != 1 or train_refs.keys() != val_refs.keys():
            raise ValueError("V2 requires exactly one shared train and validation speaker")
        speaker, reference = next(iter(train_refs.items()))
        val_refs = {speaker: reference}
        validation = [(reference, target) for _, target in validation]
    elif len(train_refs) != 52 or len(val_refs) != 7 or train_refs.keys() & val_refs.keys():
        raise ValueError("Unexpected train/validation speakers in the selected V1 pool")
    plan = {
        "model": str(model), "pool": str(pool), "seed": args.seed, "lr": args.lr,
        "rank": 8, "alpha": 16, "batch_size": 1, "max_target_seconds": args.max_seconds,
        "train_per_speaker": args.train_per_speaker, "validation_per_speaker": args.validation_per_speaker,
        "train_sha256": file_hash(train_file), "validation_sha256": file_hash(validation_file),
        "train": describe(train_refs, training), "validation": describe(val_refs, validation),
    }
    if old is None or "objective" in old:
        plan["objective"] = ALIGNED_OBJECTIVE
        plan["objective_sha256"] = file_hash(Path(__file__).with_name("voice_objective.py"))
    if args.training_seed is not None and args.training_seed != args.seed:
        plan["training_seed"] = args.training_seed
    if args.gradient_accumulation_steps != 1:
        plan.update(gradient_accumulation_steps=args.gradient_accumulation_steps,
                    effective_batch_size=args.gradient_accumulation_steps)
    if args.profile == "v2":
        plan.update(profile="v2", init_adapter_sha256=file_hash(args.init_adapter),
                    init_adapter=str(args.init_adapter), fixed_reference_id=reference["sample_id"])
    print(json.dumps(plan, ensure_ascii=False), flush=True)
    if args.plan_only:
        for reference, target in (training[0], validation[0]):
            read_wave(pool, reference)
            read_wave(pool, target)
        return
    plan["model_sha256"] = file_hash(model / "model.safetensors")
    plan["tokenizer_sha256"] = file_hash(model / "speech_tokenizer" / "model.safetensors")
    plan["training_code_sha256"] = file_hash(Path(__file__))
    plan["training_core_sha256"] = file_hash(Path(__file__).with_name("v1_training_smoke.py"))
    if args.resume:
        plan = resume_plan(plan, old)
    else:
        output.mkdir(parents=True)
    stop = StopRequest()
    lock = output / "run.lock"
    owns_lock = False
    try:
        with lock.open("x", encoding="utf-8") as file:
            owns_lock = True
            file.write(str(os.getpid()) + "\n")
        if not args.resume:
            atomic_json(output / "plan.json", plan)
            write_selection(output / "train-selection.jsonl", training)
            write_selection(output / "validation-selection.jsonl", validation)
        if stop.keyboard is not None:
            print("Press q to save and exit after the current batch. Ctrl+C interrupts immediately.", flush=True)
        run(args, model, pool, output, plan, training, validation, stop)
    finally:
        if owns_lock:
            lock.unlink()


if __name__ == "__main__":
    main()

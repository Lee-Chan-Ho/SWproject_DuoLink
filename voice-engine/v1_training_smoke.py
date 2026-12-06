"""Run a bounded Qwen3-TTS Base ICL LoRA training and validation check."""

import argparse
from collections import defaultdict
from contextlib import nullcontext
import hashlib
import io
import json
import math
import os
from pathlib import Path
import wave
from zipfile import ZipFile

from aihub542 import RATE, inside_lab, write_json


def pairs_from_split(path):
    by_speaker = defaultdict(list)
    with path.open(encoding="utf-8") as manifest:
        for line in manifest:
            row = json.loads(line)
            if 1.5 <= row["duration_seconds"] <= 4:
                by_speaker[row["speaker_id"]].append(row)
    pairs = []
    for gender in ("Male", "Female"):
        for speaker in sorted(by_speaker):
            short = by_speaker[speaker]
            if short[0]["gender"] != gender:
                continue
            reference = min(short, key=lambda row: (abs(row["duration_seconds"] - 3.5), row["sample_id"]))
            target = next((row for row in short if row["transcript_key"] != reference["transcript_key"]
                           and row["pcm_sha256"] != reference["pcm_sha256"]), None)
            if target is not None:
                pairs.append((reference, target))
                break
        else:
            raise ValueError(f"No usable {gender} pair in {path.name}")
    return pairs


def read_wave(pool, row, open_archive=None):
    from numpy import frombuffer, float32

    if Path(row["archive"]).name != row["archive"]:
        raise ValueError("Unexpected bundle path")
    source = ZipFile(pool / row["archive"]) if open_archive is None else nullcontext(open_archive)
    with source as archive, wave.open(
        io.BytesIO(archive.read(row["audio"])), "rb"
    ) as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) != (
            1, 2, RATE, row["frames"]
        ):
            raise ValueError("Unexpected wave format")
        raw = stream.readframes(row["frames"])
    if hashlib.sha256(raw).hexdigest() != row["pcm_sha256"]:
        raise ValueError("PCM hash mismatch")
    return frombuffer(raw, dtype="<i2").astype(float32) / 32768.0


def add_adapters(talker, torch):
    from torch import nn

    class LoRALinear(nn.Module):
        def __init__(self, base, rank=8):
            super().__init__()
            self.base = base
            self.scale = 2.0
            self.a = nn.Parameter(torch.empty(rank, base.in_features, device=base.weight.device))
            self.b = nn.Parameter(torch.zeros(base.out_features, rank, device=base.weight.device))
            nn.init.kaiming_uniform_(self.a, a=math.sqrt(5))

        def forward(self, hidden):
            delta = (hidden.float() @ self.a.T) @ self.b.T
            return self.base(hidden) + (self.scale * delta).to(hidden.dtype)

    for layer in talker.model.layers[-2:]:
        for name in ("q_proj", "v_proj"):
            setattr(layer.self_attn, name, LoRALinear(getattr(layer.self_attn, name)))
    return {name: parameter for name, parameter in talker.named_parameters() if parameter.requires_grad}


def encode_case(sdk, pool, pair, torch, *, wave_reader=None, reference_cache=None, target_cache=None):
    reference, target = pair
    if wave_reader is None:
        def wave_reader(row):
            return read_wave(pool, row)
    model = sdk.model
    talker = model.talker
    config = model.config
    codec = config.talker_config
    device = talker.device

    def ids(values):
        return torch.tensor([values], device=device)

    with torch.no_grad():
        ref_key = reference["sample_id"]
        ref = reference_cache.get(ref_key) if reference_cache is not None else None
        if ref is None:
            prompt = sdk.create_voice_clone_prompt(
                ref_audio=(wave_reader(reference), RATE), ref_text=reference["text"], x_vector_only_mode=False
            )[0]
            ref = (prompt.ref_code.cpu(), prompt.ref_spk_embedding.cpu())
            if reference_cache is not None:
                reference_cache[ref_key] = ref
        ref_code, ref_speaker = ref
        target_key = target["sample_id"]
        codes = target_cache.get(target_key) if target_cache is not None else None
        if codes is None:
            codes = model.speech_tokenizer.encode(wave_reader(target), sr=RATE).audio_codes[0]
            if target_cache is not None:
                target_cache[target_key] = codes.to(device="cpu", dtype=torch.int16)
        codes = codes.to(device=device, dtype=torch.long).clone()
        if codes.ndim != 2 or codes.shape[1] != talker.config.num_code_groups or not len(codes):
            raise ValueError("Unexpected codec target shape")
        target_ids = sdk._tokenize_texts([sdk._build_assistant_text(target["text"])])[0].to(device)
        ref_ids = sdk._tokenize_texts([sdk._build_ref_text(reference["text"])])[0].to(device)
        text_projection = lambda token_ids: talker.text_projection(talker.get_text_embeddings()(token_ids))
        bos, eos, pad = text_projection(ids([
            config.tts_bos_token_id, config.tts_eos_token_id, config.tts_pad_token_id,
        ])).chunk(3, dim=1)
        codec_input = talker.get_input_embeddings()
        control = codec_input(ids([
            codec.codec_think_id, codec.codec_think_bos_id,
            codec.codec_language_id["korean"], codec.codec_think_eos_id,
        ]))
        speaker = ref_speaker.to(device=device, dtype=control.dtype).view(1, 1, -1)
        control = torch.cat((control, speaker, codec_input(ids([codec.codec_pad_id]))), dim=1)
        role = text_projection(target_ids[:, :3])
        prefix = torch.cat((role, control + torch.cat((pad.expand(-1, 5, -1), bos), dim=1)), dim=1)
        icl, trailing = model.generate_icl_prompt(
            text_id=target_ids[:, 3:-5], ref_id=ref_ids[:, 3:-2], ref_code=ref_code.to(device),
            tts_pad_embed=pad, tts_eos_embed=eos, non_streaming_mode=False,
        )
        target_embed = codec_input(codes[:, 0])
        for i, embedding in enumerate(talker.code_predictor.get_input_embeddings(), start=1):
            target_embed = target_embed + embedding(codes[:, i])
        text_tail = torch.cat((trailing, pad.expand(-1, len(codes), -1)), dim=1)[:, :len(codes)]
        inputs = torch.cat((prefix, icl, target_embed.unsqueeze(0) + text_tail), dim=1)
    return inputs, codes, codec.codec_eos_token_id


def losses(talker, encoded, torch):
    inputs, codes, eos = encoded
    length = len(codes)
    mask = torch.ones(inputs.shape[:2], dtype=torch.long, device=inputs.device)
    output = talker(inputs_embeds=inputs, attention_mask=mask, use_cache=False, output_hidden_states=True)
    aligned = output.logits[0, -(length + 1):]
    target = torch.cat((codes[:, 0], codes.new_tensor([eos])))
    loss0 = torch.nn.functional.cross_entropy(aligned.float(), target)
    states = output.hidden_states[0][-1][0, -(length + 1):-1]
    _, subloss = talker.forward_sub_talker_finetune(codes, states)
    total = loss0 + 0.3 * subloss.float()
    if not torch.isfinite(total):
        raise ValueError("Non-finite target codec loss")
    return total, {"first_codec": loss0.item(), "remaining_codecs": subloss.item(), "total": total.item()}


def run(args, model_path, pool, output, cases):
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    import torch
    from qwen_tts import Qwen3TTSModel
    from safetensors.torch import load_file, save_file

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("This smoke run requires a CUDA GPU with BF16 support")
    torch.manual_seed(args.seed)
    torch.cuda.reset_peak_memory_stats()
    print(f"Loading local Base checkpoint on {torch.cuda.get_device_name(0)}", flush=True)
    sdk = Qwen3TTSModel.from_pretrained(
        str(model_path), device_map="cuda:0", dtype=torch.bfloat16,
        attn_implementation="eager", local_files_only=True,
    )
    sdk.model.eval().requires_grad_(False)
    talker = sdk.model.talker
    adapters = add_adapters(talker, torch)
    optimizer = torch.optim.AdamW(adapters.values(), lr=args.lr)
    history = []
    for pair in cases["train"]:
        print(f"Encoding train pair {len(history) + 1}/{len(cases['train'])}", flush=True)
        optimizer.zero_grad(set_to_none=True)
        loss, report = losses(talker, encode_case(sdk, pool, pair, torch), torch)
        loss.backward()
        grads = [p.grad for p in adapters.values()]
        if any(g is None or not torch.isfinite(g).all() for g in grads):
            raise ValueError("Missing or non-finite adapter gradient")
        torch.nn.utils.clip_grad_norm_(adapters.values(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        if not any(torch.count_nonzero(p).item() for name, p in adapters.items() if name.endswith(".b")):
            raise ValueError("Optimizer did not update the zero-initialized adapters")
        history.append(report)
        print(f"Train step {len(history)}/{len(cases['train'])} loss {report['total']:.5f}", flush=True)
    print("Measuring validation loss", flush=True)
    with torch.no_grad():
        validation = [losses(talker, encode_case(sdk, pool, pair, torch), torch)[1]
                      for pair in cases["validation"]]
    state = {key: value.detach().cpu() for key, value in adapters.items()}
    checkpoint = output / "adapter.safetensors"
    save_file(state, str(checkpoint))
    restored = load_file(str(checkpoint))
    if state.keys() != restored.keys() or any(not torch.equal(state[key], restored[key]) for key in state):
        raise ValueError("Adapter checkpoint verification failed")
    torch.save({
        "optimizer": optimizer.state_dict(), "steps": len(history), "seed": args.seed,
        "cpu_rng": torch.get_rng_state(), "cuda_rng": torch.cuda.get_rng_state(),
    }, output / "training-state.pt")
    try:
        import psutil
        memory = psutil.Process().memory_info()
        ram = {"process_rss_bytes": memory.rss, "process_peak_working_set_bytes": getattr(memory, "peak_wset", None)}
    except ImportError:
        ram = {}
    metrics = {
        "model": str(model_path), "seed": args.seed, "learning_rate": args.lr,
        "status": "smoke_complete", "batch_size": 1, "adapter_rank": 8, "adapter_alpha": 16,
        "trainable_parameters": sum(p.numel() for p in adapters.values()),
        "train_steps": history, "validation": validation,
        "peak_vram_allocated_bytes": torch.cuda.max_memory_allocated(),
        "peak_vram_reserved_bytes": torch.cuda.max_memory_reserved(), **ram,
    }
    write_json(output / "metrics.json", metrics)
    print(json.dumps(metrics, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "pool", "splits", "output"):
        parser.add_argument(f"--{key}", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-only", action="store_true")
    mode.add_argument("--run-gpu", action="store_true")
    parser.add_argument("--seed", type=int, default=542)
    parser.add_argument("--lr", type=float, default=2e-5)
    args = parser.parse_args()
    if not math.isfinite(args.lr) or args.lr <= 0:
        parser.error("Learning rate must be positive and finite")
    model, pool, splits, output = args.model.resolve(strict=True), inside_lab(args.pool), inside_lab(args.splits), inside_lab(args.output)
    config = json.loads((model / "config.json").read_text(encoding="utf-8"))
    if config.get("tts_model_type") != "base" or not (model / "speech_tokenizer" / "model.safetensors").is_file():
        raise ValueError("Use the local Base checkpoint with its audio tokenizer")
    cases = {split: pairs_from_split(splits / f"{split}.jsonl") for split in ("train", "validation")}
    if {pair[0]["speaker_id"] for pair in cases["train"]} & {pair[0]["speaker_id"] for pair in cases["validation"]}:
        raise ValueError("Train/validation speaker overlap")
    output.mkdir(parents=True)
    write_json(output / "cases.json", {
        split: [{"speaker": r["speaker_id"], "reference_id": r["sample_id"], "target_id": t["sample_id"]}
                for r, t in pairs] for split, pairs in cases.items()
    })
    if args.prepare_only:
        for pairs in cases.values():
            for ref, target in pairs:
                read_wave(pool, ref)
                read_wave(pool, target)
        print("Prepared and checked two train and two validation pairs. No model loaded.", flush=True)
    else:
        run(args, model, pool, output, cases)


if __name__ == "__main__":
    main()

# Optional isolated voice engine — not installed or verified

Qwen3-TTS 0.6B Base is the first trial candidate, not the selected production model.
Its official card declares Korean and Apache-2.0. The official repository recommends
an isolated Python 3.12 environment. Metadata inspection found qwen-tts 0.1.1,
transformers 4.57.3 and accelerate 1.12.0. This is candidate information, not a
tested Windows dependency lock. No model or environment has been installed.

- Official model: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base
- Reference revision inspected: `5d83992436eae1d760afd27aff78a71d676296fc`
- Official SDK: https://github.com/QwenLM/Qwen3-TTS
- Official package: https://pypi.org/project/qwen-tts/0.1.1/

`qwen_runner.py` is isolated from API/ComfyUI dependencies. It imports the SDK only
when explicitly executed; loads an existing local model directory offline; accepts
local WAV only; uses Korean/bfloat16/eager attention; and returns bounded PCM WAV
plus measured loading/synthesis/RTF/allocated VRAM fields. It does not fetch URLs,
install packages or automatically start with the API. Eager compatibility and
8GB feasibility remain unverified. Blank reference text requests x-vector-only
mode, which the official SDK documents as potentially lower quality. No automatic
transcription or finetuning is performed.

The caller executes one isolated child per job with a 180-second deadline. This
favors bounded cancellation and memory release; per-job cold loading is an explicit
temporary cost. Do not present this as optimized interactive performance. Durable
profiles keep normalized reference WAV/transcript; reusable embeddings are deferred
until the engine and its serialization format have been actually verified.

After explicit installation/GPU approval: create a NEW Python 3.12 environment,
select a compatible matching Torch/Torchaudio CUDA pair, pin all resolved packages,
download and verify a local snapshot including its tokenizer, then test one allowed
reference clip. Never change existing backend/ComfyUI environments. Never assume
FlashAttention exists on Windows. Compare alternatives only if this trial warrants it.

The API is opt-in (`DUOLINK_VOICE=1`) and separate from engine readiness
(`DUOLINK_VOICE_ENGINE_CONFIGURED=1`). The latter only enables queuing; it is NOT
evidence of a functioning or measured engine. Start `tools/run_voice_worker.py`
explicitly with the existing runtime DB, private voice directory, isolated interpreter,
local model and `--run-model`. Do not execute it without GPU approval. No server
restart or environment change has been performed for this implementation.

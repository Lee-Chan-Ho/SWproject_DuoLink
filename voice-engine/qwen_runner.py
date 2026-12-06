"""Isolated optional Qwen runner. Executed only by an explicitly started voice worker.

No imports of torch/qwen at module import time; no package installation/download.
Input is a private local request file produced by IsolatedQwenEngine.
"""
import argparse
import json
import os
from pathlib import Path
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--adapter',type=Path,help='Load a selected local V1 or V2 LoRA adapter.')
    args=parser.parse_args()
    request=json.loads(args.request.read_text(encoding='utf-8'))
    model=Path(request['model']).resolve();reference=Path(request['reference']).resolve()
    if not model.is_dir() or not reference.is_file():raise ValueError('Local model and reference required')
    if not 1<=len(request['text'])<=2000:raise ValueError('Text limit')
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
    import torch
    import soundfile as sf
    from qwen_tts import Qwen3TTSModel
    if not torch.cuda.is_available():raise RuntimeError('CUDA unavailable; CPU execution was not requested')
    torch.cuda.reset_peak_memory_stats()
    start=time.perf_counter()
    # Eager avoids assuming Windows FlashAttention installation. Compatibility
    # and memory use remain unverified until an approved actual-model trial.
    engine=Qwen3TTSModel.from_pretrained(str(model),device_map='cuda:0',dtype=torch.bfloat16,attn_implementation='eager',local_files_only=True)
    adapter_sha256 = None
    if args.adapter:
        from safetensors.torch import load_file
        from compare_v1_audio import verify_adapter
        from train_v1 import file_hash, restore_adapters
        from v1_training_smoke import add_adapters

        adapter = args.adapter.resolve(strict=True)
        verify_adapter(adapter, model, 8)
        engine.model.eval().requires_grad_(False)
        parameters = add_adapters(engine.model.talker, torch)
        restore_adapters(parameters, load_file(adapter), torch)
        adapter_sha256 = file_hash(adapter)
    torch.cuda.synchronize();loaded=time.perf_counter()
    with torch.inference_mode():
        wavs,sample_rate=engine.generate_voice_clone(text=request['text'],language='Korean',ref_audio=str(reference),
            ref_text=request['reference_text'] or None,x_vector_only_mode=not bool(request['reference_text'].strip()),max_new_tokens=1536)
    torch.cuda.synchronize();finished=time.perf_counter()
    sf.write(request['output'],wavs[0],sample_rate,subtype='PCM_16')
    duration=len(wavs[0])/sample_rate
    report={'model_id':'Qwen/Qwen3-TTS-12Hz-0.6B-Base','model_revision':'UNVERIFIED_LOCAL_SNAPSHOT',
        'load_seconds':loaded-start,'synthesis_seconds':finished-loaded,'rtf':(finished-loaded)/duration,
        'peak_vram_bytes':torch.cuda.max_memory_allocated()}
    if adapter_sha256:
        report['adapter_sha256'] = adapter_sha256
    Path(request['report']).write_text(json.dumps(report,allow_nan=False),encoding='utf-8')


if __name__=='__main__':main()

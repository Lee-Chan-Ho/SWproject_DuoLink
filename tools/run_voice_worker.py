"""Run ONE synthesis with an explicitly configured isolated local model environment.

Starting this command can consume GPU. Obtain the user's approval first.
Does not start/restart HTTP servers, install dependencies or download models.
"""
import argparse
from pathlib import Path
from runtime_paths import require_media_database
import sys
import subprocess
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.image_manager.repository import MediaRepository
from app.voice.repository import VoiceRepository
from app.voice.engine import IsolatedQwenEngine
from app.voice.worker import SynthesisWorker


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,required=True)
    parser.add_argument('--voice-directory',type=Path,required=True)
    parser.add_argument('--engine-python',type=Path,required=True)
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--run-model',action='store_true',required=True)
    parser.add_argument('--min-free-vram-mib',type=int,default=4096)
    args=parser.parse_args()
    if not args.database.is_file():parser.error('An existing runtime database is required')
    # A conservative guard, not a measured model memory requirement. Never stop
    # another program or unload its model to satisfy this check.
    if args.min_free_vram_mib<4096:parser.error('The initial trial requires at least 4096 MiB free; feasibility remains unverified')
    try:
        result=subprocess.run(['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],
            capture_output=True,text=True,check=True,timeout=10,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        free=int(result.stdout.splitlines()[0].strip())
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):parser.error('Could not establish free GPU memory; no model was started')
    if free<args.min_free_vram_mib:parser.error('Insufficient free GPU memory; no model was started')
    args.database=require_media_database(args.database)
    repository=MediaRepository(args.database)
    store=VoiceRepository(repository,args.voice_directory)
    engine=IsolatedQwenEngine(args.engine_python,ROOT/'voice-engine/qwen_runner.py',args.model)
    job=SynthesisWorker(store,engine).run_once()
    print('Processed one private synthesis job' if job else 'No eligible queued synthesis job')


if __name__=='__main__':main()

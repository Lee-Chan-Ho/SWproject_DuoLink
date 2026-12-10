"""Model seam. An optional isolated child process owns all heavy dependencies."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
import json
import os
import subprocess
import tempfile


@dataclass(frozen=True)
class SynthesisOutput:
    wav: bytes
    engine: dict


class VoiceEngine(Protocol):
    def synthesize(self,reference:Path,reference_text:str,text:str,*,timeout:float)->SynthesisOutput:...


class IsolatedQwenEngine:
    def __init__(self,python:Path,runner:Path,model:Path,*,adapter:Path|None=None):
        self.python,self.runner,self.model=map(lambda p:Path(p).resolve(),(python,runner,model))
        self.adapter=adapter.resolve() if adapter is not None else None
        if not self.python.is_file() or not self.runner.is_file() or not self.model.is_dir():
            raise ValueError('Configure an existing isolated interpreter, runner, and local model directory')
        if self.adapter is not None and not self.adapter.is_file():
            raise ValueError('Configure an existing local voice adapter')

    def synthesize(self,reference,reference_text,text,*,timeout):
        # Paths/text travel in a private request file, never shell commands or URLs.
        # Offline flags prevent implicit model downloads during a game request.
        with tempfile.TemporaryDirectory(prefix='duolink-voice-') as directory:
            target=Path(directory);request=target/'request.json';output=target/'output.wav';report=target/'report.json'
            request.write_text(json.dumps({'reference':str(reference.resolve()),'reference_text':reference_text,'text':text,
                'model':str(self.model),'output':str(output),'report':str(report)},ensure_ascii=False),encoding='utf-8')
            environment={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_HUB_DISABLE_TELEMETRY':'1'}
            command=[str(self.python),str(self.runner),'--request',str(request)]
            if self.adapter is not None:
                command.extend(('--adapter',str(self.adapter)))
            result=subprocess.run(command,
                env=environment,shell=False,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if result.returncode:raise RuntimeError('VOICE_ENGINE_FAILED')
            if not output.is_file() or output.stat().st_size>10*1024*1024:raise RuntimeError('VOICE_ENGINE_OUTPUT_INVALID')
            metadata=json.loads(report.read_text(encoding='utf-8'))
            # Only bounded, non-personal performance/model fields leave the child.
            allowed=('model_id','model_revision','adapter_sha256','load_seconds','synthesis_seconds','rtf','peak_vram_bytes')
            return SynthesisOutput(output.read_bytes(),{key:metadata[key] for key in allowed if key in metadata})

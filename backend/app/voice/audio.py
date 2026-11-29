"""Bounded PCM validation and mono/24 kHz normalization, without model dependencies."""
from array import array
from dataclasses import dataclass
import io
import math
import sys
import wave
from app.image_manager.repository import RepositoryError

MAX_BYTES=10*1024*1024


@dataclass(frozen=True)
class AudioInput:
    wav: bytes
    seconds: float
    sample_rate: int
    rms: float
    clipped_ratio: float


def normalize_reference(data: bytes, *, minimum=5.0, maximum=60.0, quality=True) -> AudioInput:
    if not 44<=len(data)<=MAX_BYTES:raise RepositoryError('VOICE_BYTES_LIMIT',422)
    try:
        with wave.open(io.BytesIO(data),'rb') as source:
            channels,rate,count=source.getnchannels(),source.getframerate(),source.getnframes()
            if source.getcomptype()!='NONE' or source.getsampwidth()!=2 or channels not in (1,2) or rate not in (16000,22050,24000,44100,48000):
                raise RepositoryError('VOICE_PCM_FORMAT_REQUIRED',422)
            seconds=count/rate
            if not minimum<=seconds<=maximum:raise RepositoryError('VOICE_DURATION_LIMIT',422)
            raw=source.readframes(count+1)
            if len(raw)!=count*channels*2:raise RepositoryError('VOICE_TRUNCATED',422)
        samples=array('h');samples.frombytes(raw)
        if sys.byteorder!='little':samples.byteswap()
    except (wave.Error,EOFError,ValueError,OverflowError):raise RepositoryError('VOICE_DECODE_FAILED',422) from None
    # Bound work using the validated header before allocating/resampling.
    mono=samples if channels==1 else array('h',(int((samples[i]+samples[i+1])/2) for i in range(0,len(samples),2)))
    rms=math.sqrt(sum((value/32768)**2 for value in mono)/len(mono))
    clipped=sum(abs(value)>=32700 for value in mono)/len(mono)
    if quality and rms<0.003:raise RepositoryError('VOICE_SILENT',422)
    if quality and clipped>0.05:raise RepositoryError('VOICE_CLIPPED',422)
    target_rate=24000
    if rate!=target_rate:
        output=array('h')
        for i in range(int(seconds*target_rate)):
            position=i*rate/target_rate;left=min(int(position),len(mono)-1);right=min(left+1,len(mono)-1)
            output.append(round(mono[left]+(mono[right]-mono[left])*(position-left)))
        mono=output
    if sys.byteorder!='little':mono.byteswap()
    target=io.BytesIO()
    with wave.open(target,'wb') as writer:
        writer.setnchannels(1);writer.setsampwidth(2);writer.setframerate(target_rate);writer.writeframes(mono.tobytes())
    return AudioInput(target.getvalue(),seconds,target_rate,rms,clipped)

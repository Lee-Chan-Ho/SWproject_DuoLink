import { useEffect, useId, useRef, useState } from 'react';
import type { FinalBackendApi, FinalVoiceSample } from '../../services/game/finalBackend';
import { useVoiceProfile } from '../../services/voice/useVoiceProfile';
import { VoiceRecordingPanel } from './VoiceRecordingPanel';

const scripts = [
  { id: 'greeting', name: '일상적인 인사', text: '안녕하세요. 오늘은 날씨가 좋아서 조금 일찍 나왔어요. 시간 괜찮으면 수업이 끝난 뒤에 같이 커피 한잔할래요?' },
  { id: 'excitement', name: '기쁜 소식', text: '와, 정말 해냈네요! 어제까지만 해도 걱정이 많았는데, 함께 준비한 일이 이렇게 잘 끝나서 정말 기뻐요.' },
  { id: 'reflection', name: '차분한 이야기', text: '잠깐 조용한 곳에 앉아 쉬어도 괜찮아요. 서두르지 말고, 마음이 편해지면 그때 천천히 이야기해 주세요.' },
] as const;

export function useFinalVoiceSamples(scope: string) {
  const greeting = useVoiceProfile(`${scope}:final-voice:${scripts[0].id}`);
  const excitement = useVoiceProfile(`${scope}:final-voice:${scripts[1].id}`);
  const reflection = useVoiceProfile(`${scope}:final-voice:${scripts[2].id}`);
  return [greeting, excitement, reflection] as const;
}

export function findFinalVoiceSample(sessionId: string, samples: ReturnType<typeof useFinalVoiceSamples>, selection: { profile_id: string; version: number } | null) {
  const index = scripts.findIndex(script => script.id === selection?.profile_id);
  const profile = samples[index]?.profile;
  if (!profile || profile.createdAt !== selection?.version) return null;
  return { profile_id: scripts[index].id, version: profile.createdAt, sessionId, blob: profile.blob, transcript: scripts[index].text };
}

type Props = {
  api: FinalBackendApi;
  sessionId: string;
  samples: ReturnType<typeof useFinalVoiceSamples>;
  active: FinalVoiceSample | null;
  onUse(sample: FinalVoiceSample | null): void;
  onClose(): void;
};

export function FinalVoiceRecording({ api, sessionId, samples, active, onUse, onClose }: Props) {
  const heading = useId(), dialog = useRef<HTMLDialogElement>(null), close = useRef<HTMLButtonElement>(null);
  const pending = useRef<AbortController | null>(null), player = useRef<HTMLAudioElement>(null);
  const [consent, setConsent] = useState(false);
  const [index, setIndex] = useState(0);
  const [recording, setRecording] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [text, setText] = useState('시간이 괜찮다면, 오늘은 같이 천천히 걸어갈래요?');
  const [result, setResult] = useState<{ sample: FinalVoiceSample; text: string; url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const source = samples[index].profile, script = scripts[index];
  const matching = result?.sample.profile_id === script.id && result.sample.version === source?.createdAt
    && result.sample.blob === source?.blob && result.text === text.trim();
  useEffect(() => {
    const element = dialog.current, previous = document.activeElement as HTMLElement | null;
    if (element?.showModal) element.showModal(); else element?.setAttribute('open', '');
    close.current?.focus();
    return () => { pending.current?.abort(); element?.close?.(); previous?.focus({ preventScroll: true }); };
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    void api.voiceAvailable(sessionId || null, abort.signal)
      .then(value => { if (!abort.signal.aborted) setAvailable(value); })
      .catch(() => { if (!abort.signal.aborted) setAvailable(false); });
    return () => abort.abort();
  }, [api, sessionId]);
  useEffect(() => {
    if (!result) return;
    return () => URL.revokeObjectURL(result.url);
  }, [result]);

  async function generate() {
    const line = text.trim();
    if (!consent || !source || !available || !line || pending.current) return;
    const sample = { profile_id: script.id, version: source.createdAt, sessionId, blob: source.blob, transcript: script.text };
    const abort = new AbortController();
    pending.current = abort;
    setResult(null); setBusy(true); setError('');
    try {
      const wav = await api.cloneVoice(sample, { preview: line }, abort.signal);
      if (!abort.signal.aborted) setResult({ sample, text: line, url: URL.createObjectURL(wav) });
    } catch (failure) {
      if (!abort.signal.aborted) setError(failure instanceof Error ? failure.message : '복제 음성을 만들지 못했어요.');
    } finally {
      pending.current = null;
      if (!abort.signal.aborted) setBusy(false);
    }
  }

  return <dialog className="voice-dialog final-voice-dialog" ref={dialog} aria-labelledby={heading}
    onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="voice-header"><h2 id={heading}>내 목소리 녹음하기</h2>
      <button type="button" className="text-button" ref={close} aria-label="녹음 창 닫기" onClick={onClose}>×</button></div>
    {!consent ? <>
      <h3>녹음 전 안내</h3>
      <p>대사를 하나 골라 읽고 저장하면 복제 음성을 만들어 볼 수 있어요. 원하는 문장을 입력해 내 목소리와 비교하고, 새로 보내는 채팅에도 적용할 수 있습니다.</p>
      <p>녹음 원본은 지금 사용하는 브라우저에 저장돼요. 미리듣기나 채팅의 복제 음성을 만들 때마다 녹음을 로컬 음성 서버로 보내고, 서버는 합성이 끝나면 임시 파일을 지워요.</p>
      <p>녹음은 클라우드에 업로드되지 않으며, 이 화면에서 대사별로 삭제할 수 있어요.</p>
      <div className="voice-actions">
        <button type="button" className="secondary-button" onClick={() => {
          const first = samples.findIndex(sample => sample.profile);
          if (first >= 0) setIndex(first);
          setConsent(true);
        }}>본인 음성 녹음·로컬 처리에 동의하고 계속</button>
        <button type="button" className="secondary-button final-voice-consent-close" onClick={onClose}>닫기</button>
      </div>
      {active && <button type="button" className="text-button" onClick={() => onUse(null)}>채팅에서 복제 음성 끄기</button>}
    </> : <>
      <ol className="final-voice-scripts" aria-label="녹음 대사">
        {scripts.map((item, i) => <li key={item.id}>
          <button type="button" className="secondary-button" aria-pressed={index === i} disabled={recording || busy || samples.some(sample => sample.busy)}
            onClick={() => { setIndex(i); setResult(null); setError(''); }}>
            <span>{i + 1}. {item.name}</span>{' '}<span>{samples[i].busy ? '확인 중' : samples[i].profile ? '녹음 완료' : '미녹음'}</span>
          </button>
        </li>)}
      </ol>
      <fieldset disabled={busy} className="final-voice-capture">
        <VoiceRecordingPanel key={script.id} profile={samples[index]} script={script.text} onCaptureChange={value => {
          if (value) player.current?.pause();
          setRecording(value);
        }} />
      </fieldset>
      <section className="final-voice-preview" aria-label="복제 음성 미리듣기">
        <h3>복제 음성 미리듣기</h3>
        <label>듣고 싶은 문장<input maxLength={160} value={text} disabled={busy} onChange={event => setText(event.target.value)} /></label>
        <div className="voice-actions">
          <button type="button" className="secondary-button" disabled={!available || !source || busy || recording || samples[index].busy || !text.trim()}
            onClick={() => void generate()}>{busy ? '복제 음성 생성 중…' : '이 문장으로 복제 음성 만들기'}</button>
          <button type="button" className="secondary-button" disabled={!matching || busy || recording} onClick={() => {
            void player.current?.play().catch(() => setError('복제 음성을 재생하지 못했어요. 다시 눌러 주세요.'));
          }}>미리듣기</button>
        </div>
        {matching && result && <>
          <p role="status">복제 음성을 만들었어요.</p>
          <audio ref={player} src={result.url} preload="none" />
          <button type="button" className="secondary-button" disabled={recording || busy || active?.blob === result.sample.blob}
            onClick={() => onUse(result.sample)}>내 채팅에 이 목소리 사용하기</button>
        </>}
        {active && <div><p role="status">복제 목소리를 선택했어요. 음성 설정에서 플레이어 음성을 켜고 마스터·플레이어 음량을 조절할 수 있어요.</p>
          <button type="button" className="text-button" onClick={() => onUse(null)}>채팅에서 복제 음성 끄기</button></div>}
        {available === false && <p role="status">로컬 음성 모델 연결을 확인하지 못했어요. 녹음과 저장은 계속할 수 있습니다.</p>}
        {error && <p role="alert">{error}</p>}
      </section>
      <p className="voice-description"><strong>녹음 팁</strong> 조용한 곳에서 평소처럼 읽어 보세요. 서로 다른 말투를 여럿 녹음하면 더 자연스럽게 들리는 샘플을 고를 수 있어요. 복제에는 선택한 녹음 한 개를 사용합니다.</p>
    </>}
  </dialog>;
}

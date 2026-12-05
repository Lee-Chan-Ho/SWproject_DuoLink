import { useEffect, useRef, useState } from 'react';
import { MAX_RECORDING_BYTES, MAX_RECORDING_SECONDS, MIN_RECORDING_SECONDS } from '../../services/voice/voiceProfile';
import type { VoiceProfileControls } from '../../services/voice/useVoiceProfile';

type Capture = { recorder: MediaRecorder; stream: MediaStream; started: number; chunks: Blob[]; bytes: number; invalid: boolean };
export function VoiceRecordingPanel({ profile, onBack, onCaptureChange, script }: { profile: VoiceProfileControls; onBack?(): void; onCaptureChange(active: boolean): void; script?: string }) {
  const [consent, setConsent] = useState(Boolean(profile.profile)), [phase, setPhase] = useState<'idle' | 'permission' | 'recording' | 'stopping'>('idle');
  const [draft, setDraft] = useState<{ blob: Blob; duration: number } | null>(null), [url, setUrl] = useState('');
  const [elapsed, setElapsed] = useState(0), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const capture = useRef<Capture | null>(null), generation = useRef(0), audio = useRef<HTMLAudioElement>(null);
  const timers = useRef<{ tick?: ReturnType<typeof setInterval>; stop?: ReturnType<typeof setTimeout> }>({});
  const captureChange = useRef(onCaptureChange); captureChange.current = onCaptureChange;
  const active = phase !== 'idle', canRecord = Boolean(script) || consent;
  useEffect(() => { if (profile.profile) setConsent(true); }, [profile.profile?.createdAt]);
  const clearTimers = () => { clearInterval(timers.current.tick); clearTimeout(timers.current.stop); timers.current = {}; };
  function cancel() {
    generation.current++; clearTimers();
    const current = capture.current; capture.current = null;
    if (current) {
      current.recorder.onstop = current.recorder.ondataavailable = current.recorder.onerror = null;
      try { if (current.recorder.state !== 'inactive') current.recorder.stop(); } catch { /* Closing tracks is authoritative even after a recorder failure. */ } finally { current.stream.getTracks().forEach(track => track.stop()); }
    }
    captureChange.current(false); setPhase('idle');
  }
  useEffect(() => () => { generation.current++; clearTimers(); const current = capture.current; capture.current = null;
    if (current) { current.recorder.onstop = current.recorder.ondataavailable = current.recorder.onerror = null;
      try { if (current.recorder.state !== 'inactive') current.recorder.stop(); } catch { /* Always release the microphone. */ } finally { current.stream.getTracks().forEach(track => track.stop()); } }
    captureChange.current(false);
  }, []);
  const preview = draft?.blob ?? profile.profile?.blob;
  useEffect(() => {
    if (!preview) { setUrl(''); return; }
    const next = URL.createObjectURL(preview); setUrl(next);
    return () => { audio.current?.pause(); URL.revokeObjectURL(next); };
  }, [preview]);
  function stop() { const current = capture.current; if (current?.recorder.state === 'recording') {
    try { setPhase('stopping'); current.recorder.stop(); }
    catch { cancel(); setError('녹음을 중지하지 못해 마이크 연결을 해제했습니다. 다시 녹음해 주세요.'); }
  } }
  useEffect(() => {
    const hidden = () => { if (document.visibilityState === 'hidden') { if (capture.current) stop(); else if (phase === 'permission') cancel(); } };
    document.addEventListener('visibilitychange', hidden); return () => document.removeEventListener('visibilitychange', hidden);
  }, [phase]);
  async function start() {
    if (!canRecord || active || profile.busy) return;
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { setError('이 브라우저에서 녹음을 사용할 수 없습니다. 마이크 지원 환경에서 다시 열어 주세요.'); return; }
    const revision = ++generation.current;
    audio.current?.pause(); setError(''); setNotice(''); setElapsed(0); setPhase('permission'); captureChange.current(true);
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true }, video: false });
      if (revision !== generation.current) { stream.getTracks().forEach(track => track.stop()); return; }
      const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4'].find(type => typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(type));
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const current: Capture = { recorder, stream, started: Date.now(), chunks: [], bytes: 0, invalid: false }; capture.current = current;
      recorder.ondataavailable = event => {
        if (revision !== generation.current || !event.data.size) return;
        current.bytes += event.data.size;
        if (current.bytes > MAX_RECORDING_BYTES) { current.invalid = true; setError('녹음 용량이 10MB를 넘어 중지했습니다. 더 짧게 녹음해 주세요.'); stop(); }
        else current.chunks.push(event.data);
      };
      recorder.onerror = () => { if (revision === generation.current) { setError('마이크 녹음에 실패했습니다. 장치를 확인하고 다시 시도해 주세요.'); cancel(); } };
      recorder.onstop = () => {
        clearTimers(); current.stream.getTracks().forEach(track => track.stop());
        if (revision !== generation.current) return;
        capture.current = null; captureChange.current(false); setPhase('idle');
        const duration = (Date.now() - current.started) / 1000, blob = new Blob(current.chunks, { type: recorder.mimeType || 'audio/webm' });
        if (current.invalid) return;
        if (duration < MIN_RECORDING_SECONDS || duration > MAX_RECORDING_SECONDS + 1 || !blob.size) { setError('5~60초 분량으로 다시 녹음해 주세요.'); return; }
        setDraft({ blob, duration }); setNotice('녹음이 끝났습니다. 미리듣기 후 샘플을 저장해 주세요.');
      };
      recorder.start(250); setPhase('recording');
      timers.current.tick = setInterval(() => setElapsed(Math.min(MAX_RECORDING_SECONDS, Math.floor((Date.now() - current.started) / 1000))), 250);
      timers.current.stop = setTimeout(stop, MAX_RECORDING_SECONDS * 1000);
    } catch (failure) {
      stream?.getTracks().forEach(track => track.stop());
      if (revision !== generation.current) return;
      cancel(); setError((failure as DOMException).name === 'NotAllowedError' ? '마이크 접근이 허용되지 않았습니다. 브라우저의 마이크 권한을 확인해 주세요.' : '마이크를 시작하지 못했습니다. 장치 연결과 사용 중인 앱을 확인해 주세요.');
    }
  }
  async function remove() { cancel(); setDraft(null); setNotice(''); if (await profile.remove()) setNotice('저장된 녹음과 내 음성 사용 요청을 삭제했습니다.'); }
  return <section className="voice-recording" aria-label="내 음성 녹음">
    {!script && <><button type="button" className="text-button" onClick={onBack}>음성 설정으로 돌아가기</button>
    <h3>녹음 샘플 준비</h3><p>샘플은 이 브라우저의 현재 계정에만 저장됩니다. 서버로 전송하지 않습니다.</p>
    <p className="voice-engine-note">음성 클로닝 엔진 연결 준비 중 · 녹음·미리듣기·사용 요청만 제공하며, 채팅은 기본 TTS 설정을 따릅니다.</p>
    <label className="voice-consent"><input type="checkbox" checked={consent} disabled={profile.busy} onChange={event => {
      setConsent(event.target.checked); if (!event.target.checked) { cancel(); setDraft(null); setNotice(''); if (profile.profile) void remove(); }
    }} />본인 음성이거나 사용 허가를 받은 음성임을 확인하고, 녹음 및 로컬 저장에 동의합니다.</label></>}
    <p className="voice-script">“{script ?? '안녕하세요. 오늘은 새로운 이야기를 시작하려고 합니다. 기쁜 순간도, 조용히 생각하는 순간도 자연스럽게 이야기해 볼게요.'}”</p>
    <p>조용한 곳에서 5~60초 동안 말해 주세요. 화면을 떠나거나 닫으면 마이크를 중지합니다.</p>
    <div className="voice-actions"><button type="button" className="secondary-button" disabled={!canRecord || active || profile.busy} onClick={() => void start()}>녹음 시작</button>
      <button type="button" className="secondary-button" disabled={phase !== 'recording'} onClick={stop}>녹음 중지</button>
      {phase === 'permission' && <button type="button" className="text-button" onClick={cancel}>마이크 요청 취소</button>}</div>
    {active && <p role="status">{phase === 'permission' ? '마이크 접근을 기다리고 있습니다…' : phase === 'stopping' ? '녹음을 정리하고 있습니다…' : `녹음 중 ${elapsed}초 / 60초`}</p>}
    {url && <div className="voice-sample"><audio ref={audio} controls={!active} src={url} aria-label="녹음 미리듣기" onPlay={() => captureChange.current(true)} onPause={() => captureChange.current(false)} onEnded={() => captureChange.current(false)} onError={() => { captureChange.current(false); setError('이 녹음을 재생하지 못했습니다. 다시 녹음해 주세요.'); }} />
      <p>{draft ? '저장 전 녹음' : '저장된 녹음'} · {Math.round(draft?.duration ?? profile.profile?.duration ?? 0)}초</p>
      {draft && <button type="button" className="secondary-button" disabled={!canRecord || active || profile.busy} onClick={async () => {
        if (await profile.save(draft.blob, draft.duration)) { setDraft(null); setNotice(script ? '녹음 샘플을 저장했습니다.' : '이 계정의 녹음 샘플을 저장했습니다. 채팅의 내 음성 사용 요청을 켤 수 있습니다.'); }
      }}>녹음 샘플 저장</button>}
      <button type="button" className="text-button" disabled={profile.busy || active} onClick={() => void remove()}>녹음 삭제</button>
    </div>}
    {!url && profile.error && <button type="button" className="text-button" disabled={profile.busy} onClick={() => void remove()}>저장된 녹음 삭제 다시 시도</button>}
    {(error || profile.error) && <p role="alert" className="notice">{error || profile.error}</p>}{notice && <p role="status">{notice}</p>}
  </section>;
}

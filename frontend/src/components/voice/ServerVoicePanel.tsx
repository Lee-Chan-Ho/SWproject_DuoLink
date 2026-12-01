import { useState } from 'react';
import type { VoiceProfileControls } from '../../services/voice/useVoiceProfile';
import type { ServerVoiceControls } from '../../services/voice/useServerVoice';

export function ServerVoicePanel({ local, server }: { local: VoiceProfileControls; server: ServerVoiceControls }) {
  const [consent, setConsent] = useState(false), [text, setText] = useState('');
  return <section className="voice-profile-settings" aria-labelledby="server-voice-heading">
    <h3 id="server-voice-heading">서버 음성 등록</h3>
    <p>녹음은 자동 전송하지 않습니다. 아래 동의 후 등록하면 현재 계정의 비공개 서버 저장소에 음성과 참조 문장을 보관하고, 내 대사 합성에 사용합니다. 서버 음성 삭제 시 관련 합성 결과도 삭제합니다.</p>
    <label><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} disabled={server.busy} />내 음성의 서버 저장과 음성 합성 이용에 동의합니다.</label>
    <label>녹음에서 읽은 문장 (선택)<textarea value={text} onChange={event => setText(event.target.value)} maxLength={2000} disabled={server.busy} /></label>
    <p className="voice-description">문장을 비우면 화자 특징만 사용하는 후보 방식으로 요청합니다. 실제 음질은 모델 시험 후 확인합니다.</p>
    <div className="voice-actions"><button type="button" className="secondary-button" disabled={!consent || !local.profile || local.busy || server.busy}
      onClick={() => { if (consent && local.profile) void server.register(local.profile, text); }}>{server.busy ? '서버 처리 중…' : '동의 후 현재 녹음 등록'}</button>
      <button type="button" className="text-button" disabled={!server.profile || server.busy} onClick={() => void server.remove()}>서버 음성·합성 결과 삭제</button></div>
    <p role="status">{server.profile ? '등록된 서버 프로필 v' + server.profile.version : '등록된 서버 음성이 없습니다.'} {server.engineConfigured ? '합성 요청 경로가 설정되어 있습니다. 실제 모델 검증은 별도입니다.' : '합성 엔진은 아직 연결되지 않았습니다.'}</p>
    {server.error && <p role="alert" className="notice">{server.error}</p>}
  </section>;
}

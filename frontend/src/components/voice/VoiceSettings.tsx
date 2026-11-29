import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { VoicePreferencesStore, type VoicePreferences } from '../../state/voicePreferences';
import { TtsController } from '../../services/voice/TtsController';
import type { VoiceProfileControls } from '../../services/voice/useVoiceProfile';
import { VoiceRecordingPanel } from './VoiceRecordingPanel';
import { ServerVoicePanel } from './ServerVoicePanel';
import type { ServerVoiceControls } from '../../services/voice/useServerVoice';

export function VoiceSettings({ preferences, controller, onClose, profile, serverVoice }: { preferences: VoicePreferencesStore; controller: TtsController; onClose(): void; profile?: VoiceProfileControls; serverVoice?: ServerVoiceControls }) {
  const [view, setView] = useState<'settings' | 'recording'>('settings');
  const settings = useSyncExternalStore(preferences.subscribe, preferences.getSnapshot);
  const voice = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  const dialog = useRef<HTMLDialogElement>(null), close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null, element = dialog.current;
    if (element?.showModal) element.showModal(); else element?.setAttribute('open', ''); close.current?.focus();
    return () => { element?.close?.(); previous?.focus({ preventScroll: true }); };
  }, []);
  useEffect(() => { if (dialog.current) dialog.current.scrollTop = 0; close.current?.focus(); }, [view]);
  const controls: [keyof VoicePreferences, string][] = [['master_enabled','전체 음성'],['player_enabled','플레이어 음성'],['npc_enabled','NPC 음성']];
  return <dialog className="voice-dialog" ref={dialog} aria-labelledby="voice-heading" onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="voice-header"><h2 id="voice-heading">{view === 'recording' ? '내 음성 녹음' : '음성 설정'}</h2><button className="text-button" ref={close} onClick={onClose} aria-label="음성 설정 닫기">닫기 ×</button></div>
    {view === 'recording' && profile ? <VoiceRecordingPanel profile={profile} onBack={() => setView('settings')} onCaptureChange={controller.setSuspended} /> : <>
    <p>전체 음성과 화자별 설정을 함께 켜면 새로 확정된 대사를 읽습니다. 전체 음성을 꺼도 화자별 설정은 유지됩니다.</p>
    <div className="voice-switches">{controls.map(([key,label]) => <label key={key}><span>{label}</span><input type="checkbox" checked={settings[key]} onChange={event => preferences.set(key,event.target.checked)} /></label>)}</div>
    <p className="voice-description">기기에 설치된 한국어 음성을 사용합니다. 이어하기·LOG의 과거 대사는 자동 재생하지 않습니다.</p>
    <p role="status">{voice.voiceName ? '선택된 한국어 음성: ' + voice.voiceName : '사용 가능한 한국어 음성을 확인해 주세요.'}</p>
    {voice.notice && <p role="alert" className="notice">{voice.notice}</p>}
    {preferences.notice && <p role="alert" className="notice">{preferences.notice}</p>}
    <div className="voice-actions"><button className="secondary-button" onClick={controller.stop}>모든 음성 중지</button><button className="secondary-button" onClick={controller.preview}>한국어 미리듣기</button><button className="text-button" onClick={controller.refreshVoices}>음성 다시 확인</button></div>
    <p className="voice-description">음성이 재생되지 않아도 텍스트 대화는 계속할 수 있습니다.</p>
    {profile && <section className="voice-profile-settings"><h3>내 음성</h3><p>{profile.profile ? '녹음 샘플이 저장되어 있습니다.' : '먼저 내 목소리를 녹음해 샘플을 준비하세요.'}</p>
      <button type="button" className="secondary-button" onClick={() => setView('recording')}>내 음성 녹음·관리</button>
      <p className="voice-engine-note">내 음성은 서버 등록과 엔진 준비 이후 플레이어 대사에 적용합니다. 준비 전이나 합성 실패 시 기본 TTS 설정을 따릅니다.</p></section>}
    {profile && serverVoice?.available && <ServerVoicePanel local={profile} server={serverVoice} />}
    </>}
  </dialog>;
}

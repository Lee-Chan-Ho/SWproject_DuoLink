import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react';
import { VoicePreferencesStore } from '../../state/voicePreferences';
import { TtsController } from '../../services/voice/TtsController';
import type { VoiceProfileControls } from '../../services/voice/useVoiceProfile';
import { LineIcon } from '../LineIcon';
import { VoiceRecordingPanel } from './VoiceRecordingPanel';
import { ServerVoicePanel } from './ServerVoicePanel';
import type { ServerVoiceControls } from '../../services/voice/useServerVoice';

const controls = [
  { enabled:'player_enabled', volume:'player_volume', label:'플레이어', model:'player' },
  { enabled:'npc_enabled', volume:'npc_volume', label:'NPC', model:'npc' },
] as const;
type VoiceModel = { name: string | null; refreshing: boolean; refresh(): void };
type VoiceModels = { player: VoiceModel; npc: VoiceModel };

function VolumeSlider({label, value, onChange}: {label:string; value:number; onChange(value:number):void}) {
  return <label className="voice-volume">
    <span>{label}</span><span aria-hidden="true">{value}%</span>
    <input type="range" aria-label={label} aria-valuetext={`${value}%`} min={0} max={100} step={1}
      value={value} onChange={event => onChange(event.currentTarget.valueAsNumber)} />
  </label>;
}

export function VoiceToggles({ preferences, models, playerAction, npcAction }: { preferences: VoicePreferencesStore; models?: VoiceModels; playerAction?: ReactNode; npcAction?: ReactNode }) {
  const settings = useSyncExternalStore(preferences.subscribe, preferences.getSnapshot);
  return <div className="voice-switches">
    <VolumeSlider label="마스터 음량" value={settings.master_volume} onChange={value=>preferences.set('master_volume',value)} />
   {controls.map(({enabled,volume,label,model:voiceRole}) => {
    const model = models?.[voiceRole];
    return <div key={enabled}>
      <label><span>{label} 음성</span><input type="checkbox" checked={settings[enabled]} onChange={event => preferences.set(enabled,event.target.checked)} /></label>
      <VolumeSlider label={`${label} 음량`} value={settings[volume]} onChange={value=>preferences.set(volume,value)} />
      {model && <div className="voice-selection" aria-busy={model.refreshing}>
        <p role="status">{model.name ? '선택된 한국어 음성: ' + model.name : '사용 가능한 한국어 음성을 확인해 주세요.'}</p>
        <button type="button" className="text-button voice-refresh" aria-label={`${label} 음성 모델 새로고침`}
          title={`${label} 음성 모델 새로고침`} disabled={model.refreshing} onClick={model.refresh}><LineIcon name="refresh" /></button>
      </div>}
      {voiceRole === 'player' ? playerAction : npcAction}
    </div>;
  })}</div>;
}

export function VoiceSettings({ preferences, controller, onClose, profile, serverVoice, models, playerAction }: { preferences: VoicePreferencesStore; controller: TtsController; onClose?(): void; profile?: VoiceProfileControls; serverVoice?: ServerVoiceControls; models?: VoiceModels; playerAction?: ReactNode }) {
  const [view, setView] = useState<'settings' | 'recording'>('settings');
  const voice = useSyncExternalStore(controller.subscribe, controller.getSnapshot);
  const dialog = useRef<HTMLDialogElement>(null), close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null, element = dialog.current;
    if (!element) return;
    if (element.showModal) element.showModal(); else element.setAttribute('open', ''); close.current?.focus();
    return () => { element.close?.(); previous?.focus({ preventScroll: true }); };
  }, []);
  useEffect(() => { if (dialog.current) dialog.current.scrollTop = 0; close.current?.focus(); }, [view]);
  const heading = view === 'recording' ? '내 음성 녹음' : '음성 설정';
  const content = view === 'recording' && profile ? <VoiceRecordingPanel profile={profile} onBack={() => setView('settings')} onCaptureChange={controller.setSuspended} /> : <>
    <VoiceToggles preferences={preferences} models={models} playerAction={playerAction}
      npcAction={models && <button type="button" className="secondary-button" disabled={models.npc.refreshing} onClick={controller.previewNpc}>NPC 음성 미리듣기</button>} />
    <p className="voice-description">{models ? '복제 음성을 사용할 수 없으면 기본 한국어 음성으로 재생합니다.' : '기기에 설치된 한국어 음성을 사용합니다.'} 이어하기·LOG의 과거 대사는 자동 재생하지 않습니다.</p>
    {!models && <div className="voice-selection">
      <p role="status">{voice.voiceName ? '선택된 한국어 음성: ' + voice.voiceName : '사용 가능한 한국어 음성을 확인해 주세요.'}</p>
      <button type="button" className="text-button voice-refresh" aria-label="한국어 음성 목록 새로고침"
        title="한국어 음성 목록 새로고침" onClick={controller.refreshVoices}><LineIcon name="refresh" /></button>
    </div>}
    {voice.notice && <p role="alert" className="notice">{voice.notice}</p>}
    {preferences.notice && <p role="alert" className="notice">{preferences.notice}</p>}
    <div className="voice-actions">
      {!models && <button type="button" className="secondary-button" onClick={controller.preview}>한국어 미리듣기</button>}
      <button type="button" className="secondary-button" onClick={controller.stop} disabled={!voice.playing}>모든 음성 중지</button>
    </div>
    <p className="voice-description">음성이 재생되지 않아도 텍스트 대화는 계속할 수 있습니다.</p>
    {profile && <section className="voice-profile-settings"><h3>내 음성</h3><p>{profile.profile ? '녹음 샘플이 저장되어 있습니다.' : '먼저 내 목소리를 녹음해 샘플을 준비하세요.'}</p>
      <button type="button" className="secondary-button" onClick={() => setView('recording')}>내 음성 녹음·관리</button>
      <p className="voice-engine-note">내 음성은 서버 등록과 엔진 준비 이후 플레이어 대사에 적용합니다. 준비 전이나 합성 실패 시 기본 TTS 설정을 따릅니다.</p></section>}
    {profile && serverVoice?.available && <ServerVoicePanel local={profile} server={serverVoice} />}
    </>;
  if (!onClose) return <main className="account-page account-voice" aria-labelledby="voice-heading">
    <h1 id="voice-heading">{heading}</h1><section>{content}</section>
  </main>;
  return <dialog className="voice-dialog" ref={dialog} aria-labelledby="voice-heading" onCancel={event => { event.preventDefault(); onClose(); }}>
    <div className="voice-header"><h2 id="voice-heading">{heading}</h2><button className="text-button" ref={close} onClick={onClose} aria-label="음성 설정 닫기">닫기 ×</button></div>
    {content}
  </dialog>;
}

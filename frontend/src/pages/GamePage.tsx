import { BackendGamePage } from './BackendGamePage';
import { useState, useSyncExternalStore } from 'react';
import type { GameApi } from '../services/game/api';
import { GameStore } from '../state/gameStore';
import { ChatInput } from '../components/chat/ChatInput';
import { SceneArtwork } from '../components/scene/SceneArtwork';
import { LineIcon } from '../components/LineIcon';
import { LogDialog } from '../components/chat/LogDialog';
import { SceneView } from '../components/scene/SceneView';
import { developmentSceneAssets, developmentScope } from '../services/media/sceneCatalog';
import { useGameVoice } from '../services/voice/useGameVoice';
import { VoiceSettings } from '../components/voice/VoiceSettings';
import type { SceneMediaSource } from '../services/media/sceneMedia';
import { useSceneMedia } from '../services/media/useSceneMedia';
import { useVoiceProfile } from '../services/voice/useVoiceProfile';
import { useServerVoice } from '../services/voice/useServerVoice';
import type { VoiceClient } from '../services/voice/serverVoice';

function LegacyGamePage({ store, mode, voiceStorage, media, voiceProfileKey = 'guest', voiceClient }: { store: GameStore; mode: GameApi['mode']; voiceStorage?: Storage; media?: SceneMediaSource; voiceProfileKey?: string; voiceClient?: VoiceClient }) {
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot);
  const [logSession, setLogSession] = useState<string | null>(null);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const profile = useVoiceProfile(voiceProfileKey);
  const serverVoice = useServerVoice(voiceClient);
  const cloneEnabled = Boolean(profile.profile?.useRequested && !profile.busy && serverVoice.profile?.sample_id === 'local_' + profile.profile?.createdAt && serverVoice.engineConfigured && !serverVoice.blocked && !serverVoice.busy);
  const voice = useGameVoice(store, voiceStorage, voiceClient, serverVoice.profile, cloneEnabled);
  const [profileError, setProfileError] = useState('');
  const sceneMedia = useSceneMedia(media, state.snapshot, mode === 'http' ? store.refreshPresentation : undefined);
  const fallbackCatalog = mode === 'http' ? undefined : { assets: developmentSceneAssets, scope: developmentScope };
  const busy = ['creating', 'resuming', 'sending', 'checking', 'pending'].includes(state.phase);
  const sceneTheme = state.snapshot?.scene.location_id === 'campus_courtyard' ? 'school'
    : state.snapshot?.scene.location_id === 'office_open_plan' ? 'office' : undefined;
  return <div className={'app-shell ' + (state.snapshot ? 'is-playing' : 'is-welcome')} data-scene-theme={sceneTheme}>
    <header className="app-header"><button className="wordmark" onClick={store.reset} aria-label="처음 화면으로"><span className="brand-symbol" aria-hidden="true"><i /><i /></span><span className="brand-name">DUOLINK<small>INTERACTIVE CINEMA</small></span></button>
      <div className="header-right">{mode !== 'http' && <span className="mock-badge">{mode === 'ollama' ? 'Ollama 로컬 AI' : '테스트 대사 모드'}</span>}
        {state.snapshot ? <button className="text-button back-button" onClick={store.reset}><LineIcon name="back" />처음으로</button> : <><button className="text-button" aria-label="음성 설정" onClick={() => setVoiceOpen(true)}>설정</button><span className="header-edition">A STORY BETWEEN TWO</span></>}</div></header>
    {!state.snapshot ? <main className="welcome">
      <section className="welcome-copy"><p className="eyebrow"><span />YOUR WORDS. OUR NEXT SCENE.</p>
        <h1>당신의 말이,<br />우리의 <em>장면</em>이 된다.</h1>
        <p className="intro">스쳐 갈 인연도, 오래 남을 순간도.<br />정해진 선택지 없이 당신의 대화로 이어지는 이야기.</p>
        <div className="welcome-actions"><button className="primary-button" disabled={busy} onClick={() => void store.start()}>
          <LineIcon name="play" />{state.phase === 'creating' ? '이야기를 열고 있어요…' : state.phase === 'failed' && state.resumeState === 'none' ? '새 게임 다시 확인' : '새로운 이야기 시작'}<LineIcon name="arrow" /></button>
          <button className="text-button" disabled={busy || state.resumeState === 'none'} onClick={() => void store.resume()}>{state.phase === 'resuming' ? '이야기를 불러오고 있어요…' : state.resumeState === 'error' ? '이어하기 다시 확인' : '이어하기'}</button></div>
        {state.resumeState === 'none' && <p className="resume-help">아직 저장된 이야기가 없어요.</p>}
        {state.notice && <p className="notice" role="alert">{state.notice}</p>}
        <div className="welcome-note"><span>REALISTIC ROMANCE</span><i /><span>FREE-FORM DIALOGUE</span></div>
      </section>
      <div className="welcome-art"><SceneArtwork /><div className="cover-shade" /><div className="cover-topline"><span>DUOLINK / SCENE STUDY</span><span>01</span></div>
        <div className="cover-copy"><span className="cover-kicker">어느 평범한 오후</span><p>아무 일도 없던 하루에,<br />네가 들어왔다.</p><span className="cover-meta">공간과 대화가 이어지는, 우리만의 이야기</span></div>
        <div className="cover-bottomline"><span>시각 콘셉트 · 실제 장면 연결 전</span><span aria-hidden="true">↗</span></div>
      </div></main> : <main className="game-layout">
        <section className="scene-stage" aria-label="현재 장면">
          <SceneView scene={state.snapshot.scene} composition={state.snapshot.composition}
            assets={media ? sceneMedia.catalog?.assets ?? [] : mode === 'http' ? [] : developmentSceneAssets}
            scope={sceneMedia.catalog?.scope ?? developmentScope} resolveImage={media?.resolve}
            fallbackCatalog={media ? fallbackCatalog : undefined} /><div className="stage-shade" />
          <div className="scene-heading"><span className="scene-dot" /><span>{state.snapshot.scene.location_id === 'campus_courtyard' ? '캠퍼스의 오후' : state.snapshot.scene.location_id === 'office_open_plan' ? '사무실의 오후' : '우리의 이야기'}</span><span className="scene-label">NOW PLAYING</span></div>
          <div className="scene-tools"><button className="icon-button" aria-label="대화 기록" title="대화 기록" onClick={() => setLogSession(state.snapshot!.session_id)}><LineIcon name="message" /></button><button className="icon-button" aria-label="음성 설정" title="전체·플레이어·NPC 음성 설정" onClick={() => setVoiceOpen(true)}><LineIcon name="sound" /></button></div>
        <section className="conversation" aria-label="현재 대화">
          <div className="dialogue-heading"><span className="eyebrow"><span />DIALOGUE</span><span className="conversation-status" role="status" aria-live="polite">
            {state.phase === 'sending' ? (mode === 'ollama' ? '로컬 AI가 답변을 만들고 있어요…' : '대사를 전달하고 있어요…') : state.phase === 'checking' ? '처리 결과를 확인하고 있어요…'
              : state.phase === 'pending' ? '답변을 기다리고 있어요…' : state.phase === 'uncertain' ? '처리 결과 확인 필요' : '당신의 이야기를 들려주세요.'}</span></div>
          <div className="dialogue-card" aria-live="polite" aria-relevant="additions text">
            {state.snapshot.messages.map(message => <div className={'message message-' + message.speaker.toLowerCase()} key={message.message_id}>
              <span className="speaker">{message.speaker === 'PLAYER' ? '나' : '캐릭터'}</span><p>{message.content}</p></div>)}
          </div>
          {state.pending && <p className="pending-label">{mode === 'ollama' ? '로컬 AI의 답변을 기다리고 있습니다. 첫 응답은 AI 준비 시간이 필요할 수 있어요. 입력은 그대로 보관됩니다.' : '보낸 대사의 처리 여부를 확인하고 있습니다. 입력은 그대로 보관됩니다.'}</p>}
          {state.notice && <div className="notice" role="alert">{state.notice}</div>}
          {sceneMedia.error && <p className="notice" role="alert">{sceneMedia.error}</p>}
          {voice.state.notice && <p className="voice-inline-notice" role="status">{voice.state.notice}</p>}
          <div className="clone-chat-control"><label><span>내 음성 사용 요청</span><input type="checkbox" role="switch" checked={Boolean(profile.profile?.useRequested)} disabled={!profile.profile || profile.busy}
            aria-describedby="clone-chat-hint" onChange={async event => { setProfileError(''); if (!await profile.requestUse(event.target.checked)) setProfileError('내 음성 설정을 저장하지 못했습니다. 설정에서 녹음 상태를 확인해 주세요.'); }} /></label>
            <span id="clone-chat-hint">{profile.busy ? '음성 설정 저장·확인 중…' : !profile.profile ? '설정에서 녹음 후 켤 수 있습니다.' : cloneEnabled ? '사용 요청 ON · 내 등록 음성 합성 시도, 실패 시 기본 TTS' : profile.profile.useRequested ? '사용 요청 ON · 서버 등록·엔진 준비 전에는 기본 TTS 설정을 따릅니다.' : '사용 요청 OFF · 기본 TTS 설정을 따릅니다.'}</span>
          </div>{profileError && <p role="alert" className="notice">{profileError}</p>}
          <div className="recovery-actions">
            {media && <button className="secondary-button" disabled={sceneMedia.loading} onClick={sceneMedia.refresh}>{sceneMedia.loading ? '이미지 확인 중…' : '장면 이미지 다시 확인'}</button>}
            {['pending', 'uncertain'].includes(state.phase) && <button className="secondary-button" onClick={() => void store.checkResult()}>처리 결과 확인</button>}
            {state.phase === 'uncertain' && state.pending?.mayReplay && <button className="secondary-button" onClick={() => void store.replaySameRequest()}>동일 요청 다시 확인</button>}
            {state.phase === 'conflict' && <button className="secondary-button" onClick={() => void store.refreshSession()}>최신 상태 확인</button>}
          </div>
          <ChatInput value={state.draft} locked={!!state.pending || busy || state.phase === 'conflict'} onChange={store.setDraft} onSubmit={() => void store.submit()} />
        </section>
        <div className="scene-caption">DUOLINK <span>/</span> A MOMENT BETWEEN US</div>
        </section>
      </main>}
    {state.saveNotice && <p className="save-notice" role="alert">{state.saveNotice}</p>}
    {logSession && state.snapshot?.session_id === logSession && <LogDialog store={store} sessionId={logSession} onClose={() => setLogSession(null)} />}
    {voiceOpen && <VoiceSettings preferences={voice.preferences} controller={voice.controller} profile={profile} serverVoice={serverVoice} onClose={() => setVoiceOpen(false)} />}
    <footer>{mode === 'ollama' ? 'Ollama가 실제로 답합니다. 진행·장면은 테스트용이며, 마지막 대화는 이 브라우저에 저장됩니다.' : mode === 'mock' ? '테스트 대사·임시 장면을 사용하며, 마지막 대화는 이 브라우저에 저장됩니다.' : 'DUOLINK · YOUR WORDS, OUR STORY'}</footer>
  </div>;
}

export function GamePage(props: Parameters<typeof LegacyGamePage>[0]) {
  return props.mode === 'backend' ? <BackendGamePage store={props.store} /> : <LegacyGamePage {...props} />;
}

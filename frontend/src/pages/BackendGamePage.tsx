import { useState, useSyncExternalStore } from 'react';
import { GameStore } from '../state/gameStore';
import { ChatInput } from '../components/chat/ChatInput';
import { LogDialog } from '../components/chat/LogDialog';

// director_demo v2 labels are presentation only; story/ending authority stays with the server.
const locations: Record<string, string> = { location_01: '도서관', location_02: '카페', location_03: '캠퍼스' };
const endings = { NORMAL: '노말 엔딩', BAD: '배드 엔딩', HAPPY: '해피 엔딩' };
export function BackendGamePage({ store }: { store: GameStore }) {
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot);
  const [logSession, setLogSession] = useState<string | null>(null);
  const snapshot = state.snapshot, actual = snapshot?.backend;
  const ending = actual?.story.ending_id;
  const busy = ['creating', 'resuming', 'sending', 'checking', 'pending'].includes(state.phase);
  const lastTurn = snapshot?.messages.at(-1)?.turn_id;
  const currentMessages = snapshot?.messages.filter(m => m.turn_id === lastTurn) ?? [];
  return <div className={'app-shell backend-game ' + (snapshot ? 'is-playing' : 'is-welcome')}>
    <header className="app-header"><button className="wordmark" onClick={store.reset} aria-label="처음 화면으로">DUOLINK</button>
      <div className="header-right"><span className="mock-badge">실제 게임 API · 로컬 탭</span>
        {snapshot && <button className="text-button" onClick={store.reset}>새 게임 / 처음으로</button>}</div></header>
    {!snapshot ? <main className="welcome"><section className="welcome-copy">
      <p className="eyebrow">YOUR WORDS. OUR NEXT SCENE.</p><h1>당신의 말이,<br />우리의 <em>장면</em>이 된다.</h1>
      <p className="intro">정해진 선택지 없이 대화로 이어지는 이야기.<br />이 탭의 게임 세션은 로그인 계정과 연결되지 않습니다.</p>
      <div className="welcome-actions"><button className="primary-button" disabled={busy} onClick={() => void store.start()}>
        {state.phase === 'creating' ? '이야기를 열고 있어요…' : '새로운 이야기 시작'}</button>
        <button className="text-button" disabled={busy || state.resumeState === 'none'} onClick={() => void store.resume()}>이어하기</button></div>
      {state.resumeState === 'none' && <p>이 탭에 저장된 세션이 없습니다.</p>}
      {state.notice && <p className="notice" role="alert">{state.notice}</p>}
    </section><section className="backend-cover" aria-label="게임 소개"><p>한 마디에서 시작되는 이야기</p><small>장면 이미지는 연결 준비 중입니다.</small></section></main>
    : <main className="game-layout"><section className="scene-stage backend-stage" aria-label="현재 장면" data-location={actual?.scene.location_id}>
      <div className="backend-location"><p className="eyebrow">CURRENT SCENE</p><h1>{actual?.world_id === 'director_demo' && actual.scenario_version === 2 ? locations[actual.scene.location_id] ?? actual.scene.location_id : actual?.scene.location_id}</h1>
        <p>중립적인 임시 장면 · 실제 CG 연결 전</p>
        <p data-testid="approved-scene">장소 {actual?.scene.location_id} · 캐릭터 {actual?.scene.character_id} · 감정 {actual?.scene.emotion}</p>
        <p data-testid="approved-story">활성 사건 {actual?.story.active_event_id ?? '없음'} · 상태 버전 <span data-testid="state-version">{snapshot.state_version}</span></p></div>
      <div className="scene-tools"><button className="secondary-button" onClick={() => setLogSession(snapshot.session_id)}>대화 기록</button></div>
      <section className="conversation" aria-label="현재 대화"><div className="dialogue-heading"><span className="eyebrow">DIALOGUE</span>
        <span role="status">{busy ? '서버가 처리 중입니다. AI 응답에는 시간이 걸릴 수 있어요…' : state.phase === 'uncertain' ? '처리 결과 확인 필요' : ending ? '이야기가 끝났습니다.' : '당신의 이야기를 들려주세요.'}</span></div>
        {ending && <div className="backend-ending" role="status" data-testid="ending"><strong>{actual?.world_id === 'director_demo' && actual.scenario_version === 2 ? endings[ending] : ending}</strong><span> {ending} · 마지막 대사와 LOG를 확인하거나 새 게임을 시작할 수 있습니다.</span></div>}
        <div className="dialogue-card" aria-live="polite">{currentMessages.length ? currentMessages.map(m => <div className={'message message-' + m.speaker.toLowerCase()} key={m.message_id}><span className="speaker">{m.speaker === 'PLAYER' ? '나' : '캐릭터'}</span><p>{m.content}</p></div>) : <p>첫 대화를 건네 보세요.</p>}</div>
        {state.notice && <p className="notice" role="alert">{state.notice}</p>}
        <div className="recovery-actions">{state.phase === 'uncertain' && <><button className="secondary-button" onClick={() => void store.checkResult()}>최신 상태와 LOG 확인</button>
          {state.pending?.mayReplay && <button className="secondary-button" onClick={() => void store.replaySameRequest()}>동일 요청 다시 확인</button>}</>}
          {state.phase === 'conflict' && <button className="secondary-button" onClick={() => void store.refreshSession()}>최신 상태 확인</button>}</div>
        <ChatInput value={state.draft} locked={Boolean(ending) || !!state.pending || busy || state.phase === 'conflict'} onChange={store.setDraft} onSubmit={() => void store.submit()} />
      </section></section></main>}
    {state.saveNotice && <p className="save-notice" role="alert">{state.saveNotice}</p>}
    {logSession && snapshot?.session_id === logSession && <LogDialog store={store} sessionId={logSession} onClose={() => setLogSession(null)} />}
    <footer>단일 게임 서버에 연결합니다. Story AI 실행 방식은 서버 설정을 따릅니다. 이미지·음성·Firebase 소유권 연결 전입니다.</footer>
  </div>;
}

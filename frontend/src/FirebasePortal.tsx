import { useEffect, useRef, useState } from 'react';
import { onIdTokenChanged, type User } from 'firebase/auth';
import { SignupPage } from './pages/SignupPage';
import { LoginPage } from './pages/LoginPage';
import { GamePage } from './pages/GamePage';
import { GameBootstrap, GameErrorBoundary } from './components/RecoveryScreen';
import { ReviewPage } from './pages/ReviewPage';
import { FirebaseAssetsPage } from './pages/FirebaseAssetsPage';
import { FirebaseAccountPage } from './pages/FirebaseAccountPage';
import { AdminAuditPage } from './pages/AdminAuditPage';
import { createFirebaseSceneMedia } from './services/media/firebaseSceneMedia';
import { createFirebaseVoiceClient } from './services/voice/serverVoice';
import { GameStore } from './state/gameStore';
import { createGameApi } from './services/game/client';
import { accountStorage, canVisit, landing, type MockAccount } from './services/mockAuth';
import { PortalNavigation } from './components/PortalNavigation';
import { FirebaseFinalGame } from './components/FirebaseFinalGame';
import { firebaseAuth, firebaseLogin, firebaseLogout, firebaseMessage, loadFirebaseSession, FirebaseReviewApi, type FirebaseSession } from './services/firebaseAuth';
import './portal.css';
import './pages/assets.css';

function FirebaseGame({ account }: { account: MockAccount }) {
  return <GameBootstrap initialize={() => {
    const storage = accountStorage({ ...account, id: 'firebase_' + account.id });
    const api = createGameApi('mock', storage);
    return <GamePage store={new GameStore(api)} mode={api.mode} voiceStorage={storage} voiceProfileKey={'firebase:' + account.id} media={createFirebaseSceneMedia(account.id)} voiceClient={createFirebaseVoiceClient(account.id)} />;
  }} />;
}

export function FirebasePortal({ finalStory = false }: { finalStory?: boolean }) {
  const [session, setSession] = useState<FirebaseSession | null>(null), [user, setUser] = useState<User | null>(null);
  const [path, setPath] = useState(window.location.pathname), [notice, setNotice] = useState(''), [loading, setLoading] = useState(true);
  const [voiceTarget, setVoiceTarget] = useState<HTMLElement | null>(null);
  const [homeRequest, setHomeRequest] = useState(0);
  const sequence = useRef(0), reviewApi = useRef(new FirebaseReviewApi());
  const activeUid = useRef<string | null>(null);
  const signingIn = useRef(false);
  const reviewReturn = useRef<string | null>(null);
  async function refresh(value: User | null, interactive = false) {
    const generation = ++sequence.current;
    if (!value) { activeUid.current = null; setSession(null); setUser(null); setLoading(false); return; }
    if (finalStory && activeUid.current !== value.uid) {
      setSession(null); setUser(null);
      if (!interactive && activeUid.current !== null) setLoading(true);
    }
    try { const next = await loadFirebaseSession(value); if (generation === sequence.current) { activeUid.current = value.uid; setSession(next); setUser(value); setNotice(''); } }
    catch (error) {
      if (generation !== sequence.current) return;
      activeUid.current = null;
      setSession(null); setUser(null);
      setNotice(firebaseMessage((error as { code?: string }).code ?? 'CONNECTION_UNKNOWN'));
      if (interactive && firebaseAuth().currentUser === value) await firebaseLogout().catch(() => {});
    }
    finally { if (generation === sequence.current) setLoading(false); }
  }
  useEffect(() => {
    const unsubscribe = onIdTokenChanged(firebaseAuth(), value => { if (!signingIn.current) void refresh(value); });
    const focus = () => { if (!signingIn.current) void refresh(firebaseAuth().currentUser); };
    const pop = () => setPath(window.location.pathname);
    window.addEventListener('focus', focus); window.addEventListener('popstate', pop);
    return () => { sequence.current++; unsubscribe(); window.removeEventListener('focus', focus); window.removeEventListener('popstate', pop); };
  }, []);
  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => { setSession(null); setNotice('로그인 유효 시간이 지났습니다. 다시 확인해 주세요.'); void refresh(firebaseAuth().currentUser); }, Math.max(0, session.expires_at * 1000 - Date.now()));
    return () => window.clearTimeout(timer);
  }, [session]);
  function navigate(next: string, replace = false) {
    if (next === '/review' && path !== '/review') reviewReturn.current = ['/game', '/assets', '/account', '/admin', '/admin/audit'].includes(path) ? path : null;
    if (replace) history.replaceState(null, '', next); else history.pushState(null, '', next); setPath(next);
  }
  async function authenticate(email: string, password: string) {
    signingIn.current = true;
    setNotice('');
    try { await refresh(await firebaseLogin(email, password), true); }
    finally { signingIn.current = false; }
  }
  async function logout() { sequence.current++; activeUid.current = null; setSession(null); setUser(null); navigate('/login', true); try { await firebaseLogout(); } catch { setNotice('로그아웃 상태를 확인하지 못했습니다. 연결을 확인해 주세요.'); } }
  const account: MockAccount | null = session && user ? { id: session.uid, email: user.email ?? '', name: user.displayName ?? user.email?.split('@')[0] ?? '사용자', role: session.role === 'USER' ? 'PLAYER' : session.role } : null;
  const redirectAssets = account && path === '/assets' && !canVisit(account, path);
  useEffect(() => {
    if (!loading && finalStory && !account && !['/login', '/signup'].includes(path)) navigate('/login', true);
    if (redirectAssets) navigate('/account', true);
    else if (account && ['/', '/login', '/signup'].includes(path)) navigate(finalStory ? '/game' : landing(account), true);
  }, [session?.uid, path, loading, finalStory, redirectAssets]);
  if (loading) return <main className="portal-denied"><h1>로그인 상태를 확인하고 있습니다.</h1></main>;
  if (!account && path === '/signup') return <SignupPage firebase />;
  if (!account) return <LoginPage demo={false} notice={notice} onDismissNotice={() => setNotice('')} onAuthenticate={authenticate} />;
  const voicePage = finalStory && path === '/account/voice';
  const showGame = finalStory && path === '/game';
  return <div><PortalNavigation key={account.id + path} account={account} path={path} mode="firebase" onNavigate={navigate} onLogout={() => void logout()}
    onHome={finalStory ? () => { setHomeRequest(request => request + 1); if (!showGame) navigate('/game'); } : undefined}
    accountMenu={finalStory} voiceTargetRef={showGame ? setVoiceTarget : undefined} />
    {!finalStory && <p className="portal-alert">게임 미리보기 · 이 화면에서 진행한 이야기는 이 브라우저에 저장됩니다.</p>}
    {finalStory && <div hidden={!showGame && !voicePage}><GameErrorBoundary key={account.id}>
      <FirebaseFinalGame account={account} voiceTarget={showGame ? voiceTarget : null} homeRequest={homeRequest}
        screen={showGame ? 'game' : voicePage ? 'voice' : 'hidden'} />
    </GameErrorBoundary></div>}
    {redirectAssets || showGame || voicePage ? null
      : !canVisit(account, path) ? <main className="portal-denied"><h1>이 화면에 접근할 수 없습니다.</h1><button onClick={() => navigate(landing(account), true)}>내 화면으로</button></main>
      : path === '/game' ? <FirebaseGame key={account.id} account={account} />
        : path === '/review' ? <ReviewPage key={account.id} api={reviewApi.current} firebaseSession onBack={() => navigate(reviewReturn.current && canVisit(account, reviewReturn.current) ? reviewReturn.current : '/game', true)} />
          : path === '/account' ? <FirebaseAccountPage account={account} accountSave={finalStory} />
            : path === '/admin/audit' ? <AdminAuditPage key={account.id} />
            : <FirebaseAssetsPage key={path + account.id} administrator={path === '/admin'} />}
  </div>;
}

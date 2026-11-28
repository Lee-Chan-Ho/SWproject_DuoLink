import { useEffect, useRef, useState } from 'react';
import { onIdTokenChanged, type User } from 'firebase/auth';
import { LoginPage } from './pages/LoginPage';
import { GamePage } from './pages/GamePage';
import { GameBootstrap } from './components/RecoveryScreen';
import { ReviewPage } from './pages/ReviewPage';
import { FirebaseAssetsPage } from './pages/FirebaseAssetsPage';
import { FirebaseAccountPage } from './pages/FirebaseAccountPage';
import { createFirebaseSceneMedia } from './services/media/firebaseSceneMedia';
import { GameStore } from './state/gameStore';
import { createGameApi } from './services/game/client';
import { accountStorage, canVisit, landing, roleLabels, type MockAccount } from './services/mockAuth';
import { firebaseAuth, firebaseLogin, firebaseLogout, firebaseMessage, loadFirebaseSession, FirebaseReviewApi, type FirebaseSession } from './services/firebaseAuth';
import './portal.css';
import './pages/assets.css';

function FirebaseGame({ account }: { account: MockAccount }) {
  return <GameBootstrap initialize={() => {
    const storage = accountStorage({ ...account, id: 'firebase_' + account.id });
    const api = createGameApi('mock', storage);
    return <GamePage store={new GameStore(api)} mode={api.mode} voiceStorage={storage} voiceProfileKey={'firebase:' + account.id} media={createFirebaseSceneMedia(account.id)} />;
  }} />;
}

export function FirebasePortal() {
  const [session, setSession] = useState<FirebaseSession | null>(null), [user, setUser] = useState<User | null>(null);
  const [path, setPath] = useState(window.location.pathname), [notice, setNotice] = useState(''), [loading, setLoading] = useState(true);
  const sequence = useRef(0), reviewApi = useRef(new FirebaseReviewApi());
  const reviewReturn = useRef<string | null>(null);
  async function refresh(value: User | null) {
    const generation = ++sequence.current;
    if (!value) { setSession(null); setUser(null); setLoading(false); return; }
    try { const next = await loadFirebaseSession(value); if (generation === sequence.current) { setSession(next); setUser(value); setNotice(''); } }
    catch (error) { if (generation === sequence.current) { setSession(null); setUser(value); setNotice(firebaseMessage((error as { code?: string }).code ?? 'CONNECTION_UNKNOWN')); } }
    finally { if (generation === sequence.current) setLoading(false); }
  }
  useEffect(() => {
    const unsubscribe = onIdTokenChanged(firebaseAuth(), value => void refresh(value));
    const focus = () => void refresh(firebaseAuth().currentUser);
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
    if (next === '/review' && path !== '/review') reviewReturn.current = ['/game', '/assets', '/account', '/admin'].includes(path) ? path : null;
    if (replace) history.replaceState(null, '', next); else history.pushState(null, '', next); setPath(next);
  }
  async function logout() { sequence.current++; setSession(null); setUser(null); navigate('/login', true); try { await firebaseLogout(); } catch { setNotice('로그아웃 상태를 확인하지 못했습니다. 연결을 확인해 주세요.'); } }
  const account: MockAccount | null = session && user ? { id: session.uid, email: user.email ?? '', name: user.displayName ?? user.email?.split('@')[0] ?? '사용자', role: session.role === 'USER' ? 'PLAYER' : session.role } : null;
  useEffect(() => { if (account && (path === '/' || path === '/login')) navigate(landing(account), true); }, [session?.uid, path]);
  if (loading) return <main className="portal-denied"><h1>로그인 상태를 확인하고 있습니다.</h1></main>;
  if (!account) return <><LoginPage demo={false} notice={notice} onAuthenticate={async (email, password) => { const value = await firebaseLogin(email, password); await refresh(value); }} />{user && <div className="portal-denied"><button onClick={() => void refresh(user)}>서버 권한 다시 확인</button><button onClick={() => void logout()}>로그아웃</button></div>}</>;
  const links = [{ path: '/game', title: '게임' }, { path: '/assets', title: '내 자산' }, { path: '/account', title: '내 계정' }, ...(session?.role !== 'USER' ? [{ path: '/review', title: '품질 검토' }] : []), ...(session?.role === 'ADMIN' ? [{ path: '/admin', title: '관리 조회' }] : [])];
  return <div><nav className="account-nav" aria-label="계정 메뉴"><strong>DUOLINK</strong>{links.map(link => <a key={link.path} href={link.path} onClick={event => { event.preventDefault(); navigate(link.path); }}>{link.title}</a>)}<span>{account.name} · {roleLabels[account.role]}</span><span className="preview-pill">Firebase 인증</span><button onClick={() => void logout()}>로그아웃</button></nav>
    <p className="portal-alert">Firebase 계정 연결 · 게임 대사와 진행은 개발용입니다.</p>
    {!canVisit(account, path) ? <main className="portal-denied"><h1>이 화면에 접근할 수 없습니다.</h1><button onClick={() => navigate(landing(account), true)}>내 화면으로</button></main>
      : path === '/game' ? <FirebaseGame key={account.id} account={account} />
        : path === '/review' ? <ReviewPage key={account.id} api={reviewApi.current} firebaseSession onBack={() => navigate(reviewReturn.current && canVisit(account, reviewReturn.current) ? reviewReturn.current : account.role === 'ADMIN' ? '/admin' : '/game', true)} />
          : path === '/account' ? <FirebaseAccountPage account={account} expiresAt={session!.expires_at} />
            : <FirebaseAssetsPage key={path + account.id} administrator={path === '/admin'} />}
  </div>;
}

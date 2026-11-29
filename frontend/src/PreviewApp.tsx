import { useEffect, useRef, useState } from 'react';
import { GameBootstrap } from './components/RecoveryScreen';
import { GamePage } from './pages/GamePage';
import { LoginPage } from './pages/LoginPage';
import { ReviewPage } from './pages/ReviewPage';
import { createGameApi } from './services/game/client';
import { accountStorage, canReview, canVisit, landing, logoutMock, readMockAccount, roleLabels, type MockAccount } from './services/mockAuth';
import { MockReviewApi } from './services/mockReview';
import { GameStore } from './state/gameStore';
import { AssetsPage } from './pages/AssetsPage';
import { AccountPage } from './pages/AccountPage';
import { AdminPage } from './pages/AdminPage';
import './portal.css';

function PreviewGame({ account }: { account: MockAccount }) {
  return <GameBootstrap initialize={() => {
    const storage = accountStorage(account);
    const api = createGameApi(import.meta.env.VITE_GAME_API_MODE === 'ollama' ? 'ollama' : 'mock', storage);
    return <GamePage store={new GameStore(api)} mode={api.mode} voiceStorage={storage} voiceProfileKey={'preview:' + account.id} />;
  }} />;
}

export function PreviewApp() {
  const [account, setAccount] = useState(readMockAccount), [path, setPath] = useState(window.location.pathname);
  const [reviewApi] = useState(() => new MockReviewApi());
  const [error, setError] = useState('');
  const reviewReturn = useRef<string | null>(null);
  function navigate(next: string, replace = false) {
    if (next === '/review' && path !== '/review') reviewReturn.current = ['/game', '/assets', '/account', '/admin'].includes(path) ? path : null;
    if (!readMockAccount() && !next.startsWith('/login')) { setAccount(null); setError('목 로그인 시간이 만료됐습니다. 다시 로그인해 주세요.'); window.history.replaceState(null, '', '/login'); setPath('/login'); return; }
    if (replace) window.history.replaceState(null, '', next); else window.history.pushState(null, '', next);
    setPath(new URL(next, window.location.origin).pathname); setError(''); window.scrollTo(0, 0);
  }
  useEffect(() => {
    const pop = () => { setPath(window.location.pathname); setAccount(readMockAccount()); };
    window.addEventListener('popstate', pop); return () => window.removeEventListener('popstate', pop);
  }, []);
  useEffect(() => {
    if (!account && path !== '/login') navigate('/login' + (['/game', '/review', '/admin', '/assets', '/account'].includes(path) ? '?next=' + encodeURIComponent(path) : ''), true);
    else if (account && (path === '/' || path === '/login')) navigate(landing(account), true);
  }, [account, path]);
  function signOut() {
    try { logoutMock(); setAccount(null); navigate('/login', true); } catch { setError('로그아웃하지 못했습니다. 브라우저 저장소 접근을 확인해 주세요.'); }
  }
  useEffect(() => {
    if (!account) return;
    const check = () => { if (!readMockAccount()) { setAccount(null); setError('목 로그인 시간이 만료됐습니다. 다시 로그인해 주세요.'); setPath('/login'); window.history.replaceState(null, '', '/login'); } };
    const timer = window.setInterval(check, 1000);
    window.addEventListener('focus', check);
    return () => { window.clearInterval(timer); window.removeEventListener('focus', check); };
  }, [account]);
  if (!account) return <LoginPage notice={error} onLogin={value => {
    const next = new URLSearchParams(window.location.search).get('next');
    setAccount(value); navigate(next && canVisit(value, next) ? next : landing(value), true);
  }} />;
  const allowed = canVisit(account, path);
  return <div className="preview-app"><nav className="account-nav" aria-label="계정 메뉴"><a href="/game" onClick={event => { event.preventDefault(); navigate('/game'); }}>DUOLINK</a>
    <div className="account-links"><a href="/game" aria-current={path === '/game' ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate('/game'); }}>게임</a>
      {canReview(account) && <a href="/review" aria-current={path === '/review' ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate('/review'); }}>품질 검토</a>}
      {account.role === 'ADMIN' && <a href="/admin" aria-current={path === '/admin' ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate('/admin'); }}>관리 홈</a>}</div>
    <a href="/assets" aria-current={path === '/assets' ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate('/assets'); }}>내 자산</a>
    <a href="/account" aria-current={path === '/account' ? 'page' : undefined} onClick={event => { event.preventDefault(); navigate('/account'); }}>내 계정</a>
    <span>{account.name} · {roleLabels[account.role]}</span><span className="preview-pill">목 계정</span><button onClick={signOut}>로그아웃</button></nav>
    {error && <p className="portal-alert" role="alert">{error}</p>}
    {!allowed ? <main className="portal-denied"><p className="portal-kicker">ACCESS LIMITED</p><h1>이 화면에 접근할 수 없습니다.</h1><p>현재 계정에 허용된 화면으로 이동해 주세요.</p><button className="portal-primary" onClick={() => navigate(landing(account), true)}>내 화면으로 돌아가기</button></main>
      : path === '/game' ? <PreviewGame key={account.id} account={account} />
        : path === '/review' ? <ReviewPage key={account.id} api={reviewApi} preview onBack={() => navigate(reviewReturn.current && canVisit(account, reviewReturn.current) ? reviewReturn.current : account.role === 'ADMIN' ? '/admin' : '/game', true)} />
          : path === '/assets' ? <AssetsPage key={account.id} api={reviewApi} />
            : path === '/account' ? <AccountPage key={account.id} account={account} api={reviewApi} onAssets={() => navigate('/assets')} onLogout={signOut} />
              : <AdminPage api={reviewApi} onReview={() => navigate('/review')} />}
  </div>;
}

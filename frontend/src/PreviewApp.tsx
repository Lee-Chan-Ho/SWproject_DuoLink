import { useEffect, useRef, useState } from 'react';
import { GameBootstrap } from './components/RecoveryScreen';
import { GamePage } from './pages/GamePage';
import { FinalGamePage } from './pages/FinalGamePage';
import { FinalBackendApi } from './services/game/finalBackend';
import { LoginPage } from './pages/LoginPage';
import { SignupPage } from './pages/SignupPage';
import { ReviewPage } from './pages/ReviewPage';
import { createGameApi } from './services/game/client';
import { accountStorage, canVisit, landing, logoutMock, readMockAccount, type MockAccount } from './services/mockAuth';
import { PortalNavigation } from './components/PortalNavigation';
import { MockReviewApi } from './services/mockReview';
import { GameStore } from './state/gameStore';
import { AssetsPage } from './pages/AssetsPage';
import { AccountPage } from './pages/AccountPage';
import { AdminPage } from './pages/AdminPage';
import { AdminAuditPage } from './pages/AdminAuditPage';
import './portal.css';

function PreviewGame({ account }: { account: MockAccount }) {
  return <GameBootstrap initialize={() => {
    const storage = accountStorage(account);
    const api = createGameApi(import.meta.env.VITE_GAME_API_MODE === 'ollama' ? 'ollama' : 'mock', storage);
    return <GamePage store={new GameStore(api)} mode={api.mode} voiceStorage={storage} voiceProfileKey={'preview:' + account.id} />;
  }} />;
}

const unifiedPreview = import.meta.env.DEV && import.meta.env.VITE_GAME_API_MODE === 'unified-preview';

function FinalStoryPreview({ account }: { account: MockAccount }) {
  const [storage] = useState(() => accountStorage(account, sessionStorage));
  const [api] = useState(() => new FinalBackendApi(undefined, storage));
  return <FinalGamePage api={api} storage={storage} />;
}

export function PreviewApp() {
  const [account, setAccount] = useState(readMockAccount), [path, setPath] = useState(window.location.pathname);
  const [reviewApi] = useState(() => new MockReviewApi());
  const [error, setError] = useState('');
  const reviewReturn = useRef<string | null>(null);
  function navigate(next: string, replace = false) {
    if (next === '/review' && path !== '/review') reviewReturn.current = ['/game', '/assets', '/account', '/admin', '/admin/audit'].includes(path) ? path : null;
    if (!readMockAccount() && next !== '/signup' && !next.startsWith('/login')) { setAccount(null); setError('목 로그인 시간이 만료됐습니다. 다시 로그인해 주세요.'); window.history.replaceState(null, '', '/login'); setPath('/login'); return; }
    if (replace) window.history.replaceState(null, '', next); else window.history.pushState(null, '', next);
    setPath(new URL(next, window.location.origin).pathname); setError(''); window.scrollTo(0, 0);
  }
  useEffect(() => {
    const pop = () => { setPath(window.location.pathname); setAccount(readMockAccount()); };
    window.addEventListener('popstate', pop); return () => window.removeEventListener('popstate', pop);
  }, []);
  const redirectAssets = account && path === '/assets' && !canVisit(account, path);
  useEffect(() => {
    if (!account && !['/login', '/signup'].includes(path)) navigate('/login' + (['/game', '/review', '/admin', '/admin/audit', '/assets', '/account'].includes(path) ? '?next=' + encodeURIComponent(path) : ''), true);
    else if (redirectAssets) navigate('/account', true);
    else if (account && ['/', '/login', '/signup'].includes(path)) navigate(landing(account), true);
  }, [account, path, redirectAssets]);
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
  if (!account && path === '/signup') return <SignupPage />;
  if (!account) return <LoginPage notice={error} onDismissNotice={() => setError('')} onLogin={value => {
    const next = new URLSearchParams(window.location.search).get('next');
    setAccount(value); navigate(next === '/assets' && !canVisit(value, next) ? '/account' : next && canVisit(value, next) ? next : landing(value), true);
  }} />;
  if (redirectAssets) return null;
  const allowed = canVisit(account, path);
  return <div className="preview-app"><PortalNavigation account={account} path={path} mode="mock" onNavigate={navigate} onLogout={signOut} />
    {unifiedPreview && <p className="portal-alert">최종 스토리 미리보기 · 테스트 계정과 이 탭의 게임 저장을 사용합니다.</p>}
    {error && <p className="portal-alert" role="alert">{error}</p>}
    {!allowed ? <main className="portal-denied"><p className="portal-kicker">ACCESS LIMITED</p><h1>이 화면에 접근할 수 없습니다.</h1><p>현재 계정에 허용된 화면으로 이동해 주세요.</p><button className="portal-primary" onClick={() => navigate(landing(account), true)}>내 화면으로 돌아가기</button></main>
      : path === '/game' ? unifiedPreview ? <FinalStoryPreview key={account.id} account={account} /> : <PreviewGame key={account.id} account={account} />
        : path === '/review' ? <ReviewPage key={account.id} api={reviewApi} preview onBack={() => navigate(reviewReturn.current && canVisit(account, reviewReturn.current) ? reviewReturn.current : '/game', true)} />
          : path === '/assets' ? <AssetsPage key={account.id} api={reviewApi} />
            : path === '/account' ? <AccountPage key={account.id} account={account} api={reviewApi}
              onAssets={canVisit(account, '/assets') ? () => navigate('/assets') : undefined} onLogout={signOut} />
              : path === '/admin/audit' ? <AdminAuditPage key={account.id} mockApi={reviewApi} />
              : <AdminPage api={reviewApi} onReview={() => navigate('/review')} />}
  </div>;
}

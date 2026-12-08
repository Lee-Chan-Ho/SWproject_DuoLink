// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, renderHook, screen, within } from '@testing-library/react';
import type { User } from 'firebase/auth';
import { FirebasePortal } from '../src/FirebasePortal';
import { firebaseLogin, firebaseLogout, loadFirebaseSession, updatesPreference } from '../src/services/firebaseAuth';
import { useGameVoice } from '../src/services/voice/useGameVoice';
import { accountStorage } from '../src/services/mockAuth';
import { VoicePreferencesStore } from '../src/state/voicePreferences';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';

const identity = vi.hoisted(() => ({ user: null as User | null, observer: null as ((user: User | null) => void) | null }));
vi.mock('firebase/auth', () => ({ onIdTokenChanged: (_auth: unknown, observer: (user: User | null) => void) => { identity.observer = observer; observer(identity.user); return () => {}; } }));
vi.mock('../src/services/firebaseAuth', () => ({
  firebaseAuth: () => ({ currentUser: identity.user }), firebaseLogin: vi.fn(), firebaseLogout: vi.fn(), firebaseMessage: () => '연결 실패',
  loadFirebaseSession: vi.fn(async (user: User) => ({ uid: user.uid, role: 'USER', expires_at: Date.now() / 1000 + 3600 })),
  firebaseRequest: vi.fn(), firebaseImage: vi.fn(), updatesPreference: vi.fn(async () => false), loadSignupPolicy: vi.fn(async () => ({enabled: false})), FirebaseReviewApi: class { async connect() {} async list() { return []; } },
}));
const user = (uid: string) => ({ uid, email: uid + '@example.invalid' }) as User;
beforeEach(() => { localStorage.clear(); identity.user = user('first'); history.replaceState(null, '', '/game'); vi.mocked(loadFirebaseSession).mockClear(); vi.mocked(firebaseLogout).mockClear(); });
afterEach(() => { cleanup(); localStorage.clear(); sessionStorage.clear(); vi.unstubAllGlobals(); });

it('opens the final story after Firebase login and checks owned saves through a same-origin request', async () => {
  const id = 'a'.repeat(32);
  identity.user = { ...user('first'), getIdToken: vi.fn(async () => 'fixture-firebase-id-token') } as unknown as User;
  history.replaceState(null, '', '/login');
  const fetcher = vi.fn(async () => Response.json({session_id: id}));
  vi.stubGlobal('fetch', fetcher);
  render(<FirebasePortal finalStory />);
  expect(await screen.findByRole('button', {name:'내 이야기 이어하기'})).toBeTruthy();
  expect(screen.queryByText('Firebase 인증')).toBeNull();
  fireEvent.click(screen.getByRole('button', {name:'메뉴'}));
  expect(screen.queryByText('개발 메뉴')).toBeNull();
  expect(location.pathname).toBe('/game');
  expect(location.search).toBe('');
  expect(fetcher).toHaveBeenCalledWith('/api/account/game/latest', expect.objectContaining({
    headers: new Headers({Accept:'application/json', Authorization:'Bearer fixture-firebase-id-token'}),
  }));
  expect(sessionStorage.getItem('duolink.preview.firebase-final:first.duolink.backend-session.v1.local-preview.selected')).toBe(id);
  const archived = sessionStorage.getItem('duolink.preview.firebase-final:first.duolink.backend-session.v1.local-preview.'+id);
  expect(archived).toContain('firebase-account');
  expect(archived).not.toContain('fixture-firebase-id-token');
});

it('sends signed-out final game visitors to login without requesting saved games', async () => {
  identity.user = null;
  const fetcher = vi.fn();
  vi.stubGlobal('fetch', fetcher);
  render(<FirebasePortal finalStory />);
  expect(await screen.findByRole('heading', {name:'다시 만나 반가워요.'})).toBeTruthy();
  expect(location.pathname).toBe('/login');
  expect(fetcher).not.toHaveBeenCalled();
});

it('keeps the form visible when Firebase signs in but the game server rejects the session', async () => {
  identity.user = null;
  history.replaceState(null, '', '/login');
  const verified = user('first');
  vi.mocked(firebaseLogin).mockImplementationOnce(async () => {
    identity.user = verified;
    identity.observer?.(verified);
    return verified;
  });
  let reject!: (reason: unknown) => void;
  vi.mocked(loadFirebaseSession).mockImplementationOnce(() => new Promise((_resolve, fail) => { reject = fail; }));
  vi.mocked(firebaseLogout).mockImplementationOnce(async () => {
    identity.user = null;
    identity.observer?.(null);
  });
  render(<FirebasePortal finalStory />);
  const email = await screen.findByLabelText<HTMLInputElement>('이메일');
  fireEvent.change(email, {target:{value:'first@example.invalid'}});
  fireEvent.change(screen.getByLabelText('비밀번호'), {target:{value:'fixture-only-password'}});
  fireEvent.click(screen.getByRole('button', {name:/^로그인/}));
  await screen.findByRole('button', {name:/로그인 확인 중/});
  expect(screen.getByLabelText('이메일')).toBe(email);
  await act(async () => { reject({code:'CONNECTION_UNKNOWN'}); });
  expect((await screen.findByRole('alert')).textContent).toContain('서버에 로그인할 수 없습니다.');
  expect(location.pathname).toBe('/login');
  expect(screen.getByLabelText('이메일')).toBe(email);
  expect(email.value).toBe('first@example.invalid');
  expect(screen.queryByRole('button',{name:'로그인 상태 다시 확인'})).toBeNull();
  expect(screen.queryByRole('button',{name:'로그아웃'})).toBeNull();
  expect(firebaseLogout).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole('button',{name:'로그인 오류 닫기'}));
  expect(screen.queryByRole('alert')).toBeNull();
});

it('preserves the active game and unsent draft through successful focus revalidation', async () => {
  render(<FirebasePortal />);
  fireEvent.click(await screen.findByRole('button', { name: /새로운 이야기 시작/ }));
  const input = await screen.findByLabelText<HTMLTextAreaElement>('당신의 대사');
  fireEvent.change(input, { target: { value: '작성 중인 대사' } });
  await act(async () => { window.dispatchEvent(new Event('focus')); });
  expect(loadFirebaseSession).toHaveBeenCalledTimes(2);
  expect(screen.getByLabelText<HTMLTextAreaElement>('당신의 대사').value).toBe('작성 중인 대사');
});

it('returns from review to the previous account page while keeping the Firebase login', async () => {
  vi.mocked(loadFirebaseSession).mockResolvedValueOnce({ uid: 'first', role: 'REVIEWER', expires_at: Date.now() / 1000 + 3600 });
  history.replaceState(null, '', '/account'); render(<FirebasePortal />);
  await screen.findByRole('heading', { name: '내 계정', level: 1 });
  fireEvent.click(screen.getByRole('link', { name: '관리 화면' }));
  fireEvent.click(await screen.findByRole('button', { name: '뒤로가기' }));
  expect(await screen.findByRole('heading', { name: '내 계정', level: 1 })).toBeTruthy();
  expect(window.location.pathname).toBe('/account'); expect(firebaseLogout).not.toHaveBeenCalled();
});

it('allows the signed-in subscriber to turn off update emails from their account', async () => {
  vi.mocked(updatesPreference).mockResolvedValueOnce(true);
  history.replaceState(null, '', '/account');
  render(<FirebasePortal />);
  fireEvent.click(await screen.findByRole('button', {name: '수신 해지'}));
  expect((await screen.findByText('업데이트 소식 받기를 해지했습니다.')).textContent).toContain('해지했습니다');
  expect(updatesPreference).toHaveBeenLastCalledWith('DELETE');
  expect(screen.queryByRole('button', {name: '수신 해지'})).toBeNull();
});

it('returns direct review visits to the user screen without signing out', async () => {
  vi.mocked(loadFirebaseSession).mockResolvedValueOnce({ uid: 'first', role: 'ADMIN', expires_at: Date.now() / 1000 + 3600 });
  history.replaceState(null, '', '/review'); render(<FirebasePortal />);
  fireEvent.click(await screen.findByRole('button', { name: '뒤로가기' }));
  expect(await screen.findByRole('button', { name: /새로운 이야기 시작/ })).toBeTruthy();
  expect(window.location.pathname).toBe('/game'); expect(firebaseLogout).not.toHaveBeenCalled();
});

it('lands an administrator on the user screen and switches to management and back in the same login', async () => {
  vi.mocked(loadFirebaseSession).mockResolvedValueOnce({ uid: 'first', role: 'ADMIN', expires_at: Date.now() / 1000 + 3600 });
  history.replaceState(null, '', '/login'); render(<FirebasePortal />);
  await screen.findByRole('button', { name: /새로운 이야기 시작/ });
  expect(window.location.pathname).toBe('/game');
  const mainMenu = within(screen.getByRole('navigation', { name: '계정 메뉴' }));
  expect(mainMenu.queryByRole('link', { name: '내 자산' })).toBeNull();
  expect(mainMenu.queryByRole('link', { name: '품질 검토' })).toBeNull();
  expect(screen.getByRole('link', { name: '사용자 화면' }).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('link', { name: '관리 화면' }));
  expect(await screen.findByRole('heading', { name: '관리자 자산 조회' })).toBeTruthy();
  expect(window.location.pathname).toBe('/admin');
  const managementMenu = within(screen.getByRole('navigation', { name: '관리 화면 메뉴' }));
  expect(managementMenu.getByRole('link', { name: '자산 관리' })).toBeTruthy();
  expect(managementMenu.getByRole('link', { name: '품질 검토' })).toBeTruthy();
  fireEvent.click(managementMenu.getByRole('link', { name: '원본 접근 이력' }));
  expect(await screen.findByRole('heading', { name: '관리자 원본 접근 이력', level: 1 })).toBeTruthy();
  expect(window.location.pathname).toBe('/admin/audit');
  expect(screen.getByRole('link', { name: '관리 화면' }).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('link', { name: '사용자 화면' }));
  await screen.findByRole('button', { name: /새로운 이야기 시작/ });
  expect(window.location.pathname).toBe('/game');
  expect(loadFirebaseSession).toHaveBeenCalledTimes(1); expect(firebaseLogout).not.toHaveBeenCalled();
});

it('groups personal assets under account navigation while retaining the authenticated session', async () => {
  render(<FirebasePortal />);
  await screen.findByRole('button', { name: /새로운 이야기 시작/ });
  expect(screen.queryByRole('link', { name: '계정 화면' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '계정 화면 열기' }));
  await screen.findByRole('heading', { name: '내 계정', level: 1 });
  const menu = within(screen.getByRole('navigation', { name: '계정 화면 메뉴' }));
  fireEvent.click(menu.getByRole('link', { name: '내 자산' }));
  expect(await screen.findByRole('heading', { name: '내 자산', level: 1 })).toBeTruthy();
  expect(window.location.pathname).toBe('/assets');
  expect(screen.getByRole('button', { name: '계정 화면 열기' }).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('link', { name: '계정 정보' }));
  await screen.findByRole('heading', { name: '내 계정', level: 1 });
  expect(firebaseLogout).not.toHaveBeenCalled();
});

it('keeps management hidden and forbidden for a general user', async () => {
  history.replaceState(null, '', '/admin'); render(<FirebasePortal />);
  expect(await screen.findByRole('heading', { name: '이 화면에 접근할 수 없습니다.' })).toBeTruthy();
  expect(screen.queryByRole('link', { name: '관리 화면' })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: '내 화면으로' }));
  await screen.findByRole('button', { name: /새로운 이야기 시작/ });
  expect(window.location.pathname).toBe('/game');
});

it('replaces the runtime on account change without carrying the previous draft or archive', async () => {
  render(<FirebasePortal />);
  fireEvent.click(await screen.findByRole('button', { name: /새로운 이야기 시작/ }));
  fireEvent.change(await screen.findByLabelText('당신의 대사'), { target: { value: '첫 계정의 미전송 대사' } });
  await act(async () => { identity.user = user('second'); identity.observer!(identity.user); });
  expect(screen.getByRole('button', { name: /새로운 이야기 시작/ })).toBeTruthy();
  expect(screen.queryByLabelText('당신의 대사')).toBeNull();
  expect((screen.getByRole('button', { name: '이어하기' }) as HTMLButtonElement).disabled).toBe(true);
});

it('renders a real account summary on direct account navigation without mock destructive actions', async () => {
  history.replaceState(null, '', '/account'); render(<FirebasePortal />);
  expect(await screen.findByRole('heading', { name: '내 계정', level: 1 })).toBeTruthy();
  expect(screen.getByText('first@example.invalid')).toBeTruthy();
  expect(screen.queryByRole('heading', { name: '내 자산' })).toBeNull();
  expect(screen.queryByRole('button', { name: /삭제|이전/ })).toBeNull();
});

it('isolates all three voice preferences by UID, restores them for the same UID and ignores legacy global settings', () => {
  const legacy = new VoicePreferencesStore(localStorage); legacy.set('master_enabled', true); legacy.set('npc_enabled', false);
  const storage = (id: string) => accountStorage({ id: 'firebase_' + id, name: id, email: '', role: 'PLAYER' });
  const store = new GameStore(new MockGameApi());
  const a = renderHook(() => useGameVoice(store, storage('first')));
  expect(a.result.current.preferences.getSnapshot()).toEqual({ master_enabled: false, player_enabled: true, npc_enabled: true });
  act(() => { a.result.current.preferences.set('master_enabled', true); a.result.current.preferences.set('player_enabled', false); });
  a.unmount();
  const b = renderHook(() => useGameVoice(store, storage('second')));
  expect(b.result.current.preferences.getSnapshot()).toEqual({ master_enabled: false, player_enabled: true, npc_enabled: true }); b.unmount();
  const restored = renderHook(() => useGameVoice(store, storage('first')));
  expect(restored.result.current.preferences.getSnapshot()).toEqual({ master_enabled: true, player_enabled: false, npc_enabled: true });
});

it('keeps signup reachable when the Firebase final-story mode is active', async () => {
  identity.user = null;
  history.replaceState(null, '', '/signup');
  render(<FirebasePortal finalStory />);
  expect(await screen.findByRole('heading', { name: '회원가입' })).toBeTruthy();
  expect(location.pathname).toBe('/signup');
});

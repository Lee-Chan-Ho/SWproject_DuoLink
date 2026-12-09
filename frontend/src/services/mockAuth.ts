export type MockRole = 'PLAYER' | 'REVIEWER' | 'ADMIN';
export type MockAccount = { id: string; name: string; email: string; role: MockRole };
export const mockAccounts: readonly MockAccount[] = [
  { id: 'demo_player', name: '플레이어', email: 'player@duolink.test', role: 'PLAYER' },
  { id: 'demo_reviewer', name: '김준혁', email: 'reviewer@duolink.test', role: 'REVIEWER' },
  { id: 'demo_admin', name: '관리자', email: 'admin@duolink.test', role: 'ADMIN' },
];
export const demoPassword = 'duolink123!';
export const mockSessionKey = 'duolink.preview.account.v1';
export const mockExpiryKey = 'duolink.preview.expires.v1';
export const roleLabels: Record<MockRole, string> = { PLAYER: '일반 사용자', REVIEWER: '검토 담당자', ADMIN: '관리자' };
export function readMockAccount(): MockAccount | null {
  try {
    const expires = Number(sessionStorage.getItem(mockExpiryKey));
    if (!Number.isFinite(expires) || expires <= Date.now()) return null;
    return mockAccounts.find(account => account.id === sessionStorage.getItem(mockSessionKey)) ?? null;
  } catch { return null; }
}
export function loginMock(email: string, password: string): MockAccount {
  const account = mockAccounts.find(value => value.email === email.trim().toLowerCase());
  if (!account || password !== demoPassword) throw new Error('이메일과 비밀번호를 확인해 주세요.');
  try { sessionStorage.setItem(mockExpiryKey, String(Date.now() + 3600000)); sessionStorage.setItem(mockSessionKey, account.id); } catch { throw new Error('브라우저 세션 저장을 허용한 뒤 다시 시도해 주세요.'); }
  return account;
}
export function logoutMock() { sessionStorage.removeItem(mockSessionKey); sessionStorage.removeItem(mockExpiryKey); }
export function canReview(account: MockAccount | null) { return account?.role === 'ADMIN' || account?.role === 'REVIEWER'; }
export function canVisit(account: MockAccount | null, path: string) {
  return !!account && (['/game', '/account'].includes(path) || (['/assets', '/review'].includes(path) && canReview(account)) || (['/admin','/admin/audit'].includes(path) && account.role === 'ADMIN'));
}
export function landing(account: MockAccount) { return account.role === 'REVIEWER' ? '/review' : '/game'; }

/** Isolate preview accounts' game archives without treating them as authenticated identities. */
export function accountStorage(account: MockAccount, storage: Storage = localStorage): Storage {
  const prefix = 'duolink.preview.' + account.id + '.';
  const keys = () => Array.from({length: storage.length}, (_, index) => storage.key(index)).filter((key): key is string => key?.startsWith(prefix) ?? false);
  return { get length() { return keys().length; }, key(index) { return keys()[index]?.slice(prefix.length) ?? null; },
    getItem(key) { return storage.getItem(prefix + key); }, setItem(key, value) { storage.setItem(prefix + key, value); },
    removeItem(key) { storage.removeItem(prefix + key); }, clear() { keys().forEach(key => storage.removeItem(key)); } };
}

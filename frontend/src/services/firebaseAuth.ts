import { getApps, initializeApp } from 'firebase/app';
import { browserSessionPersistence, getAuth, setPersistence, signInWithEmailAndPassword, signOut, type User } from 'firebase/auth';
import { z } from 'zod';
import { ReviewError, type Decision, type Regeneration, type ReviewClient, type ReviewAsset } from './review';
import { requestWithDeadline } from './firebaseTransport';

// Public web identifiers. No service-account key, Analytics or Storage initialization.
export const firebaseConfig = {
  apiKey: 'AIzaSyA3z_eBds1YUcdliXhEI0O7sXktAi83mLc', authDomain: 'duolink-jun.firebaseapp.com', projectId: 'duolink-jun',
  messagingSenderId: '881372222361', appId: '1:881372222361:web:be86a663cf6cb371de7908',
};
export function firebaseAuth() { const app = getApps().find(item => item.name === 'duolink-web') ?? initializeApp(firebaseConfig, 'duolink-web'); return getAuth(app); }
export const sessionSchema = z.object({ uid: z.string(), role: z.enum(['USER', 'REVIEWER', 'ADMIN']), expires_at: z.number() });
export type FirebaseSession = z.infer<typeof sessionSchema>;
export function firebaseMessage(code: string) {
  if (code === 'REQUEST_TIMEOUT') return '서버 응답 시간이 초과되었습니다. 연결을 확인하고 다시 시도해 주세요.';
  if (code === 'REQUEST_CANCELLED') return '요청이 취소되었습니다. 필요하면 다시 시도해 주세요.';
  if (['ASSET_NOT_FOUND', 'ASSET_NOT_REUSABLE', 'ASSET_VERSION_CONFLICT'].includes(code)) return '자산 상태나 접근 권한이 변경되었습니다. 목록을 새로고침해 주세요.';
  if (['ASSET_FILE_UNAVAILABLE', 'ASSET_FILE_MISSING_OR_CHANGED'].includes(code)) return '서버에서 원본 파일을 확인할 수 없습니다. 관리자에게 복구 상태를 확인해 주세요.';
  if (['ACCOUNT_NOT_ACTIVE', 'ACCOUNT_SCOPE_NOT_READY', 'ACCOUNT_BINDING_INVALID'].includes(code)) return '계정의 서버 권한 정보가 아직 준비되지 않았습니다. 계정 역할 등록을 확인해 주세요.';
  if (code === 'auth/operation-not-allowed' || code === 'auth/configuration-not-found') return 'Firebase 콘솔에서 이메일·비밀번호 로그인을 활성화해 주세요.';
  if (['auth/invalid-credential', 'auth/user-not-found', 'auth/wrong-password', 'auth/invalid-email'].includes(code)) return '이메일과 비밀번호를 확인해 주세요.';
  if (['UNAUTHORIZED', 'SESSION_EXPIRED', 'SESSION_REVOKED', 'auth/user-disabled'].includes(code)) return '로그인이 만료되었거나 계정이 비활성 상태입니다. 다시 로그인해 주세요.';
  if (code === 'CAPABILITY_REQUIRED' || code === 'ACCOUNT_SCOPE_REVOKED') return '현재 계정으로 접근할 수 없습니다. 담당자에게 권한을 확인해 주세요.';
  if (code === 'auth/too-many-requests') return '요청이 많아 잠시 로그인할 수 없습니다. 잠시 후 다시 시도해 주세요.';
  return 'Firebase 또는 서버 연결을 확인하고 다시 시도해 주세요.';
}
export async function firebaseLogin(email: string, password: string) {
  try { const auth = firebaseAuth(); await setPersistence(auth, browserSessionPersistence); return (await signInWithEmailAndPassword(auth, email.trim(), password)).user; }
  catch (error) { throw new Error(firebaseMessage((error as { code?: string }).code ?? 'CONNECTION_UNKNOWN')); }
}
export async function firebaseLogout() { await signOut(firebaseAuth()); }

export async function firebaseRequest(path: string, method = 'GET', body?: unknown, options: { signal?: AbortSignal; user?: User } = {}) {
  const user = options.user ?? firebaseAuth().currentUser;
  if (!user) throw new ReviewError('UNAUTHORIZED');
  return requestWithDeadline(path, method, body, () => user.getIdToken(), options.signal);
}

// Deduplicate focus/StrictMode reads for one SDK user object. A fresh sign-in,
// even to the same UID, must not reuse an older session's in-flight request.
const pendingSessions = new WeakMap<User, Promise<FirebaseSession>>();
export async function loadFirebaseSession(user: User) {
  let pending = pendingSessions.get(user);
  if (!pending) {
    pending = firebaseRequest('/api/auth/session', 'GET', undefined, { user }).then(response => response.json()).then(value => {
      const session = sessionSchema.parse(value); if (session.uid !== user.uid) throw new ReviewError('UNAUTHORIZED'); return session;
    }).finally(() => pendingSessions.delete(user));
    pendingSessions.set(user, pending);
  }
  return pending;
}

export async function firebaseImage(path: string, signal?: AbortSignal) {
  const response = await firebaseRequest(path, 'GET', undefined, { signal });
  if (response.headers.get('Content-Type')?.split(';')[0] !== 'image/png') throw new ReviewError('IMAGE_CONTENT_INVALID');
  const value = await response.blob(); if (value.size > 32 * 1024 * 1024) throw new ReviewError('IMAGE_BYTES_LIMIT');
  return URL.createObjectURL(value);
}

export class FirebaseReviewApi implements ReviewClient {
  async connect() { const user = firebaseAuth().currentUser; if (!user) throw new ReviewError('UNAUTHORIZED'); const session = await loadFirebaseSession(user); if (session.role === 'USER') throw new ReviewError('CAPABILITY_REQUIRED'); }
  async list(signal?: AbortSignal): Promise<ReviewAsset[]> { return (await firebaseRequest('/api/media-review/pending', 'GET', undefined, { signal })).json(); }
  async content(asset: ReviewAsset, signal?: AbortSignal) { return firebaseImage('/api/media-review/assets/' + encodeURIComponent(asset.asset_id) + '/content?v=' + asset.version, signal); }
  async decide(body: Decision) {
    const response = await firebaseRequest('/api/media-review/decisions', 'POST', body);
    try { return z.object({ asset_version: z.number().int().positive(), quality_status: z.string(), presentation: z.string() }).parse(await response.json()); }
    catch { throw new ReviewError('RESPONSE_UNKNOWN', true); }
  }
  async regenerate(body: Regeneration) {
    const response = await firebaseRequest('/api/media-review/regeneration', 'POST', body);
    try { return z.object({ request_id: z.string(), status: z.literal('AWAITING_CONTEXT_COMMIT'), generation_started: z.literal(false) }).parse(await response.json()); }
    catch { throw new ReviewError('RESPONSE_UNKNOWN', true); }
  }
  async logout() { await firebaseLogout(); }
}

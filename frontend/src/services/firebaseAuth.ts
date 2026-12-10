import { getApps, initializeApp } from 'firebase/app';
import { browserSessionPersistence, createUserWithEmailAndPassword, getAuth, inMemoryPersistence, sendEmailVerification, setPersistence, signInWithEmailAndPassword, signOut, type User } from 'firebase/auth';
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
export function firebaseMessage(code: string, fallback = '계정 정보를 확인하지 못했습니다. 잠시 뒤 다시 시도해 주세요.') {
  if (code === 'REQUEST_TIMEOUT') return '서버 응답 시간이 초과되었습니다. 연결을 확인하고 다시 시도해 주세요.';
  if (code === 'REQUEST_CANCELLED') return '요청이 취소되었습니다. 필요하면 다시 시도해 주세요.';
  if (['ASSET_NOT_FOUND', 'ASSET_NOT_REUSABLE', 'ASSET_VERSION_CONFLICT'].includes(code)) return '자산 상태나 접근 권한이 변경되었습니다. 목록을 새로고침해 주세요.';
  if (['ASSET_FILE_UNAVAILABLE', 'ASSET_FILE_MISSING_OR_CHANGED'].includes(code)) return '서버에서 원본 파일을 확인할 수 없습니다. 관리자에게 복구 상태를 확인해 주세요.';
  if (['ACCOUNT_NOT_ACTIVE', 'ACCOUNT_SCOPE_NOT_READY', 'ACCOUNT_BINDING_INVALID'].includes(code)) return '이 계정은 아직 로그인할 수 없습니다. 운영 담당자에게 문의해 주세요.';
  if (code === 'auth/operation-not-allowed' || code === 'auth/configuration-not-found') return '현재 이메일 로그인을 이용할 수 없습니다. 잠시 뒤 다시 시도해 주세요.';
  if (['auth/invalid-credential', 'auth/user-not-found', 'auth/wrong-password', 'auth/invalid-email'].includes(code)) return '이메일과 비밀번호를 확인해 주세요.';
  if (['UNAUTHORIZED', 'SESSION_EXPIRED', 'SESSION_REVOKED', 'auth/user-disabled'].includes(code)) return '로그인이 만료되었거나 계정이 비활성 상태입니다. 다시 로그인해 주세요.';
  if (code === 'CAPABILITY_REQUIRED' || code === 'ACCOUNT_SCOPE_REVOKED') return '현재 계정으로 접근할 수 없습니다. 담당자에게 권한을 확인해 주세요.';
  if (code === 'auth/too-many-requests') return '요청이 많아 잠시 로그인할 수 없습니다. 잠시 후 다시 시도해 주세요.';
  return fallback;
}
export async function firebaseLogin(email: string, password: string) {
  try { const auth = firebaseAuth(); await setPersistence(auth, browserSessionPersistence); return (await signInWithEmailAndPassword(auth, email.trim(), password)).user; }
  catch (error) { throw new Error(firebaseMessage((error as { code?: string }).code ?? 'CONNECTION_UNKNOWN')); }
}
export async function firebaseLogout() { await signOut(firebaseAuth()); }

const consentNotice = z.object({purpose: z.string(), items: z.string(), retention: z.string(), refusal: z.string()});
const signupPolicySchema = z.discriminatedUnion('enabled', [z.object({ enabled: z.literal(false) }), z.object({
  enabled: z.literal(true), version: z.string().min(1), notice: consentNotice, updates: consentNotice,
})]);
export type SignupPolicy = Extract<z.infer<typeof signupPolicySchema>, {enabled: true}>;

export async function loadSignupPolicy(signal: AbortSignal) {
  const response = await fetch('/api/auth/signup/policy', {
    credentials: 'omit', cache: 'no-store', redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(10_000)]),
  });
  if (!response.ok) throw new Error('현재 회원가입 안내를 불러오지 못했습니다. 새로고침해 주세요.');
  return signupPolicySchema.parse(await response.json());
}

export async function firebaseSignup(email: string, password: string, version: string, updatesAccepted: boolean) {
  // Use an in-memory Firebase app so an unfinished registration cannot replace a portal login session.
  const app = getApps().find(item => item.name === 'duolink-signup') ?? initializeApp(firebaseConfig, 'duolink-signup');
  const auth = getAuth(app);
  try {
    await setPersistence(auth, inMemoryPersistence);
    const credentials = await createUserWithEmailAndPassword(auth, email, password).catch(error => {
      if (error.code !== 'auth/email-already-in-use') throw error;
      // A previous attempt may have created Auth before the permission transaction succeeded.
      return signInWithEmailAndPassword(auth, email, password);
    });
    const response = await firebaseRequest('/api/auth/signup', 'POST', {policy_version: version, accepted: true, updates_accepted: updatesAccepted}, {user: credentials.user});
    return z.object({status: z.enum(['registered', 'already_registered'])}).parse(await response.json()).status;
  } catch (error) {
    const code = (error as {code?: string}).code;
    if (code === 'SIGNUP_POLICY_CHANGED') throw new Error('회원가입 안내가 변경됐습니다. 새로고침한 뒤 다시 확인해 주세요.');
    if (code === 'SIGNUP_DISABLED') throw new Error('현재 회원가입 접수가 열려 있지 않습니다.');
    if (code === 'auth/weak-password') throw new Error('비밀번호가 Firebase의 보안 기준을 충족하지 않습니다. 다른 비밀번호를 사용해 주세요.');
    if (code === 'auth/invalid-credential' || code === 'auth/wrong-password') throw new Error('이 이메일로 가입할 수 없습니다. 기존 계정이라면 로그인에서 확인해 주세요.');
    if (code?.startsWith('auth/')) throw new Error(firebaseMessage(code));
    throw new Error('계정 등록을 마치지 못했습니다. 같은 이메일과 비밀번호로 다시 시도해 주세요.');
  } finally {
    await signOut(auth).catch(() => { /* In-memory state disappears when the page closes. */ });
  }
}

export async function updatesPreference(method: 'GET' | 'DELETE' = 'GET', signal?: AbortSignal) {
  const response = await firebaseRequest('/api/auth/updates', method, undefined, {signal});
  return z.object({subscribed: z.boolean()}).parse(await response.json()).subscribed;
}

export async function requestUpdatesEmailVerification() {
  const user = firebaseAuth().currentUser;
  if (!user) throw new Error('로그인한 뒤 다시 시도해 주세요.');
  await user.reload();
  if (user.emailVerified) return '이메일 확인이 완료된 계정입니다.';
  await sendEmailVerification(user);
  return '가입한 이메일로 확인 링크를 보냈습니다.';
}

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

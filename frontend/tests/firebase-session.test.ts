import { afterEach, expect, it, vi } from 'vitest';
import type { User } from 'firebase/auth';
import { loadFirebaseSession } from '../src/services/firebaseAuth';

afterEach(() => vi.unstubAllGlobals());
it('deduplicates one SDK session but gives a fresh sign-in to the same UID its own verification', async () => {
  const replies: ((response: Response) => void)[] = [];
  const fetcher = vi.fn(() => new Promise<Response>(resolve => replies.push(resolve)));
  vi.stubGlobal('fetch', fetcher);
  const oldToken = vi.fn(async () => 'opaque-old'), newToken = vi.fn(async () => 'opaque-new');
  const firstUser = { uid: 'same-user', getIdToken: oldToken } as unknown as User;
  const nextUser = { uid: 'same-user', getIdToken: newToken } as unknown as User;
  const first = loadFirebaseSession(firstUser), duplicate = loadFirebaseSession(firstUser);
  const next = loadFirebaseSession(nextUser);
  await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  replies[1]!(new Response(JSON.stringify({ uid: 'same-user', role: 'USER', expires_at: 2000000000 })));
  replies[0]!(new Response(JSON.stringify({ uid: 'same-user', role: 'ADMIN', expires_at: 1999999999 })));
  expect((await next).role).toBe('USER');
  expect((await first).role).toBe('ADMIN');
  expect(await duplicate).toEqual(await first);
  expect(oldToken).toHaveBeenCalledOnce(); expect(newToken).toHaveBeenCalledOnce();
});

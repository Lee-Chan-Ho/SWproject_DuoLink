import { useEffect, useState } from 'react';
import { firebaseAuth } from '../services/firebaseAuth';
import { FinalBackendApi } from '../services/game/finalBackend';
import { accountStorage, type MockAccount } from '../services/mockAuth';
import { FinalGamePage } from '../pages/FinalGamePage';

export function FirebaseFinalGame({ account, voiceTarget, screen, homeRequest }: { account: MockAccount; voiceTarget: HTMLElement | null; screen: 'game' | 'voice' | 'hidden'; homeRequest: number }) {
  const [runtime] = useState(() => {
    const storage = accountStorage({ ...account, id: 'firebase-final:' + account.id }, sessionStorage);
    const authenticatedFetch: typeof fetch = async (path, init) => {
      const user = firebaseAuth().currentUser;
      if (typeof path !== 'string' || !path.startsWith('/api/') || user?.uid !== account.id) {
        throw new Error('Invalid game authentication');
      }
      init?.signal?.throwIfAborted();
      const token = await user.getIdToken();
      init?.signal?.throwIfAborted();
      if (firebaseAuth().currentUser !== user) throw new Error('Game account changed');
      const headers = new Headers(init?.headers);
      headers.set('Authorization', 'Bearer ' + token);
      return fetch(path, { ...init, headers });
    };
    return {storage, api: new FinalBackendApi(authenticatedFetch, storage)};
  });
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  useEffect(() => {
    if (screen === 'hidden' || state !== 'loading') return;
    let current = true;
    void runtime.api.loadAccountSave().then(() => { if (current) setState('ready'); })
      .catch(() => { if (current) setState('error'); });
    return () => { current = false; };
  }, [runtime, screen, state]);

  return <>
    <FinalGamePage api={runtime.api} storage={runtime.storage} accountSave accountVoiceScope={`firebase:${account.id}`} voiceTarget={voiceTarget} homeRequest={homeRequest}
      screen={screen === 'game' && state !== 'ready' ? 'hidden' : screen} />
    {screen === 'game' && state === 'loading' && <main className="portal-denied" role="status">계정의 게임 저장을 확인하고 있습니다.</main>}
    {screen === 'game' && state === 'error' && <main className="portal-denied"><p role="alert">게임 저장을 확인하지 못했습니다. 로그인 상태와 게임 서버 연결을 확인해 주세요.</p>
      <button type="button" onClick={() => setState('loading')}>다시 확인</button></main>}
  </>;
}

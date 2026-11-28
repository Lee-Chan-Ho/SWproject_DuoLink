import { afterEach, describe, expect, it, vi } from 'vitest';
import { GameStore } from '../src/state/gameStore';
import { MockGameApi } from '../src/services/game/mock';
import { GameApiError } from '../src/services/game/api';
import type { RequestStatus } from '../src/types/game';

afterEach(() => vi.useRealTimers());
async function setup() {
  const api = new MockGameApi(); const store = new GameStore(api, 1000, 2);
  await store.start(); return { api, store };
}
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}

describe('confirmed turn state', () => {
  it('blocks empty input and commits each confirmed message once', async () => {
    const { api, store } = await setup(); const send = vi.spyOn(api, 'sendTurn');
    store.setDraft('  \n '); await store.submit(); expect(send).not.toHaveBeenCalled();
    store.setDraft('안녕\n같이 이야기할래?'); await store.submit();
    expect(store.getSnapshot().messages).toHaveLength(3);
    expect(store.getSnapshot().snapshot?.state_version).toBe(1);
    expect(store.getSnapshot().draft).toBe('');
  });
  it('keeps unconfirmed text out of committed dialogue and blocks duplicate submissions', async () => {
    const { api, store } = await setup(); const reply = deferred<RequestStatus>();
    const send = vi.spyOn(api, 'sendTurn').mockReturnValue(reply.promise);
    store.setDraft('전송할 말'); const first = store.submit(); await store.submit();
    expect(send).toHaveBeenCalledOnce(); expect(store.getSnapshot().messages).toHaveLength(1);
    store.setDraft('다른 말'); expect(store.getSnapshot().draft).toBe('전송할 말');
    reply.resolve({ status: 'FAILED', request_id: send.mock.calls[0][1].request_id, code: 'GENERATION_FAILED', retryable: true });
    await first;
    expect(store.getSnapshot().phase).toBe('failed'); expect(store.getSnapshot().draft).toBe('전송할 말');
  });
  it('recovers a committed turn after its response is lost without a second POST', async () => {
    const { api, store } = await setup(); const original = api.sendTurn.bind(api);
    const send = vi.spyOn(api, 'sendTurn').mockImplementationOnce(async (session, request) => {
      await original(session, request); throw new GameApiError('NETWORK_UNCONFIRMED', '', true);
    });
    store.setDraft('답변이 유실된 말'); await store.submit();
    expect(store.getSnapshot().phase).toBe('uncertain'); expect(store.getSnapshot().snapshot?.state_version).toBe(0);
    await store.checkResult(); await store.checkResult();
    expect(send).toHaveBeenCalledOnce(); expect(store.getSnapshot().messages).toHaveLength(3);
    expect(store.getSnapshot().snapshot?.state_version).toBe(1); expect(store.getSnapshot().draft).toBe('');
  });
  it('does not treat a missing request record as permission to send a new request', async () => {
    const { api, store } = await setup();
    const send = vi.spyOn(api, 'sendTurn').mockRejectedValueOnce(new GameApiError('NETWORK_UNCONFIRMED', '', true));
    store.setDraft('보관되는 입력'); await store.submit(); await store.checkResult();
    expect(store.getSnapshot().pending?.mayReplay).toBe(true); expect(send).toHaveBeenCalledOnce();
    await store.submit(); expect(send).toHaveBeenCalledOnce();
    await store.replaySameRequest();
    expect(send).toHaveBeenCalledTimes(2); expect(send.mock.calls[0]).toEqual(send.mock.calls[1]);
    expect(store.getSnapshot().messages).toHaveLength(3);
  });
  it('refreshes conflicts without silently resending the preserved draft', async () => {
    const { api, store } = await setup(); const session = store.getSnapshot().snapshot!;
    await api.sendTurn(session.session_id, { request_id: 'external_turn', expected_state_version: 0, message: '다른 확정 대사' });
    const send = vi.spyOn(api, 'sendTurn'); store.setDraft('보존할 말'); await store.submit();
    expect(store.getSnapshot().phase).toBe('conflict'); await store.refreshSession();
    expect(send).toHaveBeenCalledOnce(); expect(store.getSnapshot().draft).toBe('보존할 말');
    expect(store.getSnapshot().snapshot?.state_version).toBe(1);
    await store.submit(); expect(send.mock.calls[1][1].expected_state_version).toBe(1);
  });
  it('discards a late turn result after leaving the session', async () => {
    const { api, store } = await setup(); const original = api.sendTurn.bind(api); const reply = deferred<RequestStatus>();
    vi.spyOn(api, 'sendTurn').mockImplementationOnce(async (session, request) => {
      const result = await original(session, request); await reply.promise; return result;
    });
    store.setDraft('이전 세션 입력'); const pending = store.submit(); store.reset(); await store.start();
    const current = store.getSnapshot().snapshot!;
    reply.resolve({ status: 'PENDING', request_id: 'irrelevant' }); await pending;
    expect(store.getSnapshot().snapshot).toEqual(current); expect(store.getSnapshot().messages).toHaveLength(1);
  });
  it('rejects an older approved response instead of moving the displayed turn backwards', async () => {
    const { api, store } = await setup(); store.setDraft('첫번째'); await store.submit();
    const current = store.getSnapshot().snapshot!;
    vi.spyOn(api, 'sendTurn').mockImplementation(async (_session, request) => ({
      status: 'SUCCEEDED', request_id: request.request_id, result: { ...current, request_id: request.request_id },
    }));
    store.setDraft('두번째'); await store.submit();
    expect(store.getSnapshot().phase).toBe('uncertain'); expect(store.getSnapshot().snapshot).toEqual(current);
    expect(store.getSnapshot().draft).toBe('두번째');
  });
  it('reuses the original creation id when confirming an unresolved new game', async () => {
    const api = new MockGameApi(); const create = vi.spyOn(api, 'createSession').mockRejectedValueOnce(new Error('lost'));
    const store = new GameStore(api); await store.start(); await store.start();
    expect(create.mock.calls[0]).toEqual(create.mock.calls[1]); expect(store.getSnapshot().snapshot).not.toBeNull();
  });
  it('preserves a newer presentation revision when refreshing the same committed context', async () => {
    const api = new MockGameApi(); const create = api.createSession.bind(api);
    vi.spyOn(api, 'createSession').mockImplementation(async (scenario, id) => {
      const result = await create(scenario, id);
      return { ...result, composition: { ...result.composition, composition_revision: 3, composition_id: 'cmp_newer' } };
    });
    const store = new GameStore(api); await store.start();
    vi.spyOn(api, 'sendTurn').mockRejectedValue(new GameApiError('STATE_CONFLICT', '', false, 409));
    store.setDraft('보존'); await store.submit(); await store.refreshSession();
    expect(store.getSnapshot().snapshot?.composition.composition_revision).toBe(3);
    expect(store.getSnapshot().draft).toBe('보존');
  });
  it('stops automatic status checks at the bounded polling limit', async () => {
    vi.useFakeTimers(); const { api, store } = await setup();
    vi.spyOn(api, 'sendTurn').mockImplementation(async (_session, request) => ({ status: 'PENDING', request_id: request.request_id }));
    const check = vi.spyOn(api, 'requestStatus').mockImplementation(async (_session, id) => ({ status: 'PENDING', request_id: id }));
    store.setDraft('기다리는 말'); await store.submit();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(check).toHaveBeenCalledTimes(2); expect(store.getSnapshot().phase).toBe('uncertain');
    store.reset(); expect(vi.getTimerCount()).toBe(0);
  });
});

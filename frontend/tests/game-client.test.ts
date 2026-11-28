import { describe, expect, it, vi } from 'vitest';
import fixture from '../../contracts/fixtures/game-snapshot.json';
import { createGameApi, HttpGameApi } from '../src/services/game/client';
import { MockGameApi } from '../src/services/game/mock';

describe('explicit mock adapter', () => {
  it('uses HTTP by default and requires an explicit mock choice', () => {
    expect(createGameApi('http').mode).toBe('http');
    expect(createGameApi('mock').mode).toBe('mock');
    expect(() => createGameApi('fallback')).toThrow();
  });
  it('replays the same request and preserves only one committed turn', async () => {
    const api = new MockGameApi();
    const session = await api.createSession('scenario_a', 'create_a');
    const request = { request_id: 'req_a', expected_state_version: 0, message: '같이 이야기할래?' };
    const first = await api.sendTurn(session.session_id, request);
    expect(await api.sendTurn(session.session_id, request)).toEqual(first);
    expect(await api.requestStatus(session.session_id, request.request_id)).toEqual(first);
    expect((await api.listMessages(session.session_id)).messages).toHaveLength(3);
    expect((await api.resumeSession(session.session_id)).state_version).toBe(1);
    await expect(api.sendTurn(session.session_id, { ...request, message: '다른 내용' })).rejects.toMatchObject({ code: 'REQUEST_ID_CONFLICT' });
    await expect(api.sendTurn(session.session_id, { ...request, request_id: 'req_b' })).rejects.toMatchObject({ code: 'STATE_CONFLICT' });
  });
  it('never mutates stored results through objects returned to the UI', async () => {
    const api = new MockGameApi();
    const first = await api.createSession('scenario_a', 'create_a');
    first.messages[0].content = 'mutated';
    expect((await api.resumeSession(first.session_id)).messages[0].content).not.toBe('mutated');
  });
});

describe('HTTP adapter', () => {
  it('sends credentials and CSRF with the caller request id', async () => {
    const response = { ...fixture, request_id: 'req_a' };
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(new Response(JSON.stringify(response)));
    const api = new HttpGameApi(fetcher, () => 'csrf_test');
    await api.sendTurn('session_fixture', { request_id: 'req_a', expected_state_version: 0, message: '안녕' });
    expect(fetcher).toHaveBeenCalledOnce();
    expect(fetcher.mock.calls[0][1]).toMatchObject({ credentials: 'same-origin', headers: { 'X-CSRF-Token': 'csrf_test' } });
    expect(JSON.parse(String(fetcher.mock.calls[0][1]?.body)).request_id).toBe('req_a');
  });
  it('does not automatically resubmit when the write response is lost', async () => {
    const fetcher = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('lost response'));
    const api = new HttpGameApi(fetcher, () => 'csrf_test');
    await expect(api.sendTurn('session_fixture', { request_id: 'req_a', expected_state_version: 0, message: '안녕' }))
      .rejects.toMatchObject({ code: 'NETWORK_UNCONFIRMED' });
    expect(fetcher).toHaveBeenCalledOnce();
  });
  it('rejects missing CSRF before sending a mutation', async () => {
    const fetcher = vi.fn<typeof fetch>();
    await expect(new HttpGameApi(fetcher, () => undefined).createSession('scenario_a', 'req_a'))
      .rejects.toMatchObject({ code: 'CSRF_TOKEN_REQUIRED' });
    expect(fetcher).not.toHaveBeenCalled();
  });
  it('rejects another session or another request instead of accepting a valid but unrelated snapshot', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify(fixture)))
      .mockResolvedValueOnce(new Response(JSON.stringify(fixture)));
    const api = new HttpGameApi(fetcher, () => 'csrf_test');
    await expect(api.resumeSession('other_session')).rejects.toMatchObject({ code: 'CONTRACT_MISMATCH' });
    await expect(api.sendTurn('session_fixture', { request_id: 'different_request', expected_state_version: 0, message: '안녕' }))
      .rejects.toMatchObject({ code: 'CONTRACT_MISMATCH' });
  });
  it('preserves the server conflict code and accepts an unchanged presentation', async () => {
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(new Response(JSON.stringify({ code: 'STATE_CONFLICT', message: '충돌', retryable: false, request_id: 'req_a' }), { status: 409 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    const api = new HttpGameApi(fetcher, () => 'csrf_test');
    await expect(api.resumeSession('session_fixture')).rejects.toMatchObject({ code: 'STATE_CONFLICT', status: 409 });
    expect(await api.presentation('session_fixture', 'ctx_fixture', 1)).toBeNull();
  });
});

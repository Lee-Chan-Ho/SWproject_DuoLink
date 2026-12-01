import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { requestWithDeadline } from '../src/services/firebaseTransport';

beforeEach(() => vi.useFakeTimers());
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
const never = () => new Promise<string>(() => {});

it('buffers private WAV under its audio limit while retaining the smaller JSON limit', async () => {
  vi.stubGlobal('fetch',vi.fn().mockResolvedValueOnce(new Response(new Uint8Array(3*1024*1024),{headers:{'Content-Type':'audio/wav'}}))
    .mockResolvedValueOnce(new Response('too large',{headers:{'Content-Type':'audio/wav','Content-Length':String(11*1024*1024)}})));
  expect((await (await requestWithDeadline('/api/voice/jobs/one/content','GET',undefined,async ()=>'opaque')).blob()).size).toBe(3*1024*1024);
  await expect(requestWithDeadline('/api/voice/jobs/two/content','GET',undefined,async ()=>'opaque')).rejects.toMatchObject({code:'RESPONSE_BYTES_LIMIT'});
});

it('limits stalled token acquisition without dispatching a write or treating it as uncertain', async () => {
  const fetcher = vi.fn(); vi.stubGlobal('fetch', fetcher);
  const result = requestWithDeadline('/api/media-review/decisions', 'POST', { review_id: 'same-id' }, never);
  const check = expect(result).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT', uncertain: false });
  await vi.advanceTimersByTimeAsync(30_000); await check;
  expect(fetcher).not.toHaveBeenCalled();
});

it('aborts stalled headers and preserves uncertainty after dispatching a write', async () => {
  let signal: AbortSignal | undefined;
  vi.stubGlobal('fetch', vi.fn((_url, options) => { signal = options.signal; return new Promise(() => {}); }));
  const result = requestWithDeadline('/api/media-review/decisions', 'POST', { review_id: 'same-id' }, async () => 'opaque');
  const check = expect(result).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT', uncertain: true });
  await vi.advanceTimersByTimeAsync(30_000); await check;
  expect(signal?.aborted).toBe(true);
});

it('also limits a stalled response body after headers have arrived', async () => {
  const cancel = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async () => new Response(new ReadableStream({ cancel }), { headers: { 'Content-Type': 'image/png' } })));
  const result = requestWithDeadline('/api/assets/image/content', 'GET', undefined, async () => 'opaque');
  const check = expect(result).rejects.toMatchObject({ code: 'REQUEST_TIMEOUT', uncertain: false });
  await vi.advanceTimersByTimeAsync(30_000); await check;
  expect(cancel).toHaveBeenCalledOnce();
});

it('cancels a read when leaving a view and never dispatches an already cancelled request', async () => {
  const fetcher = vi.fn(() => new Promise(() => {})); vi.stubGlobal('fetch', fetcher);
  const controller = new AbortController();
  const result = requestWithDeadline('/api/assets', 'GET', undefined, async () => 'opaque', controller.signal);
  const check = expect(result).rejects.toMatchObject({ code: 'REQUEST_CANCELLED', uncertain: false });
  await vi.advanceTimersByTimeAsync(0); controller.abort(); await check;
  const aborted = new AbortController(); aborted.abort();
  await expect(requestWithDeadline('/api/assets', 'GET', undefined, async () => 'opaque', aborted.signal)).rejects.toMatchObject({ code: 'REQUEST_CANCELLED', uncertain: false });
  expect(fetcher).toHaveBeenCalledOnce();
});

it('keeps definitive errors distinct from successful buffered JSON and bounds oversized bodies', async () => {
  vi.stubGlobal('fetch', vi.fn()
    .mockResolvedValueOnce(new Response('{"code":"ASSET_VERSION_CONFLICT"}', { status: 409 }))
    .mockResolvedValueOnce(new Response('{"assets":[]}', { headers: { 'Content-Type': 'application/json' } }))
    .mockResolvedValueOnce(new Response('x', { headers: { 'Content-Length': '999999999' } })));
  await expect(requestWithDeadline('/api/media-review/decisions', 'POST', {}, async () => 'opaque')).rejects.toMatchObject({ code: 'ASSET_VERSION_CONFLICT', uncertain: false });
  const response = await requestWithDeadline('/api/assets', 'GET', undefined, async () => 'opaque');
  expect(await response.json()).toEqual({ assets: [] });
  await expect(requestWithDeadline('/api/assets', 'GET', undefined, async () => 'opaque')).rejects.toMatchObject({ code: 'RESPONSE_BYTES_LIMIT' });
});

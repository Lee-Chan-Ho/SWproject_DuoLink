import { describe, expect, it, vi } from 'vitest';
import { BackendGameApi } from '../src/services/game/backend';
import { BackendSessionStorage } from '../src/services/game/backendSessionStorage';
import { backendSnapshot, backendMessage } from '../src/services/game/backendSnapshotMapper';
import { backendStateSchema, backendMessageSchema, backendTurnSchema } from '../src/types/backendGame';
import { GameStore, mergeMessages } from '../src/state/gameStore';
import { createGameApi } from '../src/services/game/client';
import type { BackendState, BackendMessage } from '../src/types/backendGame';
import type { TurnRequest, RequestStatus } from '../src/types/game';
import { GameApiError } from '../src/services/game/api';

class MemoryStorage implements Storage {
  map = new Map<string, string>(); fail = false;
  get length() { return this.map.size; }
  clear() { this.map.clear(); }
  getItem(k: string) { return this.map.get(k) ?? null; }
  key(i: number) { return [...this.map.keys()][i] ?? null; }
  removeItem(k: string) { this.map.delete(k); }
  setItem(k: string, v: string) { if (this.fail) throw new Error(); this.map.set(k, v); }
}
const initial = (): BackendState => ({ session_id: 'session_b', state_version: 0, world_id: 'director_demo',
  scenario_version: 2, scenario_digest: 'a'.repeat(64), scene: { location_id: 'location_01', character_id: 'character_01', emotion: 'neutral', revision: 0 },
  story: { active_event_id: 'event_01', event_status: { event_01: 'ACTIVE' }, event_results: {}, ending_id: null },
  relationships: { character_01: { affection: 50, trust: 50, status: 'NEW' } }, pending_actions: [] });
const message = (id = 1, turn = 'request_b', speaker: 'PLAYER' | 'CHARACTER' = 'PLAYER'): BackendMessage => ({ message_id: id, turn_id: turn,
  created_at: '2026-01-01T00:00:00Z', speaker, character_id: speaker === 'CHARACTER' ? 'character_01' : null, content: speaker === 'PLAYER' ? '안녕' : '반가워.' });
const request: TurnRequest = { request_id: 'request_b', expected_state_version: 0, message: '안녕' };
const deferred = <T,>() => { let resolve!: (value: T) => void; const promise = new Promise<T>(r => { resolve = r; }); return { promise, resolve }; };
function server() {
  let state = initial(); let log: BackendMessage[] = [];
  let drop = false, error: string | null = null;
  const bodies: TurnRequest[] = [], calls: { path: string; init: RequestInit }[] = [];
  const receipts = new Map<string, unknown>();
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input); calls.push({ path, init: init ?? {} });
    if (path === '/api/sessions') return Response.json({ state, session_token: 'synthetic-test-capability' }, { status: 201 });
    if (!(init?.headers as Record<string,string>)?.Authorization) return Response.json({ detail: { code: 'AUTH_REQUIRED', message: 'auth' } }, { status: 401 });
    if (path.endsWith('/turns')) {
      const body = JSON.parse(String(init?.body)) as TurnRequest; bodies.push(body);
      if (error) return Response.json({ detail: { code: error, message: 'detail' } }, { status: error === 'STORY_AI_UNAVAILABLE' ? 503 : 409 });
      if (receipts.has(body.request_id)) return Response.json(receipts.get(body.request_id));
      state = { ...state, state_version: state.state_version + 1 };
      const pair = [message(log.length + 1, body.request_id), message(log.length + 2, body.request_id, 'CHARACTER')]; pair[0].content = body.message;
      log.push(...pair); const receipt = { turn_id: body.request_id, state_version: state.state_version, messages: pair, scene: state.scene, story: state.story };
      receipts.set(body.request_id, receipt);
      if (drop) { drop = false; throw new TypeError('lost response'); }
      return Response.json(receipt);
    }
    if (path.includes('/messages')) return Response.json({ messages: log, next_before_id: null });
    return Response.json(state);
  });
  return { fetcher, calls, bodies, state: () => state, log: () => log,
    advance: () => { state = { ...state, state_version: state.state_version + 1 }; },
    end: (ending: 'NORMAL' | 'BAD' | 'HAPPY') => { state = { ...state, story: { ...state.story, active_event_id: null, event_status: { event_01: 'COMPLETED' }, ending_id: ending } }; },
    drop: () => { drop = true; }, error: (code: string | null) => { error = code; } };
}
async function setup() {
  const network = server(), storage = new MemoryStorage(), api = new BackendGameApi(network.fetcher, storage);
  const store = new GameStore(api); await store.start(); return { network, storage, api, store };
}
describe('B wire contract and mapping', () => {
  it('preserves actual scene/story/full state and uses explicitly local non-generating composition', () => {
    const state = initial(), snapshot = backendSnapshot(state, [message()]);
    expect(snapshot.backend).toEqual(state); expect(snapshot.scene.location_id).toBe('location_01');
    expect(snapshot.scene.characters[0].emotion).toBe(state.scene.emotion);
    expect(snapshot.context_id.startsWith('local_b_')).toBe(true); expect(snapshot.scene.generation_allowed).toBe(false);
    expect(snapshot.composition.pending_job_ids).toEqual([]); expect(snapshot.composition.fallback_used).toBe(true);
  });
  it('maps maximum exact integer ID and raw turn ID consistently in replay and LOG', () => {
    const raw = message(Number.MAX_SAFE_INTEGER, 'raw.turn:unicode'); const ui = backendMessage(raw);
    expect(ui.sequence).toBe(Number.MAX_SAFE_INTEGER); expect(ui.turn_id).toBe(raw.turn_id);
    expect(mergeMessages([ui], [backendMessage(raw)])).toHaveLength(1);
  });
  it.each([Number.MAX_SAFE_INTEGER + 1, 1.5, -1, 0])('rejects unsafe/nonpositive message ID %s', id => {
    expect(backendMessageSchema.safeParse(message(id)).success).toBe(false);
  });
  it.each(['scene', 'relationships', 'story', 'scenario_digest'])('rejects malformed actual %s', field => {
    expect(backendStateSchema.safeParse({ ...initial(), [field]: field === 'scenario_digest' ? 'invalid-digest' : null }).success).toBe(false);
  });
  it('rejects unknown DTO fields and inconsistent story/character', () => {
    expect(backendStateSchema.safeParse({ ...initial(), composition: {} }).success).toBe(false);
    const state = initial(); state.story.ending_id = 'HAPPY'; expect(backendStateSchema.safeParse(state).success).toBe(false);
    delete state.relationships.character_01; expect(backendStateSchema.safeParse(state).success).toBe(false);
  });
  it('rejects receipts with split turn identities', () => {
    expect(backendTurnSchema.safeParse({ turn_id: 'x', state_version: 1, scene: initial().scene, story: initial().story,
      messages: [message(1, 'x'), message(2, 'other', 'CHARACTER')] }).success).toBe(false);
  });
});
describe('B adapter and tab persistence', () => {
  it('creates director_demo without proposal idempotency/CSRF fields and authenticates real paths only', async () => {
    const { network, api } = await setup(); await api.sendTurn('session_b', request);
    expect(JSON.parse(String(network.calls[0].init.body))).toEqual({ world_id: 'director_demo' });
    expect(network.calls.every(c => !(c.init.headers as Record<string,string>)['X-CSRF-Token'])).toBe(true);
    expect(network.calls.slice(1).every(c => Boolean((c.init.headers as Record<string,string>).Authorization?.startsWith('Bearer ')))).toBe(true);
    expect(network.calls.some(c => /requests|presentation|dev_ollama/.test(c.path))).toBe(false);
    expect(network.calls.every(c => c.init.credentials === 'omit')).toBe(true);
  });
  it('suppresses concurrent non-idempotent creation', async () => {
    const wait = deferred<Response>(), fetcher = vi.fn(() => wait.promise), api = new BackendGameApi(fetcher, new MemoryStorage());
    const first = api.createSession('director_demo', 'first');
    await expect(api.createSession('director_demo', 'second')).rejects.toMatchObject({ code: 'CREATE_IN_PROGRESS' });
    wait.resolve(Response.json({ state: initial(), session_token: 'synthetic' })); await first; expect(fetcher).toHaveBeenCalledTimes(1);
  });
  it('does not resend lost creation and gives truthful separate-session warning', async () => {
    const fetcher = vi.fn(async () => { throw new TypeError(); }), store = new GameStore(new BackendGameApi(fetcher, new MemoryStorage()));
    await store.start(); expect(fetcher).toHaveBeenCalledTimes(1); expect(store.getSnapshot().notice).toContain('별도 세션');
    expect(store.getSnapshot().snapshot).toBeNull();
  });
  it('does not send a protected request when token is missing', async () => {
    const fetcher = vi.fn(); await expect(new BackendGameApi(fetcher, new MemoryStorage()).resumeSession('missing')).rejects.toMatchObject({ code: 'SESSION_TOKEN_MISSING' });
    expect(fetcher).not.toHaveBeenCalled();
  });
  it('reports storage failure and refuses turn POST unless original payload can be persisted', async () => {
    const { storage, api, network } = await setup(); storage.fail = true;
    await expect(api.sendTurn('session_b', request)).rejects.toMatchObject({ code: 'PENDING_SAVE_FAILED' });
    expect(network.bodies).toHaveLength(0); expect(api.saveNotice).toContain('전송하지');
  });
  it('retains new-session credentials in memory and warns when tab storage fails', async () => {
    const storage = new MemoryStorage(); storage.fail = true; const network = server(), api = new BackendGameApi(network.fetcher, storage);
    await api.createSession('director_demo', 'new'); api.selectSession('session_b');
    expect((await api.resumeSession('session_b')).session_id).toBe('session_b'); expect(api.saveNotice).toBeTruthy();
  });
  it('never writes tokens or messages to development/localStorage archives', async () => {
    const { storage } = await setup(); expect([...storage.map.keys()].every(k => k.startsWith('duolink.backend-session.v1.local-preview.'))).toBe(true);
    expect([...storage.map.values()].some(v => v.includes('relationships'))).toBe(false);
  });
  it('rejects damaged storage and keeps old sessions when selecting a new one', () => {
    const storage = new MemoryStorage(), archive = new BackendSessionStorage(storage);
    archive.create('old', 'synthetic1'); archive.select('old'); archive.create('new', 'synthetic2'); archive.select('new');
    expect(Boolean(archive.read('old').session_token)).toBe(true);
    storage.setItem('duolink.backend-session.v1.local-preview.selected', 'broken');
    expect(() => new BackendSessionStorage(storage).saved()).toThrow(GameApiError);
  });
  it('maps integer LOG cursor and preserves page-boundary messages', async () => {
    const storage = new MemoryStorage(), archive = new BackendSessionStorage(storage); archive.create('session_b','synthetic');
    const fetcher = vi.fn<typeof fetch>(async () => Response.json({ messages: [message(11, 'split', 'CHARACTER')], next_before_id: 11 }));
    const page = await new BackendGameApi(fetcher, storage).listMessages('session_b', '42');
    expect(String(fetcher.mock.calls[0][0])).toContain('before_id=42'); expect(page.next_before).toBe('11'); expect(page.messages[0].sequence).toBe(11);
  });
  it.each(['1.5','0','-1','9007199254740992','abc'])('rejects invalid LOG cursor %s before network', async before => {
    const fetcher = vi.fn(); await expect(new BackendGameApi(fetcher,new MemoryStorage()).listMessages('session_b',before)).rejects.toMatchObject({ code:'INVALID_CURSOR' }); expect(fetcher).not.toHaveBeenCalled();
  });
  it('keeps explicit backend/mock/ollama/proposal-http modes', () => {
    expect(createGameApi('backend').mode).toBe('backend'); expect(createGameApi('mock').mode).toBe('mock');
    expect(createGameApi('ollama').mode).toBe('ollama'); expect(createGameApi('http').mode).toBe('http');
  });
});
describe('B GameStore recovery and errors', () => {
  it('restores already committed pending request after refresh and explicit identical replay without duplicate messages', async () => {
    const { network, storage, store } = await setup(); network.drop(); store.setDraft('  안녕  '); await store.submit();
    expect(store.getSnapshot().phase).toBe('uncertain'); expect(network.log()).toHaveLength(2);
    const restored = new GameStore(new BackendGameApi(network.fetcher, storage)); await restored.resume();
    expect(restored.getSnapshot().snapshot?.state_version).toBe(1); expect(restored.getSnapshot().pending?.request.expected_state_version).toBe(0);
    await restored.checkResult(); expect(restored.getSnapshot().pending).not.toBeNull();
    await restored.replaySameRequest(); expect(network.bodies[0]).toEqual(network.bodies[1]); expect(network.log()).toHaveLength(2);
    expect(restored.getSnapshot().messages).toHaveLength(2); expect(restored.getSnapshot().phase).toBe('idle');
  });
  it('preserves a newer server state while confirming an older canonical receipt', async () => {
    const { network, store } = await setup(); network.drop(); store.setDraft('안녕'); await store.submit(); network.advance();
    await store.checkResult(); expect(store.getSnapshot().snapshot?.state_version).toBe(2);
    await store.replaySameRequest(); expect(store.getSnapshot().snapshot?.state_version).toBe(2); expect(network.log()).toHaveLength(2);
  });
  it('does not infer request success from a version increase', async () => {
    const { network, store } = await setup(); network.error('STORY_AI_UNAVAILABLE'); store.setDraft('안녕'); await store.submit(); network.advance();
    await store.checkResult(); expect(store.getSnapshot().pending).not.toBeNull(); expect(store.getSnapshot().phase).toBe('uncertain');
    expect(network.bodies).toHaveLength(1);
  });
  it('ignores late responses after reset without selecting the abandoned session', async () => {
    const wait = deferred<Response>(), storage = new MemoryStorage(), api = new BackendGameApi(vi.fn(() => wait.promise), storage), store = new GameStore(api);
    const start = store.start(); store.reset(); wait.resolve(Response.json({ state: initial(), session_token: 'synthetic' })); await start;
    expect(store.getSnapshot().snapshot).toBeNull(); expect(api.savedSessionId()).toBeNull();
  });
  it('keeps recovered draft on STATE_CONFLICT until latest-state confirmation', async () => {
    const { network, store, api } = await setup(); network.error('STATE_CONFLICT'); store.setDraft('안녕'); await store.submit();
    expect(store.getSnapshot().phase).toBe('conflict'); expect(api.pendingRequest('session_b')).toBeNull();
    network.error(null); await store.refreshSession(); expect(store.getSnapshot().draft).toBe('안녕'); expect(network.bodies).toHaveLength(1);
  });
  it('distinguishes REQUEST_CONFLICT from state refresh', async () => {
    const { network, store } = await setup(); network.error('REQUEST_CONFLICT'); store.setDraft('안녕'); await store.submit();
    expect(store.getSnapshot().phase).toBe('failed'); expect(store.getSnapshot().notice).toContain('동일 요청 ID'); expect(store.getSnapshot().draft).toBe('안녕');
  });
  it.each(['AUTH_REQUIRED','SESSION_NOT_FOUND','WORLD_NOT_FOUND','SCENARIO_UNAVAILABLE','VALIDATION_ERROR','STORY_CONTEXT_TOO_LARGE'])('handles definitive %s without fabricated progress', async code => {
    const { network, store } = await setup(); network.error(code); store.setDraft('안녕'); await store.submit();
    expect(store.getSnapshot().snapshot?.state_version).toBe(0); expect(store.getSnapshot().draft).toBe('안녕'); expect(store.getSnapshot().phase).toBe('failed');
  });
  it.each(['STORY_AI_INVALID_RESPONSE','STORY_AI_UNAVAILABLE','DATABASE_ERROR'])('preserves canonical pending input on %s', async code => {
    const { network, store } = await setup(); network.error(code); store.setDraft('안녕'); await store.submit();
    expect(store.getSnapshot().phase).toBe('uncertain'); expect(store.getSnapshot().pending?.request.message).toBe('안녕'); expect(store.getSnapshot().snapshot?.state_version).toBe(0);
  });
  it.each(['NORMAL','BAD','HAPPY'] as const)('restores %s and blocks new submissions in Store', async ending => {
    const { network, storage } = await setup(); network.end(ending);
    const store = new GameStore(new BackendGameApi(network.fetcher,storage)); await store.resume(); store.setDraft('new'); await store.submit();
    expect(store.getSnapshot().snapshot?.backend?.story.ending_id).toBe(ending); expect(network.bodies).toHaveLength(0); expect(store.getSnapshot().draft).toBe('');
  });
  it('refreshes ended-session errors into read-only ending state', async () => {
    const { network, store } = await setup(); network.end('HAPPY'); network.error('SESSION_ENDED'); store.setDraft('안녕'); await store.submit();
    await vi.waitFor(() => expect(store.getSnapshot().snapshot?.backend?.story.ending_id).toBe('HAPPY'));
    expect(store.getSnapshot().phase).toBe('idle');
  });
  it('does not call nonexistent media/presentation or request-status routes', async () => {
    const { api, store, network } = await setup(); await store.refreshPresentation(); expect(await api.presentation()).toBeNull();
    expect(network.calls).toHaveLength(1); await expect(api.requestStatus()).rejects.toMatchObject({ code:'REPOST_REQUIRED' }); expect(network.calls).toHaveLength(1);
  });
});

describe('shared-store compatibility boundaries', () => {
  it('does not weaken mock/ollama pending version checks', async () => {
    const network=server(), api=new BackendGameApi(network.fetcher,new MemoryStorage());
    await api.createSession('director_demo','create');api.selectSession('session_b');network.advance();
    const legacy = Object.create(api) as BackendGameApi;
    Object.defineProperty(legacy,'mode',{value:'mock'});
    vi.spyOn(legacy,'pendingRequest').mockReturnValue(request);
    const store=new GameStore(legacy);await store.resume();expect(store.getSnapshot().snapshot).toBeNull();expect(store.getSnapshot().phase).toBe('failed');
  });
  it('drops a late previous-session turn after resetting and starting a new game', async () => {
    const {api,store}=await setup();const wait=deferred<RequestStatus>();vi.spyOn(api,'sendTurn').mockImplementation(()=>wait.promise);
    store.setDraft('안녕');const sending=store.submit();store.reset();
    const next={...initial(),session_id:'new_session'};vi.spyOn(api,'createSession').mockResolvedValue(backendSnapshot(next,[],'new'));
    // Creation IDs are correlated by the store; the replacement captures its actual requested ID.
    vi.mocked(api.createSession).mockImplementation(async (_world,id)=>backendSnapshot(next,[],id));
    vi.spyOn(api,'selectSession').mockImplementation(()=>{});await store.start();
    wait.resolve({status:'SUCCEEDED',request_id:request.request_id,result:backendSnapshot({...initial(),state_version:1},[])});await sending;
    expect(store.getSnapshot().snapshot?.session_id).toBe('new_session');expect(store.getSnapshot().snapshot?.state_version).toBe(0);
  });
});

it('joins a turn split across LOG pages without inventing or duplicating its messages',()=>{
 const older=backendMessage(message(10,'split')),newer=backendMessage(message(11,'split','CHARACTER'));
 const merged=mergeMessages([newer],[older,newer]);expect(merged.map(m=>m.sequence)).toEqual([10,11]);expect(merged.every(m=>m.turn_id==='split')).toBe(true);
});

it('retries a read when a concurrent commit falls between state and LOG, without issuing any POST',async()=>{
 const network=server(),storage=new MemoryStorage(),api=new BackendGameApi(network.fetcher,storage);await api.createSession('director_demo','create');api.selectSession('session_b');
 let changed=false;const original=network.fetcher.getMockImplementation()!;
 network.fetcher.mockImplementation(async(input,init)=>{if(String(input).includes('/messages')&&!changed){changed=true;network.advance();}return original(input,init);});
 expect((await api.resumeSession('session_b')).state_version).toBe(1);expect(network.bodies).toHaveLength(0);
});

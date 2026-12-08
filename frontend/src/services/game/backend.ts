import { z } from 'zod';
import { identifier } from '../../types/scene';
import { turnRequestSchema, type TurnRequest, type RequestStatus } from '../../types/game';
import { backendCreateSchema, backendErrorSchema, backendPageSchema, backendStateSchema, backendTurnSchema } from '../../types/backendGame';
import { GameApiError, type GameApi } from './api';
import { BackendSessionStorage } from './backendSessionStorage';
import { backendMessage, backendSnapshot } from './backendSnapshotMapper';

function tabStorage() { try { return globalThis.sessionStorage; } catch { return undefined; } }
const recommendationTimeout = 350_000;
const retryable = new Set(['STORY_AI_INVALID_RESPONSE', 'STORY_AI_UNAVAILABLE', 'DATABASE_ERROR']);
export class BackendGameApi implements GameApi {
  readonly mode = 'backend' as const;
  private creating = false;
  protected readonly archive: BackendSessionStorage;
  // Two bounded 180s model calls (including one repair) + transport margin.
  constructor(protected readonly fetcher: typeof fetch = fetch, storage = tabStorage(), private readonly turnTimeout = 370_000) {
    this.archive = new BackendSessionStorage(storage);
    if (!Number.isFinite(turnTimeout) || turnTimeout <= 0 || turnTimeout > 370_000) throw new Error('Invalid turn timeout');
  }
  get saveNotice() { return this.archive.notice; }
  savedSessionId() { return this.archive.saved(); }
  selectSession(id: string) { this.archive.select(id); }
  pendingRequest(id: string) { return this.archive.pending(id); }
  discardPending(id: string, request: TurnRequest) { this.archive.clearPending(id, request); }
  protected parse<T>(schema: z.ZodType<T>, value: unknown): T {
    const parsed = schema.safeParse(value);
    if (!parsed.success) throw new GameApiError('CONTRACT_MISMATCH', '게임 응답 규격을 확인하지 못했습니다.', false);
    return parsed.data;
  }
  protected async request(path: string, method = 'GET', body?: unknown, sessionId?: string) {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (sessionId) headers.Authorization = 'Bearer ' + this.archive.read(sessionId).session_token;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    let response: Response;
    const timeout = path.endsWith('/turns') ? this.turnTimeout
      : method.toUpperCase() === 'POST' && path.endsWith('/suggestions') ? recommendationTimeout : 15_000;
    try {
      response = await this.fetcher.call(globalThis, '/api' + path, { method, headers,
        credentials: 'omit', redirect: 'error', signal: AbortSignal.timeout(timeout),
        ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    } catch { throw new GameApiError('NETWORK_UNCONFIRMED', '서버 응답을 확인하지 못했습니다.', true); }
    let value: unknown;
    try { value = await response.json(); }
    catch { throw new GameApiError('INVALID_RESPONSE', '응답 형식을 확인하지 못했습니다.', false, response.status); }
    if (!response.ok) {
      const error = this.parse(backendErrorSchema, value).detail;
      // Only this fixed public safety notice is allowlisted. Never echo arbitrary
      // diagnostic text, validation input, headers or provider errors.
      const reported = '다른 사람에게 들은 말 때문에 속상한 상황이군요. 안전성 검사로 원문을 저장하지 않았습니다. 그 표현을 반복하지 않고 상황과 기분만 이야기해 주세요.';
      const message = error.code === 'CONTENT_REJECTED'
        ? error.message === reported ? reported : '안전한 대화 범위에서 내용을 수정해 다시 보내 주세요.'
        : '게임 요청을 완료하지 못했습니다.';
      throw new GameApiError(error.code, message, retryable.has(error.code), response.status);
    }
    return value;
  }
  async health() { return this.parse(z.strictObject({ status: z.literal('ok'), service: z.literal('duolink-backend'), version: z.string() }), await this.request('/health')); }
  async createSession(worldId: string, requestId: string, profile?: unknown) {
    if (this.creating) throw new GameApiError('CREATE_IN_PROGRESS', '새 게임 생성 중입니다.', false);
    if (!['director_demo','duolink_final'].includes(worldId)) throw new GameApiError('WORLD_NOT_FOUND', '개발 시나리오를 확인해 주세요.', false);
    identifier.parse(requestId); this.creating = true;
    try {
      const value = this.parse(backendCreateSchema, await this.request('/sessions', 'POST', { world_id: worldId, ...(profile === undefined ? {} : { profile }) }));
      const snapshot = backendSnapshot(value.state, [], requestId);
      if (value.state.world_id !== worldId || value.state.state_version !== 0) throw new GameApiError('CONTRACT_MISMATCH', '', false);
      this.archive.create(value.state.session_id, value.session_token); return snapshot;
    } finally { this.creating = false; }
  }
  protected async state(id: string) {
    identifier.parse(id);
    const state = this.parse(backendStateSchema, await this.request(`/sessions/${id}`, 'GET', undefined, id));
    if (state.session_id !== id) throw new GameApiError('CONTRACT_MISMATCH', '', false);
    return state;
  }
  protected async page(id: string, before?: string) {
    identifier.parse(id);
    if (before !== undefined && (!/^[1-9][0-9]*$/.test(before) || !Number.isSafeInteger(Number(before))))
      throw new GameApiError('INVALID_CURSOR', '기록 위치를 확인해 주세요.', false);
    const query = new URLSearchParams({ limit: '30', ...(before === undefined ? {} : { before_id: before }) });
    const page = this.parse(backendPageSchema, await this.request(`/sessions/${id}/messages?${query}`, 'GET', undefined, id));
    if (before !== undefined && page.messages.some(m => m.message_id >= Number(before))
      || page.next_before_id !== null && (!page.messages.length || page.next_before_id !== page.messages[0].message_id))
      throw new GameApiError('CONTRACT_MISMATCH', '', false);
    return page;
  }
  private async committedView(id: string) {
    // Separate endpoints have no atomic read contract. Accept LOG only while its surrounding state is stable.
    for (let attempt = 0; attempt < 2; attempt++) {
      const before = await this.state(id), page = await this.page(id), state = await this.state(id);
      if (before.state_version === state.state_version) {
        if (JSON.stringify(before) !== JSON.stringify(state)) throw new GameApiError('CONTRACT_MISMATCH', '', false);
        return { state, page };
      }
    }
    throw new GameApiError('CONCURRENT_STATE_READ', '상태가 변경 중입니다. 다시 확인해 주세요.', true);
  }
  async resumeSession(id: string) {
    const { state, page } = await this.committedView(id);
    return backendSnapshot(state, page.messages);
  }
  async sendTurn(id: string, request: TurnRequest): Promise<RequestStatus> {
    identifier.parse(id);
    const wire = turnRequestSchema.parse({ ...request, message: request.message.trim() });
    this.archive.savePending(id, wire);
    const receipt = this.parse(backendTurnSchema, await this.request(`/sessions/${id}/turns`, 'POST', wire, id));
    if (receipt.turn_id !== wire.request_id || receipt.state_version !== wire.expected_state_version + 1
      || receipt.messages[0].content !== wire.message) throw new GameApiError('CONTRACT_MISMATCH', '', false);
    const { state, page } = await this.committedView(id);
    if (state.state_version < receipt.state_version
      || state.state_version === receipt.state_version && (JSON.stringify(state.scene) !== JSON.stringify(receipt.scene)
        || JSON.stringify(state.story) !== JSON.stringify(receipt.story))) throw new GameApiError('CONTRACT_MISMATCH', '', false);
    const messages = [...new Map([...receipt.messages, ...page.messages].map(m => [m.message_id, m])).values()].sort((a,b) => a.message_id-b.message_id);
    // Compare duplicates before merging, including canonical replay receipts.
    for (const m of receipt.messages) {
      const same = page.messages.find(p => p.message_id === m.message_id);
      if (same && JSON.stringify(same) !== JSON.stringify(m)) throw new GameApiError('CONTRACT_MISMATCH', '', false);
    }
    const result = backendSnapshot(state, messages, wire.request_id, receipt);
    this.archive.clearPending(id, wire);
    return { status: 'SUCCEEDED', request_id: wire.request_id, result };
  }
  async listMessages(id: string, before?: string) {
    const page = await this.page(id, before);
    return { messages: page.messages.map(backendMessage), next_before: page.next_before_id === null ? null : String(page.next_before_id) };
  }
  async requestStatus(): Promise<RequestStatus> { throw new GameApiError('REPOST_REQUIRED', '원래 요청을 다시 POST하여 확인해야 합니다.', false); }
  async presentation() { return null; }
}

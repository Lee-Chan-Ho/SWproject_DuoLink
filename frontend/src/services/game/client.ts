import { BackendGameApi } from './backend';
import { z } from 'zod';
import { compositionSchema, identifier } from '../../types/scene';
import { messagePageSchema, requestStatusSchema, snapshotSchema, turnRequestSchema } from '../../types/game';
import type { GameSnapshot, TurnRequest } from '../../types/game';
import { GameApiError } from './api';
import type { GameApi } from './api';
import { MockGameApi } from './mock';
import { OllamaGameApi } from './ollama';
import { BrowserSessionArchive, BrowserSessionReference } from './sessionArchive';

const errorSchema = z.object({
  code: z.string(), message: z.string(), retryable: z.boolean(), request_id: z.string().nullable().optional(),
});

export class HttpGameApi implements GameApi {
  readonly mode = 'http' as const;
  saveNotice: string | null = null;
  constructor(
    private readonly fetcher: typeof fetch = fetch,
    private readonly csrfToken: () => string | undefined = () =>
      globalThis.document?.querySelector<HTMLMetaElement>('meta[name="csrf-token"]')?.content,
    private readonly reference?: BrowserSessionReference,
  ) {}
  savedSessionId() { return this.reference?.read() ?? null; }
  selectSession(sessionId: string) {
    try { this.reference?.write(sessionId); this.saveNotice = null; }
    catch { this.saveNotice = '세션 참조를 저장하지 못했어요. 새로고침 전에 브라우저 저장 공간을 확인해 주세요.'; }
  }

  private async request(path: string, method = 'GET', body?: unknown): Promise<{ status: number; value: unknown }> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (method !== 'GET') {
      const csrf = this.csrfToken();
      if (!csrf) throw new GameApiError('CSRF_TOKEN_REQUIRED', '서버 접근 정보를 확인해야 합니다.', false);
      headers['X-CSRF-Token'] = csrf;
      headers['Content-Type'] = 'application/json';
    }
    let response: Response;
    try {
      response = await this.fetcher.call(globalThis, '/api' + path, {
        method, headers, credentials: 'same-origin', redirect: 'error',
        signal: AbortSignal.timeout(30_000),
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
    } catch {
      // A lost write response is unresolved. The caller checks the SAME request_id before retrying.
      throw new GameApiError('NETWORK_UNCONFIRMED', '서버 응답을 확인하지 못했습니다.', true);
    }
    if (response.status === 204) return { status: 204, value: null };
    let value: unknown;
    try { value = await response.json(); } catch {
      throw new GameApiError('INVALID_RESPONSE', '서버 응답 형식을 확인해야 합니다.', false, response.status);
    }
    if (!response.ok) {
      const error = errorSchema.safeParse(value);
      if (!error.success) throw new GameApiError('INVALID_ERROR_RESPONSE', '서버 오류 응답을 확인해야 합니다.', false, response.status);
      throw new GameApiError(error.data.code, error.data.message, error.data.retryable, response.status, error.data.request_id ?? null);
    }
    return { status: response.status, value };
  }

  private parse<T>(schema: z.ZodType<T>, value: unknown): T {
    const result = schema.safeParse(value);
    if (!result.success) throw new GameApiError('CONTRACT_MISMATCH', '게임 데이터 규격을 확인해야 합니다.', false);
    return result.data;
  }

  private snapshot(value: unknown, sessionId?: string, requestId?: string): GameSnapshot {
    const result = this.parse(snapshotSchema, value);
    if ((sessionId !== undefined && result.session_id !== sessionId)
      || (requestId !== undefined && result.request_id !== requestId)) {
      throw new GameApiError('CONTRACT_MISMATCH', '요청과 응답의 식별 정보가 다릅니다.', false);
    }
    return result;
  }

  async createSession(scenarioId: string, requestId: string) {
    identifier.parse(scenarioId); identifier.parse(requestId);
    const response = await this.request('/sessions', 'POST', { scenario_id: scenarioId, request_id: requestId });
    return this.snapshot(response.value, undefined, requestId);
  }
  async resumeSession(sessionId: string) {
    identifier.parse(sessionId);
    return this.snapshot((await this.request(`/sessions/${sessionId}`)).value, sessionId);
  }
  async sendTurn(sessionId: string, request: TurnRequest) {
    identifier.parse(sessionId); turnRequestSchema.parse(request);
    const response = await this.request(`/sessions/${sessionId}/turns`, 'POST', request);
    if (response.status === 202) {
      const pending = this.parse(requestStatusSchema, response.value);
      if (pending.status !== 'PENDING' || pending.request_id !== request.request_id)
        throw new GameApiError('CONTRACT_MISMATCH', '대기 요청 식별 정보가 다릅니다.', false);
      return pending;
    }
    return { status: 'SUCCEEDED' as const, request_id: request.request_id,
      result: this.snapshot(response.value, sessionId, request.request_id) };
  }
  async requestStatus(sessionId: string, requestId: string) {
    identifier.parse(sessionId); identifier.parse(requestId);
    const result = this.parse(requestStatusSchema, (await this.request(`/sessions/${sessionId}/requests/${requestId}`)).value);
    if (result.request_id !== requestId) throw new GameApiError('CONTRACT_MISMATCH', '요청 식별 정보가 다릅니다.', false);
    if (result.status === 'SUCCEEDED') this.snapshot(result.result, sessionId, requestId);
    return result;
  }
  async listMessages(sessionId: string, before?: string) {
    identifier.parse(sessionId);
    const query = new URLSearchParams({ limit: '30', ...(before === undefined ? {} : { before }) });
    return this.parse(messagePageSchema, (await this.request(`/sessions/${sessionId}/messages?${query}`)).value);
  }
  async presentation(sessionId: string, contextId: string, afterRevision?: number) {
    identifier.parse(sessionId); identifier.parse(contextId);
    if (afterRevision !== undefined) z.number().int().nonnegative().parse(afterRevision);
    const query = new URLSearchParams({ expected_context_id: contextId });
    if (afterRevision !== undefined) query.set('after_revision', String(afterRevision));
    const response = await this.request(`/sessions/${sessionId}/presentation?${query}`);
    if (response.status === 204) return null;
    const result = this.parse(compositionSchema, response.value);
    if (result.session_id !== sessionId || result.context_id !== contextId)
      throw new GameApiError('CONTRACT_MISMATCH', '표시 문맥이 다릅니다.', false);
    return result;
  }
}

export function createGameApi(mode: string | undefined = import.meta.env.VITE_GAME_API_MODE, scopedStorage?: Storage): GameApi {
  if (mode === 'backend') return new BackendGameApi();
  let storage: Storage | undefined;
  try { storage = scopedStorage ?? globalThis.localStorage; } catch { /* Saving failures are reported by the adapter. */ }
  let api: MockGameApi | HttpGameApi;
  if (mode === 'mock') api = new MockGameApi(550, undefined, 'mock', storage ? new BrowserSessionArchive('mock', storage) : undefined);
  else if (mode === 'ollama') api = new OllamaGameApi(fetch, 1000, storage ? new BrowserSessionArchive('ollama', storage) : undefined);
  else if (mode === undefined || mode === 'http') api = new HttpGameApi(fetch, undefined, storage ? new BrowserSessionReference(storage) : undefined);
  else throw new Error('VITE_GAME_API_MODE must be backend, http, mock or ollama');
  if (!storage && typeof document !== 'undefined') api.saveNotice = '브라우저 저장 공간을 사용할 수 없어 이번 대화는 새로고침 후 복원할 수 없습니다.';
  return api;
}

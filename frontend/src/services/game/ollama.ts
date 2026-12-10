import { z } from 'zod';
import { GameApiError } from './api';
import { MockGameApi } from './mock';
import type { ReplyContext } from './mock';
import { turnRequestSchema } from '../../types/game';
import type { RequestStatus, TurnRequest } from '../../types/game';
import type { SessionPersistence } from './sessionArchive';

const resultSchema = z.discriminatedUnion('status', [
  z.object({ status: z.literal('PENDING'), request_id: z.string(), session_id: z.string() }),
  z.object({ status: z.literal('SUCCEEDED'), request_id: z.string(), session_id: z.string(), content: z.string().min(1).max(16000), model: z.string() }),
  z.object({ status: z.literal('FAILED'), request_id: z.string(), session_id: z.string(), code: z.string(), retryable: z.boolean() }),
]);
class TurnFailed extends Error {
  constructor(readonly code: string, readonly retryable: boolean) { super(code); }
}

class OllamaTransport {
  private resolved = new Map<string, string>();
  constructor(private readonly fetcher: typeof fetch, private readonly pollDelay: number, private readonly clientId: string) {}
  private key(session: string, request: string) { return session + ':' + request; }
  private async call(path: string, context: { sessionId: string; requestId: string }, body?: unknown) {
    let response: Response;
    try {
      response = await this.fetcher.call(globalThis, '/api/dev/ollama' + path, {
        method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', redirect: 'error',
        signal: AbortSignal.timeout(10_000), headers: {
          Accept: 'application/json', 'X-Duolink-Test-Client': this.clientId,
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        }, ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
    } catch { throw new GameApiError('NETWORK_UNCONFIRMED', '로컬 AI 응답을 확인하지 못했습니다.', true); }
    if (!response.ok) {
      if (body !== undefined && response.status === 429) throw new TurnFailed('LOCAL_AI_QUEUE_FULL', true);
      throw new GameApiError('LOCAL_AI_HTTP_ERROR', '로컬 AI 연결을 확인하세요.', response.status >= 500, response.status);
    }
    let value: unknown;
    try { value = await response.json(); } catch { throw new GameApiError('INVALID_RESPONSE', '응답 형식을 확인하세요.', false); }
    const parsed = resultSchema.safeParse(value);
    if (!parsed.success || parsed.data.request_id !== context.requestId || parsed.data.session_id !== context.sessionId)
      throw new GameApiError('CONTRACT_MISMATCH', '요청과 응답이 다릅니다.', false);
    return parsed.data;
  }
  async status(sessionId: string, requestId: string) {
    return this.call(`/sessions/${encodeURIComponent(sessionId)}/requests/${encodeURIComponent(requestId)}`, { sessionId, requestId });
  }
  remember(sessionId: string, requestId: string, content: string) { this.resolved.set(this.key(sessionId, requestId), content); }
  async reply(context: ReplyContext): Promise<string> {
    const cached = this.resolved.get(this.key(context.sessionId, context.request.request_id));
    if (cached !== undefined) return cached;
    const messages = context.history.slice(-12).map(message => ({
      role: message.speaker === 'PLAYER' ? 'user' as const : 'assistant' as const, content: message.content,
    }));
    messages.push({ role: 'user', content: context.request.message });
    while (messages.reduce((sum, item) => sum + item.content.length, 0) > 16000 && messages.length > 1) messages.shift();
    const ids = { sessionId: context.sessionId, requestId: context.request.request_id };
    let result = await this.call('/requests', ids, { request_id: ids.requestId, session_id: ids.sessionId, messages });
    const deadline = Date.now() + 180_000;
    while (result.status === 'PENDING' && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, this.pollDelay));
      try { result = await this.status(ids.sessionId, ids.requestId); }
      catch (error) {
        if (error instanceof GameApiError && error.status === 404)
          throw new GameApiError('NETWORK_UNCONFIRMED', '이전 AI 작업을 다시 확인해야 합니다.', true);
        throw error;
      }
    }
    if (result.status === 'FAILED') throw new TurnFailed(result.code, result.retryable);
    if (result.status !== 'SUCCEEDED') throw new GameApiError('NETWORK_UNCONFIRMED', '처리 결과를 확인해야 합니다.', true);
    this.remember(ids.sessionId, ids.requestId, result.content);
    return result.content;
  }
}

/** Real Ollama text plus isolated, in-memory fixture game state. No B Director/state mutations. */
export class OllamaGameApi extends MockGameApi {
  private transport: OllamaTransport;
  private submitted = new Map<string, TurnRequest>();
  constructor(fetcher: typeof fetch = fetch, pollDelay = 1000, persistence?: SessionPersistence) {
    let clientId = crypto.randomUUID().replaceAll('-', '');
    try { clientId = persistence?.read()?.clientId ?? clientId; } catch { /* The base adapter reports a corrupt/unavailable save. */ }
    const transport = new OllamaTransport(fetcher, pollDelay, clientId);
    super(0, context => transport.reply(context), 'ollama', persistence, clientId);
    this.transport = transport;
  }
  override async sendTurn(sessionId: string, request: TurnRequest): Promise<RequestStatus> {
    const validated = turnRequestSchema.parse(request);
    const key = sessionId + ':' + request.request_id;
    const old = this.submitted.get(key);
    if (old && (old.message !== request.message || old.expected_state_version !== request.expected_state_version))
      throw new GameApiError('REQUEST_ID_CONFLICT', '요청 내용이 다릅니다.', false, 409);
    this.submitted.set(key, validated);
    try { return await super.sendTurn(sessionId, validated); }
    catch (error) {
      if (error instanceof TurnFailed) {
        this.settlePendingFailure(sessionId, request.request_id);
        return { status: 'FAILED', request_id: request.request_id, code: error.code, retryable: error.retryable };
      }
      if (error instanceof GameApiError && error.status !== null && [400,401,403,404,413,422].includes(error.status))
        this.settlePendingFailure(sessionId, request.request_id);
      throw error;
    }
  }
  override async requestStatus(sessionId: string, requestId: string): Promise<RequestStatus> {
    try { return await super.requestStatus(sessionId, requestId); }
    catch (error) { if (!(error instanceof GameApiError) || error.status !== 404) throw error; }
    const request = this.submitted.get(sessionId + ':' + requestId) ?? this.pendingRequest(sessionId);
    if (!request || request.request_id !== requestId) throw new GameApiError('NOT_FOUND', '요청이 없습니다.', false, 404);
    const result = await this.transport.status(sessionId, requestId);
    if (result.status === 'PENDING') return { status: 'PENDING', request_id: requestId };
    if (result.status === 'FAILED') {
      this.settlePendingFailure(sessionId, requestId);
      return { status: 'FAILED', request_id: requestId, code: result.code, retryable: result.retryable };
    }
    this.transport.remember(sessionId, requestId, result.content);
    return super.sendTurn(sessionId, request);
  }
}

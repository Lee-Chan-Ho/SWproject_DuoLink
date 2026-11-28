import fixture from '../../../../contracts/fixtures/game-snapshot.json';
import { identifier } from '../../types/scene';
import { snapshotSchema, turnRequestSchema } from '../../types/game';
import type { GameSnapshot, RequestStatus, TurnRequest } from '../../types/game';
import { GameApiError } from './api';
import type { GameApi } from './api';
import { buildSave } from './sessionArchive';
import type { SessionPersistence } from './sessionArchive';
import type { SceneComposition } from '../../types/scene';

export type ReplyContext = { sessionId: string; request: TurnRequest; history: GameSnapshot['messages'] };
export type ReplyProvider = (context: ReplyContext) => Promise<string>;

// In-memory development state with an optional real-text provider. B owns story/auth/persistence.
export class MockGameApi implements GameApi {
  readonly mode: 'mock' | 'ollama';
  private sessions = new Map<string, GameSnapshot>();
  private logs = new Map<string, GameSnapshot['messages']>();
  private requests = new Map<string, { body: string; result: GameSnapshot }>();
  private inFlight = new Map<string, { body: string; promise: Promise<RequestStatus> }>();
  private pending = new Map<string, TurnRequest>();
  private lastRequests = new Map<string, TurnRequest>();
  private selectedSession: string | null = null;
  private persistenceError: GameApiError | null = null;
  saveNotice: string | null = null;
  constructor(private readonly delayMs = 0, private readonly replyProvider?: ReplyProvider, mode: 'mock' | 'ollama' = 'mock',
    private readonly persistence?: SessionPersistence, private readonly clientId = crypto.randomUUID().replaceAll('-', '')) {
    this.mode = mode;
    try {
      const saved = persistence?.read();
      if (saved) {
        const id = saved.snapshot.session_id;
        this.selectedSession = id;
        this.sessions.set(id, saved.snapshot); this.logs.set(id, saved.messages);
        if (saved.pending) this.pending.set(id, saved.pending);
        if (saved.lastRequest) {
          this.lastRequests.set(id, saved.lastRequest);
          this.requests.set(id + ':' + saved.lastRequest.request_id, {
            body: JSON.stringify([saved.lastRequest.expected_state_version, saved.lastRequest.message]), result: saved.snapshot,
          });
        }
      }
    } catch (error) {
      this.persistenceError = error instanceof GameApiError ? error : new GameApiError('SAVE_CORRUPT', '', false);
    }
  }
  savedSessionId() {
    if (this.persistenceError) throw this.persistenceError;
    return this.selectedSession;
  }
  pendingRequest(sessionId: string) { return structuredClone(this.pending.get(sessionId) ?? null); }
  selectSession(sessionId: string) { this.session(sessionId); this.selectedSession = sessionId; this.persist(sessionId); }
  savePresentation(sessionId: string, composition: SceneComposition) {
    const current = this.session(sessionId);
    if (composition.context_id !== current.context_id || composition.state_version !== current.state_version) return;
    const next = snapshotSchema.parse({ ...current, composition });
    if (next.context_id !== current.context_id || composition.composition_revision < current.composition.composition_revision) return;
    this.sessions.set(sessionId, next); this.persist(sessionId);
  }
  protected settlePendingFailure(sessionId: string, requestId: string) {
    if (this.pending.get(sessionId)?.request_id === requestId) { this.pending.delete(sessionId); this.persist(sessionId); }
  }
  private persist(sessionId: string) {
    if (!this.persistence || this.selectedSession !== sessionId) return;
    try {
      this.persistence.write(buildSave(this.mode, this.clientId, this.session(sessionId), this.logs.get(sessionId)!,
        this.pending.get(sessionId) ?? null, this.lastRequests.get(sessionId) ?? null));
      this.saveNotice = null; this.persistenceError = null;
    } catch { this.saveNotice = '최근 대화를 브라우저에 저장하지 못했어요. 새로고침 전에 저장 공간을 확인해 주세요.'; }
  }
  private async wait() { if (this.delayMs > 0) await new Promise(resolve => setTimeout(resolve, this.delayMs)); }
  private id(prefix: string) { return prefix + '_' + crypto.randomUUID().replaceAll('-', ''); }
  private session(id: string) {
    identifier.parse(id);
    const snapshot = this.sessions.get(id);
    if (!snapshot) throw new GameApiError('NOT_FOUND', '테스트 세션이 없습니다.', false, 404);
    return structuredClone(snapshot);
  }

  async createSession(scenarioId: string, requestId: string) {
    await this.wait();
    identifier.parse(scenarioId); identifier.parse(requestId);
    const key = 'create:' + requestId;
    const old = this.requests.get(key);
    if (old) {
      if (old.body !== scenarioId) throw new GameApiError('REQUEST_ID_CONFLICT', '요청 내용이 다릅니다.', false, 409);
      return structuredClone(old.result);
    }
    const result = snapshotSchema.parse(structuredClone(fixture));
    if (this.mode === 'ollama') result.messages[0].content = '안녕, 수업 끝났어? 잠깐 이야기할래?';
    result.request_id = requestId; result.session_id = this.id('session_mock');
    result.context_id = this.id('ctx_mock'); result.turn_id = this.id('turn_mock');
    result.scene.session_id = result.session_id;
    Object.assign(result.composition, { session_id: result.session_id, context_id: result.context_id, composition_id: this.id('cmp_mock') });
    this.sessions.set(result.session_id, structuredClone(result));
    this.logs.set(result.session_id, structuredClone(result.messages));
    this.requests.set(key, { body: scenarioId, result: structuredClone(result) });
    return result;
  }
  async resumeSession(sessionId: string) { return this.session(sessionId); }
  async sendTurn(sessionId: string, request: TurnRequest): Promise<RequestStatus> {
    await this.wait();
    turnRequestSchema.parse(request);
    this.session(sessionId);
    const key = sessionId + ':' + request.request_id;
    const body = JSON.stringify([request.expected_state_version, request.message]);
    const completed = this.requests.get(key);
    if (completed) {
      if (completed.body !== body) throw new GameApiError('REQUEST_ID_CONFLICT', '요청 내용이 다릅니다.', false, 409);
      return { status: 'SUCCEEDED', request_id: request.request_id, result: structuredClone(completed.result) };
    }
    if (this.session(sessionId).state_version !== request.expected_state_version)
      throw new GameApiError('STATE_CONFLICT', '최신 상태를 확인하세요.', false, 409);
    const running = this.inFlight.get(key);
    if (running) {
      if (running.body !== body) throw new GameApiError('REQUEST_ID_CONFLICT', '요청 내용이 다릅니다.', false, 409);
      return running.promise;
    }
    if ([...this.inFlight.keys()].some(value => value.startsWith(sessionId + ':')))
      throw new GameApiError('STATE_CONFLICT', '앞선 대화의 완료를 확인하세요.', false, 409);
    this.pending.set(sessionId, structuredClone(request)); this.persist(sessionId);
    const promise = this.executeTurn(sessionId, request);
    this.inFlight.set(key, { body, promise });
    try { return await promise; } finally { this.inFlight.delete(key); }
  }
  private async executeTurn(sessionId: string, request: TurnRequest): Promise<RequestStatus> {
    const current = this.session(sessionId);
    const key = sessionId + ':' + request.request_id;
    const body = JSON.stringify([request.expected_state_version, request.message]);
    const old = this.requests.get(key);
    if (old) {
      if (old.body !== body) throw new GameApiError('REQUEST_ID_CONFLICT', '요청 내용이 다릅니다.', false, 409);
      return { status: 'SUCCEEDED', request_id: request.request_id, result: structuredClone(old.result) };
    }
    if (request.expected_state_version !== current.state_version) throw new GameApiError('STATE_CONFLICT', '최신 상태를 확인하세요.', false, 409);
    const log = this.logs.get(sessionId)!;
    const reply = this.replyProvider ? await this.replyProvider({ sessionId, request, history: structuredClone(log) })
      : '입력이 확인되었습니다. 이 응답은 테스트 대사입니다.';
    if (!reply.trim() || reply.length > 16000) throw new GameApiError('INVALID_RESPONSE', '응답을 확인하지 못했습니다.', false);
    if (this.session(sessionId).state_version !== request.expected_state_version)
      throw new GameApiError('STATE_CONFLICT', '최신 상태를 확인하세요.', false, 409);
    const sequence = log.at(-1)!.sequence + 1;
    current.request_id = request.request_id; current.state_version += 1;
    current.context_id = this.id('ctx_mock'); current.turn_id = this.id('turn_mock');
    current.messages = [
      { message_id: this.id('msg'), speaker: 'PLAYER', character_id: null, content: request.message, sequence },
      { message_id: this.id('msg'), speaker: 'CHARACTER', character_id: 'character_main', content: reply, sequence: sequence + 1 },
    ];
    current.scene.state_version = current.state_version;
    Object.assign(current.composition, { context_id: current.context_id, state_version: current.state_version,
      composition_id: this.id('cmp_mock'), composition_revision: 1 });
    snapshotSchema.parse(current);
    this.sessions.set(sessionId, structuredClone(current));
    this.logs.set(sessionId, [...log, ...structuredClone(current.messages)]);
    this.requests.set(key, { body, result: structuredClone(current) });
    this.pending.delete(sessionId); this.lastRequests.set(sessionId, structuredClone(request)); this.persist(sessionId);
    return { status: 'SUCCEEDED', request_id: request.request_id, result: current };
  }
  async requestStatus(sessionId: string, requestId: string): Promise<RequestStatus> {
    this.session(sessionId); identifier.parse(requestId);
    const request = this.requests.get(sessionId + ':' + requestId);
    if (!request && this.inFlight.has(sessionId + ':' + requestId)) return { status: 'PENDING', request_id: requestId };
    if (!request) throw new GameApiError('NOT_FOUND', '요청 기록이 없습니다.', false, 404);
    return { status: 'SUCCEEDED', request_id: requestId, result: structuredClone(request.result) };
  }
  async listMessages(sessionId: string, before?: string) {
    this.session(sessionId);
    if (before !== undefined && !/^\d+$/.test(before)) throw new GameApiError('INVALID_CURSOR', '잘못된 조회 위치입니다.', false, 400);
    const all = this.logs.get(sessionId)!.filter(item => before === undefined || item.sequence < Number(before));
    const messages = all.slice(-30);
    return { messages: structuredClone(messages), next_before: all.length > messages.length ? String(messages[0].sequence) : null };
  }
  async presentation(sessionId: string, contextId: string, afterRevision?: number) {
    const current = this.session(sessionId);
    if (contextId !== current.context_id) throw new GameApiError('CONTEXT_CHANGED', '장면이 바뀌었습니다.', false, 409);
    return afterRevision !== undefined && current.composition.composition_revision <= afterRevision
      ? null : current.composition;
  }
}

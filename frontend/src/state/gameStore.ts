import { snapshotSchema, turnRequestSchema } from '../types/game';
import type { GameMessage, GameSnapshot, RequestStatus } from '../types/game';
import { GameApiError } from '../services/game/api';
import type { GameApi } from '../services/game/api';
import { PresentationStore, type ElementPatch } from './presentationStore';

type Phase = 'idle' | 'creating' | 'resuming' | 'sending' | 'pending' | 'checking' | 'uncertain' | 'failed' | 'conflict';
type PendingTurn = {
  sessionId: string;
  request: { request_id: string; expected_state_version: number; message: string };
  mayReplay: boolean;
};
export type GameState = {
  phase: Phase; snapshot: GameSnapshot | null; messages: GameMessage[];
  draft: string; notice: string | null; pending: PendingTurn | null;
  resumeState: 'available' | 'none' | 'error'; saveNotice: string | null;
};

export function mergeMessages(previous: GameMessage[], incoming: GameMessage[]): GameMessage[] {
  const byId = new Map(previous.map(message => [message.message_id, message]));
  for (const message of incoming) {
    const old = byId.get(message.message_id);
    if (old && JSON.stringify(old) !== JSON.stringify(message))
      throw new GameApiError('CONTRACT_MISMATCH', '같은 대화의 내용이 다릅니다.', false);
    byId.set(message.message_id, message);
  }
  return [...byId.values()].sort((a, b) => a.sequence - b.sequence || a.message_id.localeCompare(b.message_id));
}

export class GameStore {
  readonly presentation = new PresentationStore();
  private state: GameState = this.initial();
  private listeners = new Set<() => void>();
  private epoch = 0;
  private operation = 0;
  private creation: { requestId: string; scenarioId: string } | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private pollCount = 0;
  constructor(private readonly api: GameApi, private readonly pollDelay = 1500, private readonly maxPolls = 10) { this.refreshSavedReference(); }
  private initial(): GameState { return { phase: 'idle', snapshot: null, messages: [], draft: '', notice: null, pending: null, resumeState: 'none', saveNotice: null }; }
  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  private set(update: Partial<GameState>) {
    if (update.snapshot) update = { ...update, snapshot: { ...update.snapshot, composition: this.presentation.activate(update.snapshot) } };
    this.state = { ...this.state, ...update, saveNotice: this.api.saveNotice ?? null }; this.listeners.forEach(listener => listener());
  }
  private refreshSavedReference() {
    try { this.set({ resumeState: this.api.savedSessionId?.() ? 'available' : 'none' }); }
    catch { this.set({ resumeState: 'error', notice: '저장 정보를 읽지 못했어요. 이어하기를 다시 확인하거나 새 게임을 시작할 수 있습니다.' }); }
  }
  private clearTimer() { clearTimeout(this.timer); this.timer = undefined; }
  private current(epoch: number, operation: number) { return epoch === this.epoch && operation === this.operation; }
  private id() { return 'req_' + crypto.randomUUID().replaceAll('-', ''); }
  reset = () => {
    this.presentation.clear();
    this.epoch++; this.operation++; this.clearTimer(); this.creation = null; this.pollCount = 0;
    this.state = this.initial(); this.listeners.forEach(listener => listener());
    this.refreshSavedReference();
  };
  setDraft = (draft: string) => {
    if (this.api.mode === 'backend' && this.state.snapshot?.backend?.story.ending_id || this.state.pending || this.state.phase === 'conflict' || draft.length > 4000) return;
    this.set({ draft, ...(this.state.phase === 'failed' ? { phase: 'idle' as const, notice: null } : {}) });
  };

  start = async (scenarioId = this.api.mode === 'backend' ? 'director_demo' : 'scenario_demo') => {
    if (this.state.snapshot || ['creating', 'resuming'].includes(this.state.phase)) return;
    this.creation ??= { requestId: this.id(), scenarioId };
    const creation = this.creation;
    const epoch = this.epoch, operation = ++this.operation;
    this.set({ phase: 'creating', notice: null });
    try {
      const snapshot = snapshotSchema.parse(await this.api.createSession(creation.scenarioId, creation.requestId));
      if (!this.current(epoch, operation)) return;
      if (snapshot.request_id !== creation.requestId) throw new GameApiError('CONTRACT_MISMATCH', '', false);
      this.api.selectSession?.(snapshot.session_id);
      this.set({ phase: 'idle', snapshot, messages: mergeMessages([], snapshot.messages), notice: null });
      this.refreshSavedReference();
      this.creation = null;
    } catch {
      if (this.current(epoch, operation)) {
        if (this.api.mode === 'backend') this.creation = null;
        this.set({ phase: 'failed', notice: this.api.mode === 'backend'
          ? '새 게임 생성 응답을 확인하지 못했어요. 자동 재전송하지 않습니다. 다시 시작하면 별도 세션이 생길 수 있으며, 토큰을 받지 못한 세션은 복구할 수 없습니다.'
          : '새 게임의 시작을 확인하지 못했어요. 같은 요청으로 다시 확인할 수 있습니다.' });
      }
    }
  };

  resume = async () => {
    if (this.state.snapshot || ['creating', 'resuming'].includes(this.state.phase)) return;
    const epoch = this.epoch, operation = ++this.operation;
    this.set({ phase: 'resuming', notice: null });
    try {
      const sessionId = this.api.savedSessionId?.();
      if (!sessionId) throw new GameApiError('NO_SAVED_SESSION', '', false, 404);
      const snapshot = snapshotSchema.parse(await this.api.resumeSession(sessionId));
      if (!this.current(epoch, operation)) return;
      if (snapshot.session_id !== sessionId) throw new GameApiError('CONTRACT_MISMATCH', '', false);
      const savedPending = this.api.pendingRequest?.(sessionId);
      const request = savedPending ? turnRequestSchema.parse(savedPending) : null;
      if (request && (this.api.mode === 'backend' ? request.expected_state_version > snapshot.state_version : request.expected_state_version !== snapshot.state_version)) throw new GameApiError('CONTRACT_MISMATCH', '', false);
      this.api.selectSession?.(sessionId);
      this.set({ snapshot, messages: mergeMessages([], snapshot.messages), phase: request ? 'uncertain' : 'idle',
        pending: request ? { sessionId, request, mayReplay: this.api.mode === 'backend' } : null, draft: request?.message ?? '', resumeState: 'available',
        notice: request ? '이전 요청의 처리 결과를 확인해야 합니다. 보관된 입력은 자동으로 재전송하지 않습니다.' : null });
    } catch (error) {
      if (!this.current(epoch, operation)) return;
      const code = error instanceof GameApiError ? error.code : '';
      const status = error instanceof GameApiError ? error.status : null;
      this.set({ phase: 'failed', notice: status === 401 || status === 403 ? '저장된 세션의 접근 권한을 확인하지 못했어요. 접속 상태를 확인한 뒤 다시 시도해 주세요.'
        : code === 'NO_SAVED_SESSION' ? '저장된 세션이 없어요. 새 게임을 시작해 주세요.'
        : status === 404 ? '저장된 세션을 찾지 못했어요. 다시 확인하거나 새 게임을 시작할 수 있습니다.'
        : '저장된 대화를 복원하지 못했어요. 다시 시도하거나 새 게임을 시작할 수 있습니다.' });
    }
  };
  listMessages = (sessionId: string, before?: string) => this.api.listMessages(sessionId, before);

  applyPresentationPatch = (patch: ElementPatch) => {
    const snapshot = this.state.snapshot;
    if (!snapshot || this.api.mode === 'backend') return false;
    const composition = this.presentation.patch(patch);
    if (!composition) return false;
    this.api.savePresentation?.(snapshot.session_id, composition);
    this.set({ snapshot: { ...snapshot, composition } }); return true;
  };
  refreshPresentation = async () => {
    const snapshot = this.state.snapshot, epoch = this.epoch;
    if (!snapshot || this.api.mode === 'backend') return;
    const composition = await this.api.presentation(snapshot.session_id, snapshot.context_id, snapshot.composition.composition_revision);
    if (!composition || epoch !== this.epoch || this.state.snapshot?.context_id !== snapshot.context_id
      || this.state.snapshot.session_id !== snapshot.session_id || this.state.snapshot.state_version !== snapshot.state_version) return;
    const next = snapshotSchema.parse({ ...this.state.snapshot, composition });
    this.set({ snapshot: next });
  };

  submit = async () => {
    const { snapshot, draft, pending, phase } = this.state;
    if (!snapshot || this.api.mode === 'backend' && snapshot.backend?.story.ending_id || pending || !['idle', 'failed'].includes(phase) || !draft.trim()) return;
    const request = turnRequestSchema.parse({ request_id: this.id(), expected_state_version: snapshot.state_version, message: draft });
    this.pollCount = 0;
    this.set({ pending: { sessionId: snapshot.session_id, request, mayReplay: false } });
    await this.sendPending();
  };

  private async sendPending() {
    const pending = this.state.pending;
    if (!pending) return;
    this.clearTimer();
    const epoch = this.epoch, operation = ++this.operation;
    this.set({ phase: 'sending', notice: null, pending: { ...pending, mayReplay: false } });
    try {
      const result = await this.api.sendTurn(pending.sessionId, pending.request);
      if (this.current(epoch, operation)) this.consume(result, pending);
    } catch (error) { if (this.current(epoch, operation)) this.failure(error); }
  }

  private consume(result: RequestStatus, pending: PendingTurn) {
    if (result.request_id !== pending.request.request_id) throw new GameApiError('CONTRACT_MISMATCH', '', false);
    if (result.status === 'PENDING') {
      this.set({ phase: 'pending', notice: null });
      if (this.pollCount < this.maxPolls) {
        const epoch = this.epoch;
        this.timer = setTimeout(() => { if (epoch === this.epoch) void this.checkResult(); }, this.pollDelay);
      } else this.set({ phase: 'uncertain', notice: '아직 처리 중입니다. 잠시 후 결과를 다시 확인해 주세요.' });
      return;
    }
    this.clearTimer();
    if (result.status === 'FAILED') {
      const localNotices: Record<string, string> = {
        OLLAMA_UNAVAILABLE: 'Ollama에 연결하지 못했어요. 로컬 Ollama의 실행 상태를 확인해 주세요. 입력은 보관 중입니다.',
        OLLAMA_TIMEOUT: '로컬 AI의 응답 시간이 초과됐어요. 잠시 후 다시 시도해 주세요. 입력은 보관 중입니다.',
        LOCAL_AI_QUEUE_FULL: '로컬 AI가 다른 요청을 처리 중입니다. 잠시 후 다시 전송해 주세요. 입력은 보관 중입니다.',
      };
      this.set({ phase: result.code === 'STATE_CONFLICT' ? 'conflict' : 'failed', pending: null,
        notice: localNotices[result.code] ?? (result.retryable ? '요청을 완료하지 못했어요. 입력한 내용을 확인하고 다시 전송해 주세요.' : '요청이 처리되지 않았어요. 입력 내용이나 접속 상태를 확인해 주세요.') });
      return;
    }
    const snapshot = snapshotSchema.parse(result.result);
    const current = this.state.snapshot;
    if (this.api.mode === 'backend') {
      const receipt = snapshot.backend_receipt;
      if (!current || !snapshot.backend || !receipt || snapshot.session_id !== pending.sessionId
        || current.session_id !== pending.sessionId || snapshot.request_id !== pending.request.request_id
        || receipt.turn_id !== pending.request.request_id || receipt.state_version !== pending.request.expected_state_version + 1
        || receipt.messages[0].content !== pending.request.message.trim() || snapshot.state_version < receipt.state_version)
        throw new GameApiError('CONTRACT_MISMATCH', '', false);
      const messages = mergeMessages(this.state.messages, snapshot.messages);
      this.set({ phase: 'idle', snapshot: snapshot.state_version >= current.state_version ? snapshot : current,
        messages, pending: null, draft: '', notice: null });
      return;
    }
    if (!current || snapshot.session_id !== pending.sessionId || snapshot.request_id !== pending.request.request_id
      || current.session_id !== pending.sessionId || current.state_version !== pending.request.expected_state_version
      || snapshot.state_version <= current.state_version || snapshot.context_id === current.context_id)
      throw new GameApiError('CONTRACT_MISMATCH', '', false);
    const messages = mergeMessages(this.state.messages, snapshot.messages);
    this.set({ phase: 'idle', snapshot, messages, pending: null, draft: '', notice: null });
  }

  private failure(error: unknown) {
    this.clearTimer();
    if (this.api.mode === 'backend') { this.backendFailure(error); return; }
    if (error instanceof GameApiError && error.code === 'STATE_CONFLICT') {
      this.set({ phase: 'conflict', pending: null, notice: '게임 상태가 바뀌었어요. 최신 상태를 확인한 뒤 입력을 다시 전송해 주세요.' });
    } else if (error instanceof GameApiError && (error.code === 'CSRF_TOKEN_REQUIRED'
      || (error.status !== null && [400, 401, 403, 404, 413, 422].includes(error.status)))) {
      this.set({ phase: 'failed', pending: null, notice: '요청이 전달되지 않았어요. 입력 내용과 세션 접근 상태를 확인해 주세요.' });
    } else {
      this.set({ phase: 'uncertain', notice: '응답을 확인하지 못했어요. 입력은 보관 중이며, 처리 결과를 먼저 확인해야 합니다.' });
    }
  }

  private backendFailure(error: unknown) {
    const code = error instanceof GameApiError ? error.code : '';
    const definitive = ['AUTH_REQUIRED', 'SESSION_NOT_FOUND', 'SESSION_TOKEN_MISSING', 'WORLD_NOT_FOUND',
      'STATE_CONFLICT', 'REQUEST_CONFLICT', 'SESSION_ENDED', 'SCENARIO_UNAVAILABLE', 'VALIDATION_ERROR',
      'STORY_CONTEXT_TOO_LARGE', 'PENDING_SAVE_FAILED'];
    const notices: Record<string, string> = {
      AUTH_REQUIRED: '세션 인증이 필요합니다. 입력은 보관됩니다.',
      SESSION_NOT_FOUND: '세션이나 토큰을 확인할 수 없어요. 입력은 보관됩니다.',
      SESSION_TOKEN_MISSING: '저장된 세션 토큰이 없거나 손상됐어요. 입력은 보관됩니다.',
      WORLD_NOT_FOUND: '등록된 시나리오를 찾지 못했어요.',
      STATE_CONFLICT: '서버 상태가 바뀌었어요. 최신 상태를 확인하고 보관된 입력을 검토한 뒤 전송해 주세요.',
      REQUEST_CONFLICT: '동일 요청 ID의 내용이 서버 기록과 다릅니다. 입력을 확인해 주세요.',
      SESSION_ENDED: '종료된 이야기입니다. 최신 상태에서 엔딩과 기록을 확인해 주세요.',
      SCENARIO_UNAVAILABLE: '이 세션의 시나리오를 사용할 수 없어요. 입력은 보관됩니다.',
      VALIDATION_ERROR: '입력 규격을 확인해 주세요. 게임 상태는 진행시키지 않습니다.',
      STORY_CONTEXT_TOO_LARGE: '대화가 모델 입력 한도를 넘었습니다. 입력은 보관됩니다.',
      STORY_AI_INVALID_RESPONSE: 'AI 응답 형식을 확인하지 못했어요. 원래 요청을 보관 중입니다.',
      STORY_AI_UNAVAILABLE: 'AI에 연결하지 못했어요. 원래 요청을 보관 중입니다.',
      DATABASE_ERROR: '저장 결과를 확인하지 못했어요. 원래 요청을 보관 중입니다.',
      PENDING_SAVE_FAILED: '미확정 요청을 저장하지 못해 전송하지 않았어요. 입력은 보관됩니다.',
    };
    const pending = this.state.pending;
    if (definitive.includes(code)) {
      if (pending) this.api.discardPending?.(pending.sessionId, pending.request);
      this.set({ phase: ['STATE_CONFLICT', 'SESSION_ENDED'].includes(code) ? 'conflict' : 'failed', pending: null,
        notice: notices[code] });
      if (code === 'SESSION_ENDED') void this.refreshSession();
    } else this.set({ phase: 'uncertain', pending: pending ? { ...pending, mayReplay: true } : null,
      notice: notices[code] ?? '응답을 확인하지 못했어요. 원래 요청을 보관 중이며 자동 재전송하지 않습니다.' });
  }

  checkResult = async () => {
    const pending = this.state.pending;
    if (!pending || !['pending', 'uncertain'].includes(this.state.phase)) return;
    this.clearTimer(); this.pollCount++;
    const epoch = this.epoch, operation = ++this.operation;
    this.set({ phase: 'checking', notice: null });
    try {
      if (this.api.mode === 'backend') {
        const snapshot = snapshotSchema.parse(await this.api.resumeSession(pending.sessionId));
        if (!this.current(epoch, operation)) return;
        const current = this.state.snapshot;
        if (!current || snapshot.session_id !== pending.sessionId) throw new GameApiError('CONTRACT_MISMATCH', '', false);
        this.set({ snapshot: snapshot.state_version >= current.state_version ? snapshot : current,
          messages: mergeMessages(this.state.messages, snapshot.messages), phase: 'uncertain', pending: { ...pending, mayReplay: true },
          notice: '최신 상태와 기록을 확인했어요. 버전 증가만으로 요청 성공을 확정하지 않습니다. 동일 요청 다시 확인으로 원래 POST 결과를 확인해 주세요.' });
        return;
      }
      const result = await this.api.requestStatus(pending.sessionId, pending.request.request_id);
      if (this.current(epoch, operation)) this.consume(result, pending);
    } catch (error) {
      if (!this.current(epoch, operation)) return;
      if (error instanceof GameApiError && error.status === 404) {
        this.set({ phase: 'uncertain', pending: { ...pending, mayReplay: true },
          notice: '아직 요청 기록을 찾지 못했어요. 같은 요청을 다시 확인할 수 있습니다.' });
      } else this.set({ phase: 'uncertain', notice: '처리 결과를 확인하지 못했어요. 입력은 보관 중입니다. 잠시 후 다시 확인해 주세요.' });
    }
  };

  replaySameRequest = async () => {
    if (this.state.phase !== 'uncertain' || !this.state.pending?.mayReplay) return;
    this.pollCount = 0;
    await this.sendPending();
  };

  refreshSession = async () => {
    const previous = this.state.snapshot;
    if (!previous || this.state.phase !== 'conflict') return;
    const epoch = this.epoch, operation = ++this.operation;
    this.set({ phase: 'checking', notice: null });
    try {
      let snapshot = snapshotSchema.parse(await this.api.resumeSession(previous.session_id));
      if (!this.current(epoch, operation)) return;
      if (snapshot.session_id !== previous.session_id || snapshot.state_version < previous.state_version
        || (snapshot.state_version === previous.state_version && (snapshot.context_id !== previous.context_id
          || snapshot.scene.scene_id !== previous.scene.scene_id || snapshot.scene.scene_revision !== previous.scene.scene_revision))
        || (snapshot.state_version > previous.state_version && snapshot.context_id === previous.context_id))
        throw new GameApiError('CONTRACT_MISMATCH', '', false);
      if (snapshot.context_id === previous.context_id
        && snapshot.composition.composition_revision < previous.composition.composition_revision)
        snapshot = { ...snapshot, composition: previous.composition };
      this.set({ snapshot, messages: mergeMessages(this.state.messages, snapshot.messages), phase: 'idle',
        notice: '최신 상태를 확인했어요. 보관된 입력을 확인한 뒤 전송해 주세요.' });
    } catch {
      if (this.current(epoch, operation)) this.set({ phase: 'conflict', notice: '최신 상태를 불러오지 못했어요. 입력은 보관 중입니다.' });
    }
  };
}

import type { SceneComposition } from '../../types/scene';
import type { GameSnapshot, MessagePage, RequestStatus, TurnRequest } from '../../types/game';

export class GameApiError extends Error {
  constructor(
    public readonly code: string, message: string,
    public readonly retryable: boolean, public readonly status: number | null = null,
    public readonly requestId: string | null = null,
  ) { super(message); this.name = 'GameApiError'; }
}

export interface GameApi {
  readonly mode: 'http' | 'mock' | 'ollama' | 'backend';
  discardPending?(sessionId: string, request: TurnRequest): void;
  savedSessionId?(): string | null;
  selectSession?(sessionId: string): void;
  pendingRequest?(sessionId: string): TurnRequest | null;
  savePresentation?(sessionId: string, composition: SceneComposition): void;
  readonly saveNotice?: string | null;
  createSession(scenarioId: string, requestId: string): Promise<GameSnapshot>;
  resumeSession(sessionId: string): Promise<GameSnapshot>;
  sendTurn(sessionId: string, request: TurnRequest): Promise<RequestStatus>;
  requestStatus(sessionId: string, requestId: string): Promise<RequestStatus>;
  listMessages(sessionId: string, before?: string): Promise<MessagePage>;
  presentation(sessionId: string, contextId: string, afterRevision?: number): Promise<SceneComposition | null>;
}

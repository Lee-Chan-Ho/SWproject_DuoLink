import { z } from 'zod';
import { snapshotSchema, messageSchema, turnRequestSchema } from '../../types/game';
import type { GameSnapshot, GameMessage, TurnRequest } from '../../types/game';
import { identifier } from '../../types/scene';
import { GameApiError } from './api';

const archiveSchema = z.object({
  version: z.literal(1), mode: z.enum(['mock', 'ollama']), clientId: z.string().regex(/^[a-f0-9]{32}$/),
  snapshot: snapshotSchema, messages: z.array(messageSchema), pending: turnRequestSchema.nullable(),
  lastRequest: turnRequestSchema.nullable(), savedAt: z.string(),
}).refine(value => {
  const ids = new Set(value.messages.map(message => message.message_id));
  return ids.size === value.messages.length && value.snapshot.messages.every(message =>
    value.messages.some(item => item.message_id === message.message_id && JSON.stringify(item) === JSON.stringify(message)))
    && value.messages.every((message, index) => index === 0 || message.sequence > value.messages[index - 1].sequence)
    && (!value.pending || value.pending.expected_state_version === value.snapshot.state_version)
    && (!value.lastRequest || (value.lastRequest.request_id === value.snapshot.request_id
      && value.lastRequest.expected_state_version + 1 === value.snapshot.state_version))
    && (!value.pending || value.pending.request_id !== value.lastRequest?.request_id);
}, 'Invalid saved conversation');
export type SavedConversation = z.infer<typeof archiveSchema>;

export interface SessionPersistence {
  read(): SavedConversation | null;
  write(value: SavedConversation): void;
  lastSessionId(): string | null;
}

/** Local development data only. Real B authentication never comes from this archive. */
export class BrowserSessionArchive implements SessionPersistence {
  private key: string;
  constructor(private readonly mode: 'mock' | 'ollama', private readonly storage: Storage) {
    this.key = 'duolink.dev-conversation.v1.' + mode;
  }
  read(): SavedConversation | null {
    let raw: string | null;
    try { raw = this.storage.getItem(this.key); }
    catch { throw new GameApiError('SAVE_UNAVAILABLE', '브라우저 저장 공간에 접근할 수 없습니다.', true); }
    if (raw === null) return null;
    try {
      const value = archiveSchema.parse(JSON.parse(raw));
      if (value.mode !== this.mode) throw new Error('Wrong mode');
      return value;
    } catch { throw new GameApiError('SAVE_CORRUPT', '저장된 대화를 읽을 수 없습니다.', false); }
  }
  write(value: SavedConversation) {
    const checked = archiveSchema.parse(value);
    try { this.storage.setItem(this.key, JSON.stringify(checked)); }
    catch { throw new GameApiError('SAVE_UNAVAILABLE', '대화를 저장하지 못했습니다.', true); }
  }
  lastSessionId() { return this.read()?.snapshot.session_id ?? null; }
}

export function buildSave(mode: 'mock' | 'ollama', clientId: string, snapshot: GameSnapshot,
  messages: GameMessage[], pending: TurnRequest | null, lastRequest: TurnRequest | null): SavedConversation {
  return archiveSchema.parse({ version: 1, mode, clientId, snapshot, messages, pending, lastRequest, savedAt: new Date().toISOString() });
}

export class BrowserSessionReference {
  private key = 'duolink.http-session-reference.v1';
  constructor(private readonly storage: Storage) {}
  read() {
    try {
      const raw = this.storage.getItem(this.key);
      return raw === null ? null : identifier.parse(raw);
    } catch { throw new GameApiError('SAVE_CORRUPT', '저장된 세션 참조를 읽을 수 없습니다.', false); }
  }
  write(id: string) {
    try { this.storage.setItem(this.key, identifier.parse(id)); }
    catch { throw new GameApiError('SAVE_UNAVAILABLE', '세션 참조를 저장하지 못했습니다.', true); }
  }
}

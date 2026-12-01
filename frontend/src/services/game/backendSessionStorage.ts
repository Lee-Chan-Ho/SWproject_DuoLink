import { z } from 'zod';
import { turnRequestSchema, type TurnRequest } from '../../types/game';
import { identifier } from '../../types/scene';
import { GameApiError } from './api';
const recordSchema = z.strictObject({ version: z.literal(1), session_id: identifier,
  session_token: z.string().min(1).max(256), pending: turnRequestSchema.nullable() });
type Record = z.infer<typeof recordSchema>;
const prefix = 'duolink.backend-session.v1.local-preview.';

// Standalone local-tab capability storage. No Firebase/account or development archive association.
export class BackendSessionStorage {
  private memory = new Map<string, Record>();
  private selected: string | null = null;
  notice: string | null = null;
  constructor(private readonly storage?: Storage) {}
  read(id: string): Record {
    identifier.parse(id);
    const cached = this.memory.get(id);
    if (cached) return cached;
    try {
      const raw = this.storage?.getItem(prefix + id);
      if (!raw) throw new Error();
      const value = recordSchema.parse(JSON.parse(raw));
      if (value.session_id !== id) throw new Error();
      this.memory.set(id, value); return value;
    } catch { throw new GameApiError('SESSION_TOKEN_MISSING', '세션 토큰을 읽지 못했습니다.', false); }
  }
  saved() {
    if (this.selected) return this.selected;
    try {
      const id = this.storage?.getItem(prefix + 'selected');
      if (!id) return null;
      identifier.parse(id); this.read(id); return id;
    } catch { throw new GameApiError('SESSION_TOKEN_MISSING', '세션 토큰을 읽지 못했습니다.', false); }
  }
  create(id: string, token: string) {
    const value = recordSchema.parse({ version: 1, session_id: id, session_token: token, pending: null });
    this.memory.set(id, value);
    try { if (!this.storage) throw new Error(); this.storage.setItem(prefix + id, JSON.stringify(value)); }
    catch { this.notice = '세션 토큰을 탭 저장소에 저장하지 못했어요. 현재 화면에서는 진행할 수 있지만 새로고침 후 복원할 수 없습니다.'; }
  }
  select(id: string) {
    this.read(id); this.selected = id;
    try { if (!this.storage) throw new Error(); this.storage.setItem(prefix + 'selected', id); }
    catch { this.notice = '이어하기 정보를 저장하지 못했어요. 새로고침하면 이 세션을 찾지 못할 수 있습니다.'; }
  }
  pending(id: string) { return this.read(id).pending; }
  savePending(id: string, request: TurnRequest) {
    const old = this.read(id), pending = turnRequestSchema.parse(request);
    if (old.pending && JSON.stringify(old.pending) !== JSON.stringify(pending))
      throw new GameApiError('PENDING_CONFLICT', '먼저 보관된 요청을 확인해 주세요.', false);
    const value = { ...old, pending };
    try { if (!this.storage) throw new Error(); this.storage.setItem(prefix + id, JSON.stringify(value)); }
    catch { this.notice = '미확정 요청을 저장하지 못해 전송하지 않았어요. 탭 저장 공간을 확인해 주세요.';
      throw new GameApiError('PENDING_SAVE_FAILED', this.notice, false); }
    this.memory.set(id, value);
  }
  clearPending(id: string, request: TurnRequest) {
    const old = this.read(id);
    if (!old.pending || old.pending.request_id !== request.request_id) return;
    const value = { ...old, pending: null };
    try { if (!this.storage) throw new Error(); this.storage.setItem(prefix + id, JSON.stringify(value)); }
    catch { this.notice = '요청 완료 기록을 저장하지 못했어요. 새로고침 후 같은 요청 확인이 다시 필요할 수 있습니다.'; }
    this.memory.set(id, value);
  }
}

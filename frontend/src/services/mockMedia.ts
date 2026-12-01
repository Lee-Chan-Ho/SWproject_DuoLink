import { canReview, readMockAccount, logoutMock, type MockAccount } from './mockAuth';
import { ReviewError, type Decision, type Regeneration, type ReviewAsset, type ReviewClient } from './review';

export type MediaItem = ReviewAsset & { title: string; scene: string; visibility: 'PRIVATE' | 'PUBLIC'; lifecycle: 'ACTIVE' | 'BLOCKED' | 'DELETE_PENDING'; sync: 'LOCAL' | 'SYNCED' | 'UPLOADING' | 'FAILED'; own: boolean; shareApproved: boolean };
type RecordItem = Omit<MediaItem, 'own'> & { ownerId: string; image: string; prompt: string };
export type MediaDetail = MediaItem & { generation?: { workflow: string; prompt: string }; content: string | null };
export type MediaFilter = { query?: string; purpose?: string; quality?: string; lifecycle?: string };
export type MediaAudit = { id: number; assetId: string; actor: string; action: string; at: string };
const base = { version: 1, width: 1536, height: 1024, mode: 'RGB', transparent: 0, lifecycle: 'ACTIVE' as const, shareApproved: false };
const school = '/media/backgrounds/school-courtyard-v1.png', office = '/media/backgrounds/office-daylight-v1.png';
function fixtures(): RecordItem[] {
  return [
    { ...base, asset_id: 'demo_school', title: '캠퍼스의 오후', purpose: 'BACKGROUND', quality_status: 'REVIEW_PENDING', context_id: 'demo_campus', scene: '학교 중정', visibility: 'PRIVATE', sync: 'LOCAL', ownerId: 'demo_reviewer', image: school, prompt: '목 예시: 따뜻한 오후의 학교 중정' },
    { ...base, asset_id: 'demo_office', title: '창가의 사무실', purpose: 'BACKGROUND', quality_status: 'REVIEW_PENDING', context_id: 'demo_office_scene', scene: '직장 사무실', visibility: 'PRIVATE', sync: 'LOCAL', ownerId: 'demo_admin', image: office, prompt: '목 예시: 차분한 직장 사무실' },
    { ...base, asset_id: 'demo_player_background', title: '나의 학교 배경', purpose: 'BACKGROUND', quality_status: 'ACCEPTED', context_id: 'demo_player_campus', scene: '학교 중정', visibility: 'PRIVATE', sync: 'FAILED', ownerId: 'demo_player', image: school, prompt: '목 예시: 산책로가 있는 캠퍼스' },
    { ...base, asset_id: 'demo_player_office', title: '이어질 다음 장면', purpose: 'BACKGROUND', quality_status: 'ACCEPTED', context_id: 'demo_player_office', scene: '직장 사무실', visibility: 'PRIVATE', sync: 'UPLOADING', ownerId: 'demo_player', image: office, prompt: '목 예시: 오후 빛이 드는 사무실' },
    { ...base, asset_id: 'demo_shared_campus', title: '공유 캠퍼스 배경', purpose: 'BACKGROUND', quality_status: 'ACCEPTED', context_id: 'demo_shared', scene: '학교 중정', visibility: 'PUBLIC', shareApproved: true, sync: 'SYNCED', ownerId: 'demo_reviewer', image: school, prompt: '소유자 전용 샘플 생성 근거' },
    { ...base, asset_id: 'demo_admin_character', title: '캐릭터 레이어 예시', purpose: 'CHARACTER', quality_status: 'ACCEPTED', context_id: 'demo_character', scene: '학교 중정', visibility: 'PRIVATE', sync: 'SYNCED', ownerId: 'demo_admin', image: '/media/character-fixture.svg', prompt: '목 예시: 인물 레이어 실루엣', mode: 'RGBA', transparent: 1 },
  ];
}

/** Memory-only fictitious records. Images are public development fixtures, not private user uploads. */
export class MockMediaApi implements ReviewClient {
  private assets = fixtures();
  private receipts = new Map<string, { payload: string; result: unknown }>();
  private audit: MediaAudit[] = [];
  private session() { const actor = readMockAccount(); if (!actor) throw new ReviewError('MOCK_SESSION_EXPIRED'); return actor; }
  private reviewer() { const actor = this.session(); if (!canReview(actor)) throw new ReviewError('MOCK_REVIEW_FORBIDDEN'); return actor; }
  private admin() { const actor = this.session(); if (actor.role !== 'ADMIN') throw new ReviewError('MOCK_ADMIN_FORBIDDEN'); return actor; }
  private row(id: string) { const row = this.assets.find(item => item.asset_id === id); if (!row) throw new ReviewError('ASSET_NOT_FOUND'); return row; }
  private accessible(row: RecordItem, actor: MockAccount) { return row.lifecycle === 'ACTIVE' && (row.ownerId === actor.id || (row.visibility === 'PUBLIC' && row.shareApproved && row.quality_status === 'ACCEPTED')); }
  private project(row: RecordItem, actor: MockAccount): MediaItem { const { ownerId, image: _image, prompt: _prompt, ...value } = row; return { ...value, own: ownerId === actor.id }; }
  private filter(rows: RecordItem[], filter: MediaFilter) {
    const query = (filter.query ?? '').trim().toLowerCase();
    return rows.filter(row => (!query || [row.title, row.scene, row.asset_id].some(value => value.toLowerCase().includes(query))) && (!filter.purpose || row.purpose === filter.purpose) && (!filter.quality || (filter.quality === 'UNAPPROVED' ? ['REVIEW_PENDING','REJECTED'].includes(row.quality_status) : row.quality_status === filter.quality)) && (!filter.lifecycle || row.lifecycle === filter.lifecycle));
  }
  private log(row: RecordItem, actor: MockAccount, action: string) { this.audit.push({ id: this.audit.length + 1, assetId: row.asset_id, actor: actor.name, action, at: new Date().toISOString() }); }
  listAssets(filter: MediaFilter = {}) { const actor = this.session(); return this.filter(this.assets.filter(row => this.accessible(row, actor)), filter).map(row => this.project(row, actor)); }
  detail(id: string): MediaDetail {
    const actor = this.session(), row = this.row(id); if (!this.accessible(row, actor)) throw new ReviewError('ASSET_NOT_FOUND');
    return { ...this.project(row, actor), content: row.quality_status === 'ACCEPTED' ? row.image : null, ...(row.ownerId === actor.id ? { generation: { workflow: '샘플 워크플로 v1', prompt: row.prompt } } : {}) };
  }
  download(id: string, version: number) { const value = this.detail(id); if (value.version !== version || !value.content) throw new ReviewError('ASSET_VERSION_CONFLICT'); return value.content; }
  listAdmin(filter: MediaFilter = {}) { const actor = this.admin(); return this.filter(this.assets, filter).map(row => this.project(row, actor)); }
  adminDetail(id: string): MediaDetail {
    const actor = this.admin(), row = this.row(id); this.log(row, actor, '상세·생성 근거 조회');
    return { ...this.project(row, actor), content: row.lifecycle === 'ACTIVE' ? row.image : null, generation: row.lifecycle === 'ACTIVE' ? { workflow: '샘플 워크플로 v1', prompt: row.prompt } : undefined };
  }
  adminDownload(id: string, version: number) { const actor = this.admin(), row = this.row(id); if (row.version !== version || row.lifecycle !== 'ACTIVE') throw new ReviewError('ASSET_VERSION_CONFLICT'); this.log(row, actor, '원본 조회'); return row.image; }
  adminChange(id: string, version: number, action: 'REVOKE_SHARE' | 'BLOCK', reason: string) {
    const actor = this.admin(), row = this.row(id); if (row.version !== version || row.lifecycle !== 'ACTIVE') throw new ReviewError('ASSET_VERSION_CONFLICT');
    if (!reason.trim()) throw new ReviewError('REVIEW_REASON_REQUIRED');
    if (action === 'REVOKE_SHARE' && (row.visibility !== 'PUBLIC' || !row.shareApproved)) throw new ReviewError('SHARE_NOT_ACTIVE');
    row.shareApproved = false; row.visibility = 'PRIVATE'; row.version++; if (action === 'BLOCK') row.lifecycle = 'BLOCKED';
    this.log(row, actor, action === 'BLOCK' ? '사용 차단: ' + reason : '공유 철회: ' + reason);
  }
  events() { this.admin(); return structuredClone(this.audit).reverse(); }
  accountStatus() { const actor = this.session(), owned = this.assets.filter(row => row.ownerId === actor.id); return { owned: owned.length, deleting: owned.filter(row => row.lifecycle === 'DELETE_PENDING').length, available: owned.filter(row => row.lifecycle === 'ACTIVE').length }; }
  hideOwnSamples() { const actor = this.session(); for (const row of this.assets.filter(row => row.ownerId === actor.id && row.lifecycle === 'ACTIVE')) { row.lifecycle = 'DELETE_PENDING'; row.visibility = 'PRIVATE'; row.shareApproved = false; row.version++; } }
  async connect() { this.reviewer(); }
  async list() { this.reviewer(); return structuredClone(this.assets.filter(row => row.quality_status === 'REVIEW_PENDING' && row.lifecycle === 'ACTIVE').map(row => ({ asset_id: row.asset_id, version: row.version, purpose: row.purpose, width: row.width, height: row.height, mode: row.mode, transparent: row.transparent, quality_status: row.quality_status, context_id: row.context_id }))); }
  content(asset: ReviewAsset) { this.reviewer(); const row = this.row(asset.asset_id); if (row.lifecycle !== 'ACTIVE') throw new ReviewError('ASSET_NOT_FOUND'); return row.image; }
  private current(body: Decision | Regeneration) { const row = this.row(body.asset_id); if (row.version !== body.expected_asset_version || row.lifecycle !== 'ACTIVE') throw new ReviewError('ASSET_VERSION_CONFLICT'); if (!body.reason.trim()) throw new ReviewError('REVIEW_REASON_REQUIRED'); return row; }
  private once<T>(id: string, body: unknown, action: () => T): T {
    this.reviewer(); const payload = JSON.stringify(body), prior = this.receipts.get(id);
    if (prior) { if (prior.payload !== payload) throw new ReviewError('REQUEST_ID_CONFLICT'); return structuredClone(prior.result) as T; }
    const result = action(); this.receipts.set(id, { payload, result }); return structuredClone(result);
  }
  async decide(body: Decision) {
    return this.once('decision:' + body.review_id, body, () => {
      const row = this.current(body); if (row.quality_status !== 'REVIEW_PENDING') throw new ReviewError('ASSET_VERSION_CONFLICT');
      const checks = row.purpose.startsWith('CHARACTER') ? ['scene_fit', 'composition', 'style', 'appearance', 'anatomy', 'alpha'] : ['scene_fit', 'composition', 'style'];
      if (body.decision === 'APPROVE' && !checks.every(key => body.checks[key])) throw new ReviewError('QUALITY_CHECKS_INCOMPLETE');
      row.quality_status = body.decision === 'APPROVE' ? 'ACCEPTED' : 'REJECTED'; row.version++;
      return { asset_version: row.version, quality_status: row.quality_status, presentation: 'NOT_APPLIED' };
    });
  }
  async regenerate(body: Regeneration) { return this.once('regeneration:' + body.request_id, body, () => { const row = this.current(body); if (!['REVIEW_PENDING', 'REJECTED'].includes(row.quality_status)) throw new ReviewError('REGENERATION_NOT_ELIGIBLE'); return { request_id: body.request_id, status: 'AWAITING_CONTEXT_COMMIT' as const, generation_started: false as const }; }); }
  async logout() { logoutMock(); }
  overview() { this.admin(); return { pending: this.assets.filter(row => row.quality_status === 'REVIEW_PENDING' && row.lifecycle === 'ACTIVE').length, approved: this.assets.filter(row => row.quality_status === 'ACCEPTED' && row.lifecycle === 'ACTIVE').length }; }
}

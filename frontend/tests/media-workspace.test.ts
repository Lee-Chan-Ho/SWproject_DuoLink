// @vitest-environment jsdom
import { afterEach, expect, it } from 'vitest';
import { loginMock, logoutMock, demoPassword, mockExpiryKey, readMockAccount } from '../src/services/mockAuth';
import { MockMediaApi } from '../src/services/mockMedia';
afterEach(() => { sessionStorage.clear(); localStorage.clear(); });
function login(role: string) { return loginMock(role + '@duolink.test', demoPassword); }

it('separates own provenance from public metadata and rejects cross-owner ids', () => {
  login('player'); const api = new MockMediaApi();
  expect(api.listAssets().length).toBe(3);
  expect(api.detail('demo_player_background').generation?.prompt).toContain('목 예시');
  expect(api.detail('demo_shared_campus').generation).toBeUndefined();
  expect(() => api.detail('demo_admin_character')).toThrow();
  expect(() => api.listAdmin()).toThrow();
  expect(api.listAssets({ query: '사무실' })).toHaveLength(1);
});

it('admin revocation invalidates previous metadata/downloads and records provenance reads', () => {
  login('player'); const api = new MockMediaApi(), cached = api.detail('demo_shared_campus');
  login('admin'); api.adminDetail(cached.asset_id);
  api.adminChange(cached.asset_id, cached.version, 'REVOKE_SHARE', '공유 사유 재검토');
  expect(api.events().map(event => event.action).join(' ')).toContain('상세·생성 근거 조회');
  expect(() => api.adminChange(cached.asset_id, cached.version, 'BLOCK', '오래된 요청')).toThrow();
  login('player'); expect(() => api.download(cached.asset_id, cached.version)).toThrow();
  expect(api.listAssets().some(item => item.asset_id === cached.asset_id)).toBe(false);
});

it('content deletion hides owned records from shared and review queues without deleting browser stories', async () => {
  login('reviewer'); const api = new MockMediaApi();localStorage.setItem('retained-story', 'story');
  api.hideOwnSamples();expect(api.accountStatus().deleting).toBe(2);
  expect((await api.list()).some(item => item.asset_id === 'demo_school')).toBe(false);
  login('player');expect(api.listAssets().some(item => item.asset_id === 'demo_shared_campus')).toBe(false);
  expect(localStorage.getItem('retained-story')).toBe('story');
});

it('expired sessions and logout deny all previously acquired media capabilities', async () => {
  login('admin'); const api = new MockMediaApi();
  sessionStorage.setItem(mockExpiryKey, '0');expect(readMockAccount()).toBeNull();
  expect(() => api.listAdmin()).toThrow();await expect(api.connect()).rejects.toThrow();
  login('reviewer');logoutMock();await expect(api.list()).rejects.toThrow();
});

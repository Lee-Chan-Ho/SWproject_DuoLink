// @vitest-environment jsdom
import { afterEach, expect, it } from 'vitest';
import { accountStorage, canVisit, demoPassword, loginMock, logoutMock, mockAccounts, mockSessionKey, readMockAccount } from '../src/services/mockAuth';
import { MockReviewApi } from '../src/services/mockReview';

afterEach(() => { sessionStorage.clear(); localStorage.clear(); });
it('resolves canonical roles from fixture id and rejects invalid login', () => {
  expect(() => loginMock('admin@duolink.test', 'wrong')).toThrow();
  sessionStorage.setItem(mockSessionKey, JSON.stringify({ role: 'ADMIN' }));
  expect(readMockAccount()).toBeNull();
  const player = loginMock('player@duolink.test', demoPassword);
  expect(canVisit(player, '/game')).toBe(true);
  expect(canVisit(player, '/review')).toBe(false);
  expect(canVisit(player, '/admin')).toBe(false);
  expect(canVisit(player, '/admin/audit')).toBe(false);
  expect(canVisit(mockAccounts[1], '/admin/audit')).toBe(false);
  expect(canVisit(mockAccounts[2], '/admin/audit')).toBe(true);
  logoutMock(); expect(readMockAccount()).toBeNull();
});
it('isolates mock accounts archives without removing previous data', () => {
  const a = accountStorage(mockAccounts[0]), b = accountStorage(mockAccounts[1]);
  localStorage.setItem('old-game', 'retained'); a.setItem('game', 'player-story');
  expect(b.getItem('game')).toBeNull(); b.setItem('game', 'reviewer-story'); a.clear();
  expect(b.getItem('game')).toBe('reviewer-story'); expect(localStorage.getItem('old-game')).toBe('retained');
});
it('guards memory review operations and stores no server or GPU requests', async () => {
  const api = new MockReviewApi(); await expect(api.list()).rejects.toThrow();
  loginMock('reviewer@duolink.test', demoPassword);
  const asset = (await api.list())[0];
  const request = { review_id: 'review_a', asset_id: asset.asset_id, expected_asset_version: 1, action: 'QUALITY' as const, decision: 'REJECT' as const, reason: '다시 검토', checks: {} };
  const result = await api.decide(request); expect(await api.decide(request)).toEqual(result);
  expect(await api.regenerate({ request_id: 'regen_a', asset_id: asset.asset_id, expected_asset_version: 2, reason: '구도 수정' })).toMatchObject({ generation_started: false });
  logoutMock(); await expect(api.decide(request)).rejects.toThrow();
});

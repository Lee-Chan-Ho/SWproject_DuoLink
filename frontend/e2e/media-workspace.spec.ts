import { expect, test } from '@playwright/test';
async function login(page: import('@playwright/test').Page, role: string) { await page.getByRole('button', { name: role, exact: true }).click(); await page.getByRole('button', { name: /^로그인/ }).click(); }

test('asset/account/admin flow stays in mock data and revoked shares disappear across accounts', async ({ page }) => {
  const apiRequests: string[] = [];page.on('request', request => { if (request.url().includes('/api/')) apiRequests.push(request.url()); });
  await page.goto('/login');await login(page, '일반 사용자');
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await page.getByRole('button', { name: /demo_shared_campus/ }).click();
  await expect(page.getByRole('heading', { name: '생성 근거', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: /demo_player_background/ }).click();
  await expect(page.getByRole('heading', { name: '생성 근거', exact: true })).toBeVisible();
  await expect(page.getByText('동기화 실패 예시입니다.', { exact: false })).toBeVisible();
  await page.getByRole('link', { name: '계정 정보', exact: true }).click();
  await page.getByRole('button', { name: '내 샘플 자산 삭제 요청' }).click();
  await expect(page.getByRole('status')).toContainText('실제 파일은 변경하지 않았습니다');
  await page.getByRole('button', { name: '로그아웃', exact: true }).first().click();
  await login(page, '관리자');
  await page.getByRole('link', { name: '관리 화면', exact: true }).click();
  await page.getByRole('tab', { name: '승인됨', exact: true }).click();
  await page.getByLabel('장면·자산 검색').fill('공유');
  await page.getByRole('button', { name: /demo_shared_campus/ }).click();
  await page.getByLabel('관리 사유').fill('공유 범위 확인');
  await page.screenshot({ path: '../.local/media-admin-20261128.png', fullPage: true });
  await page.getByRole('button', { name: '샘플 공유 철회' }).click();
  await expect(page.getByRole('status')).toContainText('공유를 철회');
  await expect(page.getByRole('listitem').filter({ hasText: '공유 철회' })).toHaveCount(1);
  await page.getByRole('button', { name: '로그아웃', exact: true }).click();
  await login(page, '일반 사용자');await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await expect(page.getByText('조건에 맞는 자산이 없습니다.')).toBeVisible();
  expect(apiRequests).toEqual([]);
});

test('expiry removes protected screens and prevents back navigation from restoring them', async ({ page }) => {
  await page.goto('/login');await login(page, '관리자');
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await page.evaluate(() => sessionStorage.setItem('duolink.preview.expires.v1', '0'));
  await expect(page.getByRole('heading', { name: '다시 만나 반가워요.' })).toBeVisible();
  await expect(page.getByRole('status')).toContainText('만료');
  await page.goBack();await expect(page.getByRole('heading', { name: '다시 만나 반가워요.' })).toBeVisible();
});

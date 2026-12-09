import { expect, test } from '@playwright/test';
async function login(page: import('@playwright/test').Page, role: string) { await page.getByRole('button', { name: role, exact: true }).click(); await page.getByRole('button', { name: /^로그인/ }).click(); }

test('general users have no asset screen and administrators can revoke mock shares', async ({ page }, testInfo) => {
  const apiRequests: string[] = [];page.on('request', request => { if (request.url().includes('/api/')) apiRequests.push(request.url()); });
  await page.goto('/login');await login(page, '일반 사용자');
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await expect(page.getByRole('link', { name: '내 자산', exact: true })).toHaveCount(0);
  await page.goto('/assets');
  await expect(page).toHaveURL(/\/account$/);
  await page.getByRole('button', { name: '로그아웃', exact: true }).first().click();
  await login(page, '관리자');
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await page.getByRole('button', { name: /demo_shared_campus/ }).click();
  await expect(page.getByRole('heading', { name: '생성 근거', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: /demo_admin_character/ }).click();
  await expect(page.getByRole('heading', { name: '생성 근거', exact: true })).toBeVisible();
  await page.getByRole('link', { name: '계정 정보', exact: true }).click();
  await page.getByRole('button', { name: '내 샘플 자산 삭제 요청' }).click();
  await expect(page.getByRole('status')).toContainText('실제 파일은 변경하지 않았습니다');
  await page.getByRole('link', { name: '관리 화면', exact: true }).click();
  await page.getByRole('tab', { name: '승인됨', exact: true }).click();
  await page.getByLabel('장면·자산 검색').fill('공유');
  await page.getByRole('button', { name: /demo_shared_campus/ }).click();
  await page.getByLabel('관리 사유').fill('공유 범위 확인');
  await page.screenshot({ path: testInfo.outputPath('media-admin.png'), fullPage: true });
  await page.getByRole('button', { name: '샘플 공유 철회' }).click();
  await expect(page.getByRole('status')).toContainText('공유를 철회');
  await expect(page.getByRole('listitem').filter({ hasText: '공유 철회' })).toHaveCount(1);
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await expect(page.getByRole('button', { name: /demo_shared_campus/ })).toHaveCount(0);
  expect(apiRequests).toEqual([]);
});

test('expiry removes protected screens and prevents back navigation from restoring them', async ({ page }) => {
  await page.goto('/login');await login(page, '관리자');
  await page.getByRole('button', { name: '계정 화면 열기', exact: true }).click();
  await page.getByRole('link', { name: '내 자산', exact: true }).click();
  await page.evaluate(() => sessionStorage.setItem('duolink.preview.expires.v1', '0'));
  await expect(page.getByRole('heading', { name: '만나서 반가워요' })).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('만료');
  await page.goBack();await expect(page.getByRole('heading', { name: '만나서 반가워요' })).toBeVisible();
});

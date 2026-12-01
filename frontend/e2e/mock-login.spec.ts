import { expect, test } from '@playwright/test';

async function login(page: import('@playwright/test').Page, role: string) {
  await page.getByRole('button', { name: role, exact: true }).click();
  await page.getByRole('button', { name: /^로그인/ }).click();
}
test('login routes by role, protects deep links, persists refresh and logs out', async ({ page }) => {
  const unexpected: string[] = [];
  page.on('request', request => { if (request.url().includes('/api/')) unexpected.push(request.url()); });
  await page.goto('/review');
  await expect(page).toHaveURL(/\/login\?next=/);
  await login(page, '일반 사용자');
  await expect(page).toHaveURL(/\/game$/);
  await expect(page.getByRole('button', { name: /새로운 이야기 시작/ })).toBeVisible();
  await expect(page.getByRole('link', { name: '품질 검토', exact: true })).toHaveCount(0);
  await page.goto('/admin');
  await expect(page.getByRole('heading', { name: '이 화면에 접근할 수 없습니다.' })).toBeVisible();
  await page.getByRole('button', { name: '로그아웃', exact: true }).click();
  await login(page, '관리자');
  await expect(page).toHaveURL(/\/game$/);
  await page.getByRole('link', { name: '관리 화면', exact: true }).click();
  await expect(page.getByRole('heading', { name: '관리 홈', exact: true })).toBeVisible();
  await page.reload(); await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole('button', { name: '검토 화면 열기 ↗' }).click();
  await page.getByRole('button', { name: /demo_school/ }).click();
  await expect(page.getByAltText('검토 대상 생성 이미지')).toBeVisible();
  await page.getByLabel('검토·재생성 사유 (필수)').fill('샘플 검토 사유');
  await page.getByRole('button', { name: '거절', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('거절 완료');
  await page.getByRole('button', { name: '로그아웃', exact: true }).click();
  await page.goBack();
  await expect(page.getByRole('heading', { name: '다시 만나 반가워요.' })).toBeVisible();
  await login(page, '검토 담당자');
  await expect(page.getByRole('heading', { name: '이미지 품질 검토', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: '자산 관리', exact: true })).toHaveCount(0);
  expect(unexpected).toEqual([]);
  await page.screenshot({ path: '../.local/mock-login-review.png', fullPage: true });
});

test('mock game still starts after login and shows school scene', async ({ page }) => {
  await page.goto('/login'); await login(page, '일반 사용자');
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await expect(page.getByRole('textbox')).toBeVisible();
  await expect(page.locator('[data-scene-theme="school"]')).toBeVisible();
});

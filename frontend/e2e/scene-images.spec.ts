import { expect, test } from './fixtures';

test('scene entry selects the theme and returning home restores the original welcome theme', async ({ page }) => {
  await page.goto('/');
  const app = page.locator('.app-shell');
  await expect(app).not.toHaveAttribute('data-scene-theme');
  expect(await app.evaluate(element => getComputedStyle(element).colorScheme)).toBe('dark');
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await expect(app).toHaveAttribute('data-scene-theme','school');
  expect(await app.evaluate(element => getComputedStyle(element).colorScheme)).toBe('light');
  await page.getByRole('button', { name: '대화 기록', exact: true }).click();
  const log = page.getByRole('dialog', { name: '우리의 대화 기록' }); await expect(log).toBeVisible();
  expect(await log.evaluate(element => getComputedStyle(element).colorScheme)).toBe('light');
  await page.keyboard.press('Escape'); await page.getByRole('button', { name: '처음으로', exact: true }).click();
  await expect(app).not.toHaveAttribute('data-scene-theme');
  expect(await app.evaluate(element => getComputedStyle(element).colorScheme)).toBe('dark');
});

test('scene image decodes and returns after continue', async ({ page }, info) => {
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const image = page.locator('.scene-stage').getByAltText('학교 중정 · 개발용 실사 배경 시안');
  await expect(image).toBeVisible();
  expect(await image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth > 0)).toBe(true);
  await page.screenshot({ path: `../.local/ui-qa/scene-${info.project.name}.png`, fullPage: true, animations: 'disabled' });
  await page.reload(); await page.getByRole('button', { name: '이어하기', exact: true }).click();
  await expect(image).toBeVisible();
});

test('missing image shows recovery while dialogue stays playable and retry succeeds', async ({ page }, info) => {
  await page.route('**/media/backgrounds/school-courtyard-v1.png', route => route.fulfill({ status: 404, body: 'missing' }));
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const retry = page.getByRole('button', { name: '장면 다시 불러오기' }); await expect(retry).toBeVisible();
  await expect(page.getByRole('img', { name: '이미지 대신 표시하는 기본 장면' })).toBeVisible();
  const input = page.getByLabel('당신의 대사'); await input.fill('배경이 없어도 계속해요.'); await input.press('Enter');
  await expect(page.locator('.message-player')).toContainText('배경이 없어도 계속해요.');
  await page.screenshot({ path: `../.local/ui-qa/scene-fallback-${info.project.name}.png`, fullPage: true, animations: 'disabled' });
  await page.unroute('**/media/backgrounds/school-courtyard-v1.png'); await retry.click();
  await expect(page.getByAltText('학교 중정 · 개발용 실사 배경 시안')).toBeVisible();
});

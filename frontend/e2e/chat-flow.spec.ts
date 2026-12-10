import { expect, test } from './fixtures';

test('new game, multiline input and confirmed dialogue work at PC viewport sizes', async ({ page }, info) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByText('테스트 대사 모드', { exact: true })).toBeVisible();
  await page.screenshot({ path: `../.local/ui-qa/landing-${info.project.name}.png`, fullPage: true, animations: 'disabled' });
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const input = page.getByLabel('당신의 대사');
  await expect(input).toBeVisible();
  await expect(input).toBeFocused();
  await input.fill('안녕하세요.'); await input.press('Shift+Enter'); await page.keyboard.insertText('같이 이야기할래요?');
  await expect(input).toHaveValue('안녕하세요.\n같이 이야기할래요?');
  await input.press('Enter');
  await expect(input).toHaveAttribute('readonly', '');
  await expect(input).toHaveValue('안녕하세요.\n같이 이야기할래요?');
  await expect(page.getByRole('button', { name: /대사 보내기/ })).toBeDisabled();
  await expect(input).toHaveValue('');
  await expect(input).toBeFocused();
  await expect(page.locator('.message-player')).toHaveCount(1);
  await expect(page.locator('.message-character')).toHaveCount(1);
  await expect(page.locator('.message-player')).toContainText('같이 이야기할래요?');
  await page.screenshot({ path: `../.local/ui-qa/game-${info.project.name}.png`, fullPage: true, animations: 'disabled' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test('returning home clears the old display and lets another game start', async ({ page }) => {
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await expect(page.getByLabel('당신의 대사')).toBeVisible();
  await page.getByRole('button', { name: '처음으로', exact: true }).click();
  await expect(page.getByLabel('당신의 대사')).toHaveCount(0);
  await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await expect(page.getByLabel('당신의 대사')).toHaveValue('');
});

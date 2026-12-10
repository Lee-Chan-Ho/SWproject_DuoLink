import { expect, test } from './fixtures';
test('transparent character scales with the logical canvas and restores on continue', async ({ page }, info) => {
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  const character = page.getByAltText('개발용 인물 실루엣 · 최종 캐릭터 아님'); await expect(character).toBeVisible();
  const before = await character.boundingBox(); expect(before!.height).toBeGreaterThan(300);
  await page.setViewportSize({ width: 1000, height: 800 });
  await expect.poll(async () => (await character.boundingBox())!.height).toBeLessThan(before!.height);
  await expect(page.getByLabel('당신의 대사')).toBeVisible();
  await page.screenshot({ path: `../.local/ui-qa/layers-${info.project.name}.png`, fullPage: true });
  await page.reload(); await page.getByRole('button', { name: '이어하기', exact: true }).click(); await expect(character).toBeVisible();
});
test('a missing character does not hide the background or block dialogue', async ({ page }) => {
  await page.route('**/media/character-fixture.svg', route => route.fulfill({ status: 404, body: 'missing' }));
  await page.goto('/'); await page.getByRole('button', { name: /새로운 이야기 시작/ }).click();
  await expect(page.getByRole('button', { name: '레이어 다시 불러오기' })).toBeAttached();
  await expect(page.getByAltText('학교 중정 · 개발용 실사 배경 시안')).toBeVisible();
  const input = page.getByLabel('당신의 대사'); await input.fill('대화는 계속'); await input.press('Enter');
  await expect(page.locator('.message-player')).toContainText('대화는 계속');
});

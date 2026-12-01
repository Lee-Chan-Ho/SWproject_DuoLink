import { expect, test } from '@playwright/test';

test('local review handles keyboard selection, preview, rejection and a non-GPU regeneration request', async ({ page }) => {
  await page.route('**/review', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, body: (await response.text()).replace('<head>', '<head><meta name="duolink-console" content="local-operator">') });
  });
  const asset = { asset_id: 'asset_review', version: 1, purpose: 'CHARACTER', width: 1024, height: 576, mode: 'RGBA', transparent: 1, quality_status: 'REVIEW_PENDING', context_id: 'context_a' };
  let decision: Record<string, unknown> | undefined, regeneration: Record<string, unknown> | undefined;
  await page.route('**/api/reviewer/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/session')) return route.fulfill({ json: { csrf: 'fixture-csrf', mode: 'LOCAL_OPERATOR' } });
    if (path.endsWith('/pending')) return route.fulfill({ json: decision ? [] : [asset] });
    if (path.endsWith('/content')) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64') });
    if (path.endsWith('/decisions')) { decision = route.request().postDataJSON(); return route.fulfill({ json: { asset_version: 2, quality_status: 'REJECTED', presentation: 'NOT_APPLIED' } }); }
    regeneration = route.request().postDataJSON(); return route.fulfill({ json: { request_id: 'regen', status: 'AWAITING_CONTEXT_COMMIT', generation_started: false } });
  });
  await page.goto('/review#grant=one-use-test-grant');
  await expect(page).toHaveURL(/\/review$/);
  const item = page.getByRole('button', { name: /1024 × 576/ });
  await item.focus(); await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: '선택 이미지 · CHARACTER' })).toBeFocused();
  await expect(page.getByAltText('검토 대상 생성 이미지')).toBeVisible();
  await page.getByLabel('투명도 확인 배경').selectOption('dark');
  await page.getByLabel('검토·재생성 사유 (필수)').fill('외형을 보완해 주세요.');
  await expect(page.getByRole('button', { name: '품질 승인' })).toBeDisabled();
  await page.getByRole('button', { name: '거절', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('거절 완료');
  await page.getByRole('button', { name: '재생성 요청 저장' }).click();
  await expect(page.getByRole('status')).toContainText('GPU 생성은 시작되지 않았습니다');
  expect(decision).toMatchObject({ expected_asset_version: 1, decision: 'REJECT' });
  expect(regeneration).toMatchObject({ expected_asset_version: 2, asset_id: 'asset_review' });
  await expect(page.locator('.app-shell')).toHaveCount(0);
});

test('approval feedback stays visible at the action through pending and completed states', async ({ page }) => {
  await page.route('**/review', async route => {
    const response = await route.fetch();
    await route.fulfill({ response, body: (await response.text()).replace('<head>', '<head><meta name="duolink-console" content="local-operator">') });
  });
  const asset = { asset_id: 'approval_fixture', version: 1, purpose: 'BACKGROUND', width: 1536, height: 1024, mode: 'RGB', transparent: 0, quality_status: 'REVIEW_PENDING', context_id: null };
  let accepted = false, calls = 0, finish!: () => void;
  const gate = new Promise<void>(resolve => { finish = resolve; });
  await page.route('**/api/reviewer/**', async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith('/session')) return route.fulfill({ json: { csrf: 'fixture-csrf', mode: 'LOCAL_OPERATOR' } });
    if (path.endsWith('/pending')) return route.fulfill({ json: accepted ? [] : [asset] });
    if (path.endsWith('/content')) return route.fulfill({ contentType: 'image/png', path: 'public/media/backgrounds/school-courtyard-v1.png' });
    if (path.endsWith('/decisions')) {
      calls++; await gate; accepted = true;
      return route.fulfill({ json: { asset_version: 2, quality_status: 'ACCEPTED', presentation: 'NOT_APPLIED' } });
    }
    return route.abort();
  });
  await page.goto('/review#grant=fixture-grant');
  await page.getByRole('button', { name: /1536 × 1024/ }).click();
  await expect(page.getByAltText('검토 대상 생성 이미지')).toBeVisible();
  await expect(page.getByText(/승인하려면 다음을 완료/)).toBeVisible();
  for (const label of ['장면 적합성', '구도', '스타일']) await page.getByLabel(label, { exact: true }).check();
  await page.getByLabel('검토·재생성 사유 (필수)').fill('독립 브라우저 시험의 승인 요청입니다.');
  await page.getByRole('button', { name: '품질 승인', exact: true }).click();
  await expect(page.getByRole('button', { name: '승인 처리 중…' })).toBeDisabled();
  await expect(page.getByRole('status')).toContainText('품질 승인 요청을 처리');
  await expect(page.getByRole('status')).toBeInViewport();
  finish();
  await expect(page.getByRole('status')).toContainText('품질 승인 완료 · 서버에 저장');
  await expect(page.getByRole('status')).toBeFocused();
  await expect(page.getByRole('status')).toBeInViewport();
  await expect(page.getByRole('button', { name: '승인 완료', exact: true })).toBeDisabled();
  await expect(page.getByRole('heading', { name: '대기 이미지 0' })).toBeVisible();
  expect(calls).toBe(1);
  await page.screenshot({ path: '../.local/ui-qa/review-approval-complete.png' });
});

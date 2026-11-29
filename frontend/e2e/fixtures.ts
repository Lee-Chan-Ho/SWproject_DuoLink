import { test as base, expect } from '@playwright/test';

// Existing gameplay scenarios start from a logged-in demo player.
export const test = base.extend({ page: async ({ page }, use) => {
  await page.addInitScript(() => {
    sessionStorage.setItem('duolink.preview.account.v1', 'demo_player');
    sessionStorage.setItem('duolink.preview.expires.v1', String(Date.now() + 3600000));
  });
  await use(page);
} });
export { expect };

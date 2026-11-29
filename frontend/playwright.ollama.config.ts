import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './e2e-live', outputDir: '../.local/playwright-ollama',
  workers: 1, retries: 0, timeout: 180_000,
  use: { baseURL: 'http://127.0.0.1:5173', channel: 'msedge', headless: true,
    viewport: { width: 1366, height: 768 }, trace: 'retain-on-failure' },
});

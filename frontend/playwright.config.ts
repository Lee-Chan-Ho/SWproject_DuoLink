import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  outputDir: '../.local/playwright-results',
  workers: 1,
  retries: 0,
  use: { baseURL: 'http://127.0.0.1:5174', channel: 'msedge', headless: true, trace: 'retain-on-failure' },
  projects: [
    { name: 'pc-1366', use: { viewport: { width: 1366, height: 768 } } },
    { name: 'pc-1920', use: { viewport: { width: 1920, height: 1080 } } },
  ],
  webServer: {
    command: 'npm run dev -- --port 5174', url: 'http://127.0.0.1:5174', reuseExistingServer: false,
    env: { VITE_GAME_API_MODE: 'mock' }, timeout: 30_000,
  },
});

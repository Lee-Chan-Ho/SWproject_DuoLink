import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import process from 'node:process';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    strictPort: true,
    port: 5173,
    proxy: { '/api': { target: process.env.DUOLINK_API_TARGET ?? 'http://127.0.0.1:8000', changeOrigin: false } },
  },
  test: { environment: 'node', include: ['tests/**/*.test.{ts,tsx}'] },
});

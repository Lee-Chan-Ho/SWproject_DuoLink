import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import process from 'node:process';

export default defineConfig(({command, mode}) => ({
  define: command === 'build' && mode === 'service'
    ? {'import.meta.env.VITE_GAME_API_MODE': JSON.stringify('firebase-final')}
    : undefined,
  plugins: [react(), {
    name: 'duolink-unified-preview-loopback',
    configureServer(server) {
      if (process.env.VITE_GAME_API_MODE === 'unified-preview' && server.config.server.host !== '127.0.0.1') {
        throw new Error('The unified screen preview must use 127.0.0.1.');
      }
    },
  }],
  server: {
    host: '127.0.0.1',
    strictPort: true,
    port: 5173,
    proxy: { '/api': { target: process.env.DUOLINK_API_TARGET ?? 'http://127.0.0.1:8000', changeOrigin: false } },
  },
  test: { environment: 'node', include: ['tests/**/*.test.{ts,tsx}'] },
}));

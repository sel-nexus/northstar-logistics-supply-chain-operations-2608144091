import { defineConfig } from '@playwright/test';

if (process.env.E2E_BASE_URL) {
  throw new Error('E2E_BASE_URL is not supported: the suite must own its disposable backend and database');
}
if (process.platform === 'win32') {
  throw new Error('Run E2E on POSIX: Playwright cannot gracefully stop the database owner on Windows');
}

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:5173', channel: 'chromium' },
  // The backend launcher owns one fresh database for the lifetime of this suite.
  webServer: [
    { command: 'node scripts/e2e-backend.cjs', url: 'http://127.0.0.1:8000/api/health', reuseExistingServer: false, timeout: 120_000, gracefulShutdown: { signal: 'SIGTERM', timeout: 30_000 } },
    { command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort', url: 'http://127.0.0.1:5173', reuseExistingServer: false, timeout: 120_000, env: { API_PROXY_TARGET: 'http://127.0.0.1:8000', VITE_API_BASE_URL: '' } },
  ],
});

import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  globalTeardown: './e2e/teardown.ts',
  timeout: 180_000,
  expect: { timeout: 30_000 },
  use: { baseURL: 'http://127.0.0.1:8099', viewport: { width: 1440, height: 1000 }, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  webServer: {
    command: `"${process.env.STUDIO_PYTHON || 'python'}" ../scripts/e2e_server.py`,
    url: 'http://127.0.0.1:8099/api/health',
    timeout: 120_000,
    reuseExistingServer: false,
    gracefulShutdown: process.platform === 'win32' ? undefined : { signal: 'SIGTERM', timeout: 20_000 },
  },
});

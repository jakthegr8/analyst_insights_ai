import { defineConfig, devices } from '@playwright/test';

// End-to-end tests: the built front end, served by the Python application on the fakes,
// in the installed Google Chrome. Build first (`npm run build`); `./check.sh` does both.
const port = Number(process.env['AIA_E2E_PORT'] ?? 8765);
const origin = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  fullyParallel: true,
  forbidOnly: !!process.env['CI'],
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: origin,
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chrome',
      use: { ...devices['Desktop Chrome'], channel: 'chrome' },
    },
  ],
  webServer: {
    // A fresh copy of the fixture store for each run, apart from the store of `./run_fakes.sh`.
    command: './run_fakes.sh',
    cwd: '..',
    // The tests share a few accounts, so together they ask more than one user may in a minute.
    env: {
      AIA_STORE_ROOT: 'data/e2e-store',
      AIA_TURNS_PER_MINUTE: '60',
      FRESH: '1',
      PORT: String(port),
    },
    url: `${origin}/healthz`,
    reuseExistingServer: false,
    stdout: 'ignore',
    stderr: 'pipe',
    timeout: 60_000,
  },
});

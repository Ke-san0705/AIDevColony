import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  use: {
    baseURL: 'http://127.0.0.1:15173',
    launchOptions: { executablePath: process.env.ADC_CHROMIUM },
  },
  webServer: [
    {
      command: '${ADC_PYTHON:-python} frontend/tests/replay_server.py',
      cwd: '..',
      env: { PYTHONPATH: '.' },
      url: 'http://127.0.0.1:18765/readyz',
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port 15173 --strictPort',
      env: { ADC_API_ORIGIN: 'http://127.0.0.1:18765' },
      url: 'http://127.0.0.1:15173',
    },
  ],
});

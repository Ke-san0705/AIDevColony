import { defineConfig } from '@playwright/test';

const ac09 = process.env.ADC_AC09 === '1';

export default defineConfig({
  testDir: './tests',
  testIgnore: ac09 ? undefined : 'ac09.spec.ts',
  testMatch: ac09 ? 'ac09.spec.ts' : undefined,
  use: {
    baseURL: 'http://127.0.0.1:15173',
    ...(ac09 && { viewport: { width: 1440, height: 1080 }, timezoneId: 'Asia/Tokyo' }),
    launchOptions: { executablePath: process.env.ADC_CHROMIUM },
  },
  webServer: [
    {
      command: '${ADC_PYTHON:-python} frontend/tests/' + (ac09 ? 'ac09_server.py' : 'replay_server.py'),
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

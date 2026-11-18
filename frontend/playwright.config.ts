// Testes E2E do navegador (F1-T29, passo 4): o backend de teste com fakes + o Vite, nos temas
// claro e escuro. O navegador vem do sistema (PW_CHROMIUM), sem `playwright install`.
import os from 'node:os';
import path from 'node:path';

import { defineConfig, devices } from '@playwright/test';

// Mesmo diretório para o backend (que grava o token) e para os testes (que o leem).
process.env.E2E_DATA_DIR ??= path.join(os.tmpdir(), `ac-e2e-${String(Date.now())}`);

const CHROMIUM = process.env.PW_CHROMIUM ?? '/opt/pw-browsers/chromium-1243/chrome-linux64/chrome';
const launchOptions = { executablePath: CHROMIUM, args: ['--no-sandbox'] };

export default defineConfig({
  testDir: 'e2e',
  timeout: 600_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    trace: 'off',
  },
  projects: [
    {
      name: 'light',
      use: { ...devices['Desktop Chrome'], colorScheme: 'light', launchOptions },
    },
    {
      name: 'dark',
      use: { ...devices['Desktop Chrome'], colorScheme: 'dark', launchOptions },
    },
  ],
  webServer: [
    {
      command: 'uv run python -m tests.e2e.server',
      cwd: '../backend',
      url: 'http://127.0.0.1:8000/healthz',
      reuseExistingServer: false,
      timeout: 180_000,
      env: { E2E_DATA_DIR: process.env.E2E_DATA_DIR },
    },
    {
      command: 'pnpm dev --port 5173 --strictPort',
      url: 'http://127.0.0.1:5173',
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});

// Capturas do manual da F3 (editor, Shorts): claro e escuro, com a API simulada (e2e/support).
// Só roda com MANUAL_CAPTURE=1 (`MANUAL_CAPTURE=1 pnpm exec playwright test manual-captures-f3`).
import path from 'node:path';

import { expect, test, type Page, type TestInfo } from '@playwright/test';

import { mockApi } from './support/editorMock';

const OUT = path.resolve('../docs/manual/img');

test.use({ deviceScaleFactor: 2, viewport: { width: 1280, height: 800 } });
test.skip(!process.env.MANUAL_CAPTURE, 'capturas só com MANUAL_CAPTURE=1');

/** Uma imagem por tema. O projeto `dark` do Playwright é pulado: o teste já troca o tema. */
async function shoot(page: Page, name: string, testInfo: TestInfo): Promise<void> {
  if (testInfo.project.name === 'dark') return;
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    const suffix = scheme === 'light' ? 'claro' : 'escuro';
    await page.screenshot({ path: path.join(OUT, `${name}-${suffix}.png`) });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

test('capturas do editor de timeline', async ({ page }, testInfo) => {
  await mockApi(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  await expect(page.getByTestId('clip-block')).toHaveCount(2);
  await shoot(page, 'editor-timeline', testInfo);
});

test('capturas da aba Shorts', async ({ page }, testInfo) => {
  await mockApi(page);
  await page.goto('/p/canal/production/prod1?tab=shorts');
  await expect(page.getByRole('heading', { name: 'Shorts (vídeo vertical 9:16)' })).toBeVisible();
  await shoot(page, 'shorts', testInfo);
});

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

const SCENE_BASE = {
  locked: false,
  asset_override_id: null,
  caption_text: '',
};

test('capturas da aba Cenas com vídeo por IA', async ({ page }, testInfo) => {
  await mockApi(page);
  // fixtures sobrepostas (a última rota registrada tem prioridade)
  await page.route('**/api/v1/projects/p1/productions/prod1/scenes', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        {
          ...SCENE_BASE,
          id: 's1',
          position: 0,
          visual_query_en: 'sleeping child',
          content_hash: 'h1',
          visual_source: 'ai_video',
          video_prompt: 'A calm bedroom at night',
          video_gen_provider: 'veo',
          target_duration_s: 8,
        },
        {
          ...SCENE_BASE,
          id: 's2',
          position: 1,
          visual_query_en: 'moon over a lake',
          content_hash: 'h2',
          visual_source: 'stock',
          video_prompt: '',
          video_gen_provider: null,
          target_duration_s: 6,
        },
      ]),
    }),
  );
  await page.route('**/api/v1/projects/p1/productions/prod1/script', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        scenes: [
          {
            section: 'hook',
            narration_text: 'Você acorda cansado? Veja o que pode estar acontecendo.',
          },
          { section: 'body', narration_text: 'A qualidade do sono depende do ambiente do quarto.' },
        ],
      }),
    }),
  );
  await page.route('**/api/v1/projects/p1/settings/video_gen', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        namespace: 'video_gen',
        values: { price_per_second_usd: 0.05, clip_seconds: 5, veo: { clip_seconds: 5 } },
        origins: {},
      }),
    }),
  );
  await page.goto('/p/canal/production/prod1?tab=scenes');
  await expect(page.getByRole('button', { name: 'Gerar com IA' })).toBeVisible();
  await shoot(page, 'cenas-ia', testInfo);
});

test('capturas da tela Comentários', async ({ page }, testInfo) => {
  await mockApi(page);
  await page.route('**/api/v1/projects/p1/comments**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([
        {
          id: 'c1',
          publication_id: 'pub1',
          author_name: 'Maria',
          text: 'Posso trocar banana por maçã?',
          published_at: '2026-11-20T12:00:00Z',
          like_count: 0,
          risk_flags: [],
          status: 'drafted',
          reply: {
            id: 'r1',
            status: 'draft',
            draft_text: 'Pode sim! A maçã também traz fibras.',
            final_text: null,
            model: '',
            sent_at: null,
            last_error: '',
          },
        },
      ]),
    }),
  );
  await page.goto('/p/canal/engagement');
  await expect(page.getByRole('heading', { name: 'Comentários' })).toBeVisible();
  await shoot(page, 'comentarios', testInfo);
});

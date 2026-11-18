// Capturas do manual (F1-T31, passo 2): as telas citadas nos capítulos, nos temas claro e escuro.
// Só roda com MANUAL_CAPTURE=1 (`MANUAL_CAPTURE=1 pnpm exec playwright test manual-captures`).
// Nada de chave real: o onboarding é fotografado antes de qualquer chave ser cadastrada.
import fs from 'node:fs';
import path from 'node:path';

import { expect, test, type APIResponse, type Page } from '@playwright/test';

const API = 'http://127.0.0.1:5173/api/v1';
const DATA_DIR = process.env.E2E_DATA_DIR ?? '';
const OUT = path.resolve('../docs/manual/img');

test.use({ deviceScaleFactor: 2, viewport: { width: 1280, height: 800 } });
test.skip(!process.env.MANUAL_CAPTURE, 'capturas só com MANUAL_CAPTURE=1');

async function jsonOf<T>(response: APIResponse): Promise<T> {
  return (await response.json()) as T;
}

/** Fotografa a tela nos dois temas: claro e escuro (o app segue o tema do sistema). */
async function shoot(page: Page, name: string): Promise<void> {
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    const suffix = scheme === 'light' ? 'claro' : 'escuro';
    await page.screenshot({ path: path.join(OUT, `${name}-${suffix}.png`) });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

test('capturas das telas do manual', async ({ page }) => {
  fs.mkdirSync(OUT, { recursive: true });
  const token = fs.readFileSync(path.join(DATA_DIR, 'token.txt'), 'utf8').trim();
  await page
    .context()
    .addCookies([{ name: 'ac_token', value: token, domain: '127.0.0.1', path: '/' }]);

  // O tour de primeiro uso cobre a tela: marca como já visto (a captura é do conteúdo).
  await page.request.patch(`${API}/me`, { data: { tour_completed_at: new Date().toISOString() } });
  // Primeiros passos: antes de cadastrar a chave.
  await page.goto('/onboarding');
  await expect(page.getByRole('heading', { name: 'Primeiros passos' })).toBeVisible();
  await shoot(page, 'onboarding');

  // Chave fictícia (o provedor do teste é o fake) e um projeto com provedores fake.
  const stored = await page.request.post(`${API}/credentials`, {
    data: { provider: 'gemini', kind: 'api_key', label: 'FAKE (captura)', secret: 'test-key-0000' },
  });
  expect(stored.status()).toBe(201);
  const created = await page.request.post(`${API}/projects`, {
    data: { name: 'Canal de sono', slug: 'canal-de-sono' },
  });
  const projectApi = `${API}/projects/${(await jsonOf<{ id: string }>(created)).id}`;
  await page.request.put(`${projectApi}/settings/ai`, { data: { provider: 'fake' } });
  await page.request.put(`${projectApi}/settings/voice`, {
    data: { provider: 'fake', aligner: 'fake' },
  });
  await page.request.post(`${projectApi}/voice-profiles`, {
    data: { name: 'Voz de teste', provider: 'fake', voice_id: 'fake-pt', is_default: true },
  });

  // Ideias: gerar e mostrar a lista.
  await page.goto('/p/canal-de-sono/ideas');
  const generate = page.locator('header').getByRole('button', { name: 'Gerar ideias' });
  await expect(generate).toBeEnabled();
  await generate.click();
  const row = page.getByRole('row').filter({ hasText: 'Rotina simples para dormir melhor' });
  await expect(row).toBeVisible({ timeout: 120_000 });
  await shoot(page, 'ideias');
  await row.getByRole('button', { name: 'Aprovar' }).click();

  // Esteira: a produção aparece na coluna do roteiro.
  await page.goto('/p/canal-de-sono/pipeline');
  await expect(page.getByText('Roteiro em revisão').first()).toBeVisible({ timeout: 180_000 });
  await shoot(page, 'esteira');

  // Estúdio, aba Roteiro: aprovar quando a verificação ficar pronta.
  const productions = await jsonOf<{ items: { id: string }[] }>(
    await page.request.get(`${projectApi}/productions`),
  );
  const production = productions.items[0];
  expect(production).toBeDefined();
  const studio = `/p/canal-de-sono/production/${production?.id ?? ''}`;
  await page.goto(studio);
  const approve = page.getByRole('button', { name: 'Aprovar roteiro' });
  await expect(approve).toBeEnabled({ timeout: 180_000 });
  await shoot(page, 'estudio-roteiro');
  await approve.click();

  // Estúdio, aba Narração com o render: quando a fila terminar.
  await expect(page.getByText('Pronto para revisão', { exact: true })).toBeVisible({
    timeout: 420_000,
  });
  await page.getByRole('tab', { name: 'Narração' }).click();
  await shoot(page, 'estudio-narracao');

  // Conformidade e publicação: depois das respostas e dos metadados de SEO.
  await expect
    .poll(async () =>
      (await page.request.get(`${projectApi}/productions/${production?.id ?? ''}/seo`)).status(),
    )
    .toBe(200);
  await page.getByRole('tab', { name: 'Conformidade' }).click();
  await page.getByRole('checkbox', { name: 'Revisei a divulgação de conteúdo sintético' }).check();
  await page.getByRole('checkbox', { name: 'Revisei a classificação para crianças' }).check();
  await page.getByRole('button', { name: 'Salvar respostas' }).click();
  await expect(page.getByRole('button', { name: 'Exportar para publicação manual' })).toBeEnabled({
    timeout: 120_000,
  });
  await shoot(page, 'publicacao');
});

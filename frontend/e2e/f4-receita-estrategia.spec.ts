// Fluxos novos da Fase 4 no navegador (F4-T15, passo 4), nos temas claro e escuro, com axe:
// - Receita: importar o CSV do Studio (prévia, confirmação) e ver o cartão de receita mudar;
// - Estratégia: navegar pelas 4 abas, cada uma com o aria-current certo.
// O backend usa provedores fake e bloqueia conexões externas; nada aqui chama API real.
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test, type APIResponse, type Page } from '@playwright/test';

const require = createRequire(import.meta.url);
const AXE_SOURCE = path.resolve(require.resolve('axe-core/axe.min.js'));
const DATA_DIR = process.env.E2E_DATA_DIR ?? '';
const API = 'http://127.0.0.1:5173/api/v1';

async function jsonOf<T>(response: APIResponse): Promise<T> {
  return (await response.json()) as T;
}

/** Zero violações do axe na página inteira (o axe é injetado uma vez); mostra os elementos afetados. */
async function expectNoViolations(page: Page, step: string): Promise<void> {
  if (!(await page.evaluate(() => 'axe' in window))) {
    await page.addScriptTag({ path: AXE_SOURCE });
  }
  const violations = await page.evaluate(async () => {
    const axe = (
      window as unknown as {
        axe: { run: () => Promise<{ violations: { id: string; nodes: { html: string }[] }[] }> };
      }
    ).axe;
    return (await axe.run()).violations.map(
      (item) => `${item.id}: ${item.nodes.map((node) => node.html.slice(0, 160)).join(' | ')}`,
    );
  });
  expect(violations, `axe após: ${step}`).toEqual([]);
}

async function signIn(page: Page): Promise<void> {
  const token = fs.readFileSync(path.join(DATA_DIR, 'token.txt'), 'utf8').trim();
  await page
    .context()
    .addCookies([{ name: 'ac_token', value: token, domain: '127.0.0.1', path: '/' }]);
  // O tour de primeiro uso cobriria a tela.
  await page.request.patch(`${API}/me`, { data: { tour_completed_at: new Date().toISOString() } });
}

/** Chave fictícia do Gemini (o assistente só conclui com ela) e um projeto próprio do tema. */
async function seedProject(page: Page, slug: string): Promise<string> {
  const keys = await jsonOf<unknown[]>(await page.request.get(`${API}/credentials`));
  if (keys.length === 0) {
    const stored = await page.request.post(`${API}/credentials`, {
      data: { provider: 'gemini', kind: 'api_key', label: 'FAKE (e2e)', secret: 'test-key-0000' },
    });
    expect(stored.status()).toBe(201);
  }
  const created = await page.request.post(`${API}/projects`, {
    data: { name: `Canal ${slug}`, slug },
  });
  expect(created.status()).toBe(201);
  return (await jsonOf<{ id: string }>(created)).id;
}

/** Data ISO de `daysAgo` dias atrás (UTC), para o CSV nunca cair no futuro. */
function isoDaysAgo(daysAgo: number): string {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() - daysAgo);
  return date.toISOString().slice(0, 10);
}

test('importing the Studio CSV shows the preview, confirms and updates the revenue card', async ({
  page,
}, testInfo) => {
  const slug = `f4-receita-${testInfo.project.name}`;
  await signIn(page);
  await seedProject(page, slug);

  await page.goto(`/p/${slug}/revenue?periodo=year`);
  await expect(page.getByRole('heading', { level: 1, name: 'Receita' })).toBeVisible();
  await expectNoViolations(page, 'receita: vazia');

  await page.getByRole('button', { name: 'Importar CSV' }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Importar CSV do YouTube Studio' });
  await expect(dialog).toBeVisible();
  await expectNoViolations(page, 'importação: diálogo aberto');

  const csv = [
    'Data,Receita estimada (USD)',
    `${isoDaysAgo(2)},1.20`,
    `${isoDaysAgo(3)},2.30`,
    '',
  ].join('\n');
  await dialog.getByLabel('Arquivo CSV').setInputFiles({
    name: 'receita.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf8'),
  });

  // A prévia (dry_run) não grava nada: o botão de confirmar só habilita com o que gravar.
  await expect(dialog.getByText(/2 linhas lidas: 2 novas, 0 atualizadas/)).toBeVisible();
  await expectNoViolations(page, 'importação: prévia');
  await dialog.getByRole('button', { name: 'Confirmar importação' }).click();

  await expect(dialog).toBeHidden();
  await expect(page.getByText(/Importação concluída: 2 novas/)).toBeVisible();
  // 1,20 + 2,30 = 3,50 no cartão de receita do período.
  await expect(page.getByText(/3,50/).first()).toBeVisible();
  await expectNoViolations(page, 'receita: depois da importação');

  // Reimportar o mesmo arquivo não duplica: tudo volta como "sem mudança" e não há o que gravar.
  await page.getByRole('button', { name: 'Importar CSV' }).first().click();
  const again = page.getByRole('dialog', { name: 'Importar CSV do YouTube Studio' });
  await again.getByLabel('Arquivo CSV').setInputFiles({
    name: 'receita.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf8'),
  });
  await expect(again.getByText(/Nada para gravar/)).toBeVisible();
  await expect(again.getByRole('button', { name: 'Confirmar importação' })).toBeDisabled();
});

test('the four Strategy tabs are linked and mark the active one', async ({ page }, testInfo) => {
  const slug = `f4-estrategia-${testInfo.project.name}`;
  await signIn(page);
  await seedProject(page, slug);

  await page.goto(`/p/${slug}/strategy`);
  await expect(page.getByRole('heading', { level: 1, name: 'Estratégia' })).toBeVisible();
  const nav = page.getByRole('navigation', { name: 'Seções da estratégia' });
  await expect(nav.getByRole('link')).toHaveCount(4);
  await expect(nav.getByRole('link', { name: 'Palavras-chave' })).toHaveAttribute(
    'aria-current',
    'page',
  );
  await expectNoViolations(page, 'estratégia: palavras-chave');

  const tabs = [
    { name: 'Horários', path: 'posting-times' },
    { name: 'Ganchos e CTAs', path: 'hooks' },
    { name: 'Monetização', path: 'monetization' },
  ];
  for (const tab of tabs) {
    await nav.getByRole('link', { name: tab.name }).click();
    await expect(page).toHaveURL(new RegExp(`/p/${slug}/strategy/${tab.path}$`));
    await expect(nav.getByRole('link', { name: tab.name })).toHaveAttribute('aria-current', 'page');
    await expect(nav.getByRole('link', { name: 'Palavras-chave' })).not.toHaveAttribute(
      'aria-current',
    );
    await expect(page.getByRole('heading', { level: 1, name: 'Estratégia' })).toBeVisible();
    await expectNoViolations(page, `estratégia: ${tab.name}`);
  }
});

// Caminho feliz na interface (F1-T29, passo 4): ideia → roteiro → REVIEW → conformidade → exportação.
// O backend usa provedores fake; os passos longos (voz, render) rodam pela fila, e a tela acompanha.
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test, type APIResponse, type Page, type TestInfo } from '@playwright/test';

const require = createRequire(import.meta.url);
const AXE_SOURCE = path.resolve(require.resolve('axe-core/axe.min.js'));
const DATA_DIR = process.env.E2E_DATA_DIR ?? '';
const API = 'http://127.0.0.1:5173/api/v1';

/** Corpo JSON de uma resposta da API, com o tipo que o teste espera. */
async function jsonOf<T>(response: APIResponse): Promise<T> {
  return (await response.json()) as T;
}

async function signIn(page: Page): Promise<void> {
  const token = fs.readFileSync(path.join(DATA_DIR, 'token.txt'), 'utf8').trim();
  await page
    .context()
    .addCookies([{ name: 'ac_token', value: token, domain: '127.0.0.1', path: '/' }]);
}

/** Marca o tour como visto: ele abre sozinho no primeiro uso e cobriria a tela. */
async function skipTour(page: Page): Promise<void> {
  await page.request.patch(`${API}/me`, { data: { tour_completed_at: new Date().toISOString() } });
}

/**
 * Deixa o app como instalação nova. Os dois temas compartilham o mesmo backend: o segundo teste
 * encontraria o assistente já concluído, então as chaves salvas são apagadas para ele reaparecer.
 */
async function resetOnboarding(page: Page): Promise<void> {
  const keys = await jsonOf<{ id: string }[]>(await page.request.get(`${API}/credentials`));
  for (const key of keys) {
    const removed = await page.request.delete(`${API}/credentials/${key.id}`);
    expect(removed.status()).toBe(204);
  }
}

/**
 * Assistente de primeiros passos pela interface: chave, voz e primeiro projeto. O provedor do
 * teste é o fake, então a chave é inventada e nunca é usada. Devolve o endereço do projeto.
 */
async function completeOnboarding(page: Page, name: string): Promise<string> {
  await page.goto('/');
  await expect(page).toHaveURL(/\/onboarding$/);
  await expect(page.getByRole('heading', { level: 1, name: 'Primeiros passos' })).toBeVisible();
  await expectNoViolations(page, 'onboarding: chave');

  await page.getByRole('textbox', { name: 'Chave do Gemini' }).fill('test-key-0000');
  await page.getByRole('button', { name: 'Salvar', exact: true }).click();
  // A tela só mostra o valor mascarado, nunca a chave digitada.
  await expect(page.getByLabel('Valor mascarado')).toBeVisible();
  await expect(page.getByText('test-key-0000')).toHaveCount(0);
  await page.getByRole('button', { name: 'Continuar' }).click();

  await expect(page.getByRole('heading', { name: 'Voz padrão' })).toBeVisible();
  await expectNoViolations(page, 'onboarding: voz');
  await page.getByRole('button', { name: 'Continuar' }).click();

  await expect(page.getByRole('heading', { name: 'Primeiro projeto' })).toBeVisible();
  await page.getByRole('textbox', { name: 'Nome do canal' }).fill(name);
  await page.getByRole('textbox', { name: 'Nicho (opcional)' }).fill('sono e bem-estar');
  await expectNoViolations(page, 'onboarding: projeto');
  await page.getByRole('button', { name: 'Criar projeto' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/pipeline$/);
  return /\/p\/([^/]+)\/pipeline/.exec(page.url())?.[1] ?? '';
}

/** Violações do axe na página: o id da regra e os elementos afetados (para o relatório). */
async function axeViolations(page: Page): Promise<string[]> {
  if (!(await page.evaluate(() => 'axe' in window))) {
    await page.addScriptTag({ path: AXE_SOURCE });
  }
  const violations: { id: string; nodes: { html: string }[] }[] = await page.evaluate(async () => {
    const axe = (window as unknown as { axe: { run: () => Promise<{ violations: unknown[] }> } })
      .axe;
    return (await axe.run()).violations as { id: string; nodes: { html: string }[] }[];
  });
  return violations.map(
    (violation) => `${violation.id}: ${violation.nodes.map((node) => node.html).join(' | ')}`,
  );
}

/** Confere o axe na tela atual; soft, para um único passe listar todas as telas com problema. */
async function expectNoViolations(page: Page, screen: string): Promise<void> {
  expect.soft(await axeViolations(page), `axe em "${screen}"`).toEqual([]);
}

test('ideia até a exportação, na interface', async ({ page }, testInfo: TestInfo) => {
  const theme = testInfo.project.name;
  await signIn(page);
  await skipTour(page);
  await resetOnboarding(page);

  // 0) Primeiros passos e projeto, pela interface.
  const slug = await completeOnboarding(page, `Canal de sono (${theme})`);
  expect(slug).not.toBe('');
  await page.goto('/');
  await expect(page.getByRole('main')).toBeVisible();
  await expectNoViolations(page, 'visão geral');

  // Provedores fake e portão do storyboard: configurações do projeto pela mesma API da interface.
  const projects = await jsonOf<{ items: { id: string; slug: string }[] }>(
    await page.request.get(`${API}/projects?limit=100`),
  );
  const project = projects.items.find((item) => item.slug === slug);
  expect(project, 'o projeto criado no assistente deve existir').toBeDefined();
  const projectApi = `${API}/projects/${project?.id ?? ''}`;
  await page.request.put(`${projectApi}/settings/ai`, { data: { provider: 'fake' } });
  await page.request.put(`${projectApi}/settings/voice`, {
    data: { provider: 'fake', aligner: 'fake', storyboard_gate: true },
  });
  const voice = await page.request.post(`${projectApi}/voice-profiles`, {
    data: { name: 'Voz de teste', provider: 'fake', voice_id: 'fake-pt', is_default: true },
  });
  expect(voice.status()).toBe(201);

  // 1) Esteira e Ideias: gerar e aprovar. O botão do cabeçalho é o principal e fica habilitado ao carregar.
  await page.goto(`/p/${slug}/pipeline`);
  await expect(page.getByRole('main')).toBeVisible();
  await expectNoViolations(page, 'esteira');
  await page.goto(`/p/${slug}/ideas`);
  const generate = page.locator('header').getByRole('button', { name: 'Gerar ideias' });
  await expect(generate).toBeEnabled();
  await generate.click();
  const row = page.getByRole('row').filter({ hasText: 'Rotina simples para dormir melhor' });
  await row.getByRole('button', { name: 'Aprovar' }).click();
  await expectNoViolations(page, 'ideias');

  // 2) Estúdio: aprovar o roteiro quando o relatório de guardrails estiver pronto.
  const productions = await jsonOf<{ items: { id: string }[] }>(
    await page.request.get(`${projectApi}/productions`),
  );
  const production = productions.items[0];
  expect(production, 'a ideia aprovada deve ter criado a produção').toBeDefined();
  await page.goto(`/p/${slug}/production/${production?.id ?? ''}`);
  const approveScript = page.getByRole('button', { name: 'Aprovar roteiro' });
  await expect(approveScript).toBeEnabled({ timeout: 180_000 });
  await expectNoViolations(page, 'estúdio: roteiro');
  await approveScript.click();

  // 3) Storyboard: a fila gera voz e mídia e para no portão; confere as cenas e aprova.
  await expect(page.getByText('Revisão do storyboard', { exact: true })).toBeVisible({
    timeout: 300_000,
  });
  await page.getByRole('tab', { name: 'Storyboard' }).click();
  const panel = page.getByRole('tabpanel');
  const player = panel.getByRole('region', { name: 'Storyboard' });
  await expect(player).toBeVisible();
  await expect(panel.getByText('Ainda não há cenas no storyboard.')).toHaveCount(0);
  await expect(panel.getByRole('option', { name: /^Cena \d+$/ })).toHaveCount(3);
  await expect(panel.getByRole('button', { name: 'Reproduzir' })).toBeVisible();
  await expectNoViolations(page, 'estúdio: storyboard');
  await panel.getByRole('button', { name: 'Aprovar storyboard' }).click();

  // 4) A fila monta o vídeo. A tela mostra o estado quando chega a revisão.
  await expect(page.getByText('Pronto para revisão', { exact: true })).toBeVisible({
    timeout: 420_000,
  });
  await page.getByRole('tab', { name: 'Narração' }).click();
  await expectNoViolations(page, 'estúdio: narração e vídeo');

  // 5) Conformidade: responder e exportar.
  await page.getByRole('tab', { name: 'Conformidade' }).click();
  await page.getByRole('checkbox', { name: 'Revisei a divulgação de conteúdo sintético' }).check();
  await page.getByRole('checkbox', { name: 'Revisei a classificação para crianças' }).check();
  // A conformidade depende dos metadados de SEO, que a fila gera depois do render.
  const productionApi = `${projectApi}/productions/${production?.id ?? ''}`;
  await expect
    .poll(async () => (await page.request.get(`${productionApi}/seo`)).status())
    .toBe(200);
  await page.getByRole('button', { name: 'Salvar respostas' }).click();
  await expectNoViolations(page, 'estúdio: conformidade');
  const exportButton = page.getByRole('button', { name: 'Exportar para publicação manual' });
  await expect(exportButton).toBeEnabled({ timeout: 120_000 });
  await exportButton.click();
  await expect(page.getByText('Exportado', { exact: true })).toBeVisible({ timeout: 120_000 });
  await expectNoViolations(page, 'estúdio: exportado');

  // 6) Demais telas principais: SEO, miniaturas, fila, configurações e ajuda.
  for (const tab of ['SEO', 'Thumbnails']) {
    await page.getByRole('tab', { name: tab }).click();
    await expect(page.getByRole('tabpanel')).toBeVisible();
    await expectNoViolations(page, `estúdio: ${tab}`);
  }
  for (const [route, label] of [
    ['/queue', 'fila'],
    ['/settings/providers', 'configurações: provedores'],
    ['/settings/appearance', 'configurações: aparência'],
    ['/help', 'ajuda'],
  ] as const) {
    await page.goto(route);
    await expect(page.getByRole('main')).toBeVisible();
    await expectNoViolations(page, label);
  }
});

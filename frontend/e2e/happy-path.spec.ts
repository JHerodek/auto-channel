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

/** Assistente de primeiros passos: falta a chave do Gemini. O provedor do teste é o fake, então a chave é inventada e não é usada. */
async function completeOnboarding(page: Page): Promise<void> {
  // O tour de primeiro uso abre sozinho e cobre a tela: o teste marca como já visto.
  await page.request.patch(`${API}/me`, { data: { tour_completed_at: new Date().toISOString() } });
  const keys = await jsonOf<{ provider: string }[]>(await page.request.get(`${API}/credentials`));
  if (keys.some((key: { provider: string }) => key.provider === 'gemini')) return;
  const stored = await page.request.post(`${API}/credentials`, {
    data: { provider: 'gemini', kind: 'api_key', label: 'FAKE (E2E)', secret: 'test-key-0000' },
  });
  expect(stored.status()).toBe(201);
}

/** Violações do axe na página: o id da regra e os elementos afetados (para o relatório). */
async function axeViolations(page: Page): Promise<string[]> {
  await page.addScriptTag({ path: AXE_SOURCE });
  const violations: { id: string; nodes: { html: string }[] }[] = await page.evaluate(async () => {
    const axe = (window as unknown as { axe: { run: () => Promise<{ violations: unknown[] }> } })
      .axe;
    return (await axe.run()).violations as { id: string; nodes: { html: string }[] }[];
  });
  return violations.map(
    (violation) => `${violation.id}: ${violation.nodes.map((node) => node.html).join(' | ')}`,
  );
}

test('ideia até a exportação, na interface', async ({ page }, testInfo: TestInfo) => {
  const slug = `canal-sono-${testInfo.project.name}`;
  await signIn(page);
  await completeOnboarding(page);

  // Projeto e provedores fake pela mesma API que a interface usa.
  const created = await page.request.post(`${API}/projects`, {
    data: { name: `Canal de sono (${testInfo.project.name})`, slug },
  });
  expect(created.status()).toBe(201);
  const projectApi = `${API}/projects/${(await jsonOf<{ id: string }>(created)).id}`;
  await page.request.put(`${projectApi}/settings/ai`, { data: { provider: 'fake' } });
  await page.request.put(`${projectApi}/settings/voice`, {
    data: { provider: 'fake', aligner: 'fake' },
  });
  const voice = await page.request.post(`${projectApi}/voice-profiles`, {
    data: { name: 'Voz de teste', provider: 'fake', voice_id: 'fake-pt', is_default: true },
  });
  expect(voice.status()).toBe(201);

  // 1) Ideias: gerar e aprovar. O botão do cabeçalho é o principal e fica habilitado ao carregar.
  await page.goto(`/p/${slug}/ideas`);
  const generate = page.locator('header').getByRole('button', { name: 'Gerar ideias' });
  await expect(generate).toBeEnabled();
  await generate.click();
  const row = page.getByRole('row').filter({ hasText: 'Rotina simples para dormir melhor' });
  await row.getByRole('button', { name: 'Aprovar' }).click();

  // Acessibilidade na tela de Ideias (depois de aprovar a ideia).
  expect(await axeViolations(page)).toEqual([]);

  // 2) Estúdio: aprovar o roteiro quando o relatório de guardrails estiver pronto.
  const productions = await jsonOf<{ items: { id: string }[] }>(
    await page.request.get(`${projectApi}/productions`),
  );
  const production = productions.items[0];
  expect(production, 'a ideia aprovada deve ter criado a produção').toBeDefined();
  await page.goto(`/p/${slug}/production/${production?.id ?? ''}`);
  const approveScript = page.getByRole('button', { name: 'Aprovar roteiro' });
  await expect(approveScript).toBeEnabled({ timeout: 180_000 });
  await approveScript.click();

  // 3) A fila faz o resto (voz, mídia, render). A tela mostra o estado quando chega a revisão.
  await expect(page.getByText('Pronto para revisão', { exact: true })).toBeVisible({
    timeout: 420_000,
  });

  // 4) Conformidade: responder e exportar.
  await page.getByRole('tab', { name: 'Conformidade' }).click();
  await page.getByRole('checkbox', { name: 'Revisei a divulgação de conteúdo sintético' }).check();
  await page.getByRole('checkbox', { name: 'Revisei a classificação para crianças' }).check();
  // A conformidade depende dos metadados de SEO, que a fila gera depois do render.
  const productionApi = `${projectApi}/productions/${production?.id ?? ''}`;
  await expect
    .poll(async () => (await page.request.get(`${productionApi}/seo`)).status())
    .toBe(200);
  await page.getByRole('button', { name: 'Salvar respostas' }).click();
  const exportButton = page.getByRole('button', { name: 'Exportar para publicação manual' });
  await expect(exportButton).toBeEnabled({ timeout: 120_000 });
  await exportButton.click();
  await expect(page.getByText('Exportado', { exact: true })).toBeVisible({ timeout: 120_000 });

  // 5) Acessibilidade na tela final: nenhuma violação do axe.
  expect(await axeViolations(page)).toEqual([]);
});

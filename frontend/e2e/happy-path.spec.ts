// Caminho feliz na interface (F1-T29, passos 3 e 4): ideia → roteiro → REVIEW → conformidade → exportação
// manual OU agendamento no YouTube (OAuth e API fake, ADR-013). O backend usa provedores fake e bloqueia
// qualquer conexão externa; os passos longos (voz, render) rodam pela fila, e a tela acompanha.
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

  // passo opcional de medir o computador: o teste segue sem medir
  await expect(page.getByRole('heading', { name: 'Seu computador' })).toBeVisible();
  await page.getByRole('button', { name: 'Ajustar depois' }).click();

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

interface Reviewed {
  slug: string;
  projectId: string;
  projectApi: string;
  productionId: string;
  productionApi: string;
}

/** Linhas gravadas pelo YouTube/Google fake do servidor de E2E (nada disso sai da máquina). */
function youtubeCalls(): { call: string; status?: Record<string, unknown> }[] {
  const file = path.join(DATA_DIR, 'youtube-calls.jsonl');
  if (!fs.existsSync(file)) return [];
  return fs
    .readFileSync(file, 'utf8')
    .split('\n')
    .filter((line) => line !== '')
    .map((line) => JSON.parse(line) as { call: string; status?: Record<string, unknown> });
}

/**
 * Da instalação nova até a revisão final: onboarding, ideia, roteiro, storyboard, render e
 * conformidade respondida. Para na aba Conformidade, com o painel "Pronto para publicar".
 */
async function produceUntilReview(page: Page, label: string): Promise<Reviewed> {
  await signIn(page);
  await skipTour(page);
  await resetOnboarding(page);

  // 0) Primeiros passos e projeto, pela interface.
  const slug = await completeOnboarding(page, label);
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
  const projectId = project?.id ?? '';
  const projectApi = `${API}/projects/${projectId}`;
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
  const productionId = production?.id ?? '';
  await page.goto(`/p/${slug}/production/${productionId}`);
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

  // 5) Conformidade: responder (a exportação e o agendamento partem daqui).
  await page.getByRole('tab', { name: 'Conformidade' }).click();
  await page.getByRole('checkbox', { name: 'Revisei a divulgação de conteúdo sintético' }).check();
  await page.getByRole('checkbox', { name: 'Revisei a classificação para crianças' }).check();
  // A conformidade depende dos metadados de SEO, que a fila gera depois do render.
  const productionApi = `${projectApi}/productions/${productionId}`;
  await expect
    .poll(async () => (await page.request.get(`${productionApi}/seo`)).status())
    .toBe(200);
  await page.getByRole('button', { name: 'Salvar respostas' }).click();
  await expectNoViolations(page, 'estúdio: conformidade');
  return { slug, projectId, projectApi, productionId, productionApi };
}

/** Telas secundárias: SEO, miniaturas (abas do Estúdio), fila, configurações e ajuda. */
async function checkOtherScreens(page: Page): Promise<void> {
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
}

test('ideia até a exportação manual, na interface', async ({ page }, testInfo: TestInfo) => {
  const theme = testInfo.project.name;
  await produceUntilReview(page, `Canal de sono (${theme})`);

  const exportButton = page.getByRole('button', { name: 'Exportar para publicação manual' });
  await expect(exportButton).toBeEnabled({ timeout: 120_000 });
  await exportButton.click();
  await expect(page.getByText('Exportado', { exact: true })).toBeVisible({ timeout: 120_000 });
  await expectNoViolations(page, 'estúdio: exportado');
  await checkOtherScreens(page);
});

test('ideia até o agendamento no YouTube fake, na interface', async ({
  page,
}, testInfo: TestInfo) => {
  const theme = testInfo.project.name;
  const callsBefore = youtubeCalls().length;
  const reviewed = await produceUntilReview(page, `Canal agendado (${theme})`);
  // Sem conta conectada, nada de YouTube foi chamado até aqui.
  expect(youtubeCalls().length).toBe(callsBefore);

  // Conectar o YouTube pela interface (Configurações › Contas conectadas, OAuth fake, ADR-013).
  await page.goto(`/p/${reviewed.slug}/settings/accounts`);
  await expect(page.getByRole('heading', { level: 1, name: 'Contas conectadas' })).toBeVisible();
  await expect(page.getByRole('status').getByText('Desconectada', { exact: true })).toBeVisible();
  await expectNoViolations(page, 'contas conectadas: desconectada');

  // Sem o cliente OAuth do Google cadastrado, o Conectar explica e leva às credenciais.
  await page.getByRole('button', { name: 'Conectar o YouTube' }).click();
  const missing = page.getByRole('alert').filter({ hasText: 'cliente OAuth do Google' });
  await expect(missing).toBeVisible();
  await expect(missing.getByRole('link', { name: 'Ir para as credenciais' })).toHaveAttribute(
    'href',
    '/settings/providers',
  );
  await expectNoViolations(page, 'contas conectadas: cliente ausente');

  // A tela de credenciais ainda não cadastra o cliente OAuth: ele entra pela API, como a UI fará.
  const client = await page.request.post(`${reviewed.projectApi}/credentials`, {
    data: {
      provider: 'google_oauth_client',
      kind: 'oauth_client',
      label: 'Cliente de teste',
      secret: JSON.stringify({ client_id: 'cid-e2e.apps', client_secret: 'sec-e2e' }),
    },
  });
  expect(client.status()).toBe(201);

  // O navegador não vai ao Google de verdade: a aba aberta recebe uma página simulada.
  await page.context().route('https://accounts.google.com/**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'text/html',
      body: '<!doctype html><title>Google (simulado)</title><p>Consentimento simulado</p>',
    }),
  );
  const popupPromise = page.waitForEvent('popup');
  await page.getByRole('button', { name: 'Conectar o YouTube' }).click();
  const popup = await popupPromise;
  await expect(page.getByText('Aguardando a autorização no Google…')).toBeVisible();
  await expectNoViolations(page, 'contas conectadas: aguardando');
  await popup.waitForURL(/accounts\.google\.com/);
  const state = new URL(popup.url()).searchParams.get('state') ?? '';
  expect(state).not.toBe('');
  expect(popup.url()).toContain('code_challenge=');
  await popup.close();

  // O retorno do consentimento: o callback local recebe o código, como o navegador faria.
  const callback = await page.request.get(`${API}/oauth/youtube/callback`, {
    params: { code: 'code-e2e', state },
  });
  expect(callback.status()).toBe(200);
  expect(await callback.text()).toContain('Conta conectada');

  // A tela confere sozinha (polling) e passa a mostrar a conta conectada, sem segredos.
  await expect(page.getByRole('status').getByText('Conectada', { exact: true })).toBeVisible({
    timeout: 20_000,
  });
  await expect(page.getByText('Conta do YouTube conectada.')).toBeVisible();
  await expect(page.getByText(/sec-e2e|cid-e2e|at-e2e|rt-e2e/)).toHaveCount(0);
  await expectNoViolations(page, 'contas conectadas: conectada');

  // Recarrega o Estúdio: o painel passa a conhecer a conta e avisa da auditoria pendente.
  await page.goto(`/p/${reviewed.slug}/production/${reviewed.productionId}`);
  await page.getByRole('tab', { name: 'Conformidade' }).click();
  await expect(page.getByRole('note').filter({ hasText: 'auditoria da API' })).toBeVisible();

  // Agendar: sem data o botão fica desabilitado, com o motivo; com data, abre a confirmação.
  const schedule = page.getByRole('button', { name: 'Agendar no YouTube' });
  await expect(schedule).toBeDisabled({ timeout: 120_000 });
  await expect(page.getByText('Escolha a data e a hora de publicação.')).toBeVisible();
  const day = new Date(Date.now() + 3 * 24 * 3600 * 1000);
  const pad = (value: number) => String(value).padStart(2, '0');
  const when = `${String(day.getFullYear())}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}T10:00`;
  await page.getByLabel(/Data e hora de publicação/).fill(when);
  await expect(schedule).toBeEnabled();
  await schedule.click();
  const dialog = page.getByRole('alertdialog').or(page.getByRole('dialog'));
  await expect(dialog.getByText('Agendar a publicação?')).toBeVisible();
  await expectNoViolations(page, 'estúdio: confirmar agendamento');
  await dialog.getByRole('button', { name: 'Agendar', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Publicação agendada' })).toBeVisible();

  // A fila publica no YouTube fake: o estado passa por Agendado/Publicando e termina em Publicado.
  await expect(page.getByText('Publicado', { exact: true })).toBeVisible({ timeout: 180_000 });
  await expectNoViolations(page, 'estúdio: publicado');
  const production = await jsonOf<{ status: string }>(
    await page.request.get(reviewed.productionApi),
  );
  expect(production.status).toBe('PUBLISHED');

  // O que "saiu": uma única inserção, privada (sem auditoria), sem tocar em rede real.
  const calls = youtubeCalls().slice(callsBefore);
  expect(calls.filter((entry) => entry.call === 'videos.insert')).toHaveLength(1);
  const insert = calls.find((entry) => entry.call === 'videos.insert');
  expect(insert?.status?.privacyStatus).toBe('private');
  expect(insert?.status).not.toHaveProperty('publishAt'); // sem auditoria aprovada
  expect(calls.map((entry) => entry.call)).toContain('videos.upload');

  // Esteira: o cartão aparece na coluna Publicado.
  await page.goto(`/p/${reviewed.slug}/pipeline`);
  const column = page
    .getByRole('region', { name: 'Esteira' })
    .locator('section')
    .filter({
      has: page.getByText('Publicado', { exact: true }),
    });
  await expect(column.getByText('Rotina simples para dormir melhor')).toBeVisible();
  await expectNoViolations(page, 'esteira: publicado');
  await page.goto(`/p/${reviewed.slug}/production/${reviewed.productionId}`);
  await checkOtherScreens(page);

  // Desconectar pela mesma seção, com confirmação.
  await page.goto(`/p/${reviewed.slug}/settings/accounts`);
  await page.getByRole('button', { name: 'Desconectar o YouTube' }).click();
  const confirm = page.getByRole('dialog');
  await expect(confirm.getByText('Desconectar a conta do YouTube?')).toBeVisible();
  await expectNoViolations(page, 'contas conectadas: confirmar desconexão');
  await confirm.getByRole('button', { name: 'Desconectar', exact: true }).click();
  await expect(page.getByText('Conta do YouTube desconectada.')).toBeVisible();
  await expect(page.getByRole('status').getByText('Desconectada', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Conectar o YouTube' })).toBeVisible();
  await expectNoViolations(page, 'contas conectadas: desconectada de novo');
});

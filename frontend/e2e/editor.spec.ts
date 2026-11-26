// Editor da timeline no navegador (F3-T21, passo 4): fluxos de dividir, aparar, texto, transição,
// desfazer e renderizar trecho, nos temas claro e escuro, com axe a cada passo. A API é simulada
// (e2e/support/editorMock.ts), então não depende do render.
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test, type Page } from '@playwright/test';

import { BASE, mockApi } from './support/editorMock';

const require = createRequire(import.meta.url);
const AXE_SOURCE = path.resolve(require.resolve('axe-core/axe.min.js'));

/** Roda o axe na página inteira (injetando-o uma vez) e exige zero violações. */
async function expectNoViolations(page: Page, step: string) {
  const loaded = await page.evaluate(() => 'axe' in window);
  if (!loaded) await page.addScriptTag({ path: AXE_SOURCE });
  const violations = await page.evaluate(async () => {
    const result = await (
      window as unknown as {
        axe: { run: (c: Document) => Promise<{ violations: { id: string; nodes: unknown[] }[] }> };
      }
    ).axe.run(document);
    return result.violations.map((item) => `${item.id} (${String(item.nodes.length)})`);
  });
  expect(violations, `axe após: ${step}`).toEqual([]);
}

/** Simula o render do trecho: aceita o pedido e passa a devolver o resultado pronto. */
/** Abre o diálogo "Renderizar trecho…" e confirma com o intervalo sugerido (5 s do cursor). */
async function renderRangeFromDialog(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Renderizar trecho…' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Renderizar', exact: true }).click();
}

async function mockRangeRender(page: Page): Promise<unknown[]> {
  const bodies: unknown[] = [];
  let queued = false;
  // rotas registradas depois do mock geral: as mais específicas vencem
  await page.route(`**${BASE}/actions/render-range`, async (route) => {
    bodies.push(route.request().postDataJSON());
    queued = true;
    await route.fulfill({
      status: 202,
      contentType: 'application/json',
      body: JSON.stringify({ job_id: 'j9' }),
    });
  });
  // o diálogo acompanha o job até o fim: aqui ele já nasce concluído
  await page.route('**/api/v1/jobs/j9', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ id: 'j9', status: 'succeeded' }),
    }),
  );
  await page.route(`**${BASE}/range-render`, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(
        queued
          ? { status: 'done', asset_id: 'r1', start_frame: 0, end_frame: 150 }
          : { status: null, asset_id: null, start_frame: null, end_frame: null },
      ),
    }),
  );
  return bodies;
}

test('editor opens, passes axe and splits the clip under the playhead with S', async ({ page }) => {
  const ops = await mockApi(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  await expect(page.getByRole('heading', { name: 'Editor de timeline' })).toBeVisible();
  await expect(page.getByTestId('clip-block')).toHaveCount(2);
  await expectNoViolations(page, 'abrir o editor');

  // cursor no meio do segundo clipe (quadro 150 a 2 px/quadro = 300 px na régua)
  const ruler = page.getByTestId('ruler');
  const box = await ruler.boundingBox();
  if (!box) throw new Error('régua sem caixa');
  await page.mouse.click(box.x + 300, box.y + 5);
  await expect(page.getByRole('slider', { name: 'Cursor' })).toHaveAttribute(
    'aria-valuenow',
    '150',
  );
  await page.keyboard.press('s');

  await expect.poll(() => ops.length).toBe(1);
  expect(ops[0]).toEqual({ base_version: 1, op: { op: 'split', clip: 'c2', at_frame: 150 } });
});

test('renders a 5 s preview from the cursor and shows the result', async ({ page }) => {
  await mockApi(page);
  const bodies = await mockRangeRender(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  await renderRangeFromDialog(page);
  await expect(page.getByLabel('Trecho renderizado')).toBeVisible();
  expect(bodies).toEqual([{ start_frame: 0, end_frame: 150 }]);
});

test('edits end to end: trim, text, transition, undo and range render, with axe at each step', async ({
  page,
}) => {
  const ops = await mockApi(page, { stateful: true });
  const bodies = await mockRangeRender(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  await expect(page.getByTestId('clip-block')).toHaveCount(2);
  await expectNoViolations(page, 'abrir o editor');

  // aparar: seleciona o clipe 1 e tira 1 quadro do fim com "]"
  await page.getByTestId('clip-block').first().click();
  await page.keyboard.press(']');
  await expect.poll(() => ops.length).toBe(1);
  expect(ops[0]).toEqual({
    base_version: 1,
    op: { op: 'trim', clip: 'c1', edge: 'end', delta: -1 },
  });
  await expect(page.getByTestId('clip-block').first()).toHaveCSS('width', '202px');
  await expectNoViolations(page, 'aparar');

  // texto no cursor, com o estilo "Topo"
  await page.getByLabel('Texto', { exact: true }).fill('Olá, mundo');
  await page.getByText('Topo', { exact: true }).click();
  await page.getByRole('button', { name: 'Adicionar texto no cursor' }).click();
  await expect(page.getByTestId('text-block')).toHaveCount(1);
  expect(ops[1]).toMatchObject({
    op: { op: 'add_text', start_frame: 0, text: 'Olá, mundo', preset: 'caption_top' },
  });
  await expectNoViolations(page, 'adicionar texto');

  // transição na junção
  await page.getByTestId('junction').click();
  await expect(page.getByRole('button', { name: 'Aplicar transição' })).toBeVisible();
  await expectNoViolations(page, 'abrir o seletor de transição');
  await page.getByRole('button', { name: 'Aplicar transição' }).click();
  await expect(page.getByTestId('transition-block')).toContainText('Esmaecer 0,5 s');
  await expectNoViolations(page, 'aplicar transição');

  // desfazer tira a transição
  await page.getByRole('button', { name: 'Desfazer' }).click();
  await expect(page.getByTestId('transition-block')).toHaveCount(0);
  expect(ops.at(-1)).toEqual({ undo: true });
  await expectNoViolations(page, 'desfazer');

  // renderizar trecho
  await renderRangeFromDialog(page);
  await expect(page.getByLabel('Trecho renderizado')).toBeVisible();
  expect(bodies).toEqual([{ start_frame: 0, end_frame: 150 }]);
  await expectNoViolations(page, 'renderizar trecho');
});

test('the playhead is one slider operated by keyboard, and scene markers move it', async ({
  page,
}) => {
  await mockApi(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  const slider = page.getByRole('slider', { name: 'Cursor' });
  await slider.focus();

  await page.keyboard.press('ArrowRight');
  await expect(slider).toHaveAttribute('aria-valuenow', '1');
  await page.keyboard.press('Shift+ArrowRight');
  await expect(slider).toHaveAttribute('aria-valuenow', '31');
  await page.keyboard.press('End');
  await expect(slider).toHaveAttribute('aria-valuenow', '213');
  await page.keyboard.press('Home');
  await expect(slider).toHaveAttribute('aria-valuenow', '0');

  await page.getByRole('button', { name: 'Ir para a cena 2' }).click();
  await expect(slider).toHaveAttribute('aria-valuenow', '102');
});

// Editor da timeline no navegador (F3-T21, passo 4): fluxo de dividir, nos temas claro e escuro,
// com axe. A API é simulada (e2e/support/editorMock.ts), então não depende do render.
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test } from '@playwright/test';

import { BASE, mockApi } from './support/editorMock';

const require = createRequire(import.meta.url);
const AXE_SOURCE = path.resolve(require.resolve('axe-core/axe.min.js'));

test('editor opens, passes axe and splits the clip under the playhead with S', async ({ page }) => {
  const ops = await mockApi(page);
  await page.goto('/p/canal/production/prod1?tab=editor');
  await expect(page.getByRole('heading', { name: 'Editor de timeline' })).toBeVisible();
  await expect(page.getByTestId('clip-block')).toHaveCount(2);

  await page.addScriptTag({ path: AXE_SOURCE });
  const violations = await page.evaluate(async () => {
    const result = await (
      window as unknown as { axe: { run: (c: Document) => Promise<{ violations: unknown[] }> } }
    ).axe.run(document);
    return result.violations;
  });
  expect(violations).toEqual([]);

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
  await page.goto('/p/canal/production/prod1?tab=editor');
  await page.getByRole('button', { name: 'Renderizar 5 s a partir do cursor' }).click();
  await expect(page.getByText('Trecho enfileirado', { exact: false })).toBeVisible();
  await expect(page.getByLabel('Trecho renderizado')).toBeVisible();
  expect(bodies).toEqual([{ start_frame: 0, end_frame: 150 }]);
});

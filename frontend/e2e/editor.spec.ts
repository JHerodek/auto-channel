// Editor da timeline no navegador (F3-T21, passo 4): fluxo de dividir, nos temas claro e escuro,
// com axe. A API é simulada (e2e/support/editorMock.ts), então não depende do render.
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test } from '@playwright/test';

import { mockApi } from './support/editorMock';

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

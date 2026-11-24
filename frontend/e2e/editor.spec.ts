// Editor da timeline no navegador (F3-T21, passo 4): fluxo de dividir e prévia do trecho, nos
// temas claro e escuro, com axe. A API é simulada no navegador (rotas), então o teste é rápido e
// não depende do render: o caminho completo com FFmpeg fica no teste de backend (test_range_av).
import { createRequire } from 'node:module';
import path from 'node:path';

import { expect, test, type Page, type Route } from '@playwright/test';

const require = createRequire(import.meta.url);
const AXE_SOURCE = path.resolve(require.resolve('axe-core/axe.min.js'));
const BASE = '/api/v1/projects/p1/productions/prod1/timeline';

const DOC = {
  fps: 30,
  clips: [
    {
      id: 'c1',
      asset_id: 'a1',
      scene_id: 's1',
      start_frame: 0,
      in_frame: 0,
      frame_count: 102,
      volume: 1,
      source_frames: 300,
    },
    {
      id: 'c2',
      asset_id: 'a2',
      scene_id: 's2',
      start_frame: 102,
      in_frame: 0,
      frame_count: 111,
      volume: 1,
      source_frames: 300,
    },
  ],
  texts: [],
  transitions: [],
  audio: { master_asset_id: 'm1', music_volume: 0.25 },
};

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

/** Simula a API do editor. Devolve as operações recebidas, para o teste conferir. */
async function mockApi(page: Page): Promise<unknown[]> {
  const ops: unknown[] = [];
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path === '/api/v1/events') return route.abort();
    if (path === '/api/v1/auth/status')
      return json(route, { login_enabled: false, authenticated: true });
    if (path === '/api/v1/projects')
      return json(route, {
        items: [{ id: 'p1', name: 'Canal', slug: 'canal' }],
        next_cursor: null,
      });
    if (path === '/api/v1/projects/p1/productions/prod1') {
      return json(route, {
        id: 'prod1',
        project_id: 'p1',
        working_title: 'Sono',
        status: 'REVIEW',
        allowed_actions: [],
      });
    }
    if (path === BASE)
      return json(route, {
        version: 1,
        variant: 'long_16x9',
        document: DOC,
        can_undo: false,
        can_redo: false,
      });
    if (path === `${BASE}/media`)
      return json(route, { clips: [], waveform_asset_id: null, pending: false });
    if (path === `${BASE}/range-render`)
      return json(route, { status: null, asset_id: null, start_frame: null, end_frame: null });
    if (path === `${BASE}/ops` && request.method() === 'POST') {
      ops.push(request.postDataJSON());
      return json(route, {
        version: 2,
        variant: 'long_16x9',
        document: DOC,
        can_undo: true,
        can_redo: false,
      });
    }
    return json(route, { code: 'not_found', title: path }, 404);
  });
  return ops;
}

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

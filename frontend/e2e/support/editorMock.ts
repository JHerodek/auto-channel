// Simulação da API do editor e do Estúdio para os E2E e as capturas do manual (F3). Sem rede real:
// cada rota devolve um fixture fixo, e as operações enviadas ficam registradas para o teste conferir.
import fs from 'node:fs';
import path from 'node:path';

import type { Page, Route } from '@playwright/test';

const SAMPLE = path.join(path.dirname(new URL(import.meta.url).pathname), 'sample.mp4');

export const BASE = '/api/v1/projects/p1/productions/prod1/timeline';

export const DOC = {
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

export interface MockOptions {
  shorts?: unknown;
}

/** Simula a API: projeto, produção, timeline, mídia, trecho, Shorts. Devolve as operações enviadas. */
export async function mockApi(page: Page, options: MockOptions = {}): Promise<unknown[]> {
  const ops: unknown[] = [];
  const shorts = options.shorts ?? {
    can_generate_script: true,
    script: { id: 's1', version: 1, stale: false },
    render: { status: 'done', asset_id: 'a7' },
    vertical_mode: 'blur_bg',
  };
  await page.route('**/api/v1/**', (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/v1/events') return route.abort();
    if (path.endsWith('/content')) {
      return route.fulfill({
        status: 200,
        contentType: 'video/mp4',
        body: fs.readFileSync(SAMPLE),
      });
    }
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
    if (path === '/api/v1/projects/p1/productions/prod1/shorts') return json(route, shorts);
    if (path === '/api/v1/projects/p1/productions/prod1/scenes') return json(route, []);
    return json(route, { code: 'not_found', title: path }, 404);
  });
  return ops;
}

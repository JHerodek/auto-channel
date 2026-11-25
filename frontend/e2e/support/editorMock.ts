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
  /** Aplica as operações ao documento (trim, texto, transição, exclusão) e suporta desfazer. */
  stateful?: boolean;
}

type Doc = Omit<typeof DOC, 'texts' | 'transitions'> & {
  transitions: Record<string, unknown>[];
  texts: Record<string, unknown>[];
};

/** Aplicador mínimo das operações usadas nos E2E (o servidor real valida tudo de verdade). */
function applyOp(doc: Doc, op: Record<string, unknown>): void {
  const clips = doc.clips as { id: string; start_frame: number; frame_count: number }[];
  if (op.op === 'trim') {
    const clip = clips.find((item) => item.id === op.clip);
    if (!clip) return;
    const delta = Number(op.delta);
    if (op.edge === 'end') clip.frame_count += delta;
    else clip.frame_count -= delta;
    let start = 0;
    for (const item of clips) {
      item.start_frame = start;
      start += item.frame_count;
    }
  } else if (op.op === 'add_text') {
    doc.texts.push({
      id: `t${String(doc.texts.length + 1)}`,
      start_frame: op.start_frame,
      frame_count: op.frame_count,
      text: op.text,
      preset: op.preset,
    });
  } else if (op.op === 'set_transition') {
    doc.transitions = doc.transitions.filter(
      (item) => !(item.from_clip === op.from_clip && item.to_clip === op.to_clip),
    );
    if (op.kind !== 'none') {
      doc.transitions.push({
        from_clip: op.from_clip,
        to_clip: op.to_clip,
        kind: op.kind,
        frame_count: op.frame_count,
      });
    }
  }
}

/** Simula a API: projeto, produção, timeline, mídia, trecho, Shorts. Devolve as operações enviadas. */
export async function mockApi(page: Page, options: MockOptions = {}): Promise<unknown[]> {
  const ops: unknown[] = [];
  let version = 1;
  let current = structuredClone(DOC) as Doc;
  const history: Doc[] = [];
  const draft = () => ({
    version,
    variant: 'long_16x9',
    document: options.stateful ? current : DOC,
    can_undo: history.length > 0,
    can_redo: false,
  });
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
        // o clipe de exemplo é ignorado pelo git; sem ele a prévia fica sem imagem, mas o editor roda
        body: fs.existsSync(SAMPLE) ? fs.readFileSync(SAMPLE) : Buffer.alloc(0),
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
    if (path === `${BASE}/versions`) {
      return json(
        route,
        Array.from({ length: version }, (_, index) => ({
          version: version - index,
          is_current: index === 0,
          created_at: '2026-01-01T10:00:00Z',
        })),
      );
    }
    if (path === BASE) return json(route, draft());
    if (path === `${BASE}/actions/undo` && request.method() === 'POST') {
      ops.push({ undo: true });
      const previous = history.pop();
      if (previous) current = previous;
      version += 1;
      return json(route, draft());
    }
    if (path === `${BASE}/media`)
      return json(route, { clips: [], waveform_asset_id: null, pending: false });
    if (path === `${BASE}/range-render`)
      return json(route, { status: null, asset_id: null, start_frame: null, end_frame: null });
    if (path === `${BASE}/ops` && request.method() === 'POST') {
      const body = request.postDataJSON() as { op: Record<string, unknown> };
      ops.push(body);
      if (options.stateful) {
        history.push(structuredClone(current));
        applyOp(current, body.op);
      }
      version += 1;
      return json(route, { ...draft(), can_undo: true });
    }
    if (path === '/api/v1/projects/p1/productions/prod1/shorts') return json(route, shorts);
    if (path === '/api/v1/projects/p1/productions/prod1/scenes') return json(route, []);
    return json(route, { code: 'not_found', title: path }, 404);
  });
  return ops;
}

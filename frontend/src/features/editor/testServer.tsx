// Apoio dos testes do editor: servidor falso (sem rede real) e a casca com o React Query.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { EditorTab } from './EditorTab';

export const BASE = '/api/v1/projects/p1/productions/pr1/timeline';

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

export const DOC = {
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
  ],
  texts: [],
  transitions: [],
};

export const THREE_CLIPS = {
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
    { id: 'c3', asset_id: 'a3', scene_id: 's3', start_frame: 213, frame_count: 90, volume: 1 },
  ],
  texts: [],
  transitions: [],
};

export interface Call {
  method: string;
  path: string;
  body: unknown;
}

export interface Stub {
  opStatus?: number;
  opBody?: unknown;
  doc?: unknown;
  /** Quantas leituras do documento foram feitas (para provar o recarregamento). */
  reads?: { count: number };
}

/** Fake do servidor: devolve o documento e registra cada chamada (sem rede real). */
export function stubServer(options: Stub = {}): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (method !== 'GET') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        const body: unknown = text === '' ? null : (JSON.parse(text) as unknown);
        calls.push({ method, path, body });
      }
      const draft = (version: number) => ({
        version,
        variant: 'long_16x9',
        document: options.doc ?? DOC,
        can_undo: true,
        can_redo: false,
      });
      if (path === `${BASE}/media`)
        return json({ clips: [], waveform_asset_id: null, pending: false });
      if (path === `${BASE}/versions`)
        return json([{ version: 1, is_current: true, created_at: '2026-01-01T10:00:00Z' }]);
      if (path === BASE && method === 'GET') {
        if (options.reads) options.reads.count += 1;
        return json(draft(1));
      }
      if (path === `${BASE}/ops` && method === 'POST' && options.opStatus) {
        return json(
          options.opBody ?? {
            code: 'x',
            title: 'Recusado',
            status: options.opStatus,
            detail: 'o clipe zeraria',
          },
          options.opStatus,
        );
      }
      if (method !== 'GET') return json(draft(2));
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return calls;
}

export function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <EditorTab projectId="p1" productionId="pr1" />
    </QueryClientProvider>,
  );
}

export function opsOf(calls: Call[]) {
  return calls.filter((call) => call.path === `${BASE}/ops`).map((call) => call.body);
}

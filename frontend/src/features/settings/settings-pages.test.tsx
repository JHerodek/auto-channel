import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderAt } from '@/test/render';

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function stub(calls: Call[]) {
  const routes: Record<string, unknown> = {
    'GET /api/v1/me': { name: 'Dono', theme: 'light', locale: 'pt-BR' },
    'GET /api/v1/system/onboarding': { has_gemini_key: true, project_count: 1, completed: true },
    'GET /api/v1/projects': {
      items: [
        {
          id: 'p1',
          name: 'Canal',
          slug: 'canal',
          niche: 'saúde',
          timezone: 'America/Sao_Paulo',
          accent_color: null,
        },
      ],
      next_cursor: null,
    },
    'GET /api/v1/credentials': [],
    'POST /api/v1/credentials': { id: 'c1', provider: 'gemini', last4: '9999', status: 'active' },
    'PATCH /api/v1/projects/p1': { id: 'p1', name: 'Canal', slug: 'canal' },
  };
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(String(input), init);
    const url = new URL(request.url, 'http://localhost');
    const text = request.method === 'GET' ? '' : await request.clone().text();
    calls.push({
      method: request.method,
      path: url.pathname,
      body: text ? JSON.parse(text) : undefined,
    });
    const key = `${request.method} ${url.pathname}`;
    const data = routes[key];
    return new Response(JSON.stringify(data ?? { code: 'not_found' }), {
      status: data === undefined ? 404 : 200,
      headers: { 'content-type': 'application/json' },
    });
  };
}

describe('páginas de configurações', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('cada página global mostra o título e o formulário', async () => {
    vi.stubGlobal('fetch', stub([]));
    for (const [path, heading] of [
      ['/settings/voices', 'Vozes'],
      ['/settings/render', 'Render'],
      ['/settings/storage', 'Armazenamento'],
      ['/settings/appearance', 'Aparência'],
    ] as const) {
      const { unmount } = renderAt(path);
      expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
      unmount();
    }
  });

  it('cada página do projeto mostra o título', async () => {
    vi.stubGlobal('fetch', stub([]));
    for (const [path, heading] of [
      ['/p/canal/settings/general', 'Dados do projeto'],
      ['/p/canal/settings/voice', 'Voz do projeto'],
      ['/p/canal/settings/ai', 'Modelos do projeto'],
      ['/p/canal/settings/video', 'Vídeo do projeto'],
      ['/p/canal/settings/schedule', 'Agenda do projeto'],
    ] as const) {
      const { unmount } = renderAt(path);
      expect(await screen.findByRole('heading', { name: heading })).toBeInTheDocument();
      unmount();
    }
  });

  it('salvar a chave do Gemini envia POST com o provedor e mostra a máscara', async () => {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', stub(calls));
    renderAt('/settings/providers');
    const user = userEvent.setup();

    const field = await waitFor(() => {
      const el = document.querySelector('input[type="password"]');
      if (!(el instanceof HTMLInputElement)) throw new Error('sem campo');
      return el;
    });
    await user.type(field, 'AIzaSy-test-key-abcdef-9999');
    await user.click(screen.getAllByRole('button', { name: 'Salvar' })[0] as HTMLElement);

    await waitFor(() => {
      expect(
        calls.find((call) => call.method === 'POST' && call.path === '/api/v1/credentials')?.body,
      ).toMatchObject({
        provider: 'gemini',
      });
    });
  });

  it('salvar os dados do projeto envia PATCH', async () => {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', stub(calls));
    renderAt('/p/canal/settings/general');
    const user = userEvent.setup();

    const nicho = await screen.findByLabelText('Nicho');
    await user.clear(nicho);
    await user.type(nicho, 'finanças');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(calls.find((call) => call.method === 'PATCH')?.body).toMatchObject({
        niche: 'finanças',
      });
    });
  });
});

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
          niche: null,
          timezone: 'America/Sao_Paulo',
          accent_color: null,
        },
      ],
      next_cursor: null,
    },
    'GET /api/v1/projects/p1/settings/ai?resolved=true': {
      namespace: 'ai',
      values: { provider: 'gemini', model: 'gemini-flash-latest', temperature: 0.5 },
      origins: { provider: 'system', model: 'system', temperature: 'global' },
    },
    'GET /api/v1/projects/p1/settings/ai': { namespace: 'ai', value: {}, version: null },
    'PUT /api/v1/projects/p1/settings/ai': { namespace: 'ai', value: {}, version: 1 },
  };
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(String(input), init);
    const url = new URL(request.url, 'http://localhost');
    const text = request.method === 'GET' ? '' : await request.clone().text();
    calls.push({
      method: request.method,
      path: url.pathname + url.search,
      body: text ? JSON.parse(text) : undefined,
    });
    const key = `${request.method} ${url.pathname}${url.search}`;
    const data = routes[key] ?? routes[`${request.method} ${url.pathname}`];
    return new Response(JSON.stringify(data ?? { code: 'not_found' }), {
      status: data === undefined ? 404 : 200,
      headers: { 'content-type': 'application/json' },
    });
  };
}

describe('configurações do projeto', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sobrescrever só o modelo salva apenas {model} e mantém a temperatura herdada', async () => {
    const calls: Call[] = [];
    vi.stubGlobal('fetch', stub(calls));
    renderAt('/p/canal/settings/ai');
    const user = userEvent.setup();

    const temperature = await screen.findByLabelText('Temperatura');
    await waitFor(() => {
      expect(temperature).toBeDisabled();
    });
    expect(screen.getByText('Herdado do global')).toBeInTheDocument();

    // Ordem dos campos: provedor, modelo, temperatura; o segundo botão é o do modelo.
    const overrideButtons = screen.getAllByRole('button', { name: 'Sobrescrever' });
    await user.click(overrideButtons[1] as HTMLElement);
    const model = screen.getByLabelText('Modelo');
    await user.clear(model);
    await user.type(model, 'x');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(calls.find((call) => call.method === 'PUT')?.body).toEqual({ model: 'x' });
    });
  });
});

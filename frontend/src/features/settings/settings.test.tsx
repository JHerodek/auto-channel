import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderAt } from '@/test/render';

interface Recorded {
  method: string;
  path: string;
  search: string;
  body: unknown;
}

function stub(routes: Record<string, unknown>, recorded: Recorded[]) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(String(input), init);
    const url = new URL(request.url, 'http://localhost');
    const text = request.method === 'GET' ? '' : await request.clone().text();
    const body: unknown = text ? (JSON.parse(text) as unknown) : undefined;
    recorded.push({ method: request.method, path: url.pathname, search: url.search, body });
    const key = `${request.method} ${url.pathname}${url.search}`;
    const data = routes[key] ?? routes[`${request.method} ${url.pathname}`];
    if (data === undefined) {
      return new Response(JSON.stringify({ code: 'not_found' }), { status: 404 });
    }
    return new Response(JSON.stringify(data), {
      status: request.method === 'PUT' ? 200 : 200,
      headers: { 'content-type': 'application/json' },
    });
  };
}

const AI_RESOLVED = {
  namespace: 'ai',
  values: { provider: 'gemini', model: 'gemini-flash-latest', temperature: 0.7 },
  origins: {},
};

describe('configurações globais', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lista as chaves dos provedores mostrando só os últimos 4 caracteres', async () => {
    const recorded: Recorded[] = [];
    vi.stubGlobal(
      'fetch',
      stub(
        {
          'GET /api/v1/me': { name: 'Dono', theme: 'light', locale: 'pt-BR' },
          'GET /api/v1/system/onboarding': {
            has_gemini_key: true,
            project_count: 1,
            completed: true,
          },
          'GET /api/v1/projects': { items: [], next_cursor: null },
          'GET /api/v1/credentials': [
            { id: '1', provider: 'gemini', last4: '0000', status: 'active', kind: 'api_key' },
          ],
        },
        recorded,
      ),
    );

    renderAt('/settings/providers');

    expect(await screen.findByText('••••0000')).toBeInTheDocument();
  });

  it('alterar a temperatura e salvar envia só o campo alterado', async () => {
    const recorded: Recorded[] = [];
    vi.stubGlobal(
      'fetch',
      stub(
        {
          'GET /api/v1/me': { name: 'Dono', theme: 'light', locale: 'pt-BR' },
          'GET /api/v1/system/onboarding': {
            has_gemini_key: true,
            project_count: 1,
            completed: true,
          },
          'GET /api/v1/projects': { items: [], next_cursor: null },
          'GET /api/v1/settings/ai?resolved=true': AI_RESOLVED,
          'GET /api/v1/settings/ai': { namespace: 'ai', value: {}, version: null },
          'PUT /api/v1/settings/ai': { namespace: 'ai', value: {}, version: 1 },
        },
        recorded,
      ),
    );
    renderAt('/settings/models');
    const user = userEvent.setup();

    const temperature = await screen.findByLabelText('Temperatura');
    await waitFor(() => {
      expect(temperature).toHaveValue(0.7);
    });
    await user.clear(temperature);
    await user.type(temperature, '0.5');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(recorded.find((call) => call.method === 'PUT')?.body).toEqual({ temperature: 0.5 });
    });
    expect(await screen.findByText('Salvo')).toBeInTheDocument();
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { AgentsPanel } from './AgentsPanel';

const TOKEN = 'acag_teste-token-0000';
const SIGNING_KEY = 'c2VncmVkby1kZS10ZXN0ZS0wMDAw';

const agent = {
  id: 'a1',
  name: 'pc-da-sala',
  capabilities: ['ffmpeg'],
  slots: 1,
  version: '0.1.0',
  os: 'win32',
  gpu: 'RTX 3060',
  last_seen_at: new Date().toISOString(),
  status: 'online',
};

type Call = { method: string; path: string };

/** Respostas por "MÉTODO /caminho". Requests do openapi-fetch chegam como `Request`. */
function fakeFetch(
  routes: Record<string, () => Response>,
  calls: Call[],
  input: RequestInfo | URL,
  init?: RequestInit,
): Response {
  const method = input instanceof Request ? input.method : (init?.method ?? 'GET');
  const path = new URL(urlOf(input), 'http://x').pathname;
  calls.push({ method, path });
  const route = routes[`${method} ${path}`];
  return route ? route() : new Response('{}', { status: 404 });
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AgentsPanel />
    </QueryClientProvider>,
  );
}

describe('AgentsPanel', () => {
  let calls: Call[];
  let routes: Record<string, () => Response>;

  beforeEach(() => {
    calls = [];
    routes = {
      'GET /api/v1/agents': () => json([agent]),
      'POST /api/v1/agents': () =>
        json({ id: 'a2', name: 'pc-da-sala', token: TOKEN, signing_key: SIGNING_KEY }, 201),
      'POST /api/v1/agents/a1/actions/revoke': () => json({ ...agent, status: 'revoked' }),
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
        fakeFetch(routes, calls, input, init),
      ),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o token e a chave uma vez e os remove ao confirmar o fechamento', async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole('button', { name: 'Novo agente' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText('Nome do computador'), {
      target: { value: 'pc-da-sala' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Criar agente' }));

    expect(await screen.findByDisplayValue(TOKEN)).toBeInTheDocument();
    expect(screen.getByDisplayValue(SIGNING_KEY)).toBeInTheDocument();
    const close = screen.getByRole('button', { name: 'Fechar' });
    expect(close).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Já guardei estes dados' }));
    fireEvent.click(close);

    await waitFor(() => {
      expect(screen.queryByDisplayValue(TOKEN)).toBeNull();
    });
    expect(screen.queryByDisplayValue(SIGNING_KEY)).toBeNull();
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('revogar pede confirmação e chama o endpoint de revogação', async () => {
    renderPanel();
    // O DataTable mostra a versão em tabela e a de cartões: a primeira basta.
    const revokeButtons = await screen.findAllByRole('button', { name: 'Revogar pc-da-sala' });
    fireEvent.click(revokeButtons[0] as HTMLElement);
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Revogar agente' }));

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/agents/a1/actions/revoke',
      });
    });
  });

  it('não oferece revogar um agente já revogado', async () => {
    routes['GET /api/v1/agents'] = () => json([{ ...agent, status: 'revoked' }]);
    renderPanel();
    expect((await screen.findAllByText('Revogado'))[0]).toBeInTheDocument();
    expect(screen.queryAllByRole('button', { name: 'Revogar pc-da-sala' })).toHaveLength(0);
  });

  it('a situação tem texto, não só cor', async () => {
    renderPanel();
    expect((await screen.findAllByText('Online'))[0]).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = renderPanel();
    await screen.findAllByText('Online');
    expect(await axe(container)).toHaveNoViolations();
  });
});

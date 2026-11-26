import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { AgentsPanel } from './AgentsPanel';

const AGENT = {
  id: 'a1',
  name: 'pc-da-sala',
  capabilities: ['ffmpeg'],
  slots: 1,
  version: '0.1.0',
  os: 'win32',
  gpu: null,
  last_seen_at: null,
  status: 'online',
};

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
  let revokeCalls: string[];
  beforeEach(() => {
    revokeCalls = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const url = new URL(urlOf(input), 'http://x');
        if (url.pathname === '/api/v1/system/status') {
          return json({ credentials_need_reconnect: false, deploy_profile: 'hybrid' });
        }
        const method = (input instanceof Request ? input.method : init?.method) ?? 'GET';
        if (url.pathname === '/api/v1/agents' && method === 'POST') {
          return json(
            { id: 'a2', name: 'novo', token: 'acag_SEGREDO', signing_key: 'Y2hhdmU=' },
            201,
          );
        }
        if (url.pathname.endsWith('/actions/revoke')) {
          revokeCalls.push(url.pathname);
          return json({ ...AGENT, status: 'revoked' });
        }
        return json([AGENT]);
      }),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('não aparece fora do perfil hybrid', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => json({ credentials_need_reconnect: false, deploy_profile: 'desktop' })),
    );
    const { container } = renderPanel();
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it('lista os agentes com situação em texto', async () => {
    renderPanel();
    expect(await screen.findByText('pc-da-sala')).toBeInTheDocument();
    expect(screen.getByText('Online')).toBeInTheDocument();
  });

  it('mostra o token uma vez, exige confirmação e some ao fechar', async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole('button', { name: 'Novo agente' }));
    fireEvent.change(screen.getByLabelText('Nome do agente'), { target: { value: 'novo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Criar agente' }));
    expect(await screen.findByDisplayValue('acag_SEGREDO')).toBeInTheDocument();
    const close = screen.getByRole('button', { name: 'Fechar' });
    expect(close).toBeDisabled();
    fireEvent.click(screen.getByLabelText('Já guardei o token e a chave'));
    fireEvent.click(close);
    await waitFor(() => expect(screen.queryByDisplayValue('acag_SEGREDO')).not.toBeInTheDocument());
  });

  it('revogar pede confirmação e chama o endpoint', async () => {
    renderPanel();
    fireEvent.click(await screen.findByRole('button', { name: 'Revogar' }));
    const buttons = screen.getAllByRole('button', { name: 'Revogar' });
    fireEvent.click(buttons[buttons.length - 1] as HTMLElement);
    await waitFor(() => { expect(revokeCalls).toEqual(['/api/v1/agents/a1/actions/revoke']); });
  });
});

import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { FinalApproval } from './FinalApproval';

const STATUS = '/api/v1/projects/p1/publishing-status';
const DISCONNECT = '/api/v1/projects/p1/oauth/youtube/actions/disconnect';
const POSTING = '/api/v1/projects/p1/strategy/posting-times';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stub(options: { fail?: boolean }, calls: string[]): void {
  const state = { connected: true };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push(`${method} ${path}`);
    if (path === POSTING)
      return Promise.resolve(
        json({
          matrix: [],
          mean_views: [],
          counts: [],
          suggestions: [
            {
              starts_at: '2026-11-26T22:00:00Z',
              local_time: '2026-11-26T19:00',
              weekday: 3,
              hour: 19,
              source: 'own_data',
            },
          ],
          sample_size: 8,
          source: 'own_data',
        }),
      );
    if (path === STATUS)
      return Promise.resolve(
        json({ youtube: { connected: state.connected, audit_approved: true } }),
      );
    if (path === DISCONNECT && method === 'POST') {
      if (options.fail) {
        return Promise.resolve(json({ title: 'Falhou', status: 500, code: 'x' }, 500));
      }
      state.connected = false;
      return Promise.resolve(
        json({ status: 'disconnected', disconnected_accounts: 1, remote_revoked: true }),
      );
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <FinalApproval
        projectId="p1"
        productionId="prod1"
        timeZone="America/Sao_Paulo"
        allowedActions={['schedule', 'export']}
        blocking={false}
      />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('FinalApproval: desconectar o YouTube', () => {
  it('confirma, desconecta e esconde o botão', async () => {
    const calls: string[] = [];
    stub({}, calls);
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: 'Desconectar o YouTube' }));
    expect(calls).not.toContain(`POST ${DISCONNECT}`);
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Desconectar' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Conta do YouTube desconectada.');
    expect(calls).toContain(`POST ${DISCONNECT}`);
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Desconectar o YouTube' })).toBeNull();
    });
  });

  it('cancelar não chama a API', async () => {
    const calls: string[] = [];
    stub({}, calls);
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: 'Desconectar o YouTube' }));
    await user.click(await screen.findByRole('button', { name: 'Cancelar' }));

    expect(calls).not.toContain(`POST ${DISCONNECT}`);
  });

  it('mostra erro em role=alert quando falha', async () => {
    stub({ fail: true }, []);
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: 'Desconectar o YouTube' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Desconectar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Não foi possível desconectar');
  });
});

describe('FinalApproval: sugestões de horário', () => {
  it('preenche a data com a sugestão e mostra de onde ela vem', async () => {
    stub({}, []);
    const user = userEvent.setup();
    const { container } = renderPanel();

    expect(await screen.findByText('Baseado em 8 vídeos', { exact: false })).toBeInTheDocument();
    await user.click(
      await screen.findByRole('button', { name: /Usar quinta-feira, 26\/11, 19:00/ }),
    );

    const input = container.querySelector('input[type="datetime-local"]');
    expect(input).toHaveValue('2026-11-26T19:00');
  });
});

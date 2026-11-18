import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ComplianceTab } from './ComplianceTab';

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Relatório: bloqueia enquanto `made_for_kids` estiver sem resposta, como o backend. */
function stubCompliance(state: { kidsAnswered: boolean }, calls: Call[]): void {
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const text =
      input instanceof Request
        ? input.clone().text()
        : Promise.resolve(typeof init?.body === 'string' ? init.body : '');
    return text.then((raw) => {
      const body = raw ? (JSON.parse(raw) as unknown) : null;
      calls.push({ method, path, body });
      if (path.endsWith('/compliance') && method === 'GET') {
        const items = [
          {
            code: 'made_for_kids',
            status: state.kidsAnswered ? 'ok' : 'fail',
            message: 'Responda se é para crianças.',
          },
        ];
        return json({ blocking: !state.kidsAnswered, items });
      }
      if (path.endsWith('/compliance/answers')) {
        state.kidsAnswered = true;
        return json({ version: 1, answers: body });
      }
      if (path === '/api/v1/projects/p1/publishing-status') {
        return json({ youtube: { connected: true, audit_approved: false } });
      }
      if (path.endsWith('/actions/schedule') || path.endsWith('/actions/export')) {
        return json({ id: 'prod1', status: 'SCHEDULED' });
      }
      return json({ code: 'not_found' }, 404);
    });
  });
}

function renderTab(allowedActions: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ComplianceTab
        projectId="p1"
        productionId="prod1"
        timeZone="America/Sao_Paulo"
        allowedActions={allowedActions}
      />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ComplianceTab', () => {
  it('answering the children question removes the blocker', async () => {
    const state = { kidsAnswered: false };
    const calls: Call[] = [];
    stubCompliance(state, calls);
    renderTab(['schedule', 'export']);
    const user = userEvent.setup();

    expect(await screen.findByText('Bloqueio')).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'O vídeo é feito para crianças?' }));
    await user.click(
      screen.getByRole('checkbox', { name: 'Revisei a classificação para crianças' }),
    );
    await user.click(screen.getByRole('button', { name: 'Salvar respostas' }));

    await waitFor(() => {
      expect(calls.some((call) => call.path.endsWith('/compliance/answers'))).toBe(true);
    });
    expect(state.kidsAnswered).toBe(true);
    expect(await screen.findByText('OK')).toBeInTheDocument();
  });

  it('keeps scheduling disabled and explains why while the report blocks', async () => {
    stubCompliance({ kidsAnswered: false }, []);
    renderTab(['schedule', 'export']);

    const schedule = await screen.findByRole('button', { name: 'Agendar no YouTube' });
    expect(schedule).toBeDisabled();
    expect(schedule).toHaveAccessibleDescription(
      'Resolva os itens de bloqueio da conformidade primeiro.',
    );
  });

  it('warns that the video stays private without an approved API audit', async () => {
    stubCompliance({ kidsAnswered: true }, []);
    renderTab(['schedule', 'export']);

    expect(await screen.findByRole('note')).toHaveTextContent('ficará privado');
  });

  it('sends the chosen date to the schedule action in UTC, read in the project timezone', async () => {
    const calls: Call[] = [];
    stubCompliance({ kidsAnswered: true }, calls);
    renderTab(['schedule', 'export']);
    const user = userEvent.setup();

    const when = await screen.findByLabelText(/Data e hora de publicação/);
    await user.type(when, '2026-11-20T12:00');
    await user.click(screen.getByRole('button', { name: 'Agendar no YouTube' }));
    await user.click(await screen.findByRole('button', { name: 'Agendar' }));

    await waitFor(() => {
      expect(calls.some((call) => call.path.endsWith('/actions/schedule'))).toBe(true);
    });
    const sent = calls.find((call) => call.path.endsWith('/actions/schedule'));
    // 12:00 em São Paulo (UTC-3, sem horário de verão) = 15:00 UTC
    expect(sent?.body).toEqual({ scheduled_at: '2026-11-20T15:00:00.000Z' });
  });
});

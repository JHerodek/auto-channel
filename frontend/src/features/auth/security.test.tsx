import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import SecurityPage from '@/features/auth/SecurityPage';

function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('Segurança: desligar e inatividade', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('desligar com senha errada mostra a falha; trocar a inatividade envia PATCH em /me', async () => {
    const patches: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        const path = new URL(request.url).pathname;
        if (path === '/api/v1/auth/status')
          return json({ login_enabled: true, authenticated: true });
        if (path === '/api/v1/me' && request.method === 'GET') {
          return json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 });
        }
        if (path === '/api/v1/me' && request.method === 'PATCH') {
          patches.push(JSON.parse(await request.clone().text()) as unknown);
          return json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 15 });
        }
        if (path === '/api/v1/auth/disable') return json({ title: 'Senha incorreta' }, 401);
        return json({ code: 'not_found' }, 404);
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <SecurityPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByLabelText('Senha atual'), {
      target: { value: 'errada-xxxx' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Desligar login' }));
    expect(await screen.findByText('Senha incorreta')).toBeInTheDocument();

    const lock = screen.getByLabelText('Bloquear após (minutos sem uso)');
    fireEvent.change(lock, { target: { value: '15' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar tempo de bloqueio' }));
    await waitFor(() => {
      expect(patches).toEqual([{ auto_lock_minutes: 15 }]);
    });
  });
});

import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import LoginPage from '@/features/auth/LoginPage';
import { PowerMenu } from '@/features/auth/PowerMenu';
import SecurityPage from '@/features/auth/SecurityPage';

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });
}

function wrap(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function stubApi(routes: Record<string, (request: Request) => Response | Promise<Response>>) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const request =
        input instanceof Request ? input : new Request(urlOf(input), { method: 'GET' });
      const path = new URL(request.url).pathname;
      const key = `${request.method.toUpperCase()} ${path}`;
      const handler = routes[key];
      if (!handler) return json({ code: 'not_found' }, 404);
      return handler(request);
    }),
  );
}

describe('autenticação (F0-T26)', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'EventSource',
      class {
        addEventListener() {}
        removeEventListener() {}
        close() {}
      },
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('senha errada mostra o erro do servidor', async () => {
    stubApi({
      'POST /api/v1/auth/login': () =>
        json({ title: 'Senha incorreta', code: 'auth.invalid_password' }, 401),
    });
    wrap(<LoginPage />);

    fireEvent.change(document.querySelector('input[type="password"]') as HTMLElement, {
      target: { value: 'errada-xxxx' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));

    expect(await screen.findByText(/Senha incorreta/)).toBeInTheDocument();
  });

  it('com login desligado, o menu ⏻ só oferece Sair do Auto-Channel', async () => {
    stubApi({
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
    });
    wrap(<PowerMenu />);

    fireEvent.click(screen.getByRole('button', { name: 'Sair' }));

    expect(
      await screen.findByRole('menuitem', { name: 'Sair do Auto-Channel' }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByRole('menuitem', { name: 'Encerrar sessão' })).toBeNull();
    });
  });

  it('o código de recuperação aparece uma vez e só fecha depois de confirmar', async () => {
    stubApi({
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
      'GET /api/v1/me': () =>
        json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 }),
      'POST /api/v1/auth/enable': () => json({ recovery_code: 'K7QF2-M9XPA-3TWBC-HJ6ND' }),
    });
    wrap(<SecurityPage />);

    fireEvent.change(await screen.findByLabelText('Nova senha'), {
      target: { value: 'senha-forte-123' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Ligar senha' }));

    expect(await screen.findByText('K7QF2-M9XPA-3TWBC-HJ6ND')).toBeInTheDocument();
    const close = screen.getByRole('button', { name: 'Fechar' });
    expect(close).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox', { name: /Já guardei o código/ }));
    fireEvent.click(close);

    await waitFor(() => {
      expect(screen.queryByText('K7QF2-M9XPA-3TWBC-HJ6ND')).toBeNull();
    });
  });
});

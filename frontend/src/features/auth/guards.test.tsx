import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthGuard } from '@/features/auth/AuthGuard';
import { PowerMenu } from '@/features/auth/PowerMenu';
import LoginPage from '@/features/auth/LoginPage';
import { OnboardingGate } from '@/features/onboarding/OnboardingGate';

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });
}

function setup(node: React.ReactNode, initial: string, routes: Record<string, () => Response>) {
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(String(input), init);
      const key = `${request.method.toUpperCase()} ${new URL(request.url).pathname}`;
      calls.push(key);
      const handler = routes[key];
      return Promise.resolve(handler ? handler() : json({ code: 'not_found' }, 404));
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/login" element={<p>tela de login</p>} />
          <Route path="/onboarding" element={<p>tela de onboarding</p>} />
          <Route path="*" element={node} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('guardas de rota', () => {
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

  it('login ligado e sem sessão manda para /login', async () => {
    setup(
      <AuthGuard>
        <p>conteúdo</p>
      </AuthGuard>,
      '/queue',
      {
        'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: false }),
      },
    );
    expect(await screen.findByText('tela de login')).toBeInTheDocument();
  });

  it('login ligado com sessão mostra o conteúdo', async () => {
    setup(
      <AuthGuard>
        <p>conteúdo</p>
      </AuthGuard>,
      '/queue',
      {
        'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: true }),
      },
    );
    expect(await screen.findByText('conteúdo')).toBeInTheDocument();
  });

  it('onboarding pendente manda para o assistente', async () => {
    setup(
      <OnboardingGate>
        <p>conteúdo</p>
      </OnboardingGate>,
      '/queue',
      {
        'GET /api/v1/system/onboarding': () =>
          json({ has_gemini_key: false, project_count: 0, completed: false }),
      },
    );
    expect(await screen.findByText('tela de onboarding')).toBeInTheDocument();
  });

  it('se o status do onboarding falhar, o app não fica bloqueado', async () => {
    setup(
      <OnboardingGate>
        <p>conteúdo</p>
      </OnboardingGate>,
      '/queue',
      {
        'GET /api/v1/system/onboarding': () => json({ code: 'boom' }, 500),
      },
    );
    expect(await screen.findByText('conteúdo')).toBeInTheDocument();
  });
});

describe('login e menu de energia', () => {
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

  it('429 mostra a espera do Retry-After e bloqueia o botão', async () => {
    // Caminho que não é /login, para o LoginPage ser o nó renderizado pela rota "*".
    setup(<LoginPage />, '/outra-tela', {
      'POST /api/v1/auth/login': () =>
        json({ title: 'Muitas tentativas' }, 429, { 'Retry-After': '7' }),
    });
    fireEvent.change(document.querySelector('input[type="password"]') as HTMLElement, {
      target: { value: 'x-xxxxxxx' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));

    expect(await screen.findByText(/Tente de novo em 7 s\./)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeDisabled();
  });

  it('Encerrar sessão chama logout e volta para /login', async () => {
    const { container } = setup(<PowerMenu />, '/queue', {
      'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: true }),
      'POST /api/v1/auth/logout': () => json(null, 204),
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Sessão e saída' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Encerrar sessão' }));

    expect(await screen.findByText('tela de login')).toBeInTheDocument();
    expect(container).toBeTruthy();
  });

  it('Sair do Auto-Channel exige confirmação e depois mostra a tela de encerrado', async () => {
    const calls: string[] = [];
    setup(<PowerMenu />, '/queue', {
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
      'POST /api/v1/system/shutdown': () => {
        calls.push('shutdown');
        return json({ status: 'shutting_down' }, 202);
      },
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Sessão e saída' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Sair do Auto-Channel' }));
    expect(calls).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: 'Sair do Auto-Channel' }));

    expect(
      await screen.findByText('Auto-Channel encerrado. Pode fechar esta aba.'),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(calls).toEqual(['shutdown']);
    });
  });
});

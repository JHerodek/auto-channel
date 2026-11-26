import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthGuard } from '@/features/auth/AuthGuard';
import SetupPage from '@/features/auth/SetupPage';

const TOKEN = 'token-de-configuracao-de-teste-0000000000'; // inventado
const PASSWORD = 'senha-do-painel-0000'; // inventada
const CODE = 'K7QF2-M9XPA-3TWBC-HJ6ND'; // código de teste

function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi(routes: Record<string, (request: Request) => Response | Promise<Response>>) {
  const calls: { key: string; body: unknown }[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request =
        input instanceof Request ? input : new Request(urlOf(input), { method: 'GET', ...init });
      const path = new URL(request.url).pathname;
      const key = `${request.method.toUpperCase()} ${path}`;
      const text = request.method === 'GET' ? '' : await request.clone().text();
      calls.push({ key, body: text ? (JSON.parse(text) as unknown) : undefined });
      const handler = routes[key];
      if (!handler) return json({ code: 'not_found' }, 404);
      return handler(request);
    }),
  );
  return calls;
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/projects"
            element={
              <AuthGuard>
                <p>area-do-app</p>
              </AuthGuard>
            }
          />
          <Route path="/setup" element={<SetupPage />} />
          <Route path="/login" element={<p>tela-de-login</p>} />
          <Route path="/" element={<p>inicio-do-app</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const NOT_CONFIGURED = { login_enabled: false, authenticated: false };
const CONFIGURED = { login_enabled: true, authenticated: true };

function fillForm(token: string, password: string, confirmation: string) {
  fireEvent.change(screen.getByLabelText('Token de configuração'), { target: { value: token } });
  fireEvent.change(screen.getByLabelText('Nova senha'), { target: { value: password } });
  fireEvent.change(screen.getByLabelText('Repita a senha'), { target: { value: confirmation } });
  fireEvent.click(screen.getByRole('button', { name: 'Configurar' }));
}

describe('primeiro acesso do painel (F6-T05)', () => {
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

  it('sem senha definida, qualquer tela do app vai para o setup', async () => {
    stubApi({ 'GET /api/v1/auth/status': () => json(NOT_CONFIGURED) });
    renderAt('/projects');
    expect(await screen.findByRole('heading', { name: 'Configurar o painel' })).toBeInTheDocument();
    expect(screen.queryByText('area-do-app')).not.toBeInTheDocument();
  });

  it('com o login ligado, o guard não manda para o setup', async () => {
    stubApi({ 'GET /api/v1/auth/status': () => json(CONFIGURED) });
    renderAt('/projects');
    expect(await screen.findByText('area-do-app')).toBeInTheDocument();
  });

  it('recusa senha curta e senhas diferentes sem chamar o servidor', async () => {
    const calls = stubApi({ 'GET /api/v1/auth/status': () => json(NOT_CONFIGURED) });
    renderAt('/setup');
    fillForm(TOKEN, 'curta-1234', 'curta-1234');
    expect(await screen.findByRole('alert')).toHaveTextContent('pelo menos 12');
    fillForm(TOKEN, PASSWORD, 'outra-senha-0000');
    expect(await screen.findByRole('alert')).toHaveTextContent('não são iguais');
    expect(calls.some((call) => call.key === 'POST /api/v1/auth/setup')).toBe(false);
  });

  it('mostra o código uma vez, só libera a saída depois da confirmação e reconfere o status', async () => {
    const calls = stubApi({
      'GET /api/v1/auth/status': () => json(NOT_CONFIGURED),
      'POST /api/v1/auth/setup': () => json({ recovery_code: CODE }),
    });
    renderAt('/setup');
    fillForm(TOKEN, PASSWORD, PASSWORD);

    expect(await screen.findByTestId('recovery-code')).toHaveTextContent(CODE);
    const sent = calls.find((call) => call.key === 'POST /api/v1/auth/setup');
    expect(sent?.body).toEqual({ setup_token: TOKEN, password: PASSWORD });

    const continueButton = screen.getByRole('button', { name: 'Continuar' });
    expect(continueButton).toBeDisabled();
    fireEvent.click(screen.getByLabelText('Já guardei o código'));
    expect(continueButton).toBeEnabled();
    fireEvent.click(continueButton);
    expect(await screen.findByText('inicio-do-app')).toBeInTheDocument();
  });

  it('token errado mostra a mensagem certa e não mostra código', async () => {
    stubApi({
      'GET /api/v1/auth/status': () => json(NOT_CONFIGURED),
      'POST /api/v1/auth/setup': () =>
        json({ title: 'Token inválido', code: 'auth.invalid_setup_token' }, 401),
    });
    renderAt('/setup');
    fillForm('token-errado-0000000000000000000000', PASSWORD, PASSWORD);
    expect(await screen.findByRole('alert')).toHaveTextContent('Token de configuração inválido');
    expect(screen.queryByTestId('recovery-code')).not.toBeInTheDocument();
  });

  it('já configurado (409) leva para o login', async () => {
    stubApi({
      'GET /api/v1/auth/status': () => json(NOT_CONFIGURED),
      'POST /api/v1/auth/setup': () =>
        json({ title: 'O login já está ligado', code: 'auth.already_enabled' }, 409),
    });
    renderAt('/setup');
    fillForm(TOKEN, PASSWORD, PASSWORD);
    expect(await screen.findByText('tela-de-login')).toBeInTheDocument();
  });

  it('o botão Configurar fica bloqueado durante o envio', async () => {
    let release: (value: Response) => void = () => {};
    stubApi({
      'GET /api/v1/auth/status': () => json(NOT_CONFIGURED),
      'POST /api/v1/auth/setup': () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    });
    renderAt('/setup');
    fillForm(TOKEN, PASSWORD, PASSWORD);
    const submit = screen.getByRole('button', { name: 'Configurar' });
    await waitFor(() => {
      expect(submit).toBeDisabled();
    });
    release(json({ recovery_code: CODE }));
    expect(await screen.findByTestId('recovery-code')).toBeInTheDocument();
  });
});

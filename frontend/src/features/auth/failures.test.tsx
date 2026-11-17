import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { api } from '@/api/client';
import { AuthGuard } from '@/features/auth/AuthGuard';
import LoginPage from '@/features/auth/LoginPage';
import { PowerMenu } from '@/features/auth/PowerMenu';
import SecurityPage from '@/features/auth/SecurityPage';
import { StepVoice } from '@/features/onboarding/StepVoice';
import { urlOf } from '@/lib/text';

type Handler = (request: Request) => Response | Promise<Response>;

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json', ...headers },
  });
}

function stub(routes: Record<string, Handler>) {
  const calls: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(urlOf(input));
      const key = `${request.method.toUpperCase()} ${new URL(request.url).pathname}`;
      calls.push(key);
      const handler = routes[key];
      return Promise.resolve(handler ? handler(request) : json({ code: 'not_found' }, 404));
    }),
  );
  return calls;
}

function wrap(node: React.ReactNode, initial = '/outra') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/login" element={<p>tela de login</p>} />
          <Route path="*" element={node} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const passwordInput = () => document.querySelector('input[type="password"]') as HTMLInputElement;

describe('falhas visíveis, nunca em silêncio', () => {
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

  it('login: erro de rede mostra a causa, mantém a senha e libera o botão', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    );
    wrap(<LoginPage />);

    fireEvent.change(passwordInput(), { target: { value: 'minha-senha-123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));

    expect(await screen.findByText(/Sem conexão com o servidor/)).toBeInTheDocument();
    expect(passwordInput().value).toBe('minha-senha-123');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeEnabled();
  });

  it('login: erro 500 não vira "senha incorreta"', async () => {
    stub({ 'POST /api/v1/auth/login': () => json({ title: 'Erro interno inesperado' }, 500) });
    wrap(<LoginPage />);

    fireEvent.change(passwordInput(), { target: { value: 'minha-senha-123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Entrar' }));

    expect(await screen.findByText('Erro interno inesperado')).toBeInTheDocument();
    expect(screen.queryByText('Senha incorreta.')).toBeNull();
  });

  it('menu: logout que falha não leva a /login e avisa', async () => {
    stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: true }),
      'POST /api/v1/auth/logout': () => json({ title: 'x' }, 500),
    });
    wrap(<PowerMenu />);

    fireEvent.click(await screen.findByRole('button', { name: 'Sessão e saída' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Encerrar sessão' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Não foi possível concluir');
    expect(screen.queryByText('tela de login')).toBeNull();
  });

  it('menu: desligamento que falha não mostra "encerrado"', async () => {
    stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
      'POST /api/v1/system/shutdown': () => json({ title: 'x' }, 500),
    });
    wrap(<PowerMenu />);

    fireEvent.click(await screen.findByRole('button', { name: 'Sessão e saída' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Sair do Auto-Channel' }));
    fireEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Sair do Auto-Channel' }),
    );

    expect(await screen.findByRole('alert')).toHaveTextContent('Não foi possível concluir');
    expect(screen.queryByText(/Auto-Channel encerrado/)).toBeNull();
  });

  it('menu: Esc fecha a lista e devolve o foco ao botão', async () => {
    stub({ 'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }) });
    wrap(<PowerMenu />);
    const trigger = await screen.findByRole('button', { name: 'Sessão e saída' });

    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute('aria-expanded', 'true');
    fireEvent.keyDown(document, { key: 'Escape' });

    expect(trigger).toHaveAttribute('aria-expanded', 'false');
    expect(trigger).toHaveFocus();
  });

  it('voz: falha ao gravar mostra o erro e não avança', async () => {
    stub({ 'PUT /api/v1/settings/voice': () => json({ title: 'Valor inválido' }, 422) });
    const onDone = vi.fn();
    wrap(<StepVoice onDone={onDone} />);

    fireEvent.click(screen.getByRole('button', { name: 'Continuar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Valor inválido');
    expect(onDone).not.toHaveBeenCalled();
  });

  it('segurança: senha curta é recusada antes de chamar o servidor', async () => {
    const calls = stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
      'GET /api/v1/me': () =>
        json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 }),
    });
    wrap(<SecurityPage />);

    fireEvent.change(await screen.findByLabelText('Nova senha'), { target: { value: 'curta' } });
    fireEvent.click(screen.getByRole('button', { name: 'Ligar senha' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('pelo menos 8 caracteres');
    expect(calls.filter((call) => call.startsWith('POST'))).toEqual([]);
  });

  it('segurança: tempo de bloqueio fora de 5 a 480 é recusado sem chamar o servidor', async () => {
    const calls = stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: false, authenticated: true }),
      'GET /api/v1/me': () =>
        json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 }),
    });
    wrap(<SecurityPage />);

    fireEvent.change(await screen.findByLabelText('Bloquear após (minutos sem uso)'), {
      target: { value: '3' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar tempo de bloqueio' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('de 5 a 480');
    expect(calls.filter((call) => call.startsWith('PATCH'))).toEqual([]);
  });

  it('segurança: trocar a senha envia a senha atual e a nova', async () => {
    const bodies: unknown[] = [];
    stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: true }),
      'GET /api/v1/me': () =>
        json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 }),
      'POST /api/v1/auth/change-password': async (request) => {
        bodies.push(await request.json());
        return json(null, 204);
      },
    });
    wrap(<SecurityPage />);

    fireEvent.change(await screen.findByLabelText('Senha atual'), {
      target: { value: 'senha-antiga-1' },
    });
    fireEvent.change(screen.getByLabelText('Nova senha'), { target: { value: 'senha-nova-22' } });
    fireEvent.click(screen.getByRole('button', { name: 'Trocar senha' }));

    expect(await screen.findByText(/Senha trocada/)).toBeInTheDocument();
    expect(bodies).toEqual([{ old_password: 'senha-antiga-1', new_password: 'senha-nova-22' }]);
  });

  it('segurança: gerar novo código mostra o código uma vez', async () => {
    stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: true }),
      'GET /api/v1/me': () =>
        json({ name: 'Dono', theme: 'system', locale: 'pt-BR', auto_lock_minutes: 30 }),
      'POST /api/v1/auth/recovery-code': () => json({ recovery_code: 'AAAAA-BBBBB-CCCCC-DDDDD' }),
    });
    wrap(<SecurityPage />);

    fireEvent.change(await screen.findByLabelText('Senha atual'), {
      target: { value: 'senha-antiga-1' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Gerar novo código' }));

    expect(await screen.findByText('AAAAA-BBBBB-CCCCC-DDDDD')).toBeInTheDocument();
  });
});

describe('sessão expirada com o app aberto', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function Probe() {
    const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 5 } } });
    return <p>{projects.isError ? 'consulta falhou' : 'conteúdo protegido'}</p>;
  }

  it('um 401 auth.session_required leva a /login', async () => {
    let expired = false;
    stub({
      'GET /api/v1/auth/status': () => json({ login_enabled: true, authenticated: !expired }),
      'GET /api/v1/projects': () => {
        expired = true; // a sessão expira entre a checagem inicial e esta consulta
        return json({ code: 'auth.session_required', title: 'Entre para continuar' }, 401);
      },
    });

    wrap(
      <AuthGuard>
        <Probe />
      </AuthGuard>,
      '/queue',
    );

    await waitFor(() => {
      expect(screen.getByText('tela de login')).toBeInTheDocument();
    });
  });
});

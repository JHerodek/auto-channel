import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render as rtlRender, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import SystemPage from './SystemPage';

function render(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return rtlRender(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const VOICE = {
  id: 'pt_BR-teste-medium',
  language: 'pt-BR',
  size_mb: 63,
  license_name: 'CC0',
  license_url: 'https://example.test/licenca',
  installed: false,
};

type Call = { method: string; path: string; body: unknown };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function fakeBackend(calls: Call[], items: unknown[]) {
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const raw = input instanceof Request ? input.url : String(input);
    const url = new URL(raw, 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const text =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    calls.push({ method, path: url.pathname, body: text ? JSON.parse(text) : null });
    if (url.pathname === '/api/v1/voices/catalog') return json({ items });
    if (url.pathname.endsWith('/actions/install')) return json({ job_id: 'j1' }, 202);
    if (method === 'DELETE' && url.pathname.startsWith('/api/v1/voices/')) {
      return new Response(null, { status: 204 });
    }
    return json({ detail: 'não previsto' }, 404);
  };
}

type Bridge = Record<string, unknown>;

describe('SystemPage', () => {
  let calls: Call[];

  beforeEach(() => {
    calls = [];
    delete (window as unknown as { autochannel?: Bridge }).autochannel;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as { autochannel?: Bridge }).autochannel;
  });

  it('fora do desktop não mostra atalho nem início automático', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, []));
    render(<SystemPage />);

    expect(await screen.findByText(/Nenhuma voz disponível para baixar agora/)).toBeInTheDocument();
    expect(
      screen.getByText(
        'Atalho e início com o Windows só estão disponíveis no aplicativo instalado.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Criar atalho na área de trabalho' })).toBeNull();
    expect(screen.queryByRole('checkbox', { name: 'Iniciar com o Windows' })).toBeNull();
  });

  it('baixar fica desabilitado até aceitar a licença, e então envia o aceite', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, [VOICE]));
    render(<SystemPage />);

    const download = await screen.findByRole('button', { name: 'Baixar pt_BR-teste-medium' });
    expect(download).toBeDisabled();
    await userEvent.click(
      screen.getByRole('checkbox', { name: 'Li e aceito a licença (CC0) desta voz' }),
    );
    expect(download).toBeEnabled();
    await userEvent.click(download);

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/voices/pt_BR-teste-medium/actions/install',
        body: { accepted_license: true },
      });
    });
  });

  it('licença aparece com link seguro para a fonte', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, [VOICE]));
    render(<SystemPage />);

    const link = await screen.findByRole('link', { name: /CC0/ });
    expect(link).toHaveAttribute('href', 'https://example.test/licenca');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
  });

  it('no desktop, o atalho é criado pela ponte e confirmado na tela', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, []));
    const createShortcut = vi.fn(() => Promise.resolve('C:\\Desktop\\Auto-Channel.lnk'));
    (window as unknown as { autochannel: Bridge }).autochannel = {
      createShortcut,
      componentsState: () => Promise.resolve({ shortcut: false, autoStart: false }),
      setAutoStart: () => Promise.resolve(),
    };
    render(<SystemPage />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Criar atalho na área de trabalho' }),
    );

    expect(await screen.findByText('Atalho criado na área de trabalho.')).toBeInTheDocument();
    expect(createShortcut).toHaveBeenCalledTimes(1);
  });

  it('falha ao carregar as vozes mostra o alerta com tentar de novo', async () => {
    vi.stubGlobal('fetch', () => Promise.resolve(json({ detail: 'falha' }, 500)));
    render(<SystemPage />);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível carregar as vozes',
    );
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });

  it('falha ao baixar mostra o erro sem marcar a voz como em download', async () => {
    const failing = fakeBackend(calls, [VOICE]);
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const raw = input instanceof Request ? input.url : String(input);
      if (raw.includes('/actions/install')) {
        return Promise.resolve(json({ title: 'Falha', detail: 'sem espaço' }, 507));
      }
      return failing(input, init);
    });
    render(<SystemPage />);

    await userEvent.click(await screen.findByRole('checkbox', { name: /Li e aceito/ }));
    await userEvent.click(await screen.findByRole('button', { name: 'Baixar pt_BR-teste-medium' }));

    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.queryByText(/Baixando/)).toBeNull();
  });

  it('não tem violações de acessibilidade', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, [VOICE]));
    const { container } = render(<SystemPage />);
    await screen.findByRole('button', { name: 'Baixar pt_BR-teste-medium' });

    expect(await axe(container)).toHaveNoViolations();
  });

  it('ligar o início automático usa a ponte e confirma na tela', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, []));
    const setAutoStart = vi.fn(() => Promise.resolve());
    (window as unknown as { autochannel: Bridge }).autochannel = {
      createShortcut: () => Promise.resolve('C:\\Desktop\\Auto-Channel.lnk'),
      componentsState: () => Promise.resolve({ shortcut: true, autoStart: false }),
      setAutoStart,
    };
    render(<SystemPage />);

    await userEvent.click(await screen.findByRole('checkbox', { name: 'Iniciar com o Windows' }));

    expect(setAutoStart).toHaveBeenCalledWith(true);
    expect(await screen.findByText('O Auto-Channel vai abrir com o Windows.')).toBeInTheDocument();
  });

  it('remover uma voz instalada chama a API e confirma', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, [{ ...VOICE, installed: true }]));
    render(<SystemPage />);

    await userEvent.click(
      await screen.findByRole('button', { name: 'Remover pt_BR-teste-medium' }),
    );

    expect(await screen.findByText('Voz removida.')).toBeInTheDocument();
    expect(calls).toContainEqual({
      method: 'DELETE',
      path: '/api/v1/voices/pt_BR-teste-medium',
      body: null,
    });
  });
});

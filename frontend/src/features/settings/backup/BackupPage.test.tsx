import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { BackupPage } from './BackupPage';

const LIST = [
  {
    name: 'autochannel-20261119-100000.zip',
    size_bytes: 2 * 1024 * 1024,
    created_at: '2026-11-19T10:00:00Z',
  },
];

interface Call {
  method: string;
  path: string;
  body: string;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi(calls: Call[], listResponse: () => Response = () => json(LIST)): void {
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const rawBody = typeof init?.body === 'string' ? init.body : '';
    const body = input instanceof Request ? await input.clone().text() : rawBody;
    calls.push({ method, path: url.pathname, body });
    if (url.pathname === '/api/v1/system/backups') return listResponse();
    if (url.pathname === '/api/v1/system/backup') return json({ job_id: 'job-1' }, 202);
    return json({}, 404);
  });
}

function renderPage(pollMs?: number) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <BackupPage {...(pollMs === undefined ? {} : { pollMs })} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  delete (window as unknown as { autochannel?: unknown }).autochannel;
});

describe('BackupPage', () => {
  it('lista os backups existentes com nome e tamanho', async () => {
    stubApi([]);
    renderPage();
    expect(await screen.findByText('autochannel-20261119-100000.zip')).toBeInTheDocument();
    expect(screen.getByText('2,0 MB')).toBeInTheDocument();
  });

  it('ao falhar, mostra o motivo do problem+json e o que fazer', async () => {
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(urlOf(input), 'http://localhost');
      const method = (
        input instanceof Request ? input.method : (init?.method ?? 'GET')
      ).toUpperCase();
      if (method === 'POST') {
        return Promise.resolve(
          new Response(JSON.stringify({ title: 'Disco cheio', status: 507 }), {
            status: 507,
            headers: { 'content-type': 'application/problem+json' },
          }),
        );
      }
      return Promise.resolve(
        url.pathname === '/api/v1/system/backups' ? json(LIST) : json({}, 404),
      );
    });
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('autochannel-20261119-100000.zip');

    await user.click(screen.getByRole('button', { name: 'Criar backup agora' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Não foi possível criar o backup.');
    expect(alert).toHaveTextContent('Motivo: Disco cheio.');
    expect(alert).toHaveTextContent('veja o log');
  });

  it('sem o aplicativo desktop, a restauração fica desativada com aviso', async () => {
    stubApi([]);
    renderPage();
    const button = await screen.findByRole('button', { name: 'Restaurar de um arquivo…' });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription(
      'A restauração está disponível no aplicativo desktop.',
    );
    expect(screen.getByText('A restauração está disponível no aplicativo desktop.')).toBeVisible();
  });

  it('criar com o escopo completo envia scope "full"', async () => {
    const calls: Call[] = [];
    stubApi(calls);
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('autochannel-20261119-100000.zip');

    await user.click(screen.getByRole('radio', { name: /Completo/ }));
    await user.click(screen.getByRole('button', { name: 'Criar backup agora' }));

    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/api/v1/system/backup')).toBe(
        true,
      );
    });
    const post = calls.find((c) => c.method === 'POST');
    expect(JSON.parse(post?.body ?? '{}')).toEqual({ scope: 'full' });
    expect(await screen.findByRole('status')).toHaveTextContent('Backup enfileirado');
  });

  it('depois do 202, consulta a lista até o novo backup aparecer e avisa que terminou', async () => {
    const created = { posted: false };
    const NEW = {
      name: 'autochannel-20261119-110000-data.zip',
      size_bytes: 1024,
      created_at: '2026-11-19T11:00:00Z',
    };
    const calls: Call[] = [];
    stubApi(calls, () => json(created.posted ? [NEW, ...LIST] : LIST));
    const user = userEvent.setup();
    renderPage(30);
    await screen.findByText('autochannel-20261119-100000.zip');

    created.posted = true; // o job termina em segundo plano, depois da resposta 202
    await user.click(screen.getByRole('button', { name: 'Criar backup agora' }));

    expect(await screen.findByText(NEW.name)).toBeInTheDocument();
    expect(await screen.findByRole('status')).toHaveTextContent('Backup concluído');
  });

  it('mostra erro com ação quando a lista não carrega e tenta de novo', async () => {
    const state = { fail: true };
    stubApi([], () => (state.fail ? json({ title: 'erro' }, 500) : json(LIST)));
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível carregar a lista de backups',
    );
    state.fail = false;
    await user.click(screen.getByRole('button', { name: 'Tentar de novo' }));

    expect(await screen.findByText('autochannel-20261119-100000.zip')).toBeInTheDocument();
  });

  it('com a ponte do desktop, a restauração pede duas confirmações antes de agir', async () => {
    stubApi([]);
    const restoreBackup = vi.fn().mockResolvedValue({ ok: true });
    (window as unknown as { autochannel: unknown }).autochannel = { restoreBackup };
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole('button', { name: 'Restaurar de um arquivo…' }));
    await user.click(await screen.findByRole('button', { name: 'Continuar' }));
    expect(restoreBackup).not.toHaveBeenCalled();

    await user.type(await screen.findByRole('textbox'), 'RESTAURAR');
    await user.click(screen.getByRole('button', { name: 'Restaurar agora' }));

    await waitFor(() => {
      expect(restoreBackup).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Backup restaurado');
  });
});

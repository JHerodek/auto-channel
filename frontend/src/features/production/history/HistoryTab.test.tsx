import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import { urlOf } from '@/lib/text';

import { HistoryTab } from './HistoryTab';

const HISTORY = {
  items: [
    {
      at: '2026-11-20T10:00:00Z',
      kind: 'script',
      label: 'Roteiro v1',
      ref_id: 'v1',
      actor: 'system',
    },
    {
      at: '2026-11-21T10:00:00Z',
      kind: 'approval',
      label: 'Roteiro aprovado',
      ref_id: 'a1',
      actor: 'me',
    },
  ],
  next_cursor: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function installFetch(restored: string[], editorRestores: unknown[] = []) {
  const fake = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    if (method === 'POST' && url.endsWith('/scripts/1/actions/restore')) {
      restored.push(url);
      return json({ id: 'v3', version: 3 });
    }
    if (method === 'POST' && url.endsWith('/timeline/versions/1/actions/restore')) {
      const body = input instanceof Request ? input.clone().json() : Promise.resolve(null);
      return body.then((parsed: unknown) => {
        editorRestores.push(parsed);
        return json({ version: 3 });
      });
    }
    if (url.endsWith('/timeline')) return json({ version: 2 });
    if (url.endsWith('/history')) return json(HISTORY);
    if (url.endsWith('/timeline/versions')) {
      return json([
        { version: 1, is_current: false, created_at: '2026-11-22T10:00:00Z' },
        { version: 2, is_current: true, created_at: '2026-11-22T11:00:00Z' },
      ]);
    }
    if (url.endsWith('/scripts/compare')) {
      return json([
        {
          status: 'edited',
          before_position: 0,
          after_position: 0,
          words: [
            { op: 'equal', text: 'Narração' },
            { op: 'delete', text: '1.0' },
            { op: 'insert', text: '2.0' },
          ],
        },
        { status: 'added', before_position: null, after_position: 1, words: [] },
      ]);
    }
    if (url.endsWith('/scripts'))
      return json([
        { id: 'v1', version: 1, model: 'm', created_at: '2026-11-20T10:00:00Z' },
        { id: 'v2', version: 2, model: 'm', created_at: '2026-11-21T10:00:00Z' },
      ]);
    return json({ code: 'not_found' }, 404);
  });
  vi.stubGlobal('fetch', fake);
  return fake;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <HistoryTab projectId="p1" productionId="pr1" />
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('HistoryTab', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lista os eventos com tipo em texto', async () => {
    installFetch([]);
    renderTab();
    expect(await screen.findByText('Roteiro v1')).toBeInTheDocument();
    expect(within(screen.getByRole('list')).getByText('Aprovação')).toBeInTheDocument();
  });

  it('restaura uma versão de roteiro só depois de confirmar', async () => {
    const restored: string[] = [];
    installFetch(restored);
    renderTab();
    await userEvent.click(await screen.findByRole('button', { name: 'Restaurar' }));
    const dialog = await screen.findByRole('dialog');
    expect(restored).toEqual([]);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Restaurar' }));
    await waitFor(() => {
      expect(restored).toHaveLength(1);
    });
    expect(restored[0]).toMatch(/\/scripts\/1\/actions\/restore$/);
  });

  it('compara duas versões: o texto acrescentado vira <ins> e o removido vira <del>', async () => {
    installFetch([]);
    renderTab();
    const user = userEvent.setup();

    const [a, b] = await screen.findAllByRole('combobox', { name: /versão/i });
    if (!a || !b) throw new Error('seletores de versão não encontrados');
    await user.selectOptions(a, '1');
    await user.selectOptions(b, '2');

    const insertion = await screen.findByText('2.0', { selector: 'ins' });
    expect(insertion.tagName).toBe('INS');
    expect(screen.getByText('1.0', { selector: 'del' }).tagName).toBe('DEL');
    expect(screen.getByText('Acrescentada')).toBeInTheDocument();
  });

  it('mostra os logs de um render ao abrir o painel, com o nível em texto', async () => {
    const render = {
      items: [
        {
          at: '2026-11-22T10:00:00Z',
          kind: 'render',
          label: 'Render v1 · done',
          ref_id: 'r1',
          actor: 'sistema',
        },
      ],
      next_cursor: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), 'http://localhost').pathname;
        if (url.endsWith('/renders/r1/logs')) {
          return Promise.resolve(
            json([
              {
                at: '2026-11-22T10:00:01Z',
                level: 'warning',
                message: 'início do segmento',
                job_type: 'render.segment',
                job_status: 'succeeded',
              },
            ]),
          );
        }
        if (url.endsWith('/history')) return Promise.resolve(json(render));
        return Promise.resolve(json([]));
      }),
    );
    renderTab();
    const user = userEvent.setup();

    const toggle = await screen.findByRole('button', { name: /^Ver logs/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await user.click(toggle);

    expect(await screen.findByText('início do segmento')).toBeInTheDocument();
    expect(screen.getByText('aviso')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Ocultar logs/ })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });

  it('mostra um esqueleto enquanto o histórico carrega', () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise<Response>(() => undefined)),
    );
    renderTab();
    expect(screen.getByRole('status', { name: 'Carregando histórico…' })).toBeInTheDocument();
  });

  it('avisa com um toast quando a versão é restaurada', async () => {
    installFetch([]);
    renderTab();
    await userEvent.click(await screen.findByRole('button', { name: 'Restaurar' }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Restaurar' }));
    expect(await screen.findByText('Versão restaurada.')).toBeInTheDocument();
  });

  it('lista as versões do editor, a atual marcada em texto', async () => {
    installFetch([]);
    renderTab();
    const section = await screen.findByRole('region', { name: 'Versões do editor' });
    expect(within(section).getAllByRole('listitem')).toHaveLength(2);
    expect(within(section).getByText('Atual')).toBeInTheDocument();
    expect(within(section).getByText('Versão 2 da timeline')).toBeInTheDocument();
  });

  it('restaura uma versão do editor enviando o base_version atual, após confirmar', async () => {
    const editorRestores: unknown[] = [];
    installFetch([], editorRestores);
    renderTab();
    const button = await screen.findByRole('button', { name: 'Restaurar a versão 1 do editor' });
    // A versão atual não tem botão.
    expect(screen.queryByRole('button', { name: 'Restaurar a versão 2 do editor' })).toBeNull();
    await waitFor(() => {
      expect(button).toBeEnabled();
    });
    await userEvent.click(button);
    const dialog = await screen.findByRole('dialog');
    expect(editorRestores).toEqual([]);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Restaurar' }));
    expect(await screen.findByText('Versão do editor restaurada.')).toBeInTheDocument();
    expect(editorRestores).toEqual([{ base_version: 2 }]);
  });
});

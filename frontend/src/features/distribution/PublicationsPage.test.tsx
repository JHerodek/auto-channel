import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import PublicationsPage from './PublicationsPage';

interface Row {
  id: string;
  production_id: string;
  social_account_id: string;
  title: string;
  platform: string;
  format: string;
  status: string;
  scheduled_at: string | null;
  url: string;
  last_error: string;
  quota_units_used: number;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function row(overrides: Partial<Row> & Pick<Row, 'id' | 'title' | 'platform' | 'status'>): Row {
  return {
    production_id: 'pr1',
    social_account_id: 'acc1',
    format: 'long',
    scheduled_at: '2026-12-01T15:00:00Z',
    url: '',
    last_error: '',
    quota_units_used: 0,
    ...overrides,
  };
}

/** Servidor falso: filtra por plataforma e status como a API, e atualiza a linha em cancelar. */
function stubServer(rows: Row[]) {
  const posts: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const target = new URL(urlOf(input), 'http://localhost');
      const method = (
        input instanceof Request ? input.method : (init?.method ?? 'GET')
      ).toUpperCase();
      if (target.pathname === '/api/v1/projects') {
        return Promise.resolve(
          json({
            items: [{ id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' }],
            next_cursor: null,
          }),
        );
      }
      if (target.pathname === '/api/v1/projects/p1/platforms') {
        return Promise.resolve(json({ accounts: [], unavailable: [] }));
      }
      if (target.pathname === '/api/v1/projects/p1/publications' && method === 'GET') {
        const platform = target.searchParams.get('platform');
        const status = target.searchParams.get('status');
        const items = rows.filter(
          (item) =>
            (!platform || item.platform === platform) && (!status || item.status === status),
        );
        return Promise.resolve(json({ items, next_cursor: null }));
      }
      const cancel = /\/publications\/([^/]+)\/actions\/cancel$/.exec(target.pathname);
      if (cancel && method === 'POST') {
        posts.push(target.pathname);
        const found = rows.find((item) => item.id === cancel[1]);
        if (found) {
          found.status = 'failed';
          found.last_error = 'Cancelada pelo usuário.';
        }
        return Promise.resolve(json(found ?? { code: 'not_found' }, found ? 200 : 404));
      }
      return Promise.resolve(json({ code: 'not_found' }, 404));
    }),
  );
  return { posts };
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/p/:slug/distribution" element={<PublicationsPage />} />
          <Route path="/p/:slug/pipeline" element={<p>esteira</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const ROWS: Row[] = [
  row({
    id: 'a',
    title: 'Vídeo publicado',
    platform: 'youtube',
    status: 'uploaded',
    url: 'https://youtu.be/x',
  }),
  row({ id: 'b', title: 'Vídeo na fila', platform: 'tiktok', format: 'short', status: 'queued' }),
  row({
    id: 'c',
    title: 'Vídeo com falha',
    platform: 'tiktok',
    format: 'reel',
    status: 'failed',
    last_error: 'Conta desconectada.',
  }),
];

/** A tabela só existe depois que a consulta responde: espera por ela. */
function tableEl(): Promise<HTMLElement> {
  return screen.findByRole('table', { name: 'Lista de publicações' });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('PublicationsPage', () => {
  it('filtra por plataforma: com platform=tiktok só aparecem publicações do TikTok', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution?platform=tiktok');

    const inTable = within(await tableEl());
    expect(await inTable.findByText('Vídeo na fila')).toBeInTheDocument();
    expect(inTable.getByText('Vídeo com falha')).toBeInTheDocument();
    expect(inTable.queryByText('Vídeo publicado')).not.toBeInTheDocument();
  });

  it('mostra o motivo guardado quando a publicação falhou', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution');

    const failed = await within(await tableEl()).findByText('Vídeo com falha');
    const line = failed.closest('tr');
    expect(line).not.toBeNull();
    expect(within(line as HTMLElement).getByText('Conta desconectada.')).toBeInTheDocument();
  });

  it('cancelar pede confirmação, chama o endpoint e atualiza a linha', async () => {
    const user = userEvent.setup();
    const server = stubServer(ROWS);
    renderAt('/p/canal/distribution');

    const line = (await within(await tableEl()).findByText('Vídeo na fila')).closest(
      'tr',
    ) as HTMLElement;
    await user.click(within(line).getByRole('button', { name: 'Cancelar' }));
    await user.click(await screen.findByRole('button', { name: 'Cancelar publicação' }));

    await waitFor(() => {
      expect(server.posts).toEqual(['/api/v1/projects/p1/publications/b/actions/cancel']);
    });
    expect(await within(await tableEl()).findByText('Cancelada pelo usuário.')).toBeInTheDocument();
  });

  it('desabilita cancelar e tentar de novo numa publicação já publicada, com o motivo', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution');

    const line = (await within(await tableEl()).findByText('Vídeo publicado')).closest(
      'tr',
    ) as HTMLElement;
    expect(within(line).getByRole('button', { name: 'Cancelar' })).toBeDisabled();
    expect(within(line).getByRole('button', { name: 'Tentar de novo' })).toBeDisabled();
    expect(
      within(line).getByText(
        'Só dá para cancelar aqui antes do envio. Se a publicação já está agendada na rede, cancele pelo painel da própria rede.',
      ),
    ).toBeInTheDocument();
  });
});

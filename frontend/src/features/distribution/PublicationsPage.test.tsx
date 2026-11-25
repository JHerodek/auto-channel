import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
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
function stubServer(rows: Row[], unavailable: { platform: string; reason: string }[] = []) {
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
        return Promise.resolve(json({ accounts: [], unavailable: unavailable }));
      }
      if (target.pathname === '/api/v1/projects/p1/publications' && method === 'GET') {
        const platform = target.searchParams.get('platform');
        const status = target.searchParams.get('status');
        const items = rows.filter(
          (item) =>
            (!platform || item.platform === platform) && (!status || item.status === status),
        );
        const start = Number(target.searchParams.get('cursor') ?? 0);
        const size = Number(target.searchParams.get('limit') ?? 50);
        const page = items.slice(start, start + size);
        const next = start + size < items.length ? String(start + size) : null;
        return Promise.resolve(json({ items: page, next_cursor: next }));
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
      <ToastProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/p/:slug/distribution" element={<PublicationsPage />} />
            <Route path="/p/:slug/pipeline" element={<p>esteira</p>} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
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
  it('deriva as opções de rede e de status do schema, com rótulos em português', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution');
    await tableEl();

    const platform = screen.getByRole('combobox', { name: 'Plataforma' });
    expect(
      within(platform)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Todas', 'YouTube', 'TikTok', 'Instagram', 'Facebook', 'X']);
    const status = screen.getByRole('combobox', { name: 'Status' });
    expect(
      within(status)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual([
      'Todas',
      'Na fila',
      'Enviando',
      'Agendada na plataforma',
      'Privada até a auditoria',
      'Publicada',
      'Falhou',
    ]);
  });

  it('ignora um filtro da URL que não é valor do schema', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution?platform=myspace');

    const inTable = within(await tableEl());
    expect(await inTable.findByText('Vídeo publicado')).toBeInTheDocument();
    expect(inTable.getByText('Vídeo na fila')).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade', async () => {
    stubServer(ROWS);
    const { container } = renderAt('/p/canal/distribution');
    await within(await tableEl()).findByText('Vídeo publicado');

    expect(await axe(container)).toHaveNoViolations();
  });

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

  it('pagina: com 120 publicações o último item fica alcançável por "Carregar mais"', async () => {
    const user = userEvent.setup();
    const many = Array.from({ length: 120 }, (_, index) =>
      row({
        id: `r${String(index)}`,
        title: `Item ${String(index)}`,
        platform: 'youtube',
        status: 'uploaded',
      }),
    );
    stubServer(many);
    renderAt('/p/canal/distribution');

    const inTable = within(await tableEl());
    expect(await inTable.findByText('Item 0')).toBeInTheDocument();
    expect(inTable.queryByText('Item 119')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));
    expect(await within(await tableEl()).findByText('Item 119')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('mostra o esqueleto enquanto carrega a lista', async () => {
    stubServer(ROWS);
    renderAt('/p/canal/distribution');
    expect(await screen.findByRole('status', { name: 'Carregando publicações' })).toBeVisible();
    await tableEl();
  });

  it('sem resultado com filtro, mostra texto próprio e "Limpar filtros" volta à lista', async () => {
    const user = userEvent.setup();
    stubServer(ROWS);
    renderAt('/p/canal/distribution?platform=x');

    expect(await screen.findByText('Nenhuma publicação com esses filtros')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Limpar filtros' }));
    expect(await within(await tableEl()).findByText('Vídeo publicado')).toBeInTheDocument();
  });

  it('mostra o motivo de uma rede indisponível', async () => {
    stubServer(ROWS, [{ platform: 'x', reason: 'o adaptador de x não está ativo' }]);
    renderAt('/p/canal/distribution');
    expect(await screen.findByText('o adaptador de x não está ativo')).toBeInTheDocument();
  });

  it('avisa com um toast de sucesso ao cancelar', async () => {
    const user = userEvent.setup();
    stubServer([row({ id: 'q', title: 'Vídeo na fila', platform: 'tiktok', status: 'queued' })]);
    renderAt('/p/canal/distribution');

    const line = (await within(await tableEl()).findByText('Vídeo na fila')).closest(
      'tr',
    ) as HTMLElement;
    await user.click(within(line).getByRole('button', { name: 'Cancelar' }));
    await user.click(await screen.findByRole('button', { name: 'Cancelar publicação' }));
    expect(await screen.findByText('Publicação cancelada.')).toBeInTheDocument();
  });
});

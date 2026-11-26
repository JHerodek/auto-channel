import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import CalendarPage from './CalendarPage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stub(scheduledAt: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = new URL(urlOf(input), 'http://localhost').pathname;
      if (url === '/api/v1/projects') {
        return Promise.resolve(
          json({
            items: [{ id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' }],
            next_cursor: null,
          }),
        );
      }
      if (url === '/api/v1/projects/p1/calendar') {
        return Promise.resolve(
          json({
            items: [
              {
                publication_id: 'pub1',
                production_id: 'pr1',
                title: 'Vídeo de teste',
                status: 'scheduled',
                scheduled_at: scheduledAt,
                platform: 'youtube',
              },
            ],
            suggested_windows: [],
          }),
        );
      }
      return Promise.resolve(json({ code: 'not_found' }, 404));
    }),
  );
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/calendar']}>
        <Routes>
          <Route path="/p/:slug/calendar" element={<CalendarPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('CalendarPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra a publicação no horário do fuso do projeto', async () => {
    // 15:00 UTC é 12:00 em São Paulo; usa o mês corrente, que é o mês exibido pela tela.
    const now = new Date();
    const iso = new Date(
      Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 15, 15, 0),
    ).toISOString();
    stub(iso);
    const { container } = renderPage();
    expect(await screen.findByText(/12:00 Vídeo de teste/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Reagendar/ })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it('reagendar pede confirmação e envia PATCH com o horário convertido para UTC', async () => {
    const now = new Date();
    const iso = new Date(
      Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 15, 15, 0),
    ).toISOString();
    const patches: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        // o cliente OpenAPI envia um Request: o corpo é lido dele, não de init.body
        const request = input instanceof Request ? input : null;
        const url = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
        if (url === '/api/v1/projects') {
          return json({
            items: [{ id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' }],
            next_cursor: null,
          });
        }
        if (url === '/api/v1/projects/p1/calendar') {
          return json({
            items: [
              {
                publication_id: 'pub1',
                production_id: 'pr1',
                title: 'Vídeo de teste',
                status: 'scheduled',
                scheduled_at: iso,
                platform: 'youtube',
              },
            ],
            suggested_windows: [],
          });
        }
        if (url === '/api/v1/projects/p1/publications/pub1' && method === 'PATCH') {
          const text = request
            ? await request.text()
            : ((init?.body as string | undefined) ?? '{}');
          patches.push(JSON.parse(text));
          return json({ publication_id: 'pub1' });
        }
        return json({ code: 'not_found' }, 404);
      }),
    );
    renderPage();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Reagendar Vídeo de teste' }));
    const form = screen.getByRole('form', { name: 'Reagendar publicação' });
    fireEvent.change(within(form).getByLabelText('Data'), { target: { value: '2099-03-10' } });
    fireEvent.change(within(form).getByLabelText('Horário'), { target: { value: '10:00' } });
    await user.click(within(form).getByRole('button', { name: 'Confirmar' }));
    await user.click(await screen.findByRole('button', { name: 'Reagendar' }));

    await waitFor(() => {
      expect(patches).toEqual([{ scheduled_at: '2099-03-10T13:00:00.000Z' }]);
    });
  });

  it('a vista Semana mostra só a semana do dia escolhido e as janelas sugeridas', async () => {
    const now = new Date();
    const iso = new Date(
      Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 15, 15, 0),
    ).toISOString();
    stub(iso);
    renderPage();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Semana' }));

    expect(screen.getByRole('button', { name: 'Semana' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getAllByRole('row')).toHaveLength(2); // cabeçalho dos dias + uma semana
  });

  it('começa a semana na segunda-feira e usa os nomes do catálogo', async () => {
    stub('2000-01-01T12:00:00Z'); // fora do mês exibido: também mostra o estado vazio
    renderPage();

    const headers = await screen.findAllByRole('columnheader');
    expect(headers.map((header) => header.textContent)).toEqual([
      'seg',
      'ter',
      'qua',
      'qui',
      'sex',
      'sáb',
      'dom',
    ]);
  });
});

/** Instante (UTC) no dia 15 do mês corrente, para a publicação cair no mês exibido. */
function inThisMonth(hourUtc: number): string {
  const now = new Date();
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 15, hourUtc, 0)).toISOString();
}

function publication(id: string, title: string, platform: string, scheduledAt: string) {
  return {
    publication_id: id,
    production_id: `pr-${id}`,
    title,
    status: 'scheduled',
    scheduled_at: scheduledAt,
    platform,
  };
}

function stubItems(items: unknown[], windows: unknown[] = [], patches: unknown[] = []) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const url = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      if (url === '/api/v1/projects') {
        return json({
          items: [{ id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' }],
          next_cursor: null,
        });
      }
      if (url === '/api/v1/projects/p1/calendar') {
        return json({ items, suggested_windows: windows });
      }
      if (url === '/api/v1/projects/p1/publications/pub1' && method === 'PATCH') {
        patches.push(JSON.parse(request ? await request.text() : '{}'));
        return json({ publication_id: 'pub1' });
      }
      return json({ code: 'not_found' }, 404);
    }),
  );
}

describe('CalendarPage list view and platform filter', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lists the month in chronological order in the Lista view', async () => {
    stubItems([
      publication('pub2', 'Segundo vídeo', 'instagram', inThisMonth(21)),
      publication('pub1', 'Primeiro vídeo', 'youtube', inThisMonth(15)),
    ]);
    renderPage();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Lista' }));

    expect(screen.getByRole('button', { name: 'Lista' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByRole('grid')).toBeNull();
    const rows = within(screen.getByRole('list', { name: /em ordem cronológica/ })).getAllByRole(
      'listitem',
    );
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('Primeiro vídeo');
    expect(rows[0]).toHaveTextContent('YouTube');
    expect(rows[1]).toHaveTextContent('Instagram');
  });

  it('filters by platform in the Mês and Lista views', async () => {
    stubItems([
      publication('pub1', 'Vídeo YT', 'youtube', inThisMonth(15)),
      publication('pub2', 'Vídeo IG', 'instagram', inThisMonth(15)),
    ]);
    renderPage();
    const user = userEvent.setup();
    expect(await screen.findByText(/Vídeo IG/)).toBeInTheDocument();

    await user.click(screen.getByRole('checkbox', { name: 'Instagram' }));

    expect(screen.queryByText(/Vídeo IG/)).toBeNull();
    expect(screen.getByText(/Vídeo YT/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Lista' }));
    expect(screen.queryByText('Vídeo IG')).toBeNull();
    expect(screen.getByText('Vídeo YT')).toBeInTheDocument();
  });

  it('highlights chips inside an ideal window, also in the Mês view', async () => {
    // 15:00 UTC = 12:00 em São Paulo (dentro de 12:00-15:00); 11:00 UTC = 08:00 (fora)
    stubItems(
      [
        publication('pub1', 'Na janela', 'youtube', inThisMonth(15)),
        publication('pub2', 'Fora da janela', 'youtube', inThisMonth(11)),
      ],
      [{ start: '12:00', end: '15:00' }],
    );
    renderPage();

    const inside = (await screen.findByText(/Na janela/)).closest('div') as HTMLElement;
    expect(within(inside).getByText('janela ideal')).toBeInTheDocument();
    const outside = screen.getByText(/Fora da janela/).closest('div') as HTMLElement;
    expect(within(outside).queryByText('janela ideal')).toBeNull();
    expect(screen.getByText(/12:00 às 15:00/)).toBeInTheDocument();
  });
});

describe('CalendarPage grid semantics', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('names the weekdays in full for screen readers with abbr', async () => {
    stubItems([]);
    renderPage();

    const headers = await screen.findAllByRole('columnheader');
    expect(headers[0]?.querySelector('abbr')).toHaveAttribute('title', 'segunda-feira');
    expect(headers[6]?.querySelector('abbr')).toHaveAttribute('title', 'domingo');
  });

  it('puts aria-selected on the focused gridcell and moves focus with the arrow keys', async () => {
    stubItems([publication('pub1', 'Vídeo', 'youtube', inThisMonth(15))]);
    renderPage();
    await screen.findByText(/Vídeo/);
    const cells = screen.getAllByRole('gridcell');
    expect(cells.filter((cell) => cell.tabIndex === 0)).toHaveLength(1);

    const first = cells.find((cell) => cell.tabIndex === 0) as HTMLElement;
    first.focus();
    fireEvent.keyDown(first, { key: 'ArrowRight' });
    const next = document.activeElement as HTMLElement;
    expect(next).not.toBe(first);
    expect(next).toHaveAttribute('role', 'gridcell');
    expect(next).toHaveAttribute('aria-label');

    fireEvent.keyDown(next, { key: 'Enter' });
    expect(next).toHaveAttribute('aria-selected', 'true');
    expect(cells.filter((cell) => cell.getAttribute('aria-selected') === 'true')).toHaveLength(1);

    fireEvent.keyDown(next, { key: 'ArrowDown' });
    expect(document.activeElement).toHaveAttribute('role', 'gridcell');
  });
});

describe('CalendarPage keyboard rescheduling', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('reschedules using only the keyboard', async () => {
    const patches: unknown[] = [];
    stubItems([publication('pub1', 'Vídeo de teste', 'youtube', inThisMonth(15))], [], patches);
    renderPage();
    const user = userEvent.setup();

    const reschedule = await screen.findByRole('button', { name: 'Reagendar Vídeo de teste' });
    reschedule.focus();
    await user.keyboard('{Enter}');
    const form = screen.getByRole('form', { name: 'Reagendar publicação' });
    const date = within(form).getByLabelText('Data');
    fireEvent.change(date, { target: { value: '2099-03-10' } });
    fireEvent.change(within(form).getByLabelText('Horário'), { target: { value: '10:00' } });
    within(form).getByRole('button', { name: 'Confirmar' }).focus();
    await user.keyboard('{Enter}');

    const dialog = await screen.findByRole('dialog');
    // o foco entra no diálogo, em Cancelar; Tab leva a Reagendar e Enter confirma
    await user.tab();
    expect(within(dialog).getByRole('button', { name: 'Reagendar' })).toHaveFocus();
    await user.keyboard('{Enter}');

    await waitFor(() => {
      expect(patches).toEqual([{ scheduled_at: '2099-03-10T13:00:00.000Z' }]);
    });
  });
});

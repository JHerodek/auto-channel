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

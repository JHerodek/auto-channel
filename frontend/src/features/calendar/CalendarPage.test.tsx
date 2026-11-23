import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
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
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react';
import { axe } from 'jest-axe';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { formatSlot } from '@/lib/format';

import PostingTimesTab, { cellLabel } from './PostingTimesTab';

const PATH = '/api/v1/projects/p1/strategy/posting-times';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Grade 7x24 em que cada célula vem de `cell(dia, hora)`. */
function grid(cell: (day: number, hour: number) => number | null): (number | null)[][] {
  return Array.from({ length: 7 }, (_, day) =>
    Array.from({ length: 24 }, (_unused, hour) => cell(day, hour)),
  );
}

/** Só quinta 19h (dia 3, hora 19) tem dado: 2 posts, média 240, pico da matriz. */
const isThursdayEvening = (day: number, hour: number) => day === 3 && hour === 19;

function payload() {
  const matrix = grid((day, hour) => (isThursdayEvening(day, hour) ? 1 : null));
  const meanViews = grid((day, hour) => (isThursdayEvening(day, hour) ? 240 : null));
  const counts = grid((day, hour) => (isThursdayEvening(day, hour) ? 2 : 0));
  return {
    matrix,
    mean_views: meanViews,
    counts,
    suggestions: [
      {
        starts_at: '2026-11-26T22:00:00Z',
        local_time: '2026-11-26T19:00',
        weekday: 3,
        hour: 19,
        source: 'own_data',
      },
    ],
    sample_size: 8,
    source: 'own_data',
  };
}

function stub(response: () => Response) {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    if (path === PATH) return Promise.resolve(response());
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <PostingTimesTab projectId="p1" timeZone="America/Sao_Paulo" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('PostingTimesTab', () => {
  it('mostra o texto "sem dados" nas células vazias e o valor nas preenchidas', async () => {
    stub(() => json(payload()));
    const { container } = renderTab();

    expect(
      await screen.findByRole('button', { name: 'quinta 19h: 240 views em média' }),
    ).toBeInTheDocument();
    expect(screen.getAllByText('sem dados').length).toBe(7 * 24 - 1);
    expect(
      container.querySelectorAll('button[title="quinta 19h: 240 views em média"]'),
    ).toHaveLength(1);
  });

  it('mostra legenda da escala, horas com "h" e o valor da célula focada', async () => {
    stub(() => json(payload()));
    renderTab();
    const cell = await screen.findByRole('button', { name: 'quinta 19h: 240 views em média' });

    expect(screen.getByText(/menos views \(/)).toBeInTheDocument();
    expect(screen.getByText(/mais views \(/)).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: '19h' })).toBeInTheDocument();
    act(() => {
      cell.focus();
    });
    expect(
      screen.getByText('quinta 19h: 240 views em média', { selector: 'p' }),
    ).toBeInTheDocument();
  });

  it('erro de carga tem "Tentar de novo"', async () => {
    stub(() => json({ title: 'Falhou', status: 500, code: 'x' }, 500));
    renderTab();
    expect(await screen.findByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });

  it('lista as sugestões no fuso do projeto e diz de onde vêm', async () => {
    stub(() => json(payload()));
    renderTab();

    expect(await screen.findByText('Baseado em 8 vídeos')).toBeInTheDocument();
    expect(screen.getByText(/quinta-feira, 26\/11, 19:00/)).toBeInTheDocument();
  });

  it('mostra erro em role=alert quando a API falha', async () => {
    stub(() => json({ title: 'Falhou', status: 500, code: 'x' }, 500));
    renderTab();

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível carregar os horários.',
    );
  });

  it('não tem violações de acessibilidade', async () => {
    stub(() => json(payload()));
    const { container } = renderTab();
    await screen.findByRole('button', { name: 'quinta 19h: 240 views em média' });

    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('rótulos', () => {
  it('monta o texto da célula com dia, hora e média arredondada', () => {
    expect(cellLabel(1, 12, 120.4)).toBe('terça 12h: 120 views em média');
  });

  it('formata a sugestão no fuso informado', () => {
    // 23:30 UTC de terça (24/11) é 20:30 em São Paulo.
    expect(formatSlot('2026-11-24T23:30:00Z', 'America/Sao_Paulo')).toMatch(/20:30/);
  });
});

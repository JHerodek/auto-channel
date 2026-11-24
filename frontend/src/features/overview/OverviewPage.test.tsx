import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import OverviewPage from './OverviewPage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function project(id: string, slug: string, name: string, accent: string | null = null) {
  return {
    project: { id, slug, name, accent_color: accent },
    productions_by_status: {},
    pending_approvals: 0,
    spent_month_usd: 0,
    budget_pct: null,
    views_28d: 0,
  };
}

/** EventSource falso: `emit` entrega um evento SSE com `data` em JSON. */
class FakeEventSource {
  static instances: FakeEventSource[] = [];
  private listeners = new Map<string, (event: MessageEvent) => void>();
  readyState = 1;
  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(name: string, fn: (event: MessageEvent) => void) {
    this.listeners.set(name, fn);
  }
  removeEventListener(name: string) {
    this.listeners.delete(name);
  }
  close() {
    this.readyState = 2;
  }
  listens(name: string) {
    return this.listeners.has(name);
  }
  emit(name: string, data: unknown) {
    this.listeners.get(name)?.({ data: JSON.stringify(data) } as MessageEvent);
  }
}

/** fetch falso: visão geral com os cartões dados; o resto (checklist) responde vazio. */
function stubOverview(cards: unknown[], overrides: Record<string, unknown> = {}) {
  const body = {
    projects: cards,
    quota: { youtube_used: 1600, youtube_limit: 10000, next_reset_at: '2026-11-25T08:00:00Z' },
    disk: { total_bytes: 0, quota_bytes: 21474836480, percent: 0, state: 'ok' },
    alerts: [],
    ...overrides,
  };
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    if (path === '/api/v1/overview') return json(body);
    if (path === '/api/v1/projects') return json({ items: [], next_cursor: null });
    return json({ code: 'test.unexpected', title: path }, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

/** Quantas vezes a visão geral foi buscada (cada evento que a invalida gera uma busca nova). */
function overviewFetches(fetchMock: ReturnType<typeof stubOverview>): number {
  return fetchMock.mock.calls.filter(
    ([input]) => new URL(urlOf(input), 'http://localhost').pathname === '/api/v1/overview',
  ).length;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <OverviewPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  FakeEventSource.instances = [];
});

describe('OverviewPage', () => {
  it('links each project card to its pipeline', async () => {
    stubOverview([
      project('p1', 'canal-sono', 'Canal do sono', '#3b82f6'),
      project('p2', 'canal-foco', 'Canal do foco'),
    ]);
    renderPage();

    const link = await screen.findByRole('link', { name: 'Canal do sono' });
    expect(link).toHaveAttribute('href', '/p/canal-sono/pipeline');
    expect(screen.getByRole('link', { name: 'Canal do foco' })).toHaveAttribute(
      'href',
      '/p/canal-foco/pipeline',
    );
  });

  it('shows the global quota and disk indicators', async () => {
    stubOverview([project('p1', 'canal-sono', 'Canal do sono')]);
    renderPage();

    expect(await screen.findByText('1.600 / 10.000')).toBeInTheDocument();
    expect(screen.getByText('Cota do YouTube hoje')).toBeInTheDocument();
    expect(screen.getByText('Disco')).toBeInTheDocument();
  });

  it('says there are no channels yet when the list is empty', async () => {
    stubOverview([]);
    renderPage();

    expect(
      await screen.findByText('Nenhum canal ainda. Crie o primeiro em Primeiros passos.'),
    ).toBeInTheDocument();
  });

  it('adds a dead job to the activity feed when job.updated arrives', async () => {
    vi.stubGlobal('EventSource', FakeEventSource);
    stubOverview([project('p1', 'canal-sono', 'Canal do sono')]);
    renderPage();

    expect(
      await screen.findByText('Nada por enquanto. Jobs concluídos e falhas aparecem aqui.'),
    ).toBeInTheDocument();
    // A tela tem outra fonte SSE (checklist); a da visão geral é a que escuta job.updated.
    const source = FakeEventSource.instances.find((item) => item.listens('job.updated'));
    if (!source) throw new Error('EventSource não aberto');
    act(() => {
      source.emit('job.updated', {
        job_id: 'j1',
        type: 'render.segment',
        status: 'dead',
        progress: null,
        project_id: 'p1',
      });
    });

    expect(await screen.findByText('Esgotou as tentativas: render.segment')).toBeInTheDocument();
  });

  it.each(['quota.exhausted', 'storage.alert', 'analytics.updated'])(
    'refreshes the overview when %s arrives',
    async (event) => {
      vi.stubGlobal('EventSource', FakeEventSource);
      const fetchMock = stubOverview([project('p1', 'canal-sono', 'Canal do sono')]);
      renderPage();
      await screen.findByRole('link', { name: 'Canal do sono' });
      const before = overviewFetches(fetchMock);

      const source = FakeEventSource.instances.find((item) => item.listens(event));
      act(() => {
        source?.emit(event, {});
      });

      await waitFor(() => {
        expect(overviewFetches(fetchMock)).toBeGreaterThan(before);
      });
    },
  );
});

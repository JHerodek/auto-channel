import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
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

/** fetch falso: lista de projetos; o resto (checklist) responde vazio. */
function stubProjects(items: unknown[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects') return json({ items, next_cursor: null });
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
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
});

describe('OverviewPage', () => {
  it('links each channel to its pipeline', async () => {
    stubProjects([
      { id: 'p1', slug: 'canal-sono', name: 'Canal do sono' },
      { id: 'p2', slug: 'canal-foco', name: 'Canal do foco' },
    ]);
    renderPage();

    const link = await screen.findByRole('link', { name: 'Canal do sono' });
    expect(link).toHaveAttribute('href', '/p/canal-sono/pipeline');
    expect(screen.getByRole('link', { name: 'Canal do foco' })).toHaveAttribute(
      'href',
      '/p/canal-foco/pipeline',
    );
  });

  it('says there are no channels yet when the list is empty', async () => {
    stubProjects([]);
    renderPage();

    expect(
      await screen.findByText('Nenhum canal ainda. Crie o primeiro em Primeiros passos.'),
    ).toBeInTheDocument();
  });
});

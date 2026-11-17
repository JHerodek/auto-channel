import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ProjectSettingsPage from '@/features/projects/ProjectSettingsPage';

const project = { id: 'p1', name: 'Canal Um', slug: 'canal-um', niche: 'tech', accent_color: null };

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function setup(section: string, patches: unknown[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(String(input));
      const url = new URL(request.url).pathname;
      if (url === '/api/v1/projects') return json({ items: [project], next_cursor: null });
      if (request.method === 'PATCH') {
        patches.push(JSON.parse(await request.clone().text()) as unknown);
        return json(project);
      }
      return json({ namespace: 'ai', values: { model: 'm' }, origins: { model: 'global' } });
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/p/canal-um/settings/${section}`]}>
        <Routes>
          <Route
            path="/p/:slug/settings/:section"
            element={<ProjectSettingsPage section={section} />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('ProjectSettingsPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('salva o nome e o nicho com PATCH no projeto', async () => {
    const patches: unknown[] = [];
    setup('general', patches);

    fireEvent.change(await screen.findByDisplayValue('Canal Um'), {
      target: { value: 'Canal Dois' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(patches).toEqual([{ name: 'Canal Dois', niche: 'tech' }]);
    });
  });

  it('uma seção de namespace mostra o formulário herdável', async () => {
    setup('ai', []);

    expect(await screen.findByText('Herdado do global')).toBeInTheDocument();
  });
});

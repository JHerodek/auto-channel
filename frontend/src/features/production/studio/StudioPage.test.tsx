import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { axe } from 'jest-axe';
import { afterEach, describe, expect, it, vi } from 'vitest';

import StudioPage from './StudioPage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const PRODUCTION = {
  id: 'prod1',
  project_id: 'p1',
  working_title: 'Sono profundo',
  status: 'REVIEW',
  allowed_actions: ['schedule', 'export', 'archive'],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi() {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    return Promise.resolve(route(path));
  });
}

function route(path: string): Response {
  if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
  if (path === '/api/v1/projects/p1/productions/prod1') return json(PRODUCTION);
  if (path.endsWith('/script')) return json({ code: 'script.not_found' }, 404);
  if (path.endsWith('/scripts')) return json([]);
  if (path.endsWith('/storyboard')) return json([]);
  if (path.endsWith('/render')) return json({ status: 'none' });
  return json({ code: 'not_found' }, 404);
}
function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.search}</output>;
}

function renderStudio(entry: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route
            path="/p/:slug/production/:productionId"
            element={
              <>
                <StudioPage />
                <LocationProbe />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('StudioPage', () => {
  it('moves the active tab into the URL and keeps it after a reload', async () => {
    stubApi();
    const first = renderStudio('/p/canal/production/prod1');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('tab', { name: 'Narração' }));
    expect(screen.getByTestId('location')).toHaveTextContent('?tab=voice');
    expect(screen.getByRole('tab', { name: 'Narração' })).toHaveAttribute('aria-selected', 'true');
    first.unmount();

    renderStudio('/p/canal/production/prod1?tab=voice');
    expect(await screen.findByRole('tab', { name: 'Narração' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
  });

  it('keeps schedule and export out of the header (they have their own confirmed panel)', async () => {
    stubApi();
    renderStudio('/p/canal/production/prod1');

    const header = (await screen.findByRole('heading', { name: 'Sono profundo' })).closest(
      'header',
    );
    expect(header).not.toBeNull();
    const buttons = within(header as HTMLElement).getAllByRole('button');
    const names = buttons.map((button) => button.textContent);
    expect(names).toEqual(['Arquivar']);
  });

  it('renders the history tab instead of the placeholder', async () => {
    stubApi();
    renderStudio('/p/canal/production/prod1?tab=history');

    expect(
      await screen.findByText(/Histórico da produção|Não foi possível carregar o histórico/),
    ).toBeInTheDocument();
  });

  it('has no accessibility violations on the voice tab', async () => {
    stubApi();
    const { container } = renderStudio('/p/canal/production/prod1?tab=voice');

    await screen.findByRole('heading', { name: 'Sono profundo' });
    expect(await screen.findByText('Aguardando render')).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});

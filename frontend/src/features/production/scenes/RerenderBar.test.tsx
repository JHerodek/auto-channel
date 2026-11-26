import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { RerenderBar } from './RerenderBar';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function renderBar() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RerenderBar projectId="p1" productionId="pr1" changedCount={2} anchorSceneId="s1" />
    </QueryClientProvider>,
  );
}

/** fetch falso: plano com `toRender` segmentos; o POST responde `rerenderStatus`. */
function stubApi(toRender: number, rerenderStatus: number) {
  const posts: string[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (path.endsWith('/render-plan'))
        return json({ total: 12, to_render: toRender, cached: 11 });
      if (path.endsWith('/actions/rerender') && method === 'POST') {
        posts.push(path);
        return rerenderStatus === 202
          ? json({ job_id: 'j9' }, 202)
          : json(
              { code: 'render.failed', title: 'Falhou', status: rerenderStatus },
              rerenderStatus,
            );
      }
      if (path === '/api/v1/jobs/j9') {
        return json({ id: 'j9', status: 'running', progress: 0.1, progress_message: null });
      }
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return posts;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RerenderBar', () => {
  it('shows the estimate and starts the re-render job', async () => {
    const posts = stubApi(3, 202);
    renderBar();
    const user = userEvent.setup();

    expect(
      await screen.findByText('2 cenas alteradas · re-render de 3 de 12 segmentos'),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Re-renderizar' }));

    await waitFor(() => {
      expect(posts).toHaveLength(1);
    });
    expect(posts[0]).toBe('/api/v1/projects/p1/productions/pr1/scenes/s1/actions/rerender');
    expect(await screen.findByRole('button', { name: 'Re-renderizar' })).toBeDisabled();
  });

  it('disables the button when nothing needs rendering', async () => {
    stubApi(0, 202);
    renderBar();

    const button = await screen.findByRole('button', { name: 'Nada a re-renderizar' });
    expect(button).toBeDisabled();
  });

  it('shows an alert when the re-render cannot start', async () => {
    stubApi(1, 409);
    renderBar();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Re-renderizar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível iniciar o re-render.',
    );
  });
});

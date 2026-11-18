import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { StoryboardPanel } from './StoryboardPanel';

const BASE = '/api/v1/projects/p1/productions/pr1';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('StoryboardPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('aprovar o storyboard atualiza a consulta da produção (o Estúdio muda de estado)', async () => {
    const scene = {
      scene_id: 's1',
      position: 0,
      caption: 'Legenda 1',
      audio_url: null,
      clip: null,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn((request: Request) => {
        const path = new URL(request.url).pathname;
        if (request.method === 'GET' && path === `${BASE}/storyboard`)
          return Promise.resolve(json([scene]));
        if (request.method === 'POST' && path === `${BASE}/actions/approve-storyboard`)
          return Promise.resolve(json({ id: 'pr1', status: 'PRODUCING' }));
        return Promise.resolve(json({ code: 'test.unexpected', title: path }, 404));
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    render(
      <QueryClientProvider client={client}>
        <StoryboardPanel projectId="p1" productionId="pr1" gateRequired />
      </QueryClientProvider>,
    );

    const approve = await screen.findByRole('button', { name: 'Aprovar storyboard' });
    await waitFor(() => {
      expect(approve).toBeEnabled();
    });
    await userEvent.click(approve);

    await waitFor(() => {
      expect(invalidate).toHaveBeenCalledWith({
        queryKey: ['get', '/api/v1/projects/{project_id}/productions/{production_id}'],
      });
    });
  });
});

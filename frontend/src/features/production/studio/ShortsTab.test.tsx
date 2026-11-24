import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { ShortsTab } from './ShortsTab';

const SHORTS = '/api/v1/projects/p1/productions/pr1/shorts';

interface Calls {
  method: string;
  path: string;
  body: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi(state: unknown): Calls[] {
  const calls: Calls[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (method !== 'GET') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        calls.push({ method, path, body: text === '' ? null : (JSON.parse(text) as unknown) });
        return json({ job_id: 'j1' }, 202);
      }
      if (path === SHORTS) return json(state);
      return json({ code: 'test.unexpected', title: path }, 404);
    }),
  );
  return calls;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ShortsTab projectId="p1" productionId="pr1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

const EMPTY = { can_generate_script: true, script: null, render: null, vertical_mode: 'blur_bg' };

describe('ShortsTab', () => {
  it('asks for the short script when the long script exists', async () => {
    const calls = stubApi(EMPTY);
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Gerar roteiro do Short' }));

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: `${SHORTS}/actions/generate-script`,
        body: null,
      });
    });
  });

  it('sends the chosen vertical mode with a PUT', async () => {
    const calls = stubApi(EMPTY);
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('radio', { name: /Corte central/ }));

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'PUT',
        path: `${SHORTS}/vertical-mode`,
        body: { mode: 'crop_center' },
      });
    });
  });

  it('blocks rendering while there is no short script', async () => {
    stubApi(EMPTY);
    renderTab();

    expect(await screen.findByRole('button', { name: 'Gerar o vídeo do Short' })).toBeDisabled();
  });

  it('shows the video once the short render is done', async () => {
    stubApi({
      can_generate_script: true,
      script: { id: 's1', version: 1, stale: false },
      render: { status: 'done', asset_id: 'a7' },
      vertical_mode: 'blur_bg',
    });
    const { container } = renderTab();

    await waitFor(() => {
      expect(container.querySelector('video')?.getAttribute('src')).toBe(
        '/api/v1/projects/p1/assets/a7/content',
      );
    });
  });
});

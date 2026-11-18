import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RenderPlayer } from './RenderPlayer';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function renderWith(payload: unknown) {
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    return Promise.resolve(path.endsWith('/render') ? json(payload) : json({ code: 'not_found' }));
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RenderPlayer projectId="p1" productionId="prod1" />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RenderPlayer', () => {
  it('says what is missing while there is no finished render', async () => {
    renderWith({ status: 'none', version: null, duration_s: null, output_url: null });

    expect(await screen.findByText('Aguardando render')).toBeInTheDocument();
    expect(document.querySelector('video')).toBeNull();
  });

  it('plays the finished render with its duration', async () => {
    const { container } = renderWith({
      status: 'done',
      version: 1,
      duration_s: 4.7,
      output_url: '/api/v1/projects/p1/assets/a1/content',
    });

    expect(await screen.findByText('Duração: 4.7 s')).toBeInTheDocument();
    await waitFor(() => {
      expect(container.querySelector('video')).toHaveAttribute(
        'src',
        '/api/v1/projects/p1/assets/a1/content',
      );
    });
  });
});

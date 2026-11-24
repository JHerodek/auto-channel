import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { RenderRangeButton, rangeFromPlayhead } from './RenderRangeButton';

const PATH = '/api/v1/projects/p1/productions/pr1/timeline/actions/render-range';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('rangeFromPlayhead', () => {
  it('takes five seconds from the playhead, in frames', () => {
    expect(rangeFromPlayhead(90, 500, 30)).toEqual({ start_frame: 90, end_frame: 240 });
  });

  it('stops at the end of the timeline', () => {
    expect(rangeFromPlayhead(400, 420, 30)).toEqual({ start_frame: 400, end_frame: 420 });
  });
});

describe('RenderRangeButton', () => {
  it('sends the range in frames to the render-range endpoint', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : null;
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path === PATH) {
          const text = request
            ? await request.text()
            : ((init?.body as string | undefined) ?? '{}');
          bodies.push(JSON.parse(text) as unknown);
          return new Response(JSON.stringify({ job_id: 'j1' }), {
            status: 202,
            headers: { 'content-type': 'application/json' },
          });
        }
        return new Response('{}', { status: 404 });
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <RenderRangeButton
          projectId="p1"
          productionId="pr1"
          playhead={90}
          totalFrames={500}
          fps={30}
        />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Renderizar 5 s a partir do cursor' }));

    await waitFor(() => {
      expect(bodies).toEqual([{ start_frame: 90, end_frame: 240 }]);
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Trecho enfileirado');
  });
});

describe('RenderRangeButton result', () => {
  it('shows the rendered range as a video once the render is done', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : null;
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path.endsWith('/range-render')) {
          return new Response(
            JSON.stringify({ status: 'done', asset_id: 'a9', start_frame: 90, end_frame: 240 }),
            { status: 200, headers: { 'content-type': 'application/json' } },
          );
        }
        return new Response('{}', { status: 404 });
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={client}>
        <RenderRangeButton
          projectId="p1"
          productionId="pr1"
          playhead={90}
          totalFrames={500}
          fps={30}
        />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(container.querySelector('video')).not.toBeNull();
    });
    expect(container.querySelector('video')?.getAttribute('src')).toBe(
      '/api/v1/projects/p1/assets/a9/content',
    );
  });
});

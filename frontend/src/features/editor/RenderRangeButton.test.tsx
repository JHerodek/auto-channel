import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { RenderRangeButton, rangeFromPlayhead } from './RenderRangeButton';

const PATH = '/api/v1/projects/p1/productions/pr1/timeline/actions/render-range';

afterEach(() => {
  vi.unstubAllGlobals();
});

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stub(jobStatus: string, rangeResult: unknown) {
  const bodies: unknown[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (path === PATH) {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '{}');
        bodies.push(JSON.parse(text) as unknown);
        return json({ job_id: 'j1' }, 202);
      }
      if (path === '/api/v1/jobs/j1') {
        return json({ id: 'j1', status: jobStatus, progress: 0.4, progress_message: 'Montando' });
      }
      if (path.endsWith('/range-render')) return json(rangeResult);
      return new Response('{}', { status: 404 });
    }),
  );
  return bodies;
}

const NO_RESULT = { status: null, asset_id: null };

function renderButton(range?: { start: number; end: number }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RenderRangeButton
        projectId="p1"
        productionId="pr1"
        playhead={90}
        totalFrames={500}
        fps={30}
        range={range ?? null}
      />
    </QueryClientProvider>,
  );
}

describe('rangeFromPlayhead', () => {
  it('takes five seconds from the playhead, in frames', () => {
    expect(rangeFromPlayhead(90, 500, 30)).toEqual({ start_frame: 90, end_frame: 240 });
  });

  it('stops at the end of the timeline', () => {
    expect(rangeFromPlayhead(400, 420, 30)).toEqual({ start_frame: 400, end_frame: 420 });
  });
});

describe('RenderRangeButton', () => {
  it('opens a dialog with the fidelity note and renders the playhead range by default', async () => {
    const bodies = stub('running', NO_RESULT);
    renderButton();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Renderizar trecho…' }));
    const dialog = screen.getByRole('dialog', { name: 'Renderizar trecho' });
    expect(within(dialog).getByText(/Prévia fiel/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Início (s)')).toHaveValue(3);
    expect(within(dialog).getByLabelText('Fim (s)')).toHaveValue(8);
    await user.click(within(dialog).getByRole('button', { name: 'Renderizar' }));

    await waitFor(() => {
      expect(bodies).toEqual([{ start_frame: 90, end_frame: 240 }]);
    });
    expect(await within(dialog).findByRole('progressbar')).toHaveAttribute('aria-valuenow', '40');
    expect(within(dialog).getByText('Montando')).toBeInTheDocument();
  });

  it('uses the range picked on the ruler', async () => {
    const bodies = stub('running', NO_RESULT);
    renderButton({ start: 60, end: 150 });
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Renderizar trecho…' }));
    await user.click(screen.getByRole('button', { name: 'Renderizar' }));

    await waitFor(() => {
      expect(bodies).toEqual([{ start_frame: 60, end_frame: 150 }]);
    });
  });

  it('refuses a range longer than 10 s', async () => {
    stub('running', NO_RESULT);
    renderButton();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Renderizar trecho…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText('Fim (s)'), { target: { value: '14' } });

    expect(within(dialog).getByRole('alert')).toHaveTextContent('10 s');
    expect(within(dialog).getByRole('button', { name: 'Renderizar' })).toBeDisabled();
  });

  it('shows the rendered range as a video once the job succeeds', async () => {
    stub('succeeded', { status: 'done', asset_id: 'a9', start_frame: 90, end_frame: 240 });
    renderButton();
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Renderizar trecho…' }));
    await user.click(screen.getByRole('button', { name: 'Renderizar' }));

    const video = await screen.findByLabelText('Trecho renderizado');
    expect(video.getAttribute('src')).toBe('/api/v1/projects/p1/assets/a9/content');
  });
});

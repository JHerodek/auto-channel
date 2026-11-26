import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { CandidatePicker, previewKind } from './CandidatePicker';

const BASE = '/api/v1/projects/p1/productions/pr1/scenes/s1/actions';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const CANDIDATE = {
  external_id: '123',
  preview_url: 'https://cdn.example.test/preview.mp4',
  author: 'Ana',
  page_url: 'https://example.test/clip/123',
  duration_s: 5,
  width: 1280,
  height: 720,
  license: 'Pexels License',
  attribution_required: true,
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('CandidatePicker', () => {
  it('shows the candidates with attribution and picks the chosen one', async () => {
    const bodies: Record<string, unknown> = {};
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : null;
        const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
        const key = `${method} ${new URL(request?.url ?? urlOf(input), 'http://localhost').pathname}`;
        if (method !== 'GET') bodies[key] = JSON.parse(request ? await request.text() : '{}');
        if (key === `POST ${BASE}/search`) return json({ job_id: 'j1' }, 202);
        if (key === 'GET /api/v1/jobs/j1') {
          return json({ id: 'j1', status: 'succeeded', result: { candidates: [CANDIDATE] } });
        }
        if (key === `POST ${BASE}/pick`) return json({ job_id: 'j2' }, 202);
        return json({ code: 'x', title: key }, 404);
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <CandidatePicker projectId="p1" productionId="pr1" sceneId="s1" initialQuery="calm sea" />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: 'Buscar' }));
    expect(await screen.findByText(/Por Ana · Pexels License/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /usar clipe de ana/i }));
    expect(play).toHaveBeenCalled(); // o foco no botão toca a prévia de 3 s

    await waitFor(() => {
      expect(bodies[`POST ${BASE}/pick`]).toEqual({ query: 'calm sea', external_id: '123' });
    });
  });
});

describe('previewKind', () => {
  it('distingue vídeo (Pexels), imagem de capa (Pixabay) e ausência de prévia', () => {
    expect(previewKind('https://cdn.example.test/p.mp4')).toBe('video');
    expect(previewKind('https://cdn.pixabay.com/video/2015/125_small.jpg')).toBe('image');
    expect(previewKind('https://cdn.example.test/capa.WEBP?size=small')).toBe('image');
    expect(previewKind('')).toBe('none');
    expect(previewKind('   ')).toBe('none');
  });
});

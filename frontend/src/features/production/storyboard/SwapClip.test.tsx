import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SwapClip } from './SwapClip';

const PROJECT = 'p1';
const PRODUCTION = 'pr1';
const SCENE = 's1';
const SEARCH = `/api/v1/projects/${PROJECT}/productions/${PRODUCTION}/scenes/${SCENE}/actions/search`;
const PICK = `/api/v1/projects/${PROJECT}/productions/${PRODUCTION}/scenes/${SCENE}/actions/pick`;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** fetch falso: responde pela rota "MÉTODO caminho" e registra o corpo das chamadas. */
function stubApi(routes: Record<string, unknown>) {
  const bodies: Record<string, unknown> = {};
  const fetchMock = vi.fn(async (request: Request) => {
    const key = `${request.method} ${new URL(request.url).pathname}`;
    if (request.method !== 'GET') bodies[key] = await request.clone().json();
    if (!(key in routes)) return json({ code: 'test.unexpected', title: key }, 404);
    return json(routes[key], 202);
  });
  vi.stubGlobal('fetch', fetchMock);
  return { bodies, fetchMock };
}

function renderSwap() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SwapClip projectId={PROJECT} productionId={PRODUCTION} sceneId={SCENE} />
    </QueryClientProvider>,
  );
}

const CANDIDATE = {
  external_id: '123',
  preview_url: 'https://cdn.example.test/preview.jpg',
  author: 'Ana',
  page_url: 'https://example.test/clip/123',
  duration_s: 5,
  width: 1280,
  height: 720,
  license: 'Pexels License',
  attribution_required: true,
};

describe('SwapClip', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('searches in a job, lists the candidates and picks the chosen one', async () => {
    const { bodies } = stubApi({
      [`POST ${SEARCH}`]: { job_id: 'j1' },
      'GET /api/v1/jobs/j1': {
        id: 'j1',
        status: 'succeeded',
        result: { query: 'mar', candidates: [CANDIDATE] },
      },
      [`POST ${PICK}`]: { job_id: 'j2' },
    });
    renderSwap();
    const user = userEvent.setup();

    await user.type(screen.getByRole('textbox'), 'mar');
    await user.click(screen.getByRole('button', { name: /buscar/i }));

    expect(await screen.findByText(/Ana/)).toBeInTheDocument();
    // a prévia do Pexels é uma imagem (`image` do vídeo), não um arquivo de vídeo
    expect(screen.getByRole('img', { name: /prévia: ana/i })).toHaveAttribute(
      'src',
      CANDIDATE.preview_url,
    );
    await user.click(screen.getByRole('button', { name: /usar este/i }));

    await waitFor(() => {
      expect(bodies[`POST ${PICK}`]).toEqual({ query: 'mar', external_id: '123' });
    });
  });

  it('says when the search found nothing', async () => {
    stubApi({
      [`POST ${SEARCH}`]: { job_id: 'j1' },
      'GET /api/v1/jobs/j1': { id: 'j1', status: 'succeeded', result: { candidates: [] } },
    });
    renderSwap();
    const user = userEvent.setup();

    await user.type(screen.getByRole('textbox'), 'nada');
    await user.click(screen.getByRole('button', { name: /buscar/i }));

    expect(await screen.findByText(/nenhum clipe encontrado/i)).toBeInTheDocument();
  });

  it('shows an error, not "no results", when the search job fails', async () => {
    stubApi({
      [`POST ${SEARCH}`]: { job_id: 'j1' },
      'GET /api/v1/jobs/j1': { id: 'j1', status: 'failed', result: null },
    });
    renderSwap();
    const user = userEvent.setup();

    await user.type(screen.getByRole('textbox'), 'mar');
    await user.click(screen.getByRole('button', { name: /buscar/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/busca falhou/i);
    expect(screen.queryByText(/nenhum clipe encontrado/i)).not.toBeInTheDocument();
  });
});

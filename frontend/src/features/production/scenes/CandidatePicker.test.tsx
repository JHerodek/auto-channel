import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { CandidatePicker } from './CandidatePicker';

const CANDIDATES = [
  {
    external_id: 'c1',
    preview_url: 'https://cdn.example/c1.mp4',
    author: 'Ana',
    page_url: 'https://example/c1',
    duration_s: 8,
    license: 'Pexels',
  },
];

const picks: unknown[] = [];
const PREVIEW_MS = 3000;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function installFetch() {
  const fake = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (init?.method ?? 'GET').toUpperCase();
    if (method === 'POST' && url.endsWith('/actions/search')) {
      return json({ job_id: 'j-search' }, 202);
    }
    if (method === 'POST' && url.endsWith('/actions/pick')) {
      picks.push(JSON.parse(typeof init?.body === 'string' ? init.body : '{}'));
      return json({ job_id: 'j-pick' }, 202);
    }
    if (url.endsWith('/jobs/j-search')) {
      return json({ id: 'j-search', status: 'succeeded', result: { candidates: CANDIDATES } });
    }
    if (url.endsWith('/jobs/j-pick')) {
      return json({ id: 'j-pick', status: 'succeeded', result: {} });
    }
    return json({ code: 'not_found' }, 404);
  });
  vi.stubGlobal('fetch', fake);
  return fake;
}

function renderPicker() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <CandidatePicker
        projectId="p1"
        productionId="pr1"
        sceneId="s1"
        initialQuery="sleeping child"
      />
    </QueryClientProvider>,
  );
}

describe('CandidatePicker', () => {
  beforeEach(() => {
    // jsdom não implementa mídia: a prévia de 3 s só precisa não quebrar.
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    picks.length = 0;
  });

  it('busca candidatos e envia a escolha de um deles', async () => {
    installFetch();
    renderPicker();
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }));
    const use = await screen.findByRole('button', { name: 'Usar clipe de Ana' });
    expect(screen.getByText('Por Ana · Pexels')).toBeInTheDocument();
    await userEvent.click(use);
    await waitFor(() => {
      expect(picks).toEqual([{ query: 'sleeping child', external_id: 'c1' }]);
    });
  });

  it('avisa quando o clipe escolhido foi aplicado', async () => {
    installFetch();
    const onPicked = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <CandidatePicker
          projectId="p1"
          productionId="pr1"
          sceneId="s1"
          initialQuery="sleeping child"
          onPicked={onPicked}
        />
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Usar clipe de Ana' }));
    await waitFor(() => {
      expect(onPicked).toHaveBeenCalledTimes(1);
    });
  });

  it('mostra erro quando a aplicação do clipe falha no job', async () => {
    const fake = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(urlOf(input), 'http://localhost').pathname;
      const method = (init?.method ?? 'GET').toUpperCase();
      if (method === 'POST' && url.endsWith('/actions/search'))
        return json({ job_id: 'j-search' }, 202);
      if (method === 'POST' && url.endsWith('/actions/pick'))
        return json({ job_id: 'j-pick' }, 202);
      if (url.endsWith('/jobs/j-search')) {
        return json({ id: 'j-search', status: 'succeeded', result: { candidates: CANDIDATES } });
      }
      if (url.endsWith('/jobs/j-pick')) return json({ id: 'j-pick', status: 'failed', result: {} });
      return json({ code: 'not_found' }, 404);
    });
    vi.stubGlobal('fetch', fake);
    renderPicker();
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Usar clipe de Ana' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'A busca falhou. Tente outro termo.',
    );
  });

  it('cancela a prévia pendente quando o cartão sai da tela', async () => {
    installFetch();
    const { unmount } = renderPicker();
    await userEvent.click(screen.getByRole('button', { name: 'Buscar' }));
    const video = await screen.findByLabelText('Prévia do clipe candidato');
    const pauseSpy = vi.spyOn(HTMLMediaElement.prototype, 'pause');
    vi.useFakeTimers();
    try {
      fireEvent.mouseEnter(video);
      unmount();
      vi.advanceTimersByTime(PREVIEW_MS + 100);
      expect(pauseSpy).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });
});

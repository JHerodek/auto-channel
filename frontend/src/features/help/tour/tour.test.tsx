import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { TOUR_START_EVENT, TOUR_STEPS, startTour } from './tour';
import { TourController } from './TourController';

const driveSpy = vi.fn();
const driverFactory = vi.fn<(config: unknown) => { drive: () => void }>(() => ({
  drive: driveSpy,
}));

vi.mock('driver.js', () => ({ driver: (config: unknown) => driverFactory(config) }));
vi.mock('driver.js/dist/driver.css', () => ({}));

interface PatchCall {
  body: unknown;
}

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

/** fetch falso: /me com ou sem tour concluído; registra os PATCH. */
function stubMe(tourCompletedAt: string | null): PatchCall[] {
  const patches: PatchCall[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const me = {
      name: 'Dono',
      theme: 'system',
      locale: 'pt-BR',
      auto_lock_minutes: 30,
      tour_completed_at: tourCompletedAt,
      help_seen: [],
    };
    if (path === '/api/v1/me' && method === 'PATCH') {
      // O cliente OpenAPI entrega um Request: o corpo está nele, não em `init`.
      const source =
        input instanceof Request
          ? input.clone().text()
          : Promise.resolve(typeof init?.body === 'string' ? init.body : '');
      return source.then((text) => {
        patches.push({ body: text ? (JSON.parse(text) as unknown) : null });
        return json(me);
      });
    }
    if (path === '/api/v1/me') return Promise.resolve(json(me));
    return Promise.resolve(json({ code: 'not_found' }));
  });
  return patches;
}

function renderController(): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TourController />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  driverFactory.mockClear();
  driveSpy.mockClear();
  document.body.innerHTML = '';
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('tour de primeiro uso', () => {
  it('não abre sozinho quando o tour já foi concluído', async () => {
    stubMe('2026-11-18T12:00:00Z');
    document.body.innerHTML = '<nav data-tour="sidebar"></nav>';
    renderController();

    await new Promise((resolve) => setTimeout(resolve, 1200));
    expect(driveSpy).not.toHaveBeenCalled();
  });

  it('abre sozinho na primeira vez, com os passos cujos alvos existem', async () => {
    stubMe(null);
    document.body.innerHTML = '<nav data-tour="sidebar"></nav><a data-tour="nav-pipeline"></a>';
    renderController();

    await waitFor(
      () => {
        expect(driveSpy).toHaveBeenCalledTimes(1);
      },
      { timeout: 3000 },
    );
    const config = driverFactory.mock.calls[0]?.[0] as { steps: { element: string }[] };
    expect(config.steps.map((step) => step.element)).toEqual([
      '[data-tour="sidebar"]',
      '[data-tour="nav-pipeline"]',
    ]);
  });

  it('Refazer tour abre mesmo depois de concluído', () => {
    stubMe('2026-11-18T12:00:00Z');
    document.body.innerHTML = '<nav data-tour="sidebar"></nav>';
    renderController();

    window.dispatchEvent(new Event(TOUR_START_EVENT));

    expect(driveSpy).toHaveBeenCalledTimes(1);
  });

  it('ao sair do tour, grava a data de conclusão em /me', async () => {
    const patches = stubMe('2026-11-18T12:00:00Z');
    document.body.innerHTML = '<nav data-tour="sidebar"></nav>';
    renderController();
    window.dispatchEvent(new Event(TOUR_START_EVENT));

    const config = driverFactory.mock.calls.at(-1)?.[0] as { onDestroyed: () => void };
    config.onDestroyed();

    await waitFor(() => {
      expect(patches).toHaveLength(1);
    });
    const body = patches[0]?.body as { tour_completed_at: string };
    expect(Number.isNaN(Date.parse(body.tour_completed_at))).toBe(false);
  });

  it('não desenha passo para um alvo que não está na tela', () => {
    document.body.innerHTML = '';
    expect(startTour(() => undefined)).toBe(false);
    expect(TOUR_STEPS.length).toBeGreaterThan(0);
    expect(driverFactory).not.toHaveBeenCalled();
  });
});

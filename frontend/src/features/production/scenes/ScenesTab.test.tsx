import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { ScenesTab } from './ScenesTab';

const P = 'p1';
const PR = 'pr1';
const SCENES = [
  {
    id: 's1',
    position: 0,
    visual_query_en: 'sleeping child',
    caption_text: 'Durma bem',
    locked: false,
    asset_override_id: null,
    content_hash: 'h1',
  },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

let patches: unknown[] = [];

function installFetch(toRender: number) {
  const fake = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : null;
    const url = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
    const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
    if (method === 'PATCH' && url.endsWith('/scenes/s1')) {
      patches.push(JSON.parse(request ? await request.text() : '{}'));
      return json({ ...SCENES[0], locked: true });
    }
    if (url.endsWith('/scenes')) return json(SCENES);
    if (url.endsWith('/render-plan')) return json({ total: 12, to_render: toRender, cached: 11 });
    if (url.endsWith('/script')) {
      return json({
        hook: '',
        summary: '',
        cta: '',
        disclaimer: '',
        scenes: [
          {
            id: 's1',
            position: 0,
            section: 'hook',
            narration_text: 'Durma bem todas as noites',
            caption_text: '',
            visual_query_en: '',
            target_duration_s: 5,
          },
        ],
      });
    }
    return json({ code: 'not_found' }, 404);
  });
  vi.stubGlobal('fetch', fake);
  return fake;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ScenesTab projectId={P} productionId={PR} />
    </QueryClientProvider>,
  );
}

describe('ScenesTab', () => {
  beforeEach(() => {
    patches = [];
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('alterna o cadeado e envia PATCH com locked true', async () => {
    installFetch(1);
    renderTab();
    const lock = await screen.findByRole('button', { name: 'Livre' });
    expect(lock).toHaveAttribute('aria-pressed', 'false');
    await userEvent.click(lock);
    await waitFor(() => {
      expect(patches).toEqual([{ locked: true }]);
    });
  });

  it('mostra "1 de 12" quando um segmento precisa de re-render', async () => {
    installFetch(1);
    renderTab();
    const bar = await screen.findByText(/re-render de 1 de 12 segmentos/);
    expect(within(bar.parentElement as HTMLElement).getByRole('button')).toBeEnabled();
  });

  it('não tem violações de acessibilidade (axe)', async () => {
    installFetch(1);
    const { container } = renderTab();
    await screen.findByRole('button', { name: 'Livre' });
    expect(await axe(container)).toHaveNoViolations();
  });

  it('mostra a narração da cena em texto', async () => {
    installFetch(0);
    renderTab();
    expect(await screen.findByText('Durma bem todas as noites')).toBeInTheDocument();
  });

  it('has no accessibility violations', async () => {
    installFetch(1);
    const { container } = renderTab();
    await screen.findByRole('button', { name: 'Livre' });
    expect(await axe(container)).toHaveNoViolations();
  });

  it('liga a narração pelo id da cena, mesmo com cena removida ou reordenada', async () => {
    const scene = (id: string, position: number) => ({ ...SCENES[0], id, position });
    const sceneScript = (id: string, position: number, narration: string) => ({
      id,
      position,
      section: 'body',
      narration_text: narration,
      caption_text: '',
      visual_query_en: '',
      target_duration_s: 5,
      content_hash: `h${String(position)}`,
    });
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = new URL(urlOf(input instanceof Request ? input.url : input), 'http://localhost')
          .pathname;
        if (url.endsWith('/scenes')) return json([scene('sB', 0), scene('sA', 1)]);
        if (url.endsWith('/render-plan')) return json({ total: 2, to_render: 0, cached: 2 });
        if (url.endsWith('/script')) {
          return json({
            hook: '',
            summary: '',
            cta: '',
            disclaimer: '',
            scenes: [
              sceneScript('sX', 0, 'Narração da cena removida'),
              sceneScript('sA', 1, 'Narração da cena A'),
              sceneScript('sB', 2, 'Narração da cena B'),
            ],
          });
        }
        return json({ code: 'not_found' }, 404);
      }),
    );
    renderTab();

    const articles = await screen.findAllByRole('article');
    expect(await within(articles[0] as HTMLElement).findByText(/cena B/)).toBeInTheDocument();
    expect(within(articles[1] as HTMLElement).getByText(/cena A/)).toBeInTheDocument();
    expect(screen.queryByText(/cena removida/)).not.toBeInTheDocument();
  });
});

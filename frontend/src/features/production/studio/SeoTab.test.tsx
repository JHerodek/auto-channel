import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SeoTab } from './SeoTab';

const CURRENT = {
  id: 'seo1',
  version: 1,
  platform: 'youtube',
  title: 'Sono melhor',
  description: 'Texto',
  tags: ['sono'],
  hashtags: [],
  category: '',
  language: 'pt-BR',
  made_for_kids: false,
  synthetic_content: false,
  affiliate_block: false,
  created_at: '2026-11-18T12:00:00Z',
};

const calls: string[] = [];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Emula o servidor: filtra por `production_id` e devolve só o mais recente (`limit`). */
function serveJobs(url: string, jobs: unknown[]): Response {
  const query = new URL(url, 'http://localhost').searchParams;
  const mine = (jobs as { production_id: string }[]).filter(
    (item) => item.production_id === query.get('production_id'),
  );
  return json({ items: mine.slice(0, Number(query.get('limit') ?? 50)), next_cursor: null });
}

/** Simula a validação do backend: título acima de 100 caracteres vira problema. */
function stubSeo(jobs: unknown[] = [], regenerate: Response | null = null): void {
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    if (path.endsWith('/seo/actions/regenerate') && method === 'POST') {
      calls.push(path);
      return Promise.resolve(regenerate ?? json({ job_id: 'j-new' }, 202));
    }
    if (path === '/api/v1/jobs') return Promise.resolve(serveJobs(urlOf(input), jobs));
    if (path.endsWith('/seo') && method === 'GET') return Promise.resolve(json(CURRENT));
    if (path.endsWith('/seo/validate')) {
      return (
        input instanceof Request
          ? input.clone().text()
          : Promise.resolve(typeof init?.body === 'string' ? init.body : '')
      ).then((text) => {
        const body = JSON.parse(text || '{}') as { title?: string };
        const title = body.title ?? '';
        const problems = title.length > 100 ? ['title_too_long'] : [];
        return json({
          problems,
          title_chars: title.length,
          title_max: 100,
          description_bytes: 5,
          tags_chars: 4,
          hashtags: 0,
        });
      });
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
}

function renderTab(): void {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <SeoTab projectId="p1" productionId="prod1" />
    </QueryClientProvider>,
  );
}

function job(status: string, production = 'prod1', createdAt = '2026-11-18T12:30:00Z') {
  return { id: `j-${status}`, status, production_id: production, created_at: createdAt };
}

afterEach(() => {
  calls.length = 0;
  vi.unstubAllGlobals();
});

describe('SeoTab', () => {
  it('flags a title over 100 characters and blocks saving', async () => {
    stubSeo();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <SeoTab projectId="p1" productionId="prod1" />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    const title = await screen.findByDisplayValue('Sono melhor');

    await user.clear(title);
    await user.type(title, 'x'.repeat(101));

    expect(await screen.findByText('O título passa de 100 caracteres.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Salvar nova versão' })).toBeDisabled();
  });

  it.each(['failed', 'dead'])('warns when the latest SEO job is %s', async (status) => {
    stubSeo([job(status)]);
    renderTab();

    expect(await screen.findByRole('alert')).toHaveTextContent('A geração de SEO falhou.');
    expect(screen.getByRole('button', { name: 'Gerar de novo' })).toBeEnabled();
  });

  it('asks the server for the latest SEO job of this production only', async () => {
    stubSeo([job('failed'), ...Array.from({ length: 150 }, () => job('succeeded', 'other'))]);
    const base = globalThis.fetch;
    const jobUrls: URL[] = [];
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(urlOf(input), 'http://localhost');
      if (url.pathname === '/api/v1/jobs') jobUrls.push(url);
      return base(input, init);
    });
    renderTab();

    expect(await screen.findByRole('alert')).toHaveTextContent('A geração de SEO falhou.');
    expect(jobUrls[0]?.searchParams.get('production_id')).toBe('prod1');
    expect(jobUrls[0]?.searchParams.get('project_id')).toBe('p1');
    expect(jobUrls[0]?.searchParams.get('limit')).toBe('1');
  });

  it('shows no warning when a newer job succeeded or the failure belongs to another production', async () => {
    stubSeo([job('succeeded', 'prod1', '2026-11-18T14:00:00Z'), job('failed', 'other')]);
    renderTab();

    await screen.findByDisplayValue('Sono melhor');
    await waitFor(() => {
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });
  });

  it('hides the warning once a version newer than the failed job exists', async () => {
    stubSeo([job('failed', 'prod1', '2026-11-18T11:00:00Z')]); // versão salva às 12:00
    renderTab();

    await screen.findByDisplayValue('Sono melhor');
    await waitFor(() => {
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });
  });

  it('queues a new SEO generation when clicking Gerar de novo', async () => {
    stubSeo();
    renderTab();
    const user = userEvent.setup();
    await screen.findByDisplayValue('Sono melhor');

    await user.click(screen.getByRole('button', { name: 'Gerar de novo' }));

    await waitFor(() => {
      expect(calls).toEqual(['/api/v1/projects/p1/productions/prod1/seo/actions/regenerate']);
    });
  });

  it('disables Gerar de novo while the latest SEO job is queued or running', async () => {
    stubSeo([job('queued')]);
    renderTab();

    await screen.findByDisplayValue('Sono melhor');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Gerar de novo' })).toBeDisabled();
    });
  });

  it('shows an alert when the regenerate request is refused', async () => {
    stubSeo([], json({ code: 'seo.regenerate_invalid_state' }, 409));
    renderTab();
    const user = userEvent.setup();
    await screen.findByDisplayValue('Sono melhor');

    await user.click(screen.getByRole('button', { name: 'Gerar de novo' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível pedir um novo SEO',
    );
  });
});

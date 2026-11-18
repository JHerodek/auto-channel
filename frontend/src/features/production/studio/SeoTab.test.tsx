import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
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

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Simula a validação do backend: título acima de 100 caracteres vira problema. */
function stubSeo(): void {
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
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

afterEach(() => {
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
});

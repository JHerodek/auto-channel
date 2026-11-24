import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { ScriptCompare } from './ScriptCompare';

const DIFF = [
  {
    status: 'edited',
    before_position: 0,
    after_position: 0,
    words: [
      { op: 'equal', text: 'Durma' },
      { op: 'equal', text: 'bem' },
      { op: 'insert', text: 'sem' },
      { op: 'insert', text: 'telas' },
    ],
  },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function renderCompare(versions: number[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ScriptCompare projectId="p1" productionId="pr1" versions={versions} />
    </QueryClientProvider>,
  );
}

describe('ScriptCompare', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o trecho acrescentado entre duas versões', async () => {
    const fake = vi.fn((input: RequestInfo | URL) => {
      const url = new URL(urlOf(input), 'http://localhost');
      if (url.pathname.endsWith('/scripts/diff')) {
        expect(url.searchParams.get('from')).toBe('1');
        expect(url.searchParams.get('to')).toBe('2');
        return Promise.resolve(json(DIFF));
      }
      return Promise.resolve(json({ code: 'not_found' }));
    });
    vi.stubGlobal('fetch', fake);

    renderCompare([1, 2]);

    const inserted = await screen.findByText('telas', { exact: false });
    expect(inserted.closest('ins')).not.toBeNull();
    expect(screen.getByText(/Narração editada/)).toBeInTheDocument();
  });

  it('avisa quando há só uma versão', () => {
    renderCompare([1]);
    expect(
      screen.getByText('Com duas versões do roteiro você pode compará-las aqui.'),
    ).toBeInTheDocument();
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { RenderEditedButton } from './RenderEditedButton';

const PATH = '/api/v1/projects/p1/productions/pr1/timeline/actions/render';

afterEach(() => {
  vi.unstubAllGlobals();
});

function setup(status: number, body: unknown) {
  const calls: string[] = [];
  const bodies: unknown[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      if (request?.method === 'POST') bodies.push(JSON.parse(await request.text()) as unknown);
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      calls.push(`${request?.method ?? init?.method ?? 'GET'} ${path}`);
      return new Response(JSON.stringify(body), {
        status,
        headers: {
          'content-type': status >= 400 ? 'application/problem+json' : 'application/json',
        },
      });
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <RenderEditedButton projectId="p1" productionId="pr1" baseVersion={4} />
    </QueryClientProvider>,
  );
  return { calls, bodies };
}

describe('RenderEditedButton', () => {
  it('queues the final render of the edited version', async () => {
    const { calls, bodies } = setup(202, { job_id: 'j1' });

    await userEvent
      .setup()
      .click(screen.getByRole('button', { name: 'Renderizar versão editada' }));

    await waitFor(() => {
      expect(calls).toContain(`POST ${PATH}`);
    });
    expect(bodies).toEqual([{ base_version: 4 }]);
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Render da versão editada enfileirado',
    );
  });

  it('shows the reason when the server refuses', async () => {
    setup(409, {
      type: 'about:blank',
      title: 'Sem rascunho',
      status: 409,
      code: 'timeline.no_draft',
      detail: 'Não há edições para renderizar.',
    });

    await userEvent
      .setup()
      .click(screen.getByRole('button', { name: 'Renderizar versão editada' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Sem rascunho');
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProjectNamespaceForm } from '@/features/settings/ProjectNamespaceForm';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

describe('ProjectNamespaceForm', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sobrescrever model envia PUT só com model; temperature segue herdada do global', async () => {
    const puts: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : null;
        const method = (request ? request.method : 'GET').toUpperCase();
        if (method === 'PUT' && request) {
          puts.push(JSON.parse(await request.clone().text()) as unknown);
          return json({ namespace: 'ai', value: {}, version: 1 });
        }
        return json({
          namespace: 'ai',
          values: { temperature: 0.5, model: 'modelo-global' },
          origins: { temperature: 'global', model: 'global' },
        });
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ProjectNamespaceForm projectId="p1" namespace="ai" title="Modelos" />
      </QueryClientProvider>,
    );

    expect(await screen.findAllByText('Herdado do global')).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'Sobrescrever Modelo' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Modelo' }), { target: { value: 'x' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ model: 'x' });
    expect(screen.getByRole('spinbutton', { name: 'Temperatura' })).toBeDisabled();
  });
});

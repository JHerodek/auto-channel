import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { NamespaceForm } from '@/features/settings/NamespaceForm';
import ProvidersPage from '@/features/settings/ProvidersPage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function wrap(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

describe('telas de configurações', () => {
  const puts: unknown[] = [];

  beforeEach(() => {
    puts.length = 0;
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('provedores mostram só os últimos 4 caracteres da chave', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), 'http://x');
        if (url.pathname === '/api/v1/credentials') {
          return json([{ id: 'c1', provider: 'gemini', label: 'Principal', last4: '0000' }]);
        }
        return json({ code: 'not_found' }, 404);
      }),
    );
    wrap(<ProvidersPage />);

    expect(await screen.findByText('••••0000')).toBeInTheDocument();
  });

  it('alterar temperature e salvar envia PUT com o valor novo', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        // openapi-fetch envia um objeto Request: o corpo se lê dele, não de init.body.
        const request = input instanceof Request ? input : null;
        const url = new URL(urlOf(input), 'http://x');
        const method = (request ? request.method : 'GET').toUpperCase();
        if (url.pathname === '/api/v1/settings/ai' && method === 'GET') {
          return json({
            namespace: 'ai',
            values: { temperature: 0.2, model: 'm', fps: 30 },
            origins: { temperature: 'global', model: 'system', fps: 'system' },
          });
        }
        if (url.pathname === '/api/v1/settings/ai' && method === 'PUT' && request) {
          puts.push(JSON.parse(await request.clone().text()) as unknown);
          return json({ namespace: 'ai', value: {}, version: 1 });
        }
        return json({ code: 'not_found' }, 404);
      }),
    );
    wrap(<NamespaceForm namespace="ai" title="Modelos" />);

    const field = await screen.findByLabelText('Temperatura');
    fireEvent.change(field, { target: { value: '0.5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    // Só o que já era global e o que mudou: `model` e `fps` continuam sendo do sistema.
    expect(puts[0]).toEqual({ temperature: 0.5 });
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { StepProject, deriveSlug } from '@/features/onboarding/StepProject';

describe('StepProject', () => {
  it('deriveSlug remove acentos e usa hífens', () => {
    expect(deriveSlug('Canal Ação  Teste!')).toBe('canal-acao-teste');
  });

  it('nome vazio mostra o erro de validação e não cria o projeto', async () => {
    const posts: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        if (request.method === 'POST') posts.push(request.url);
        return Promise.resolve(
          new Response('{}', { status: 201, headers: { 'content-type': 'application/json' } }),
        );
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <StepProject />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Criar projeto' }));

    expect(await screen.findByText('Informe um nome para o canal.')).toBeInTheDocument();
    expect(posts).toHaveLength(0);
    vi.unstubAllGlobals();
  });

  it('nome válido cria o projeto com fuso e idioma padrão', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        if (request.method === 'POST')
          bodies.push(JSON.parse(await request.clone().text()) as unknown);
        return new Response(JSON.stringify({ id: 'p1', slug: 'canal-novo' }), {
          status: 201,
          headers: { 'content-type': 'application/json' },
        });
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <StepProject />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(screen.getByLabelText('Nome do canal'), { target: { value: 'Canal Novo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Criar projeto' }));

    await waitFor(() => {
      expect(bodies).toHaveLength(1);
    });
    expect(bodies[0]).toMatchObject({
      name: 'Canal Novo',
      language: 'pt-BR',
      timezone: 'America/Sao_Paulo',
    });
    vi.unstubAllGlobals();
  });
});

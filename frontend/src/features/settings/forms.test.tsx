import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { NamespaceForm } from '@/features/settings/NamespaceForm';

describe('NamespaceForm, erros do servidor', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('um 422 com erros de campo mostra a mensagem junto ao formulário', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        if (request.method === 'PUT') {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                title: 'Valor inválido',
                errors: [{ msg: 'temperatura fora do intervalo' }],
              }),
              { status: 422, headers: { 'content-type': 'application/problem+json' } },
            ),
          );
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({ namespace: 'ai', values: { temperature: 0.2 }, origins: {} }),
            {
              status: 200,
              headers: { 'content-type': 'application/json' },
            },
          ),
        );
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <NamespaceForm namespace="ai" title="Modelos" />
      </QueryClientProvider>,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('temperatura fora do intervalo');
    expect(screen.queryByText('Salvo')).toBeNull();
  });
});

describe('caminhos restantes das configurações', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('campo booleano vira caixa de seleção e o teste de provedor não suportado avisa', async () => {
    const { default: ProvidersPage } = await import('@/features/settings/ProvidersPage');
    const { NamespaceForm: Form } = await import('@/features/settings/NamespaceForm');
    const puts: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        const path = new URL(request.url).pathname;
        if (path === '/api/v1/credentials') {
          return Promise.resolve(
            new Response(
              JSON.stringify([{ id: 'c9', provider: 'gemini', label: 'x', last4: '1234' }]),
              {
                status: 200,
                headers: { 'content-type': 'application/json' },
              },
            ),
          );
        }
        if (path === '/api/v1/credentials/c9/test') {
          return Promise.resolve(
            new Response(JSON.stringify({ status: 'unsupported' }), {
              status: 200,
              headers: { 'content-type': 'application/json' },
            }),
          );
        }
        if (request.method === 'PUT') puts.push(path);
        return Promise.resolve(
          new Response(
            JSON.stringify({ namespace: 'render', values: { hardware: true }, origins: {} }),
            {
              status: 200,
              headers: { 'content-type': 'application/json' },
            },
          ),
        );
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <Form namespace="render" title="Renderização" />
        <ProvidersPage />
      </QueryClientProvider>,
    );

    const checkbox = await screen.findByRole('checkbox');
    expect(checkbox).toBeChecked();
    fireEvent.click(checkbox);
    expect(checkbox).not.toBeChecked();

    fireEvent.click(await screen.findByRole('button', { name: 'Testar conexão' }));
    expect(
      await screen.findByText('Teste disponível quando o provedor for implementado.'),
    ).toBeInTheDocument();
  });

  it('restaurar herança remove a sobrescrita e volta a mostrar o valor herdado', async () => {
    const { ProjectNamespaceForm: Herdavel } =
      await import('@/features/settings/ProjectNamespaceForm');
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              namespace: 'ai',
              values: { model: 'do-projeto' },
              origins: { model: 'project' },
            }),
            { status: 200, headers: { 'content-type': 'application/json' } },
          ),
        ),
      ),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <Herdavel projectId="p1" namespace="ai" title="Modelos" />
      </QueryClientProvider>,
    );

    // Campo que já é sobrescrito pelo projeto: aparece com "Restaurar herança".
    fireEvent.click(await screen.findByRole('button', { name: 'Restaurar herança' }));

    expect(await screen.findByText('Herdado do projeto')).toBeInTheDocument();
  });
});

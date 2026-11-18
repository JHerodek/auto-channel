import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { ThemeProvider } from '@/app/theme';
import AppearancePage from '@/features/settings/AppearancePage';
import { SecretField } from '@/components/SecretField';

describe('AppearancePage', () => {
  it('escolher Escuro aplica o modo escuro', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response(null, { status: 204 }))),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThemeProvider>
          <AppearancePage />
        </ThemeProvider>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole('radio', { name: 'Escuro' }));

    await waitFor(() => {
      expect(screen.getByRole('radio', { name: 'Escuro' })).toBeChecked();
    });
    vi.unstubAllGlobals();
  });

  it('o título da tela é o h1 da página (axe: page-has-heading-one)', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThemeProvider>
          <AppearancePage />
        </ThemeProvider>
      </QueryClientProvider>,
    );
    expect(screen.getByRole('heading', { level: 1, name: 'Aparência' })).toBeInTheDocument();
  });
});

describe('SecretField, caminhos de erro', () => {
  it('mostra erro quando salvar falha', async () => {
    render(<SecretField label="Chave" onReplace={() => Promise.reject(new Error('falhou'))} />);
    fireEvent.change(screen.getByLabelText('Chave'), { target: { value: 'k-0000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('Não foi possível salvar a chave.')).toBeInTheDocument();
  });

  it('teste de conexão com sucesso mostra confirmação', async () => {
    render(
      <SecretField
        label="Chave"
        last4="0000"
        onReplace={() => Promise.resolve()}
        onTest={() => Promise.resolve(undefined)}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Testar conexão' }));

    expect(await screen.findByText('Conexão testada com sucesso.')).toBeInTheDocument();
  });

  it('teste de conexão que falha mostra erro', async () => {
    render(
      <SecretField
        label="Chave"
        last4="0000"
        onReplace={() => Promise.resolve()}
        onTest={() => Promise.reject(new Error('sem rede'))}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Testar conexão' }));

    expect(await screen.findByText('Falha ao testar a conexão.')).toBeInTheDocument();
  });
});

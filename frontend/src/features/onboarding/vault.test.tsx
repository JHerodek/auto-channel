import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SecretField } from '@/components/SecretField';
import OnboardingPage from '@/features/onboarding/OnboardingPage';
import { ProblemError } from '@/lib/problem';

describe('chave mestra do cofre', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('o passo 1 avisa o que fazer quando o cofre não está pronto', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              vault_ready: false,
              has_gemini_key: false,
              project_count: 0,
              completed: false,
            }),
            { status: 200, headers: { 'content-type': 'application/json' } },
          ),
        ),
      ),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <OnboardingPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByRole('alert')).toHaveTextContent('APP_MASTER_KEY');
  });

  it('o SecretField mostra a causa informada pelo servidor, não a mensagem genérica', async () => {
    render(
      <SecretField
        label="Chave"
        onReplace={() =>
          Promise.reject(new ProblemError({ title: 'Chave mestra não configurada.' }))
        }
      />,
    );
    fireEvent.change(document.querySelector('input[type="password"]') as HTMLElement, {
      target: { value: 'k-0000' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('Chave mestra não configurada.')).toBeInTheDocument();
  });
});

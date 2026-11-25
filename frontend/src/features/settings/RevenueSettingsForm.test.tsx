import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useRevenueSettings } from '@/features/revenue/useRevenueSettings';
import { urlOf } from '@/lib/text';

import { RevenueSettingsForm } from './RevenueSettingsForm';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Stub {
  puts: unknown[];
  state: { values: Record<string, unknown> };
}

function stub(initial: Record<string, unknown>, putStatus = 200): Stub {
  const result: Stub = { puts: [], state: { values: initial } };
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(urlOf(input), init);
      if (request.method === 'PUT') {
        const body = JSON.parse(await request.clone().text()) as Record<string, unknown>;
        result.puts.push(body);
        if (putStatus !== 200) return json({ title: 'Taxa recusada pelo servidor' }, putStatus);
        result.state.values = body;
        return json({ namespace: 'revenue', values: body });
      }
      return json({ namespace: 'revenue', values: result.state.values, origins: {} });
    }),
  );
  return result;
}

function Probe() {
  const { money } = useRevenueSettings('p1');
  return <p data-testid="probe">{money.format('10.0000')}</p>;
}

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RevenueSettingsForm projectId="p1" />
      <Probe />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RevenueSettingsForm', () => {
  it('salva a moeda e a taxa com vírgula, e o painel passa a usar a nova moeda', async () => {
    const server = stub({ display_currency: 'USD', default_fx_rate: null });
    const user = userEvent.setup();
    setup();

    await screen.findByLabelText('Moeda de exibição');
    expect(screen.getByTestId('probe')).toHaveTextContent('US$');
    await user.selectOptions(screen.getByLabelText('Moeda de exibição'), 'BRL');
    await user.type(screen.getByLabelText('Taxa de câmbio'), '5,2');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(server.puts).toEqual([{ display_currency: 'BRL', default_fx_rate: '5.2' }]);
    });
    await waitFor(() => {
      expect(screen.getByTestId('probe')).toHaveTextContent('R$ 52,00');
    });
  });

  it.each([
    ['abc', 'Informe um número, como 5,2.'],
    ['0', 'A taxa precisa ser maior que zero.'],
    ['5,12345', 'Use no máximo 4 casas decimais.'],
  ])('taxa %s mostra erro no campo e não chama o servidor', async (typed, message) => {
    const server = stub({ display_currency: 'BRL', default_fx_rate: null });
    const user = userEvent.setup();
    setup();

    await user.type(await screen.findByLabelText('Taxa de câmbio'), typed);
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(screen.getByLabelText('Taxa de câmbio')).toHaveAttribute('aria-invalid', 'true');
    expect(server.puts).toEqual([]);
  });

  it('USD aceita taxa vazia; BRL sem taxa avisa que o painel mostrará US$', async () => {
    const server = stub({ display_currency: 'USD', default_fx_rate: null });
    const user = userEvent.setup();
    setup();

    await screen.findByLabelText('Moeda de exibição');
    expect(screen.queryByText(/continuará mostrando US\$/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    await waitFor(() => {
      expect(server.puts).toEqual([{ display_currency: 'USD', default_fx_rate: null }]);
    });

    await user.selectOptions(screen.getByLabelText('Moeda de exibição'), 'BRL');
    expect(screen.getByText(/continuará mostrando US\$/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(
      await screen.findByText('Salvo. Sem taxa de câmbio, o painel mostrará os valores em US$.'),
    ).toBeInTheDocument();
  });

  it('preenche com a taxa salva e mostra a falha do servidor', async () => {
    stub({ display_currency: 'BRL', default_fx_rate: '5.2000' }, 422);
    const user = userEvent.setup();
    setup();

    expect(await screen.findByLabelText('Taxa de câmbio')).toHaveValue('5,2');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Taxa recusada pelo servidor');
  });
});

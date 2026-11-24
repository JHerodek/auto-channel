import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ManualEntryDialog } from '@/features/revenue/ManualEntryDialog';

const PROJECT_ID = 'p1';
const ENTRIES = '/api/v1/projects/p1/revenue/entries';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

/** fetch falso: registra cada chamada e responde sem rede. `entryStatus` força erro ao salvar. */
function stubApi(entryStatus = 201, entryProblem: Record<string, string> = {}) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const body: unknown = raw === '' ? undefined : (JSON.parse(raw) as unknown);
    calls.push({ method, path, body });
    if (path === '/api/v1/projects/p1/monetization/links' && method === 'GET') return json([]);
    if (path === ENTRIES && method === 'POST') {
      return entryStatus === 201
        ? json({ id: 'e1' }, 201)
        : json({ title: 'Lançamento duplicado', ...entryProblem }, entryStatus);
    }
    return json({ code: 'not_found' }, 404);
  });
  return calls;
}

function renderDialog(onSaved = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ManualEntryDialog projectId={PROJECT_ID} onSaved={onSaved} onCancel={vi.fn()} />
    </QueryClientProvider>,
  );
  return { onSaved };
}

describe('ManualEntryDialog', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o equivalente em USD ao vivo (BRL 50 com taxa 5)', async () => {
    stubApi();
    renderDialog();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Valor'), '50');
    await user.type(screen.getByLabelText(/Taxa/), '5');
    expect(await screen.findByText(/≈\s*US\$\s?10,00/)).toBeInTheDocument();
  });

  it('sem taxa para moeda estrangeira: mostra erro e desabilita o botão', async () => {
    stubApi();
    renderDialog();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Valor'), '50');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByText(/Informe a taxa/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Salvar lançamento' })).toBeDisabled();
  });

  it('marca o valor inválido com aria-invalid e aponta para a mensagem de erro', async () => {
    stubApi();
    renderDialog();
    const user = userEvent.setup();
    const amount = screen.getByLabelText('Valor');
    expect(amount).toHaveAttribute('aria-invalid', 'false');
    expect(amount).not.toHaveAttribute('aria-describedby');
    await user.type(amount, '0');
    await user.selectOptions(screen.getByLabelText(/Moeda/), 'USD');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    const error = await screen.findByText('Informe um valor maior que zero, como 250,00.');
    expect(amount).toHaveAttribute('aria-invalid', 'true');
    expect(amount).toHaveAttribute('aria-describedby', error.id);
  });

  it('envia o lançamento com valor em texto, taxa e fonte manual', async () => {
    const calls = stubApi();
    const { onSaved } = renderDialog();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Valor'), '250,00');
    await user.type(screen.getByLabelText(/Taxa/), '5');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1);
    });
    const post = calls.find((call) => call.method === 'POST' && call.path === ENTRIES);
    expect(post?.body).toMatchObject({
      stream: 'affiliate',
      amount: '250.00',
      currency: 'BRL',
      fx_rate: '5',
      monetization_link_id: null,
    });
  });

  it('mostra a mensagem do servidor quando o fluxo do dia já existe', async () => {
    stubApi(409, { detail: 'já existe lançamento deste fluxo neste dia; edite-o' });
    renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(
      await screen.findByText('já existe lançamento deste fluxo neste dia; edite-o'),
    ).toBeInTheDocument();
  });
});

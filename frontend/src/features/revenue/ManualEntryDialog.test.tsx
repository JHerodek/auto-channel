import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { axe } from 'jest-axe';
import { useState } from 'react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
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
interface Extra {
  linksStatus?: number;
  publicationsStatus?: number;
}

function stubApi(entryStatus = 201, entryProblem: Record<string, unknown> = {}, extra: Extra = {}) {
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
    if (path === '/api/v1/projects/p1/monetization/links' && method === 'GET') {
      return extra.linksStatus && extra.linksStatus >= 400
        ? json({ title: 'falhou' }, extra.linksStatus)
        : json([{ id: 'l1', name: 'Link A', url: 'https://x', network: 'n', tags: [] }]);
    }
    if (path === '/api/v1/projects/p1/publications' && method === 'GET') {
      return extra.publicationsStatus && extra.publicationsStatus >= 400
        ? json({ title: 'falhou' }, extra.publicationsStatus)
        : json({
            items: [{ id: 'pub1', title: 'Meu vídeo', platform: 'youtube' }],
            next_cursor: null,
          });
    }
    if (path === ENTRIES && method === 'POST') {
      return entryStatus === 201
        ? json({ id: 'e1' }, 201)
        : json({ title: 'Lançamento duplicado', ...entryProblem }, entryStatus);
    }
    return json({ code: 'not_found' }, 404);
  });
  return calls;
}

function renderDialog(
  onSaved = vi.fn(),
  onCancel = vi.fn(),
  timezone = 'America/Sao_Paulo',
  rate: { displayCurrency?: string; defaultFxRate?: string | null } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ManualEntryDialog
          projectId={PROJECT_ID}
          timezone={timezone}
          displayCurrency={rate.displayCurrency}
          defaultFxRate={rate.defaultFxRate}
          onSaved={onSaved}
          onCancel={onCancel}
        />
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { onSaved, onCancel, view };
}

/** Tela como em RevenuePage: o botão de abrir monta o diálogo e o pai o desmonta ao fechar. */
function Harness() {
  const [open, setOpen] = useState(false);
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <button
        type="button"
        onClick={() => {
          setOpen(true);
        }}
      >
        Novo lançamento
      </button>
      {open ? (
        <ManualEntryDialog
          projectId={PROJECT_ID}
          onSaved={() => {
            setOpen(false);
          }}
          onCancel={() => {
            setOpen(false);
          }}
        />
      ) : null}
    </QueryClientProvider>
  );
}

/**
 * jsdom não tem showModal/close nem o Esc nativo. Este polyfill reproduz o que o navegador faz:
 * showModal abre o diálogo e close fecha disparando `close`. O Esc é simulado por `cancel` + close().
 */
interface DialogMethods {
  showModal: (() => void) | undefined;
  close: ((returnValue?: string) => void) | undefined;
}
const originalDialog: DialogMethods = { showModal: undefined, close: undefined };

function installNativeDialogPolyfill() {
  const proto: DialogMethods = HTMLDialogElement.prototype;
  originalDialog.showModal = proto.showModal;
  originalDialog.close = proto.close;
  proto.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute('open', '');
  };
  proto.close = function close(this: HTMLDialogElement) {
    this.removeAttribute('open');
    this.dispatchEvent(new Event('close'));
  };
}

function removeNativeDialogPolyfill() {
  const proto: DialogMethods = HTMLDialogElement.prototype;
  proto.showModal = originalDialog.showModal;
  proto.close = originalDialog.close;
}

function pressEscape(dialog: HTMLDialogElement) {
  dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
  dialog.close();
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

  it('BRL abre com a taxa padrão preenchida; trocar a taxa envia a nova', async () => {
    const calls = stubApi();
    renderDialog(vi.fn(), vi.fn(), 'America/Sao_Paulo', {
      displayCurrency: 'BRL',
      defaultFxRate: '5.2000',
    });
    const user = userEvent.setup();
    const rate = screen.getByLabelText(/Taxa/);
    expect(rate).toHaveValue('5,2');
    await user.type(screen.getByLabelText('Valor'), '52');
    expect(await screen.findByText(/≈\s*US\$\s?10,00/)).toBeInTheDocument();
    await user.clear(rate);
    await user.type(rate, '5,5');
    expect(rate).toHaveValue('5,5');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(calls.some((call) => call.method === 'POST')).toBe(true);
    });
    const post = calls.find((call) => call.method === 'POST' && call.path === ENTRIES);
    expect(post?.body).toMatchObject({ currency: 'BRL', fx_rate: '5.5' });
  });

  it('sem taxa padrão, ou com outra moeda, o campo da taxa fica em branco', async () => {
    stubApi();
    renderDialog();
    expect(screen.getByLabelText(/Taxa/)).toHaveValue('');
    renderDialog(vi.fn(), vi.fn(), 'America/Sao_Paulo', {
      displayCurrency: 'BRL',
      defaultFxRate: '5.2',
    });
    await userEvent.selectOptions(screen.getAllByLabelText('Moeda')[1] as HTMLElement, 'EUR');
    expect(screen.getAllByLabelText(/Taxa/)[1]).toHaveValue('');
  });

  it('sem taxa para moeda estrangeira: o botão nasce habilitado e o submit mostra o alerta', async () => {
    const calls = stubApi();
    renderDialog();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Valor'), '50');
    const save = screen.getByRole('button', { name: 'Salvar lançamento' });
    expect(save).toBeEnabled();
    await user.click(save);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Informe a taxa: quantas unidades da moeda valem US$ 1.');
    expect(screen.getByLabelText(/Taxa/)).toHaveAttribute('aria-invalid', 'true');
    expect(calls.some((call) => call.method === 'POST')).toBe(false);
  });

  it('taxa com mais de 4 casas mostra mensagem específica', async () => {
    stubApi();
    renderDialog();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Valor'), '50');
    await user.type(screen.getByLabelText(/Taxa/), '5,12345');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Use no máximo 4 casas decimais na taxa.',
    );
  });

  it('mostra como o valor foi lido (1.234 vira 1.234,00)', async () => {
    stubApi();
    renderDialog();
    await userEvent.type(screen.getByLabelText('Valor'), '1.234');
    expect(await screen.findByText(/Será lido como 1\.234,00/)).toBeInTheDocument();
  });

  it('recusa data futura no fuso do projeto', async () => {
    const calls = stubApi();
    renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    const date = screen.getByLabelText('Data');
    fireEvent.change(date, { target: { value: '2999-01-01' } });
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('A data não pode ser no futuro.');
    expect(calls.some((call) => call.method === 'POST')).toBe(false);
  });

  it('oferece o tipo "Outros" e o rótulo "Tipo de receita"', () => {
    stubApi();
    renderDialog();
    expect(screen.getByLabelText('Tipo de receita')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Outros' })).toBeInTheDocument();
  });

  it('envia o vídeo escolhido como publication_id', async () => {
    const calls = stubApi();
    const { onSaved } = renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.selectOptions(
      await screen.findByLabelText('Vídeo (opcional)'),
      await screen.findByRole('option', { name: 'Meu vídeo (youtube)' }),
    );
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(onSaved).toHaveBeenCalled();
    });
    const post = calls.find((call) => call.method === 'POST' && call.path === ENTRIES);
    expect(post?.body).toMatchObject({ publication_id: 'pub1' });
  });

  it('link de afiliado só aparece para o tipo Afiliado e é limpo ao trocar', async () => {
    stubApi();
    renderDialog();
    const user = userEvent.setup();
    expect(await screen.findByLabelText(/Link de afiliado/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Tipo de receita'), 'sponsorship');
    expect(screen.queryByLabelText(/Link de afiliado/)).not.toBeInTheDocument();
    expect(screen.getByText(/só se aplicam ao tipo Afiliado/)).toBeInTheDocument();
  });

  it('falha ao carregar os links mostra erro com retry', async () => {
    stubApi(201, {}, { linksStatus: 500 });
    renderDialog();
    expect(
      await screen.findByText('Não foi possível carregar os links de afiliado.'),
    ).toBeVisible();
    expect(screen.getAllByRole('button', { name: 'Tentar de novo' }).length).toBeGreaterThan(0);
  });

  it('falha ao carregar os vídeos mostra erro com retry', async () => {
    stubApi(201, {}, { publicationsStatus: 500 });
    renderDialog();
    expect(
      await screen.findByText('Não foi possível carregar os vídeos do projeto.'),
    ).toBeVisible();
  });

  it('mapeia erros do servidor por campo (problem+json errors[])', async () => {
    stubApi(422, {
      code: 'validation.failed',
      errors: [{ field: 'body.amount', message: 'valor fora do limite' }],
    });
    renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    const error = await screen.findByText('valor fora do limite');
    expect(error).toHaveAttribute('role', 'alert');
    expect(screen.getByLabelText('Valor')).toHaveAttribute('aria-invalid', 'true');
  });

  it('mapeia o código revenue.date_in_future para o campo de data', async () => {
    stubApi(422, { code: 'revenue.date_in_future', title: 'Data no futuro' });
    renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByText('Data no futuro')).toBeInTheDocument();
    expect(screen.getByLabelText('Data')).toHaveAttribute('aria-invalid', 'true');
  });

  it('mostra "Salvando…" com aria-busy durante o envio', async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    stubApi();
    const base = globalThis.fetch;
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      const method = (
        input instanceof Request ? input.method : (init?.method ?? 'GET')
      ).toUpperCase();
      if (method === 'POST') await gate;
      return base(input, init);
    });
    renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    const busy = await screen.findByRole('button', { name: 'Salvando…' });
    expect(busy).toHaveAttribute('aria-busy', 'true');
    expect(busy).toBeDisabled();
    release();
  });

  it('ao salvar, mostra o toast de sucesso e chama onSaved', async () => {
    stubApi();
    const { onSaved } = renderDialog();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Moeda'), 'USD');
    await user.type(screen.getByLabelText('Valor'), '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(onSaved).toHaveBeenCalledTimes(1);
    });
    expect(await screen.findByText('Lançamento salvo.')).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade com o diálogo aberto', async () => {
    stubApi();
    const { view } = renderDialog();
    await screen.findByLabelText(/Link de afiliado/);
    expect(await axe(view.container)).toHaveNoViolations();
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

describe('ManualEntryDialog como modal nativo', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
    stubApi();
    installNativeDialogPolyfill();
  });
  afterEach(() => {
    removeNativeDialogPolyfill();
    vi.unstubAllGlobals();
  });

  it('abre com showModal: o diálogo fica aberto e tem nome acessível', () => {
    const showModal = vi.spyOn(HTMLDialogElement.prototype, 'showModal');
    renderDialog();
    const dialog = screen.getByRole('dialog', { name: 'Novo lançamento' });
    expect(dialog).toHaveAttribute('open');
    expect(showModal).toHaveBeenCalledTimes(1);
    expect(dialog).not.toHaveAttribute('aria-modal');
    expect(dialog).not.toHaveAttribute('role');
  });

  it('Esc fecha o diálogo e avisa o pai para desmontá-lo', async () => {
    const { onCancel } = renderDialog();
    const dialog = screen.getByRole<HTMLDialogElement>('dialog', { name: 'Novo lançamento' });
    pressEscape(dialog);
    await waitFor(() => {
      expect(onCancel).toHaveBeenCalledTimes(1);
    });
    expect(dialog).not.toHaveAttribute('open');
  });

  it('ao fechar, o foco volta ao botão que abriu o diálogo', async () => {
    render(<Harness />);
    const user = userEvent.setup();
    const opener = screen.getByRole('button', { name: 'Novo lançamento' });
    await user.click(opener);
    const dialog = screen.getByRole<HTMLDialogElement>('dialog', { name: 'Novo lançamento' });
    pressEscape(dialog);
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(opener).toHaveFocus();
  });

  it('salvar com sucesso desmonta o diálogo e devolve o foco ao botão', async () => {
    stubApi(201);
    render(<Harness />);
    const user = userEvent.setup();
    const opener = screen.getByRole('button', { name: 'Novo lançamento' });
    await user.click(opener);
    await user.type(screen.getByLabelText('Valor'), '250,00');
    await user.type(screen.getByLabelText(/Taxa/), '5');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(opener).toHaveFocus();
  });
});

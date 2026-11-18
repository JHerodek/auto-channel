import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { NamespaceForm } from '@/features/settings/NamespaceForm';
import { ProjectNamespaceForm } from '@/features/settings/ProjectNamespaceForm';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function backend(resolved: unknown, puts: unknown[], loadStatus = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const request = input instanceof Request ? input : new Request(String(input));
      if (request.method === 'PUT') {
        puts.push(JSON.parse(await request.clone().text()) as unknown);
        return json({ namespace: 'ai', value: {}, version: 1 });
      }
      return loadStatus === 200 ? json(resolved) : json({ title: 'Banco ocupado' }, loadStatus);
    }),
  );
}

function renderIn(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

const RESOLVED = {
  namespace: 'ai',
  values: { temperature: 0.2, model: 'm', hardware: true },
  origins: { temperature: 'global', model: 'global', hardware: 'system' },
};

describe('configuração global tipada', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('o PUT leva a camada global atual mais a mudança, sem copiar padrões do sistema', async () => {
    const puts: unknown[] = [];
    backend(RESOLVED, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    fireEvent.change(await screen.findByLabelText('Temperatura'), { target: { value: '0.9' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    // `model` já era global (mantido); `hardware` é do sistema (fica de fora); número é número.
    expect(puts[0]).toEqual({ temperature: 0.9, model: 'm' });
  });

  it('número inválido bloqueia o envio e mostra o erro no campo', async () => {
    const puts: unknown[] = [];
    backend(RESOLVED, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    fireEvent.change(await screen.findByLabelText('Temperatura'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText('Informe um número válido.')).toBeInTheDocument();
    expect(puts).toHaveLength(0);
  });

  it('Restaurar padrão tira o campo da camada global ao salvar', async () => {
    const puts: unknown[] = [];
    backend(RESOLVED, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    fireEvent.click(
      (await screen.findAllByRole('button', { name: 'Restaurar padrão' }))[1] as HTMLElement,
    );
    expect(screen.getByText('Volta ao padrão do sistema ao salvar.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ temperature: 0.2 });
  });

  it('falha ao carregar mostra a causa e permite tentar de novo', async () => {
    backend(RESOLVED, [], 503);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Banco ocupado');
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });
});

describe('configuração do projeto tipada', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('sobrescrever um número envia número, não texto', async () => {
    const puts: unknown[] = [];
    backend(RESOLVED, puts);
    renderIn(<ProjectNamespaceForm projectId="p1" namespace="ai" title="Modelos" />);

    fireEvent.click(await screen.findByRole('button', { name: 'Sobrescrever Temperatura' }));
    fireEvent.change(screen.getByRole('spinbutton', { name: 'Temperatura' }), {
      target: { value: '0.8' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ temperature: 0.8 });
    expect(await screen.findByText('Salvo')).toBeInTheDocument();
  });

  it('um booleano sobrescrito vira caixa de seleção e envia booleano', async () => {
    const puts: unknown[] = [];
    backend(RESOLVED, puts);
    renderIn(<ProjectNamespaceForm projectId="p1" namespace="ai" title="Modelos" />);

    fireEvent.click(await screen.findByRole('button', { name: /Sobrescrever hardware/ }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'hardware' }));
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ hardware: false });
  });

  it('erro do servidor ao salvar aparece como alerta', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : new Request(String(input));
        return Promise.resolve(
          request.method === 'PUT' ? json({ title: 'Valor inválido' }, 422) : json(RESOLVED),
        );
      }),
    );
    renderIn(<ProjectNamespaceForm projectId="p1" namespace="ai" title="Modelos" />);

    fireEvent.click(await screen.findByRole('button', { name: 'Sobrescrever Modelo' }));
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Valor inválido');
  });
});

describe('limites locais de IA (rpm/rpd)', () => {
  const LIMITS = {
    namespace: 'ai',
    values: { rpm: 5, rpd: 100 },
    origins: { rpm: 'system', rpd: 'system' },
  };

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra rótulo e ajuda, e edita o valor como número', async () => {
    const puts: unknown[] = [];
    backend(LIMITS, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    const rpm = await screen.findByLabelText('Limite local (requisições por minuto)');
    expect(screen.getAllByText(/Vazio = sem limite local/)).toHaveLength(2);
    fireEvent.change(rpm, { target: { value: '12' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ rpm: 12 });
  });

  it('campo vazio vira null (sem limite local), não erro', async () => {
    const puts: unknown[] = [];
    backend(LIMITS, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    fireEvent.change(await screen.findByLabelText('Limite local (requisições por dia)'), {
      target: { value: '' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ rpd: null });
  });

  it('valor menor que 1 ou fracionário bloqueia o envio', async () => {
    const puts: unknown[] = [];
    backend(LIMITS, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    fireEvent.change(await screen.findByLabelText('Limite local (requisições por minuto)'), {
      target: { value: '0' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByText(/maior ou igual a 1/)).toBeInTheDocument();
    expect(puts).toHaveLength(0);
  });

  it('limite já desligado (null) aparece vazio e pode voltar a ter número', async () => {
    const puts: unknown[] = [];
    backend({ namespace: 'ai', values: { rpm: null }, origins: { rpm: 'global' } }, puts);
    renderIn(<NamespaceForm namespace="ai" title="Modelos" />);

    const rpm = await screen.findByLabelText('Limite local (requisições por minuto)');
    expect(rpm).toHaveValue(null);
    fireEvent.change(rpm, { target: { value: '8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(puts).toHaveLength(1);
    });
    expect(puts[0]).toEqual({ rpm: 8 });
  });
});

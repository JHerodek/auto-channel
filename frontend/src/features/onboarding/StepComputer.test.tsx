import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render as rtlRender, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { StepComputer } from './StepComputer';

// O componente lê o servidor pelo TanStack Query: cada teste tem o seu cliente, sem cache.
function render(ui: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return rtlRender(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const RESULT = {
  realtime_factor: 1.2,
  cpu_count: 8,
  ram_gb: 16,
  recommendation: { resolution: '720p', preset: 'veryfast', slots: 1, encoder: 'libx264' },
};

type Call = { method: string; path: string };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Backend falso: a medição já tem resultado; o apply responde conforme `applyStatus`. */
function fakeBackend(calls: Call[], applyStatus = 200) {
  return (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const raw = input instanceof Request ? input.url : String(input);
    const url = new URL(raw, 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({ method, path: url.pathname });
    if (url.pathname === '/api/v1/system/benchmark' && method === 'GET') {
      return Promise.resolve(json(RESULT));
    }
    if (url.pathname === '/api/v1/system/benchmark/actions/apply' && method === 'POST') {
      return Promise.resolve(
        applyStatus === 200
          ? json({ applied: { video: { resolution: '720p' } } })
          : json({ title: 'Nenhuma medição para aplicar', detail: 'Meça antes.' }, applyStatus),
      );
    }
    return Promise.resolve(json({ detail: 'não previsto no teste' }, 404));
  };
}

describe('StepComputer', () => {
  let calls: Call[];

  beforeEach(() => {
    calls = [];
    delete (window as unknown as { autochannel?: unknown }).autochannel;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    delete (window as unknown as { autochannel?: unknown }).autochannel;
  });

  it('é pulável sem chamar a API e não mostra GPU fora do desktop', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls));
    const onDone = vi.fn();
    render(<StepComputer onDone={onDone} />);

    expect(screen.getByRole('heading', { name: 'Seu computador' })).toBeInTheDocument();
    expect(screen.queryByText(/Placa de vídeo/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ajustar depois' }));

    expect(onDone).toHaveBeenCalledTimes(1);
    expect(calls).toEqual([]);
  });

  it('mostra a GPU quando a ponte do desktop informa uma NVIDIA', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls));
    (window as unknown as { autochannel: unknown }).autochannel = {
      gpuInfo: () => Promise.resolve({ vendor: 'nvidia', name: 'RTX 3060', vramMb: 12288 }),
    };
    render(<StepComputer onDone={vi.fn()} />);

    expect(await screen.findByText(/RTX 3060 \(12 GB de memória\)/)).toBeInTheDocument();
  });

  it('mede, mostra o resultado em linguagem simples e aplica a sugestão', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls));
    const onDone = vi.fn();
    render(<StepComputer onDone={onDone} />);

    await userEvent.click(screen.getByRole('button', { name: 'Medir meu computador' }));
    expect(await screen.findByRole('status')).toHaveTextContent(
      'gera vídeo cerca de 1,2× mais rápido que a duração dele; usaremos 720p.',
    );
    await userEvent.click(screen.getByRole('button', { name: 'Usar esta configuração' }));

    await waitFor(() => {
      expect(onDone).toHaveBeenCalledTimes(1);
    });
    expect(calls).toContainEqual({ method: 'GET', path: '/api/v1/system/benchmark' });
    expect(calls).toContainEqual({
      method: 'POST',
      path: '/api/v1/system/benchmark/actions/apply',
    });
  });

  it('mostra o erro quando aplicar falha e não avança sozinho', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls, 409));
    const onDone = vi.fn();
    render(<StepComputer onDone={onDone} />);

    await userEvent.click(screen.getByRole('button', { name: 'Medir meu computador' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Usar esta configuração' }));

    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });

  it('não tem violações de acessibilidade no início nem com resultado', async () => {
    vi.stubGlobal('fetch', fakeBackend(calls));
    const { container } = render(<StepComputer onDone={vi.fn()} />);
    expect(await axe(container)).toHaveNoViolations();

    await userEvent.click(screen.getByRole('button', { name: 'Medir meu computador' }));
    await screen.findByRole('status');
    expect(await axe(container)).toHaveNoViolations();
  });
});

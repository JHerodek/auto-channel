import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import { urlOf } from '@/lib/text';

import { InsightsPanel } from './InsightsPanel';
import { RetentionChart } from './RetentionChart';
import { ViewsChart } from './ViewsChart';

afterEach(() => {
  vi.unstubAllGlobals();
});

const DROPS = [
  {
    scene_id: 's1',
    index: 1,
    start_ratio: 0,
    end_ratio: 0.5,
    retention_at_start: 1,
    retention_at_end: 0.9,
    drop: 0.1,
  },
  {
    scene_id: 's2',
    index: 2,
    start_ratio: 0.5,
    end_ratio: 1,
    retention_at_start: 0.9,
    retention_at_end: 0.4,
    drop: 0.5,
  },
];
const MARKERS = DROPS.map((d) => ({
  scene_id: d.scene_id,
  index: d.index,
  start_ratio: d.start_ratio,
  narration: `fala ${String(d.index)}`,
}));

describe('RetentionChart (acessibilidade)', () => {
  it('rotula a maior queda, estiliza a cena selecionada e narra em região polida', async () => {
    const { container } = render(
      <RetentionChart curve={[1, 0.9, 0.4]} markers={MARKERS} drops={DROPS} />,
    );
    const user = userEvent.setup();
    const worst = screen.getByRole('button', { name: /Cena 2.*maior queda/ });
    expect(worst.className).toContain('--chart-3');
    expect(container.innerHTML).not.toContain('var(--warning)');
    await user.click(screen.getByRole('button', { name: /Cena 1:/ }));
    expect(screen.getByRole('button', { name: /Cena 1:/ })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /Cena 1:/ }).className).toContain('bg-accent');
    const live = container.querySelector('[aria-live="polite"]');
    expect(live).toHaveTextContent('fala 1');
  });

  it('a tabela para leitor de tela traz a coluna "Queda"', () => {
    render(<RetentionChart curve={[1, 0.9, 0.4]} markers={MARKERS} drops={DROPS} />);
    expect(screen.getByRole('columnheader', { name: 'Queda' })).toBeInTheDocument();
    expect(screen.getAllByRole('cell', { name: '50%' }).length).toBeGreaterThan(0);
  });
});

describe('ViewsChart (acessibilidade)', () => {
  it('esconde o SVG dos leitores de tela e mantém a tabela', () => {
    const { container } = render(
      <ViewsChart data={[{ date: '2026-11-20', value: 5 }]} label="Views" />,
    );
    expect(container.querySelector('[aria-hidden="true"]')).not.toBeNull();
    expect(screen.getByRole('table')).toBeInTheDocument();
  });
});

function insight(applied: boolean, id = 'i1', finding = 'Queda na cena 2') {
  return {
    id,
    report_id: 'r1',
    finding,
    evidence: ['a'],
    recommendation: 'b',
    prompt_instruction: 'c',
    applied,
    created_at: '2026-11-24T12:00:00Z',
  };
}

describe('InsightsPanel (feedback)', () => {
  it('nomeia o insight no botão, mostra a causa e qual insight falhou, e invalida prompts', async () => {
    let applyOk = false;
    vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
      const url = new URL(urlOf(input), 'http://localhost');
      const res = (b: unknown, s = 200) =>
        Promise.resolve(
          new Response(JSON.stringify(b), {
            status: s,
            headers: { 'content-type': 'application/json' },
          }),
        );
      if (url.pathname.endsWith('/insights'))
        return res([insight(false), insight(false, 'i2', 'Outra')]);
      if (url.pathname.endsWith('/actions/apply'))
        return applyOk ? res(insight(true)) : res({ title: 'Prompt travado' }, 409);
      return res({}, 404);
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spy = vi.spyOn(client, 'invalidateQueries');
    render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <InsightsPanel projectId="p1" />
        </ToastProvider>
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole('button', { name: 'Aplicar ao prompt: Queda na cena 2' }),
    );
    await user.click(await screen.findByRole('button', { name: 'Aplicar' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Queda na cena 2');
    expect(alert).toHaveTextContent('Prompt travado');

    applyOk = true;
    await user.click(screen.getByRole('button', { name: 'Aplicar ao prompt: Queda na cena 2' }));
    await user.click(await screen.findByRole('button', { name: 'Aplicar' }));
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Insight aplicado');
    });
    expect(spy.mock.calls.some((c) => typeof c[0]?.predicate === 'function')).toBe(true);
  });
});

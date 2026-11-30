import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { InsightsPanel } from './InsightsPanel';
import type { InsightReport } from './InsightsPanel';

const REPORT: InsightReport = {
  id: 'r1',
  period: 'd7',
  created_at: '2026-12-09T12:00:00Z',
  applied: false,
  applied_index: null,
  discarded: 1,
  insights: [
    {
      index: 0,
      finding: 'Queda de 27% na cena 2 logo após o gancho',
      evidence: ['cena 2: 0,82 → 0,55'],
      recommendation: 'Abra a cena 2 com uma pergunta',
      prompt_instruction: 'Comece a cena 2 com uma pergunta direta',
    },
  ],
};

function renderPanel(reports: InsightReport[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <InsightsPanel projectId="p1" reports={reports} />
    </QueryClientProvider>,
  );
}

describe('InsightsPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o texto exato da diretriz antes de aplicar e envia o índice confirmado', async () => {
    const bodies: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        if (!(input instanceof Request)) return new Response('{}', { status: 200 });
        const url = new URL(input.url);
        if (url.pathname.endsWith('/actions/apply')) {
          bodies.push(await input.json());
          return new Response(JSON.stringify({ template_version: 1 }), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          });
        }
        return new Response('{}', { status: 200, headers: { 'content-type': 'application/json' } });
      }),
    );

    renderPanel([REPORT]);
    await userEvent.click(screen.getByRole('button', { name: 'Aplicar ao prompt' }));
    expect(screen.getByText('Comece a cena 2 com uma pergunta direta')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Aplicar', exact: true }));
    await waitFor(() => {
      expect(bodies).toEqual([{ index: 0 }]);
    });
  });

  it('mostra o selo "Aplicado" quando o achado já está ativo', () => {
    renderPanel([{ ...REPORT, applied: true, applied_index: 0 }]);
    expect(screen.getByText('Aplicado')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Desfazer' })).toBeInTheDocument();
  });
});

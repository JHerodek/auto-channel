import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { InsightsPanel } from './InsightsPanel';

const PROJECT_ID = 'p1';
const INSTRUCTION = 'Comece cada gancho com uma pergunta direta.';

function insight(applied: boolean) {
  return {
    id: 'i1',
    report_id: 'r1',
    finding: 'Queda de 27% na cena 2 da retenção',
    evidence: ['cena 2: 0,82 → 0,55'],
    recommendation: 'Reforce o gancho da cena 2.',
    prompt_instruction: INSTRUCTION,
    applied,
    created_at: '2026-11-24T12:00:00Z',
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Fake do backend: a lista reflete o último apply/revert, como o servidor faria. */
function stubInsightsApi(empty = false) {
  let applied = false;
  const posted: string[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost');
    const method = init?.method ?? (input instanceof Request ? input.method : 'GET');
    if (url.pathname === `/api/v1/projects/${PROJECT_ID}/insights` && method === 'GET') {
      return Promise.resolve(json(empty ? [] : [insight(applied)]));
    }
    if (url.pathname.endsWith('/actions/apply') && method === 'POST') {
      posted.push(url.pathname);
      applied = true;
      return Promise.resolve(json(insight(true)));
    }
    if (url.pathname.endsWith('/actions/revert') && method === 'POST') {
      posted.push(url.pathname);
      applied = false;
      return Promise.resolve(json(insight(false)));
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
  return posted;
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <InsightsPanel projectId={PROJECT_ID} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('InsightsPanel', () => {
  it('mostra o texto da diretriz antes de aplicar e só chama apply ao confirmar', async () => {
    const posted = stubInsightsApi();
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: /^Aplicar ao prompt/ }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(INSTRUCTION)).toBeInTheDocument();
    expect(posted).toHaveLength(0);

    await user.click(within(dialog).getByRole('button', { name: 'Aplicar' }));

    expect(await screen.findByText('Aplicado')).toBeInTheDocument();
    expect(posted).toEqual([`/api/v1/projects/${PROJECT_ID}/insights/i1/actions/apply`]);
  });

  it('cancelar o diálogo não chama a API', async () => {
    const posted = stubInsightsApi();
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: /^Aplicar ao prompt/ }));
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancelar' }),
    );

    expect(posted).toHaveLength(0);
    expect(screen.queryByText('Aplicado')).not.toBeInTheDocument();
  });

  it('desfazer volta o insight ao estado não aplicado', async () => {
    const posted = stubInsightsApi();
    const user = userEvent.setup();
    renderPanel();

    await user.click(await screen.findByRole('button', { name: /^Aplicar ao prompt/ }));
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Aplicar' }),
    );
    await user.click(await screen.findByRole('button', { name: /^Desfazer/ }));

    expect(await screen.findByRole('button', { name: /^Aplicar ao prompt/ })).toBeInTheDocument();
    expect(posted.at(-1)).toBe(`/api/v1/projects/${PROJECT_ID}/insights/i1/actions/revert`);
  });

  it('explica quando os insights chegam (D+7) no estado vazio, sem ação', async () => {
    stubInsightsApi(true);
    renderPanel();

    expect(await screen.findByText('Ainda não há insights de retenção')).toBeInTheDocument();
    expect(screen.getByText(/D\+7/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Aplicar/ })).not.toBeInTheDocument();
  });
});

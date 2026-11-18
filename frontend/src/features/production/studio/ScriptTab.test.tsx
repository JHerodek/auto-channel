import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ScriptTab } from './ScriptTab';

const SCRIPT = {
  id: 's1',
  version: 2,
  kind: 'long',
  content: { hook: 'Gancho', summary: 'Resumo', cta: 'Inscreva-se', disclaimer: 'Aviso' },
  guardrail_report: { severity: 'blocking', findings: [] },
  model: 'gemini',
  created_at: '2026-11-18T12:00:00Z',
  scenes: [
    {
      position: 0,
      section: 'hook',
      narration_text: 'Primeira narração com texto suficiente.',
      caption_text: 'Legenda um',
      visual_query_en: 'calm room',
      target_duration_s: 20,
      content_hash: 'h0',
    },
  ],
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** fetch falso do roteiro: registra método, caminho e corpo de cada chamada. */
function stubScript(script: unknown): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    // O cliente OpenAPI entrega um Request: o corpo está nele, não em `init`.
    const text =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    const body = text ? (JSON.parse(text) as unknown) : null;
    calls.push({ method, path, body });
    if (path.endsWith('/script') && method === 'GET') return json(script);
    if (path.endsWith('/script') && method === 'PUT') return json({ ...SCRIPT, version: 3 });
    if (path.endsWith('/scripts')) return json([]);
    return json({ code: 'not_found' }, 404);
  });
  return calls;
}

function renderTab(allowedActions: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ScriptTab projectId="p1" productionId="prod1" allowedActions={allowedActions} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ScriptTab', () => {
  it('disables approval and says why while the guardrails report blocks', async () => {
    stubScript(SCRIPT);
    renderTab(['approve-script']);

    const approve = await screen.findByRole('button', { name: 'Aprovar roteiro' });
    expect(approve).toBeDisabled();
    expect(screen.getByText('Corrija os itens de bloqueio antes de aprovar.')).toBeInTheDocument();
    expect(screen.getByText('Bloqueio')).toBeInTheDocument();
  });

  it('saves an edited narration as a new version with a PUT', async () => {
    const calls = stubScript({
      ...SCRIPT,
      guardrail_report: { severity: 'none', findings: [] },
    });
    renderTab(['approve-script']);
    const user = userEvent.setup();

    const narration = await screen.findByLabelText('Narração');
    await user.clear(narration);
    await user.type(narration, 'Narração revisada pelo usuário.');
    await user.click(screen.getByRole('button', { name: 'Salvar nova versão' }));

    await waitFor(() => {
      expect(calls.some((call) => call.method === 'PUT')).toBe(true);
    });
    const put = calls.find((call) => call.method === 'PUT');
    expect(put?.path).toBe('/api/v1/projects/p1/productions/prod1/script');
    const sent = put?.body as { scenes: { narration_text: string }[]; hook: string };
    expect(sent.scenes[0]?.narration_text).toBe('Narração revisada pelo usuário.');
    expect(sent.hook).toBe('Gancho');
    expect(await screen.findByRole('status')).toHaveTextContent('Nova versão salva.');
  });

  it('does not approve a script while there are unsaved edits', async () => {
    stubScript({ ...SCRIPT, guardrail_report: { severity: 'none', findings: [] } });
    renderTab(['approve-script']);
    const user = userEvent.setup();

    const approve = await screen.findByRole('button', { name: 'Aprovar roteiro' });
    expect(approve).toBeEnabled();
    await user.type(await screen.findByLabelText('Narração'), ' extra');
    expect(approve).toBeDisabled();
    expect(screen.getByText('Salve as edições antes de aprovar o roteiro.')).toBeInTheDocument();
  });
});

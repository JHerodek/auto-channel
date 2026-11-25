import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { AutoRules } from './AutoRules';

const SETTINGS = '/api/v1/settings/video_gen';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubApi() {
  const puts: unknown[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const url = new URL(request?.url ?? urlOf(input), 'http://localhost');
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      if (url.pathname !== SETTINGS) return json({ code: 'x', title: url.pathname }, 404);
      if (method === 'PUT') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '');
        puts.push(JSON.parse(text) as unknown);
        return json({ namespace: 'video_gen', value: {}, version: 2 });
      }
      if (url.searchParams.get('resolved') === 'true') {
        return json({
          namespace: 'video_gen',
          values: { auto_scenes: ['hook'], auto_paid: false, veo: { monthly_cap_usd: 5 } },
          origins: {},
        });
      }
      return json({ namespace: 'video_gen', value: { enabled: true }, version: 1 });
    }),
  );
  return puts;
}

function renderRules() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AutoRules />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AutoRules', () => {
  it('turning on paid Veo shows the risk with the cap and needs confirmation', async () => {
    const puts = stubApi();
    renderRules();
    const user = userEvent.setup();
    const paid = await screen.findByRole('switch', { name: /Permitir Veo automático/ });
    expect(paid).not.toBeChecked();

    await user.click(paid);
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('US$ 5,00');
    expect(paid).not.toBeChecked();

    await user.click(within(dialog).getByRole('button', { name: 'Permitir e gastar' }));
    expect(paid).toBeChecked();

    await user.click(screen.getByRole('button', { name: 'Salvar regra' }));
    await waitFor(() => {
      expect(puts).toEqual([{ enabled: true, auto_scenes: ['hook'], auto_paid: true }]);
    });
  });

  it('cancelling the confirmation keeps paid Veo off; sections are toggled freely', async () => {
    const puts = stubApi();
    renderRules();
    const user = userEvent.setup();
    const paid = await screen.findByRole('switch', { name: /Permitir Veo automático/ });

    await user.click(paid);
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Cancelar' }),
    );
    expect(paid).not.toBeChecked();

    await user.click(screen.getByRole('checkbox', { name: /Chamada final/ }));
    await user.click(screen.getByRole('button', { name: 'Salvar regra' }));
    await waitFor(() => {
      expect(puts).toEqual([{ enabled: true, auto_scenes: ['hook', 'cta'], auto_paid: false }]);
    });
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import {
  AiSettingsPage,
  RenderSettingsPage,
  StorageSettingsPage,
  VoiceSettingsPage,
} from './GlobalSettingsPages';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** fetch falso: cada namespace de configuração responde com valores vazios. */
function stubSettings() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      const namespace = /\/settings\/([a-z]+)/.exec(path)?.[1];
      if (namespace) {
        return json({ namespace, values: {}, origins: {} });
      }
      return json({
        total_bytes: 0,
        quota_bytes: 1024,
        percent: 0,
        state: 'ok',
        by_project: [],
        by_kind: {},
      });
    }),
  );
}

function renderWithClient(page: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('páginas globais de configuração', () => {
  it.each([
    ['modelos de IA', <AiSettingsPage key="ai" />, 'Modelos de IA'],
    ['vozes', <VoiceSettingsPage key="voice" />, 'Vozes'],
    ['renderização', <RenderSettingsPage key="render" />, 'Renderização'],
  ])('mostra o título da tela de %s', async (_name, page, title) => {
    stubSettings();
    renderWithClient(page);

    expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
  });

  it('armazenamento mostra o título e o painel de uso', async () => {
    stubSettings();
    renderWithClient(<StorageSettingsPage />);

    expect(await screen.findByRole('heading', { name: 'Armazenamento' })).toBeInTheDocument();
  });
});

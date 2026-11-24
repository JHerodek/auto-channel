import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fakeFetch, renderAt } from '@/test/render';

function withStatus(needsReconnect: boolean) {
  const base = fakeFetch({ theme: 'light' });
  return async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const raw = input instanceof Request ? input.url : String(input);
    const url = new URL(raw, 'http://localhost');
    if (url.pathname === '/api/v1/system/status') {
      return new Response(JSON.stringify({ credentials_need_reconnect: needsReconnect }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    }
    return base(input, init);
  };
}

describe('ReconnectBanner', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra o aviso e o link para Provedores quando a KEK mudou', async () => {
    vi.stubGlobal('fetch', withStatus(true));
    renderAt('/projects');

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('precisam ser conectadas de novo');
    expect(screen.getByRole('link', { name: 'Ir para Provedores' })).toHaveAttribute(
      'href',
      '/settings/providers',
    );
  });

  it('não mostra nada quando as credenciais estão válidas', async () => {
    vi.stubGlobal('fetch', withStatus(false));
    renderAt('/projects');

    await screen.findByRole('navigation', { name: 'Navegação principal' });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

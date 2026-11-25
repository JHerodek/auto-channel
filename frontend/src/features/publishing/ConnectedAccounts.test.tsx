import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { CONNECT_TIMEOUT_MS, ConnectedAccounts, isGoogleAuthorizeUrl } from './ConnectedAccounts';

const STATUS = '/api/v1/projects/p1/publishing-status';
const START = '/api/v1/projects/p1/oauth/youtube/start';
const DISCONNECT = '/api/v1/projects/p1/oauth/youtube/actions/disconnect';
const GOOGLE = 'https://accounts.google.com/o/oauth2/v2/auth?state=abc';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface World {
  connected: boolean;
  authorizeUrl: string;
  startResponse: () => Response;
  disconnectFails: boolean;
  calls: string[];
}

function makeWorld(patch: Partial<World> = {}): World {
  const world: World = {
    connected: false,
    authorizeUrl: GOOGLE,
    startResponse: () => json({ authorize_url: world.authorizeUrl, scopes: [], expires_in_s: 600 }),
    disconnectFails: false,
    calls: [],
    ...patch,
  };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    world.calls.push(`${method} ${path}`);
    if (path === STATUS)
      return Promise.resolve(
        json({ youtube: { connected: world.connected, audit_approved: false } }),
      );
    if (path === '/api/v1/projects/p1/platforms')
      return Promise.resolve(json({ accounts: [], unavailable: [] }));
    if (path === START && method === 'POST') return Promise.resolve(world.startResponse());
    if (path === DISCONNECT && method === 'POST') {
      if (world.disconnectFails)
        return Promise.resolve(json({ title: 'Falhou', status: 500 }, 500));
      world.connected = false;
      return Promise.resolve(
        json({ status: 'disconnected', disconnected_accounts: 1, remote_revoked: true }),
      );
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
  return world;
}

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ConnectedAccounts projectId="p1" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** O cartão do YouTube: a tela tem outros cartões com os mesmos textos de estado. */
function youtube() {
  return within(screen.getByRole('article', { name: 'YouTube' }));
}

let openSpy: ReturnType<typeof vi.fn>;

beforeEach(() => {
  openSpy = vi.fn(() => null);
  vi.stubGlobal('open', openSpy);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('isGoogleAuthorizeUrl', () => {
  it('accepts only https accounts.google.com', () => {
    expect(isGoogleAuthorizeUrl(GOOGLE)).toBe(true);
    expect(isGoogleAuthorizeUrl('http://accounts.google.com/x')).toBe(false);
    expect(isGoogleAuthorizeUrl('https://accounts.google.com.evil.test/x')).toBe(false);
    expect(isGoogleAuthorizeUrl('javascript:alert(1)')).toBe(false);
    expect(isGoogleAuthorizeUrl(undefined)).toBe(false);
  });
});

describe('ConnectedAccounts', () => {
  it('shows the disconnected state and opens Google in a new tab on connect', async () => {
    const world = makeWorld();
    renderSection();
    await youtube().findByText('Desconectada');
    await userEvent.click(youtube().getByRole('button', { name: 'Conectar o YouTube' }));
    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(GOOGLE, '_blank', 'noopener,noreferrer');
    });
    expect(world.calls).toContain(`POST ${START}`);
    expect(youtube().getByText('Aguardando a autorização no Google…')).toBeTruthy();
    expect(youtube().getByRole('link', { name: 'Abrir a página do Google de novo' })).toBeTruthy();
  });

  it('refuses to open a non-Google authorize url', async () => {
    makeWorld({ authorizeUrl: 'https://evil.test/auth' });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Conectar o YouTube' }));
    expect((await youtube().findByRole('alert')).textContent).toContain('endereço de autorização');
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('points to the credentials when the OAuth client is missing', async () => {
    makeWorld({
      startResponse: () =>
        json({ title: 'x', status: 409, code: 'oauth.client_not_configured' }, 409),
    });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Conectar o YouTube' }));
    const alert = await youtube().findByRole('alert');
    expect(alert.textContent).toContain('cliente OAuth do Google');
    expect(
      within(alert).getByRole('link', { name: 'Ir para as credenciais' }).getAttribute('href'),
    ).toBe('/settings/providers');
  });

  it('shows a generic alert for other start errors', async () => {
    makeWorld({ startResponse: () => json({ title: 'x', status: 500 }, 500) });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Conectar o YouTube' }));
    expect((await youtube().findByRole('alert')).textContent).toContain('Não foi possível iniciar');
  });

  it('polls until connected, then stops waiting and shows the connected state', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld();
    renderSection();
    await youtube().findByText('Desconectada');
    await userEvent.click(youtube().getByRole('button', { name: 'Conectar o YouTube' }), {});
    await youtube().findByText('Aguardando a autorização no Google…');
    const before = world.calls.filter((call) => call === `GET ${STATUS}`).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4100);
    });
    expect(world.calls.filter((call) => call === `GET ${STATUS}`).length).toBeGreaterThan(before);
    world.connected = true;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(await youtube().findByText('Conectada')).toBeTruthy();
    expect(youtube().getByText('Conta do YouTube conectada.')).toBeTruthy();
    expect(youtube().queryByText('Aguardando a autorização no Google…')).toBeNull();
    const after = world.calls.filter((call) => call === `GET ${STATUS}`).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(world.calls.filter((call) => call === `GET ${STATUS}`).length).toBe(after);
    expect(youtube().getByRole('button', { name: 'Desconectar o YouTube' })).toBeTruthy();
  });

  it('times out with an alert and lets the user retry', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld();
    renderSection();
    await youtube().findByText('Desconectada');
    await userEvent.click(youtube().getByRole('button', { name: 'Conectar o YouTube' }));
    await youtube().findByText('Aguardando a autorização no Google…');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(CONNECT_TIMEOUT_MS + 100);
    });
    expect((await youtube().findByRole('alert')).textContent).toContain(
      'não foi concluída a tempo',
    );
    await userEvent.click(youtube().getByRole('button', { name: 'Tentar de novo' }));
    await youtube().findByText('Aguardando a autorização no Google…');
    expect(world.calls.filter((call) => call === `POST ${START}`).length).toBe(2);
  });

  it('cancels the wait and stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld();
    renderSection();
    await youtube().findByText('Desconectada');
    await userEvent.click(youtube().getByRole('button', { name: 'Conectar o YouTube' }));
    await userEvent.click(await youtube().findByRole('button', { name: 'Cancelar' }));
    expect(youtube().getByRole('button', { name: 'Conectar o YouTube' })).toBeTruthy();
    const count = world.calls.filter((call) => call === `GET ${STATUS}`).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(world.calls.filter((call) => call === `GET ${STATUS}`).length).toBe(count);
  });

  it('disconnects only after the confirmation dialog', async () => {
    const world = makeWorld({ connected: true });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Desconectar o YouTube' }));
    expect(world.calls).not.toContain(`POST ${DISCONNECT}`);
    const dialog = screen.getByRole('dialog');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Desconectar' }));
    await youtube().findByText('Conta do YouTube desconectada.');
    expect(world.calls).toContain(`POST ${DISCONNECT}`);
    expect(await youtube().findByText('Desconectada')).toBeTruthy();
    expect(youtube().getByRole('button', { name: 'Conectar o YouTube' })).toBeTruthy();
  });

  it('cancelling the dialog does not disconnect', async () => {
    const world = makeWorld({ connected: true });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Desconectar o YouTube' }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }),
    );
    expect(world.calls).not.toContain(`POST ${DISCONNECT}`);
  });

  it('shows an alert when disconnecting fails', async () => {
    makeWorld({ connected: true, disconnectFails: true });
    renderSection();
    await userEvent.click(await youtube().findByRole('button', { name: 'Desconectar o YouTube' }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Desconectar' }),
    );
    expect((await youtube().findByRole('alert')).textContent).toContain(
      'Não foi possível desconectar',
    );
  });

  it('never renders secrets or tokens', async () => {
    makeWorld({ connected: true });
    const { container } = renderSection();
    await youtube().findByText('Conectada');
    expect(container.textContent).not.toMatch(/secret|token|refresh|client_id/i);
  });
});

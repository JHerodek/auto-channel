import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { NetworkConnectionCard } from './NetworkConnectionCard';
import {
  NETWORK_CONNECT_TIMEOUT_MS,
  isAuthorizeUrlFor,
  type ConnectablePlatform,
} from './useNetworkConnection';

const PLATFORMS = '/api/v1/projects/p1/platforms';
const AUTHORIZE: Record<ConnectablePlatform, string> = {
  tiktok: 'https://www.tiktok.com/v2/auth/authorize/?state=abc',
  instagram: 'https://www.instagram.com/oauth/authorize?state=abc',
  facebook: 'https://www.facebook.com/v21.0/dialog/oauth?state=abc',
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface World {
  status: string | null;
  authorizeUrl: string | null;
  startResponse: (() => Response) | null;
  disconnectResponse: (() => Response) | null;
  pendingPages: { page_id: string; name: string }[] | null;
  selectResponse: (() => Response) | null;
  cancelResponse: (() => Response) | null;
  calls: string[];
  bodies: unknown[];
}

function makeWorld(platform: ConnectablePlatform, patch: Partial<World> = {}): World {
  const world: World = {
    status: null,
    authorizeUrl: null,
    startResponse: null,
    disconnectResponse: null,
    pendingPages: null,
    selectResponse: null,
    cancelResponse: null,
    calls: [],
    bodies: [],
    ...patch,
  };
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    world.calls.push(`${method} ${path}`);
    if (path === PLATFORMS) {
      const accounts = world.status
        ? [
            {
              id: '11111111-1111-4111-8111-111111111111',
              platform,
              label: 'Minha conta',
              status: world.status,
              capabilities: {},
              quota: null,
            },
          ]
        : [];
      return json({ accounts, unavailable: [] });
    }
    if (path === `/api/v1/projects/p1/oauth/${platform}/start` && method === 'POST') {
      const text =
        input instanceof Request
          ? await input.clone().text()
          : typeof init?.body === 'string'
            ? init.body
            : '';
      world.bodies.push(text ? JSON.parse(text) : null);
      if (world.startResponse) return world.startResponse();
      return json({ authorize_url: world.authorizeUrl ?? AUTHORIZE[platform], expires_in_s: 600 });
    }
    if (path === `/api/v1/projects/p1/oauth/${platform}/actions/disconnect` && method === 'POST') {
      if (world.disconnectResponse) return world.disconnectResponse();
      world.status = null;
      return json({ status: 'disconnected', disconnected_accounts: 1 });
    }
    const facebook = '/api/v1/projects/p1/oauth/facebook';
    if (path === `${facebook}/pending-pages`) {
      if (world.pendingPages === null) {
        return json({ title: 'x', status: 409, code: 'oauth.no_pending_selection' }, 409);
      }
      return json({ pages: world.pendingPages, expires_at: '2026-11-25T12:10:00Z' });
    }
    if (path === `${facebook}/select-page` && method === 'POST') {
      const text =
        input instanceof Request
          ? await input.clone().text()
          : typeof init?.body === 'string'
            ? init.body
            : '';
      world.bodies.push(text ? JSON.parse(text) : null);
      if (world.selectResponse) return world.selectResponse();
      world.pendingPages = null;
      world.status = 'connected';
      return json({ status: 'connected', page_id: 'p2', name: 'Página 2' });
    }
    if (path === `${facebook}/cancel-selection` && method === 'POST') {
      if (world.cancelResponse) return world.cancelResponse();
      world.pendingPages = null;
      return json({ status: 'cancelled' });
    }
    return json({ code: 'not_found' }, 404);
  });
  return world;
}

function renderCard(platform: ConnectablePlatform) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <NetworkConnectionCard projectId="p1" platform={platform} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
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

describe('isAuthorizeUrlFor', () => {
  it('accepts only https and the expected hosts of each network', () => {
    expect(isAuthorizeUrlFor('tiktok', AUTHORIZE.tiktok)).toBe(true);
    expect(isAuthorizeUrlFor('facebook', AUTHORIZE.facebook)).toBe(true);
    expect(isAuthorizeUrlFor('instagram', AUTHORIZE.instagram)).toBe(true);
    expect(isAuthorizeUrlFor('instagram', AUTHORIZE.facebook)).toBe(true);
    expect(isAuthorizeUrlFor('tiktok', AUTHORIZE.facebook)).toBe(false);
    expect(isAuthorizeUrlFor('facebook', AUTHORIZE.instagram)).toBe(false);
    expect(isAuthorizeUrlFor('tiktok', 'http://www.tiktok.com/x')).toBe(false);
    expect(isAuthorizeUrlFor('tiktok', 'https://www.tiktok.com.evil.test/x')).toBe(false);
    expect(isAuthorizeUrlFor('facebook', 'javascript:alert(1)')).toBe(false);
    expect(isAuthorizeUrlFor('facebook', undefined)).toBe(false);
  });
});

describe.each([
  ['tiktok', 'TikTok'],
  ['facebook', 'Facebook'],
] as const)('NetworkConnectionCard (%s)', (platform, name) => {
  it('starts the connection and opens the consent page in a new tab', async () => {
    const world = makeWorld(platform);
    renderCard(platform);
    await screen.findByText('Desconectada');
    await userEvent.click(screen.getByRole('button', { name: `Conectar o ${name}` }));
    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(AUTHORIZE[platform], '_blank', 'noopener,noreferrer');
    });
    expect(world.calls).toContain(`POST /api/v1/projects/p1/oauth/${platform}/start`);
    expect(screen.getByText('Conectando…')).toBeTruthy();
    expect(screen.getByRole('link', { name: `Abrir a página do ${name} de novo` })).toBeTruthy();
  });

  it('refuses a consent url from an unexpected host', async () => {
    makeWorld(platform, { authorizeUrl: 'https://evil.test/auth' });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Conectar o ${name}` }));
    expect((await screen.findByRole('alert')).textContent).toContain('endereço de autorização');
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('explains that the OAuth relay is not configured', async () => {
    makeWorld(platform, {
      startResponse: () =>
        json({ title: 'x', status: 409, code: 'oauth.relay_not_configured' }, 409),
    });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Conectar o ${name}` }));
    expect((await screen.findByRole('alert')).textContent).toContain('relay do OAuth');
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('links to the credentials when the app is not configured', async () => {
    const code = platform === 'tiktok' ? 'tiktok.client_not_configured' : 'meta.app_not_configured';
    makeWorld(platform, { startResponse: () => json({ title: 'x', status: 409, code }, 409) });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Conectar o ${name}` }));
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('credenciais');
    expect(
      within(alert).getByRole('link', { name: 'Ir para as credenciais' }).getAttribute('href'),
    ).toBe('/settings/providers');
  });

  it('shows a generic alert for other start errors', async () => {
    makeWorld(platform, { startResponse: () => json({ title: 'x', status: 500 }, 500) });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Conectar o ${name}` }));
    expect((await screen.findByRole('alert')).textContent).toContain('Não foi possível iniciar');
  });

  it('polls until connected, then stops and shows the connected state', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld(platform);
    renderCard(platform);
    await screen.findByText('Desconectada');
    await userEvent.click(screen.getByRole('button', { name: `Conectar o ${name}` }));
    await screen.findByText('Conectando…');
    const count = () => world.calls.filter((call) => call === `GET ${PLATFORMS}`).length;
    const before = count();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4100);
    });
    expect(count()).toBeGreaterThan(before);
    world.status = 'connected';
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(await screen.findByText('Conectada')).toBeTruthy();
    expect(screen.getByText(`Conta do ${name} conectada.`)).toBeTruthy();
    const after = count();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(count()).toBe(after);
    expect(screen.getByRole('button', { name: `Desconectar o ${name}` })).toBeTruthy();
  });

  it('times out with an alert and lets the user retry', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld(platform);
    renderCard(platform);
    await screen.findByText('Desconectada');
    await userEvent.click(screen.getByRole('button', { name: `Conectar o ${name}` }));
    await screen.findByText('Conectando…');
    await act(async () => {
      await vi.advanceTimersByTimeAsync(NETWORK_CONNECT_TIMEOUT_MS + 100);
    });
    expect((await screen.findByRole('alert')).textContent).toContain('não foi concluída a tempo');
    await userEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    await screen.findByText('Conectando…');
    expect(
      world.calls.filter((call) => call === `POST /api/v1/projects/p1/oauth/${platform}/start`),
    ).toHaveLength(2);
  });

  it('cancels the wait and stops polling', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld(platform);
    renderCard(platform);
    await screen.findByText('Desconectada');
    await userEvent.click(screen.getByRole('button', { name: `Conectar o ${name}` }));
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }));
    expect(screen.getByRole('button', { name: `Conectar o ${name}` })).toBeTruthy();
    const count = world.calls.filter((call) => call === `GET ${PLATFORMS}`).length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(world.calls.filter((call) => call === `GET ${PLATFORMS}`).length).toBe(count);
  });

  it('disconnects only after the confirmation dialog', async () => {
    const world = makeWorld(platform, { status: 'connected' });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Desconectar o ${name}` }));
    const path = `POST /api/v1/projects/p1/oauth/${platform}/actions/disconnect`;
    expect(world.calls).not.toContain(path);
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Desconectar' }),
    );
    await screen.findByText(`Conta do ${name} desconectada.`);
    expect(world.calls).toContain(path);
    expect(await screen.findByText('Desconectada')).toBeTruthy();
    expect(screen.getByRole('button', { name: `Conectar o ${name}` })).toBeTruthy();
  });

  it('cancelling the dialog does not disconnect', async () => {
    const world = makeWorld(platform, { status: 'connected' });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Desconectar o ${name}` }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }),
    );
    expect(world.calls.some((call) => call.endsWith('/actions/disconnect'))).toBe(false);
  });

  it('shows an alert when disconnecting fails', async () => {
    makeWorld(platform, {
      status: 'connected',
      disconnectResponse: () => json({ title: 'Falhou', status: 500 }, 500),
    });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Desconectar o ${name}` }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Desconectar' }),
    );
    expect((await screen.findByRole('alert')).textContent).toContain(
      'Não foi possível desconectar',
    );
  });

  it('says so when the network had no connected account (409 oauth.not_connected)', async () => {
    makeWorld(platform, {
      status: 'connected',
      disconnectResponse: () => json({ title: 'x', status: 409, code: 'oauth.not_connected' }, 409),
    });
    renderCard(platform);
    await userEvent.click(await screen.findByRole('button', { name: `Desconectar o ${name}` }));
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Desconectar' }),
    );
    expect((await screen.findByRole('alert')).textContent).toContain('já não tem conta conectada');
  });

  it.each([
    ['expiring', 'Expirando', `Reconectar o ${name}`],
    ['revoked', 'Revogada', `Reconectar o ${name}`],
    ['error', 'Com erro', `Reconectar o ${name}`],
  ])('shows the %s state as text and offers to reconnect', async (status, text, button) => {
    makeWorld(platform, { status });
    renderCard(platform);
    expect(await screen.findByText(text)).toBeTruthy();
    expect(screen.getByRole('button', { name: button })).toBeTruthy();
    expect(screen.getByRole('button', { name: `Desconectar o ${name}` })).toBeTruthy();
  });

  it('never renders secrets or tokens', async () => {
    makeWorld(platform, { status: 'connected' });
    const { container } = renderCard(platform);
    await screen.findByText('Conectada');
    expect(container.textContent).not.toMatch(/secret|token|refresh|client_id/i);
  });

  it('has no accessibility violations', async () => {
    makeWorld(platform, { status: 'connected' });
    const { container } = renderCard(platform);
    await screen.findByText('Conectada');
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('NetworkConnectionCard (instagram)', () => {
  const LOGIN_BUSINESS = 'Entrar com o Instagram';
  const LOGIN_FACEBOOK = 'Entrar com o Facebook';

  it('requires a login type before calling the backend', async () => {
    const world = makeWorld('instagram');
    renderCard('instagram');
    await userEvent.click(await screen.findByRole('button', { name: 'Conectar o Instagram' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Escolha o tipo de login');
    expect(world.calls).not.toContain('POST /api/v1/projects/p1/oauth/instagram/start');
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('describes each login type and sends the chosen one', async () => {
    const world = makeWorld('instagram');
    renderCard('instagram');
    const group = await screen.findByRole('group', { name: 'Tipo de login' });
    expect(within(group).getByText(/depende do seu app na Meta/)).toBeTruthy();
    expect(within(group).getByText(/ligada a uma Página/)).toBeTruthy();
    await userEvent.click(within(group).getByRole('radio', { name: new RegExp(LOGIN_FACEBOOK) }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar o Instagram' }));
    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(AUTHORIZE.instagram, '_blank', 'noopener,noreferrer');
    });
    expect(world.bodies).toEqual([{ login_type: 'facebook_login_for_business' }]);
  });

  it('sends the Instagram business login type', async () => {
    const world = makeWorld('instagram');
    renderCard('instagram');
    await userEvent.click(await screen.findByRole('radio', { name: new RegExp(LOGIN_BUSINESS) }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar o Instagram' }));
    await waitFor(() => {
      expect(world.bodies).toEqual([{ login_type: 'business_login_for_instagram' }]);
    });
  });

  it('accepts a consent url on facebook.com for the facebook login type', async () => {
    makeWorld('instagram', { authorizeUrl: AUTHORIZE.facebook });
    renderCard('instagram');
    await userEvent.click(await screen.findByRole('radio', { name: new RegExp(LOGIN_FACEBOOK) }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar o Instagram' }));
    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(AUTHORIZE.facebook, '_blank', 'noopener,noreferrer');
    });
  });

  it('shows the login type error when the backend rejects it (422)', async () => {
    makeWorld('instagram', {
      startResponse: () => json({ title: 'x', status: 422, code: 'instagram.login_type' }, 422),
    });
    renderCard('instagram');
    await userEvent.click(await screen.findByRole('radio', { name: new RegExp(LOGIN_BUSINESS) }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar o Instagram' }));
    expect((await screen.findByRole('alert')).textContent).toContain('Escolha o tipo de login');
  });

  it('has no accessibility violations with the login type selector', async () => {
    makeWorld('instagram');
    const { container } = renderCard('instagram');
    await screen.findByRole('group', { name: 'Tipo de login' });
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('NetworkConnectionCard (escolha da Página do Facebook)', () => {
  const PAGES = [
    { page_id: 'p1', name: 'Página 1' },
    { page_id: 'p2', name: 'Página 2' },
  ];

  it('lists the pending pages as a radio group and connects only the chosen one', async () => {
    const world = makeWorld('facebook', { pendingPages: PAGES });
    renderCard('facebook');
    const group = await screen.findByRole('group', { name: 'Escolha a Página do Facebook' });
    expect(within(group).getAllByRole('radio')).toHaveLength(2);
    const connect = within(group).getByRole('button', { name: 'Conectar esta Página' });
    expect((connect as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(within(group).getByRole('radio', { name: 'Página 2' }));
    await userEvent.click(connect);
    await waitFor(() => {
      expect(world.bodies).toEqual([{ page_id: 'p2' }]);
    });
    expect(await screen.findByText('Conectada')).toBeTruthy();
    expect(screen.queryByRole('group', { name: 'Escolha a Página do Facebook' })).toBeNull();
    expect(world.calls.filter((call) => call === `GET ${PLATFORMS}`).length).toBeGreaterThan(1);
  });

  it('cancels the choice and goes back to the connect button', async () => {
    const world = makeWorld('facebook', { pendingPages: PAGES });
    renderCard('facebook');
    const group = await screen.findByRole('group', { name: 'Escolha a Página do Facebook' });
    await userEvent.click(within(group).getByRole('button', { name: 'Cancelar' }));
    await waitFor(() => {
      expect(world.calls).toContain('POST /api/v1/projects/p1/oauth/facebook/cancel-selection');
    });
    expect(await screen.findByRole('button', { name: 'Conectar o Facebook' })).toBeTruthy();
    expect(screen.queryByRole('group', { name: 'Escolha a Página do Facebook' })).toBeNull();
    expect(world.calls).not.toContain('POST /api/v1/projects/p1/oauth/facebook/select-page');
  });

  it('says the choice expired when the server has no pending selection', async () => {
    makeWorld('facebook', {
      pendingPages: PAGES,
      selectResponse: () =>
        json({ title: 'x', status: 409, code: 'oauth.no_pending_selection' }, 409),
    });
    renderCard('facebook');
    await userEvent.click(await screen.findByRole('radio', { name: 'Página 1' }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar esta Página' }));
    expect((await screen.findByRole('alert')).textContent).toContain(
      'A escolha expirou; conecte de novo',
    );
    expect(screen.queryByRole('group', { name: 'Escolha a Página do Facebook' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Conectar o Facebook' })).toBeTruthy();
  });

  it('keeps the list and shows an error when choosing fails', async () => {
    makeWorld('facebook', {
      pendingPages: PAGES,
      selectResponse: () => json({ title: 'x', status: 500 }, 500),
    });
    renderCard('facebook');
    await userEvent.click(await screen.findByRole('radio', { name: 'Página 1' }));
    await userEvent.click(screen.getByRole('button', { name: 'Conectar esta Página' }));
    expect((await screen.findByRole('alert')).textContent).toContain(
      'Não foi possível conectar esta Página',
    );
    expect(screen.getByRole('group', { name: 'Escolha a Página do Facebook' })).toBeTruthy();
  });

  it('picks up the pages by polling after the consent and stops waiting', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const world = makeWorld('facebook');
    renderCard('facebook');
    await screen.findByText('Desconectada');
    await userEvent.click(screen.getByRole('button', { name: 'Conectar o Facebook' }));
    await screen.findByText('Conectando…');
    world.pendingPages = PAGES;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(await screen.findByRole('group', { name: 'Escolha a Página do Facebook' })).toBeTruthy();
    expect(screen.queryByText('Conectando…')).toBeNull();
    const count = () => world.calls.filter((call) => call.endsWith('/pending-pages')).length;
    const before = count();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(count()).toBe(before);
  });

  it('never shows a token and has no accessibility violations', async () => {
    makeWorld('facebook', { pendingPages: PAGES });
    const { container } = renderCard('facebook');
    await screen.findByRole('group', { name: 'Escolha a Página do Facebook' });
    expect(container.textContent).not.toMatch(/access_token|test-/);
    expect(await axe(container)).toHaveNoViolations();
  });
});

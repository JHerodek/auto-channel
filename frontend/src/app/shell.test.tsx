import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fakeFetch, renderAt } from '@/test/render';

describe('shell', () => {
  let patches: unknown[];

  beforeEach(() => {
    patches = [];
    window.localStorage.clear();
    document.documentElement.className = '';
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light' }, patches));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('alternar para Escuro aplica a classe dark e salva via PATCH /api/v1/me', async () => {
    renderAt('/projects');
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Escuro' }));

    expect(document.documentElement).toHaveClass('dark');
    await waitFor(() => {
      expect(patches).toContainEqual({ theme: 'dark' });
    });
  });

  it('a sidebar navega entre as rotas', async () => {
    const { router } = renderAt('/projects');
    const user = userEvent.setup();

    const navs = await screen.findAllByRole('navigation', { name: 'Navegação principal' });
    const queueLink = navs[0]?.querySelector('a[href="/queue"]');
    if (!(queueLink instanceof HTMLElement)) throw new Error('link /queue não encontrado');
    await user.click(queueLink);

    expect(router.state.location.pathname).toBe('/queue');
  });

  it('a tela não tem violações de acessibilidade', async () => {
    const { container } = renderAt('/projects');
    await screen.findByRole('button', { name: 'Escuro' });

    const results = await axe(container);

    expect(results).toHaveNoViolations();
  });
});

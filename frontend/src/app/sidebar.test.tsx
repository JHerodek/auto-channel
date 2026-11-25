import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fakeFetch, renderAt } from '@/test/render';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', accent_color: null };

async function mainNav(): Promise<HTMLElement> {
  const navs = await screen.findAllByRole('navigation', { name: 'Navegação principal' });
  const nav = navs[0];
  if (!nav) throw new Error('menu lateral não encontrado');
  return nav;
}

describe('menu lateral do projeto', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light' }, [], [PROJECT]));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    ['Analytics', '/p/canal/analytics'],
    ['Receita', '/p/canal/revenue'],
    ['Estratégia', '/p/canal/strategy'],
  ])('o item %s leva a %s', async (name, path) => {
    const { router } = renderAt('/p/canal/pipeline');
    const user = userEvent.setup();

    const link = within(await mainNav()).getByRole('link', { name: new RegExp(`^${name}`) });
    expect(link).toHaveAttribute('href', path);
    await user.click(link);

    expect(router.state.location.pathname).toBe(path);
  });

  it('marca o item ativo com aria-current', async () => {
    renderAt('/p/canal/analytics');

    const nav = await mainNav();
    expect(within(nav).getByRole('link', { name: /^Analytics/ })).toHaveAttribute(
      'aria-current',
      'page',
    );
    expect(within(nav).getByRole('link', { name: /^Receita/ })).not.toHaveAttribute('aria-current');
  });

  it('Estratégia continua ativa em uma aba filha', async () => {
    renderAt('/p/canal/strategy/hooks');

    const nav = await mainNav();
    expect(within(nav).getByRole('link', { name: /^Estratégia/ })).toHaveAttribute(
      'aria-current',
      'page',
    );
  });
});

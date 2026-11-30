import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { act } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { markTokenRequired, clearTokenRequired } from '@/app/tokenRequired';
import { Providers, TOKEN_REQUIRED_EVENT } from '@/app/providers';
import { fakeFetch, renderAt } from '@/test/render';

describe('aviso de token (dev)', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light' }));
  });

  afterEach(() => {
    clearTokenRequired();
    vi.unstubAllGlobals();
  });

  it('mostra o aviso quando a API pede token, mesmo se o aviso monta depois', async () => {
    markTokenRequired();
    render(<Providers>{null}</Providers>);

    const dialog = await screen.findByRole('dialog', { name: 'Token necessário' });
    expect(within(dialog).getByRole('link', { name: 'Colocar token' })).toHaveAttribute(
      'href',
      '/dev-token',
    );
  });

  it('abre o aviso quando o evento de token chega com a tela montada', async () => {
    render(<Providers>{null}</Providers>);
    act(() => {
      window.dispatchEvent(new Event(TOKEN_REQUIRED_EVENT));
      markTokenRequired();
    });
    expect(await screen.findByRole('dialog', { name: 'Token necessário' })).toBeInTheDocument();
  });

  it('a página de token recusa um token errado', async () => {
    renderAt('/dev-token');
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Token de desenvolvimento' });
    const input = document.querySelector('input[type="password"]');
    if (!input) throw new Error('campo de token não encontrado');
    await user.type(input, 'errado');
    await user.click(screen.getByRole('button', { name: 'Entrar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Token inválido.');
  });
});

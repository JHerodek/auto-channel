import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { act } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { TOKEN_REQUIRED_EVENT } from '@/app/providers';
import { fakeFetch, renderAt } from '@/test/render';

describe('DevTokenGate', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light' }));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('abre quando a API pede token e mostra erro se o token for recusado', async () => {
    renderAt('/projects');
    const user = userEvent.setup();
    // O layout (e o ouvinte do token) só monta depois que as guardas carregam o status.
    await screen.findByRole('navigation', { name: 'Navegação principal' });

    act(() => {
      window.dispatchEvent(new Event(TOKEN_REQUIRED_EVENT));
    });
    const dialog = await screen.findByRole('dialog', { name: 'Token de desenvolvimento' });
    const input = dialog.querySelector('input');
    if (!input) throw new Error('campo de token não encontrado');
    await user.type(input, 'errado');
    await user.click(within(dialog).getByRole('button', { name: 'Entrar' }));

    expect(dialog).toBeInTheDocument();
    expect(await screen.findByRole('alert')).toHaveTextContent('Token inválido.');
  });
});

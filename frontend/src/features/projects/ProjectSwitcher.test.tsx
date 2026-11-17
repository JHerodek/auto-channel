import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { fakeFetch, renderAt } from '@/test/render';

const PROJECTS = [
  { id: '1', name: 'Canal Um', slug: 'canal-um', accent_color: '#ff0000' },
  { id: '2', name: 'Canal Dois', slug: 'canal-dois', accent_color: null },
];

describe('ProjectSwitcher', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', fakeFetch({ theme: 'light' }, [], PROJECTS));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    document.documentElement.style.removeProperty('--accent');
  });

  it('lista os projetos e aplica a cor de destaque do projeto atual', async () => {
    renderAt('/p/canal-um/pipeline');

    const select = await screen.findByRole('combobox');
    await waitFor(() => {
      expect(select).toHaveValue('canal-um');
    });
    expect(document.documentElement.style.getPropertyValue('--accent')).toBe('#ff0000');
  });

  it('trocar de projeto mantém a seção atual', async () => {
    const { router } = renderAt('/p/canal-um/pipeline');
    const user = userEvent.setup();
    const select = await screen.findByRole('combobox');
    await screen.findByRole('option', { name: 'Canal Dois' });

    await user.selectOptions(select, 'canal-dois');

    expect(router.state.location.pathname).toBe('/p/canal-dois/pipeline');
  });
});

import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { SettingsLayout } from './SettingsLayout';

describe('SettingsLayout', () => {
  it('lista as telas de Configurações, inclusive Backup, e marca a atual', () => {
    render(
      <MemoryRouter initialEntries={['/settings/backup']}>
        <Routes>
          <Route element={<SettingsLayout />}>
            <Route path="/settings/backup" element={<p>conteúdo do backup</p>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    );

    const nav = screen.getByRole('navigation', { name: 'Seções das configurações' });
    expect(nav).toBeInTheDocument();
    const backup = screen.getByRole('link', { name: 'Backup' });
    expect(backup).toHaveAttribute('href', '/settings/backup');
    expect(backup).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Armazenamento' })).toHaveAttribute(
      'href',
      '/settings/storage',
    );
    expect(screen.getByText('conteúdo do backup')).toBeInTheDocument();
  });
});

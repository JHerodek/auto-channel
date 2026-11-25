import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import StrategyLayout from '@/features/strategy/StrategyLayout';

function setup(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/p/:slug/strategy" element={<StrategyLayout />}>
          <Route index element={<p>aba palavras</p>} />
          <Route path="posting-times" element={<p>aba horários</p>} />
          <Route path="hooks" element={<p>aba ganchos</p>} />
          <Route path="monetization" element={<p>aba monetização</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );
}

describe('StrategyLayout', () => {
  it('links every tab, including the posting-times heatmap, and marks the active one', async () => {
    setup('/p/canal/strategy');
    const nav = screen.getByRole('navigation', { name: 'Seções da estratégia' });
    expect(nav.querySelectorAll('a')).toHaveLength(4);
    expect(screen.getByRole('link', { name: 'Palavras-chave' })).toHaveAttribute(
      'aria-current',
      'page',
    );

    await userEvent.click(screen.getByRole('link', { name: 'Horários' }));
    expect(screen.getByText('aba horários')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Horários' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Palavras-chave' })).not.toHaveAttribute(
      'aria-current',
    );
  });

  it('has a single level-1 heading', () => {
    setup('/p/canal/strategy/hooks');
    expect(screen.getByRole('heading', { level: 1, name: 'Estratégia' })).toBeInTheDocument();
    expect(screen.getByText('aba ganchos')).toBeInTheDocument();
  });
});

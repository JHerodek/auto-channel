import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { ActivityFeed } from './ActivityFeed';

describe('ActivityFeed', () => {
  it('anuncia só as entradas novas, com região viva educada', () => {
    render(
      <ActivityFeed
        items={[
          { id: 1, at: new Date('2026-11-24T12:00:00Z'), text: 'Render concluído', tone: 'ok' },
        ]}
      />,
    );
    const list = screen.getByRole('list');
    expect(list).toHaveAttribute('aria-live', 'polite');
    expect(list).toHaveAttribute('aria-relevant', 'additions');
  });

  it('mantém a região viva montada mesmo sem itens', () => {
    render(<ActivityFeed items={[]} />);
    const list = document.querySelector('ol');
    expect(list).toHaveAttribute('aria-live', 'polite');
    expect(screen.getByText(/Nada por enquanto/)).toBeInTheDocument();
  });
});

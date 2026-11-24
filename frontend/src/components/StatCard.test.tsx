import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { StatCard } from './StatCard';

describe('StatCard', () => {
  it('mostra variação negativa com sinal de menos e a classe de perigo', () => {
    render(<StatCard label="Views" value="1.240" deltaPct={-3} />);
    const delta = screen.getByText('−3%');
    expect(delta.parentElement?.className).toContain('text-danger-fg');
  });

  it('mostra variação positiva com sinal de mais', () => {
    render(<StatCard label="Views" value="1.240" deltaPct={12} />);
    expect(screen.getByText('+12%')).toBeInTheDocument();
  });

  it('sem base de comparação não mostra variação', () => {
    render(<StatCard label="Views" value="0" deltaPct={null} />);
    expect(screen.queryByText(/%/)).toBeNull();
  });
});

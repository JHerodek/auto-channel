import { render, screen } from '@testing-library/react';
import { axe } from 'jest-axe';
import { describe, expect, it } from 'vitest';

import { formatDelta, StatCard } from './StatCard';

describe('StatCard', () => {
  it('mostra delta negativo com sinal de menos e a cor de perigo', () => {
    render(<StatCard title="Visualizações" value="112" delta={-3.5} />);

    const delta = screen.getByText(/3,5%/);
    expect(delta.textContent).toContain('−');
    expect(delta.closest('p')).toHaveClass('text-danger-fg');
  });

  it('mostra delta positivo com sinal de mais e a cor de sucesso', () => {
    render(<StatCard title="Visualizações" value="112" delta={12} />);

    const delta = screen.getByText(/12,0%/);
    expect(delta.textContent).toContain('+12,0%');
    expect(delta.closest('p')).toHaveClass('text-success-fg');
  });

  it('sem base de comparação não mostra delta', () => {
    render(<StatCard title="Inscritos" value="0" delta={null} />);

    expect(screen.getByText('sem comparação')).toBeInTheDocument();
  });

  it('formata zero sem sinal', () => {
    expect(formatDelta(0)).toBe('0,0%');
  });

  it('não tem violações de acessibilidade', async () => {
    const { container } = render(
      <StatCard title="Retenção média" value="41%" delta={2} ring={41} />,
    );

    expect(await axe(container)).toHaveNoViolations();
  });
});

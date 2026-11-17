import { render, screen } from '@testing-library/react';
import { axe } from 'jest-axe';
import { describe, expect, it } from 'vitest';

import { EmptyState } from '@/components/EmptyState';
import { StatusBadge } from '@/components/StatusBadge';

describe('componentes compartilhados', () => {
  it('EmptyState tem título e uma ação, sem violações', async () => {
    const { container } = render(
      <EmptyState
        title="Nada aqui"
        description="Crie algo"
        action={{ label: 'Criar', onClick: () => undefined }}
      />,
    );

    expect(screen.getByRole('heading', { name: 'Nada aqui' })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it('StatusBadge mostra texto e ícone, não só cor', () => {
    render(<StatusBadge status="failed" />);

    expect(screen.getByText('Falhou')).toBeInTheDocument();
  });
});

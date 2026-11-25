import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { Skeleton } from './Skeleton';

describe('Skeleton', () => {
  it('announces loading and draws the requested rows', () => {
    const { container } = render(<Skeleton rows={2} label="Carregando a esteira" />);
    expect(screen.getByRole('status', { name: 'Carregando a esteira' })).toBeInTheDocument();
    expect(container.querySelectorAll('[aria-hidden="true"]')).toHaveLength(2);
  });
});

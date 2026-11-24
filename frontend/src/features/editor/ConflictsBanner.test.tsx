import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ConflictsBanner } from './ConflictsBanner';

describe('ConflictsBanner', () => {
  it('shows nothing when no edit needs review', () => {
    const { container } = render(<ConflictsBanner conflicts={[]} onDismiss={vi.fn()} />);

    expect(container).toBeEmptyDOMElement();
  });

  it('lists each conflict in words, not only by colour', () => {
    render(
      <ConflictsBanner
        conflicts={[
          { code: 'scene_removed', op: 'trim' },
          { code: 'trim_clamped', op: 'trim' },
        ]}
        onDismiss={vi.fn()}
      />,
    );

    expect(
      screen.getByRole('heading', { name: /2 edições precisam de revisão/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/saiu do roteiro/)).toBeInTheDocument();
    expect(screen.getByText(/passava do tamanho/)).toBeInTheDocument();
  });

  it('dismisses the list when the user acknowledges it', () => {
    const onDismiss = vi.fn();
    render(
      <ConflictsBanner conflicts={[{ code: 'trim_clamped', op: 'trim' }]} onDismiss={onDismiss} />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Descartar avisos' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});

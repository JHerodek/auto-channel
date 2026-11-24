import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ConflictsBanner } from './ConflictsBanner';

describe('ConflictsBanner', () => {
  it('shows nothing when no edit needs review', () => {
    const { container } = render(
      <ConflictsBanner conflicts={[]} onDismiss={vi.fn()} onApply={vi.fn()} onGoTo={vi.fn()} />,
    );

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
        onApply={vi.fn()}
        onGoTo={vi.fn()}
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
      <ConflictsBanner
        conflicts={[{ code: 'trim_clamped', op: 'trim' }]}
        onDismiss={onDismiss}
        onApply={vi.fn()}
        onGoTo={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Descartar avisos' }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });
});

describe('ConflictsBanner actions', () => {
  it('offers apply only for trims that did not fit, and go-to only when the clip is known', () => {
    const onApply = vi.fn();
    const onGoTo = vi.fn();
    render(
      <ConflictsBanner
        conflicts={[
          { code: 'trim_clamped', op: 'trim', clip: 'c1', edge: 'end', delta: '-10' },
          { code: 'scene_removed', op: 'trim' },
        ]}
        onDismiss={vi.fn()}
        onApply={onApply}
        onGoTo={onGoTo}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Aplicar mesmo assim' }));
    fireEvent.click(screen.getByRole('button', { name: 'Ir para o clipe' }));

    expect(onApply).toHaveBeenCalledWith(0);
    expect(onGoTo).toHaveBeenCalledWith('c1');
    expect(screen.getAllByRole('button', { name: 'Aplicar mesmo assim' })).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: 'Ir para o clipe' })).toHaveLength(1);
  });
});

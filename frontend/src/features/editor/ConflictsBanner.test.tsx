import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ConflictsBanner, conflictText } from './ConflictsBanner';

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

describe('ConflictsBanner accessibility', () => {
  it('is announced as an alert and hides the decorative icon', () => {
    render(
      <ConflictsBanner
        conflicts={[{ code: 'scene_removed', op: 'trim' }]}
        onDismiss={vi.fn()}
        onApply={vi.fn()}
        onGoTo={vi.fn()}
      />,
    );

    expect(screen.getByRole('alert')).toBeInTheDocument();
    const icon = screen.getByText('⚠');
    expect(icon).toHaveAttribute('aria-hidden', 'true');
    expect(screen.getByRole('heading')).toHaveTextContent('1 edição precisa de revisão');
  });

  it('moves the focus away before the dismissed list disappears', () => {
    const order: string[] = [];
    render(
      <ConflictsBanner
        conflicts={[{ code: 'scene_removed', op: 'trim' }]}
        onDismiss={() => order.push('dismiss')}
        onDismissFocus={() => order.push('focus')}
        onApply={vi.fn()}
        onGoTo={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Descartar avisos' }));

    expect(order).toEqual(['focus', 'dismiss']);
  });
});

describe('conflictText', () => {
  it('explica o conflito de cena travada em vez da frase genérica', () => {
    expect(conflictText({ code: 'scene_locked_changed', op: 'trim' })).toContain('cena travada');
    expect(conflictText({ code: 'inexistente', op: 'trim' })).toBe(
      'Uma edição não coube no render novo.',
    );
  });
});

import { fireEvent, render, screen } from '@testing-library/react';
import { axe } from 'jest-axe';
import { describe, expect, it, vi } from 'vitest';

import { Toolbar } from './Toolbar';

function setup(overrides: Partial<Parameters<typeof Toolbar>[0]> = {}) {
  const handlers = {
    onTogglePlay: vi.fn(),
    onSplit: vi.fn(),
    onDelete: vi.fn(),
    onUndo: vi.fn(),
    onRedo: vi.fn(),
    onZoomIn: vi.fn(),
    onZoomOut: vi.fn(),
  };
  const view = render(
    <Toolbar
      splitTitle={null}
      canDelete
      canUndo
      canRedo
      playing={false}
      zoom={2}
      {...handlers}
      {...overrides}
    />,
  );
  return { ...handlers, ...view };
}

describe('Toolbar', () => {
  it('is a labelled toolbar and calls each handler', () => {
    const h = setup();
    expect(screen.getByRole('toolbar', { name: 'Ferramentas do editor' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Tocar' }));
    fireEvent.click(screen.getByRole('button', { name: 'Dividir no cursor' }));
    fireEvent.click(screen.getByRole('button', { name: 'Excluir clipe' }));
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Refazer' }));
    fireEvent.click(screen.getByRole('button', { name: 'Afastar' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aproximar' }));

    for (const handler of [
      h.onTogglePlay,
      h.onSplit,
      h.onDelete,
      h.onUndo,
      h.onRedo,
      h.onZoomIn,
      h.onZoomOut,
    ]) {
      expect(handler).toHaveBeenCalledTimes(1);
    }
  });

  it('disables the actions that cannot run and explains why split is blocked', () => {
    setup({
      splitTitle: 'Posicione o cursor dentro de um clipe',
      canDelete: false,
      canUndo: false,
    });

    const split = screen.getByRole('button', { name: 'Dividir no cursor' });
    expect(split).toBeDisabled();
    expect(split).toHaveAttribute('title', 'Posicione o cursor dentro de um clipe');
    expect(screen.getByRole('button', { name: 'Excluir clipe' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Desfazer' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Refazer' })).toBeEnabled();
  });

  it('shows play as a toggle and the zoom with a decimal comma', () => {
    setup({ playing: true, zoom: 0.5 });

    expect(screen.getByRole('button', { name: 'Pausar' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('zoom-label')).toHaveTextContent('0,5 px/quadro');
  });

  it('has no axe violations', async () => {
    const { container } = setup();
    expect(await axe(container)).toHaveNoViolations();
  });
});

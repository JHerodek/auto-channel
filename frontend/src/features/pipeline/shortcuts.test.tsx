import { fireEvent, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useChord } from './shortcuts';

function Probe({ onChord }: { onChord: () => void }) {
  useChord('g', 'p', onChord, 1000);
  return <input aria-label="campo" />;
}

describe('useChord (G e depois P)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('dispara quando P vem logo depois de G', () => {
    const onChord = vi.fn();
    render(<Probe onChord={onChord} />);

    fireEvent.keyDown(window, { key: 'g' });
    fireEvent.keyDown(window, { key: 'p' });

    expect(onChord).toHaveBeenCalledTimes(1);
  });

  it('não dispara quando passa da janela de tempo', () => {
    const onChord = vi.fn();
    render(<Probe onChord={onChord} />);

    fireEvent.keyDown(window, { key: 'g' });
    vi.advanceTimersByTime(1500);
    fireEvent.keyDown(window, { key: 'p' });

    expect(onChord).not.toHaveBeenCalled();
  });

  it('não dispara ao digitar dentro de um campo de texto', () => {
    const onChord = vi.fn();
    const { getByLabelText } = render(<Probe onChord={onChord} />);
    const input = getByLabelText('campo');

    fireEvent.keyDown(input, { key: 'g' });
    fireEvent.keyDown(input, { key: 'p' });

    expect(onChord).not.toHaveBeenCalled();
  });

  it('não dispara dentro de um diálogo aberto', () => {
    const onChord = vi.fn();
    const { getByRole } = render(
      <div role="dialog" aria-label="ajuda">
        <Probe onChord={onChord} />
      </div>,
    );
    const button = getByRole('dialog').querySelector('input') as HTMLElement;
    button.blur();
    fireEvent.keyDown(getByRole('dialog'), { key: 'g' });
    fireEvent.keyDown(getByRole('dialog'), { key: 'p' });

    expect(onChord).not.toHaveBeenCalled();
  });
});

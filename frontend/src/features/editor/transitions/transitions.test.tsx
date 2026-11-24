import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { describe, expect, it, vi } from 'vitest';

import { parseDoc } from '../types';

import { JunctionHandle } from './JunctionHandle';
import { consumedPerSide, defaultTransitionFrames } from './kinds';
import { TransitionBlock } from './TransitionBlock';
import { TransitionPicker } from './TransitionPicker';

const doc = parseDoc({
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
  ],
});
const [from, to] = doc.clips as [(typeof doc.clips)[number], (typeof doc.clips)[number]];

describe('kinds helpers', () => {
  it('defaults to half a second and rounds the consumed frames up per side', () => {
    expect(defaultTransitionFrames(30)).toBe(15);
    expect(consumedPerSide(15)).toBe(8);
    expect(consumedPerSide(16)).toBe(8);
  });
});

describe('JunctionHandle', () => {
  it('shows a plus when empty and a diamond when there is a transition', () => {
    const onOpen = vi.fn();
    const { rerender } = render(
      <JunctionHandle
        index={0}
        frame={102}
        zoom={2}
        kindLabel={null}
        active={false}
        onOpen={onOpen}
      />,
    );
    const add = screen.getByRole('button', { name: /Adicionar transição entre os clipes 1 e 2/ });
    expect(add).toHaveTextContent('＋');
    fireEvent.click(add);
    expect(onOpen).toHaveBeenCalled();

    rerender(
      <JunctionHandle index={0} frame={102} zoom={2} kindLabel="Esmaecer" active onOpen={onOpen} />,
    );
    expect(screen.getByTestId('junction')).toHaveTextContent('◆');
    expect(screen.getByTestId('junction')).toHaveAttribute('aria-pressed', 'true');
  });
});

describe('TransitionBlock', () => {
  it('is labelled with kind and duration, not just a colour', () => {
    render(<TransitionBlock frame={102} frames={15} fps={30} zoom={2} kind="fade" />);
    expect(screen.getByTestId('transition-block')).toHaveTextContent('Esmaecer 0,5 s');
  });
});

describe('TransitionPicker', () => {
  function renderPicker(onApply = vi.fn()) {
    const utils = render(
      <TransitionPicker
        from={from}
        to={to}
        fromIndex={0}
        fps={30}
        current={null}
        onApply={onApply}
        onClose={vi.fn()}
      />,
    );
    return { ...utils, onApply };
  }

  it('applies the chosen kind with 15 frames by default and warns about consumed frames', async () => {
    const { onApply } = renderPicker();
    expect(screen.getByTestId('transition-consumed')).toHaveTextContent('8 quadros');

    await userEvent.setup().click(screen.getByRole('button', { name: 'Aplicar transição' }));
    expect(onApply).toHaveBeenCalledWith('fade', 15);
  });

  it('disables the button with the reason when the duration exceeds half of the smaller clip', () => {
    renderPicker();
    fireEvent.change(screen.getByLabelText(/Duração/), { target: { value: '52' } });

    const button = screen.getByRole('button', { name: 'Aplicar transição' });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('title', expect.stringContaining('No máximo 51 quadros'));
    expect(screen.getByRole('alert')).toHaveTextContent('No máximo 51 quadros');
  });

  it('removes the transition when "none" is chosen', async () => {
    const { onApply } = renderPicker();
    await userEvent.setup().selectOptions(screen.getByLabelText(/Tipo/), 'none');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Remover transição' }));
    expect(onApply).toHaveBeenCalledWith('none', 15);
  });

  it('has no axe violations', async () => {
    const { container } = renderPicker();
    expect(await axe(container)).toHaveNoViolations();
  });
});

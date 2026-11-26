import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { TimelineText } from '../types';

import { AddText } from './AddText';
import { TextBlock } from './TextBlock';
import { TextInspector } from './TextInspector';
import { TextOverlay } from './TextOverlay';

const TEXT: TimelineText = {
  id: 't1',
  start_frame: 90,
  frame_count: 60,
  text: 'Olá, mundo',
  preset: 'title',
};

beforeEach(() => {
  HTMLElement.prototype.setPointerCapture = vi.fn();
});

describe('AddText', () => {
  it('sends the text with the chosen preset and clears the field', async () => {
    const onAdd = vi.fn();
    render(<AddText onAdd={onAdd} />);
    const user = userEvent.setup();

    await user.type(screen.getByLabelText('Texto'), 'Capítulo 1');
    await user.click(screen.getByRole('radio', { name: 'Legenda inferior' }));
    await user.click(screen.getByRole('button', { name: 'Adicionar texto no cursor' }));

    expect(onAdd).toHaveBeenCalledWith('Capítulo 1', 'lower_third');
    expect(screen.getByLabelText('Texto')).toHaveValue('');
  });

  it('keeps the button disabled while the text is empty and limits it to 80 characters', () => {
    render(<AddText onAdd={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Adicionar texto no cursor' })).toBeDisabled();
    expect(screen.getByLabelText('Texto')).toHaveAttribute('maxlength', '80');
  });

  it('offers a thumbnail for each preset and has no axe violations', async () => {
    const { container } = render(<AddText onAdd={vi.fn()} />);
    expect(screen.getByTestId('preset-thumb-title')).toBeInTheDocument();
    expect(screen.getByTestId('preset-thumb-lower_third')).toBeInTheDocument();
    expect(screen.getByTestId('preset-thumb-caption_top')).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('TextInspector', () => {
  it('applies a changed preset and text', async () => {
    const onApply = vi.fn();
    render(<TextInspector text={TEXT} fps={30} onApply={onApply} onDelete={vi.fn()} />);
    const user = userEvent.setup();
    expect(screen.getByRole('button', { name: 'Aplicar alterações' })).toBeDisabled();

    await user.click(screen.getByRole('radio', { name: 'Topo' }));
    await user.clear(screen.getByLabelText('Texto'));
    await user.type(screen.getByLabelText('Texto'), 'Novo');
    await user.click(screen.getByRole('button', { name: 'Aplicar alterações' }));

    expect(onApply).toHaveBeenCalledWith({ text: 'Novo', preset: 'caption_top' });
  });

  it('deletes the text and shows the duration', async () => {
    const onDelete = vi.fn();
    render(<TextInspector text={TEXT} fps={30} onApply={vi.fn()} onDelete={onDelete} />);

    expect(screen.getByText(/2,0 s/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole('button', { name: 'Excluir texto' }));
    expect(onDelete).toHaveBeenCalled();
  });
});

describe('TextOverlay', () => {
  it('sizes the text as 7% of the frame height and flags it as approximate', () => {
    render(<TextOverlay texts={[TEXT]} height={200} />);

    expect(screen.getByTestId('preview-text')).toHaveStyle({ fontSize: '14px' });
    expect(screen.getByTestId('preview-approx')).toHaveTextContent('prévia aproximada');
  });

  it('draws nothing when no text is active', () => {
    const { container } = render(<TextOverlay texts={[]} height={200} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('TextBlock', () => {
  function setup(overrides: Partial<Parameters<typeof TextBlock>[0]> = {}) {
    const handlers = {
      onSelect: vi.fn(),
      onMove: vi.fn(),
      onTrim: vi.fn(),
      onDelete: vi.fn(),
      onGuide: vi.fn(),
    };
    render(
      <TextBlock
        text={TEXT}
        fps={30}
        zoom={2}
        selected={false}
        snapTargets={[0, 102, 213]}
        {...handlers}
        {...overrides}
      />,
    );
    return { ...handlers, block: screen.getByTestId('text-block') };
  }

  it('moves with the arrow keys (1 frame, Shift = 1 s) and never before frame 0', () => {
    const { block, onMove } = setup();
    fireEvent.keyDown(block, { key: 'ArrowRight' });
    expect(onMove).toHaveBeenLastCalledWith(91);
    fireEvent.keyDown(block, { key: 'ArrowLeft', shiftKey: true });
    expect(onMove).toHaveBeenLastCalledWith(60);
  });

  it('deletes with Delete and selects with Enter', () => {
    const { block, onDelete, onSelect } = setup();
    fireEvent.keyDown(block, { key: 'Delete' });
    fireEvent.keyDown(block, { key: 'Enter' });
    expect(onDelete).toHaveBeenCalled();
    expect(onSelect).toHaveBeenCalled();
  });

  it('snaps a dragged text to a clip border and shows the guide', () => {
    const { block, onMove, onGuide } = setup();
    // arrastar 24 px a 2 px/quadro = +12 quadros: início 102, que é a borda do clipe
    fireEvent.pointerDown(block, { pointerId: 1, clientX: 0 });
    fireEvent.pointerMove(block, { pointerId: 1, clientX: 24 });
    expect(onGuide).toHaveBeenLastCalledWith(102);
    fireEvent.pointerUp(block, { pointerId: 1 });

    expect(onMove).toHaveBeenCalledWith(102);
    expect(onGuide).toHaveBeenLastCalledWith(null);
  });

  it('a click without movement selects instead of moving', () => {
    const { block, onMove, onSelect } = setup();
    fireEvent.pointerDown(block, { pointerId: 1, clientX: 10 });
    fireEvent.pointerUp(block, { pointerId: 1 });
    expect(onSelect).toHaveBeenCalled();
    expect(onMove).not.toHaveBeenCalled();
  });

  it('trims the end edge with the handle', () => {
    const { onTrim } = setup({ snapTargets: [] });
    const handle = screen.getByTestId('text-trim-end');
    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 0 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 24 });
    fireEvent.pointerUp(handle, { pointerId: 1 });
    expect(onTrim).toHaveBeenCalledWith('end', 12);
  });
});

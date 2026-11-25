import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { Ruler } from './Ruler';
import { selectRange } from './timelineMath';

describe('selectRange', () => {
  it('orders the frames and caps the span at 10 s', () => {
    expect(selectRange(200, 100, 900, 30)).toEqual({ start: 100, end: 200 });
    expect(selectRange(0, 800, 900, 30)).toEqual({ start: 0, end: 300 });
    expect(selectRange(500, 100, 900, 30)).toEqual({ start: 200, end: 500 });
  });
});

describe('Ruler range selection', () => {
  it('seeks on press and selects a range when dragged', () => {
    const onSeek = vi.fn();
    const onRangeChange = vi.fn();
    render(<Ruler total={900} zoom={2} fps={30} onSeek={onSeek} onRangeChange={onRangeChange} />);
    const ruler = screen.getByTestId('ruler');
    fireEvent.pointerDown(ruler, { clientX: 100 });
    fireEvent.pointerMove(ruler, { clientX: 101 });
    expect(onRangeChange).not.toHaveBeenCalled();
    fireEvent.pointerMove(ruler, { clientX: 300 });
    fireEvent.pointerUp(ruler);
    expect(onSeek).toHaveBeenCalledWith(50);
    expect(onRangeChange).toHaveBeenLastCalledWith({ start: 50, end: 150 });
  });

  it('highlights the selected range', () => {
    render(<Ruler total={900} zoom={2} fps={30} onSeek={vi.fn()} range={{ start: 30, end: 90 }} />);
    expect(screen.getByTestId('ruler-range')).toHaveStyle({ left: '60px', width: '120px' });
  });
});

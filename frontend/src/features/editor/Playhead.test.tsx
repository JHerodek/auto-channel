import { fireEvent, render, screen } from '@testing-library/react';
import { axe } from 'jest-axe';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { Playhead } from './Playhead';
import { SceneMarkers } from './SceneMarkers';
import { parseDoc } from './types';

const ORIGIN = { current: { getBoundingClientRect: () => ({ left: 100 }) } as HTMLElement };

function setup(frame = 90) {
  const onSeek = vi.fn();
  const onSeekExact = vi.fn();
  render(
    <Playhead
      frame={frame}
      zoom={2}
      total={300}
      fps={30}
      originRef={ORIGIN}
      onSeek={onSeek}
      onSeekExact={onSeekExact}
    />,
  );
  return { onSeek, onSeekExact, slider: screen.getByRole('slider', { name: 'Cursor' }) };
}

beforeEach(() => {
  HTMLElement.prototype.setPointerCapture = vi.fn();
});

describe('Playhead', () => {
  it('exposes the frame as a slider with the time as text', () => {
    const { slider } = setup(90);
    expect(slider).toHaveAttribute('aria-valuenow', '90');
    expect(slider).toHaveAttribute('aria-valuemax', '300');
    expect(slider).toHaveAttribute('aria-valuetext', '0:03');
  });

  it.each([
    ['ArrowRight', false, 91],
    ['ArrowLeft', false, 89],
    ['ArrowRight', true, 120],
    ['ArrowLeft', true, 60],
    ['Home', false, 0],
    ['End', false, 300],
  ])('%s (shift=%s) seeks to %i', (key, shiftKey, expected) => {
    const { slider, onSeekExact, onSeek } = setup(90);
    fireEvent.keyDown(slider, { key, shiftKey });
    expect(onSeekExact).toHaveBeenCalledWith(expected);
    expect(onSeek).not.toHaveBeenCalled(); // o teclado nunca passa pelo snap
  });

  it('stays inside 0 and the total', () => {
    const { slider, onSeekExact } = setup(0);
    fireEvent.keyDown(slider, { key: 'ArrowLeft' });
    expect(onSeekExact).toHaveBeenCalledWith(0);
  });

  it('drags with pointer events, converting the pointer to frames from the origin', () => {
    const { slider, onSeek } = setup(90);
    fireEvent.pointerDown(slider, { pointerId: 1, clientX: 280 });
    fireEvent.pointerMove(slider, { pointerId: 1, clientX: 304 }); // (304-100)/2 = 102
    fireEvent.pointerUp(slider, { pointerId: 1 });
    fireEvent.pointerMove(slider, { pointerId: 1, clientX: 400 }); // solto: ignorado
    expect(onSeek).toHaveBeenCalledTimes(1);
    expect(onSeek).toHaveBeenCalledWith(102);
  });

  it('has no axe violations', async () => {
    const { container } = render(
      <Playhead
        frame={10}
        zoom={2}
        total={300}
        fps={30}
        originRef={ORIGIN}
        onSeek={vi.fn()}
        onSeekExact={vi.fn()}
      />,
    );
    expect(await axe(container)).toHaveNoViolations();
  });
});

describe('SceneMarkers', () => {
  const doc = parseDoc({
    fps: 30,
    clips: [
      { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
      { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
    ],
  });

  it('renders one labelled button per scene that moves the cursor to its start', () => {
    const onSeek = vi.fn();
    render(<SceneMarkers doc={doc} zoom={2} onSeek={onSeek} />);

    const buttons = screen.getAllByTestId('scene-marker');
    expect(buttons).toHaveLength(2);
    fireEvent.click(screen.getByRole('button', { name: 'Ir para a cena 2' }));
    expect(onSeek).toHaveBeenCalledWith(102);
  });
});

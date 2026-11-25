import { DndContext } from '@dnd-kit/core';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ClipBlock } from './ClipBlock';
import type { TimelineClip } from './types';

const CLIP: TimelineClip = {
  id: 'c2',
  asset_id: 'a2',
  scene_id: 's2',
  start_frame: 102,
  frame_count: 111,
  volume: 1,
  in_frame: 0,
  source_frames: null,
  loop: false,
};

beforeEach(() => {
  HTMLElement.prototype.setPointerCapture = vi.fn();
});

function setup(overrides: Partial<Parameters<typeof ClipBlock>[0]> = {}) {
  const handlers = { onSelect: vi.fn(), onTrim: vi.fn(), onGuide: vi.fn() };
  render(
    <DndContext>
      <ClipBlock
        clip={CLIP}
        index={1}
        fps={30}
        zoom={2}
        selected={false}
        thumbs={null}
        snapTargets={[]}
        {...handlers}
        {...overrides}
      />
    </DndContext>,
  );
  return handlers;
}

describe('ClipBlock', () => {
  it('trims 24 px at 2 px/frame as one trim of 12 frames', () => {
    const { onTrim } = setup();
    const handle = screen.getByTestId('trim-end');

    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 0 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 24 });
    fireEvent.pointerUp(handle, { pointerId: 1 });

    expect(onTrim).toHaveBeenCalledTimes(1);
    expect(onTrim).toHaveBeenCalledWith('end', 12);
  });

  it('snaps the dragged edge to a target and draws the guide, without using itself', () => {
    const { onTrim, onGuide } = setup({ snapTargets: [0, 230] });
    const handle = screen.getByTestId('trim-end');

    // borda do fim em 213; +15 quadros = 228, a 2 quadros do alvo 230
    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 0 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 30 });
    expect(onGuide).toHaveBeenLastCalledWith(230);
    fireEvent.pointerUp(handle, { pointerId: 1 });

    expect(onTrim).toHaveBeenCalledWith('end', 17);
    expect(onGuide).toHaveBeenLastCalledWith(null);
  });

  it('does not send a trim when the pointer returns to the start', () => {
    const { onTrim } = setup();
    const handle = screen.getByTestId('trim-start');
    fireEvent.pointerDown(handle, { pointerId: 1, clientX: 50 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 50 });
    fireEvent.pointerUp(handle, { pointerId: 1 });
    expect(onTrim).not.toHaveBeenCalled();
  });

  it('selects with Enter and Space', () => {
    const { onSelect } = setup();
    const block = screen.getByTestId('clip-block');
    fireEvent.keyDown(block, { key: 'Enter' });
    fireEvent.keyDown(block, { key: ' ' });
    expect(onSelect).toHaveBeenCalledTimes(2);
  });

  it('paints thumbnails from the sprite when the proxy is ready', () => {
    setup({
      thumbs: { src: '/sprite.jpg', sprite: { interval_s: 1, w: 640, h: 360, count: 4 } },
    });
    expect(screen.getByTestId('clip-thumbs')).toBeInTheDocument();
  });

  it('has no thumbnails while the sprite is not ready', () => {
    setup();
    expect(screen.queryByTestId('clip-thumbs')).toBeNull();
  });
});

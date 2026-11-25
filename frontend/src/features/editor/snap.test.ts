import { describe, expect, it } from 'vitest';

import { snapFrame, snapSpan, snapTargets } from './snap';

describe('snapFrame', () => {
  // zoom 2 px/quadro, limiar 8 px = 4 quadros
  const targets = [0, 102, 213];

  it('snaps to a nearby border', () => {
    expect(snapFrame(100, targets, 2)).toEqual({ frame: 102, snapped: true });
  });

  it('leaves the frame alone when nothing is in reach', () => {
    expect(snapFrame(150, targets, 2)).toEqual({ frame: 150, snapped: false });
  });

  it('picks the closest target when two are in reach', () => {
    expect(snapFrame(104, [100, 106], 2)).toEqual({ frame: 106, snapped: true });
  });

  it('reach grows in frames when zoomed out', () => {
    // a 1 px/quadro o alcance é de 8 quadros
    expect(snapFrame(150, targets, 1).snapped).toBe(false);
    expect(snapFrame(106, targets, 1)).toEqual({ frame: 102, snapped: true });
  });
});

describe('snapTargets', () => {
  it('collects clip and text borders, the origin and extra markers, sorted and unique', () => {
    const values = snapTargets(
      [
        { start_frame: 0, frame_count: 102 },
        { start_frame: 102, frame_count: 111 },
      ],
      [{ start_frame: 150, frame_count: 60 }],
      [150, 213],
    );
    expect(values).toEqual([0, 102, 150, 210, 213]);
  });
});

describe('snapSpan', () => {
  it('snaps the start edge of a moving span', () => {
    expect(snapSpan(100, 30, [0, 102], 2)).toEqual({ start: 102, guide: 102 });
  });

  it('snaps the end edge and keeps the length', () => {
    expect(snapSpan(70, 30, [0, 102], 2)).toEqual({ start: 72, guide: 102 });
  });

  it('does nothing when no edge is in reach', () => {
    expect(snapSpan(40, 10, [0, 102], 2)).toEqual({ start: 40, guide: null });
  });
});

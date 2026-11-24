import { describe, expect, it } from 'vitest';

import {
  addTextOp,
  deleteOp,
  dropIndex,
  moveOp,
  splitOp,
  splitReason,
  trimOp,
  volumeOp,
} from './ops';
import { parseDoc } from './types';

const doc = parseDoc({
  fps: 30,
  clips: [
    { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 102, volume: 1 },
    { id: 'c2', asset_id: 'a2', scene_id: 's2', start_frame: 102, frame_count: 111, volume: 1 },
  ],
  texts: [],
  transitions: [],
});

describe('splitOp', () => {
  it('sends split at the playhead frame on the clip under it', () => {
    expect(splitOp(doc, 150)).toEqual({ op: 'split', clip: 'c2', at_frame: 150 });
  });

  it('refuses a cut on the very edge of a clip, with a reason', () => {
    expect(splitOp(doc, 102)).toBeNull();
    expect(splitReason(doc, 102)).toMatch(/1 quadro/);
  });

  it('refuses when the playhead is outside every clip', () => {
    expect(splitOp(doc, 500)).toBeNull();
    expect(splitReason(doc, 500)).toMatch(/não está sobre um clipe/);
  });
});

describe('trimOp', () => {
  it('sends a whole-frame trim delta', () => {
    expect(trimOp({ id: 'c1' }, 'end', 12)).toEqual({
      op: 'trim',
      clip: 'c1',
      edge: 'end',
      delta: 12,
    });
  });

  it('ignores zero and fractional deltas', () => {
    expect(trimOp({ id: 'c1' }, 'end', 0)).toBeNull();
    expect(trimOp({ id: 'c1' }, 'end', 1.5)).toBeNull();
  });
});

describe('dropIndex', () => {
  it('drops before a clip whose middle is to the right of the pointer', () => {
    // arrastar c2 até o frame 10 (antes do meio de c1, que termina em 51)
    expect(dropIndex(doc, 'c2', 10)).toBe(0);
  });

  it('drops after the first clip when the pointer passes its middle', () => {
    expect(dropIndex(doc, 'c2', 90)).toBe(1);
  });
});

describe('other builders', () => {
  it('delete always uses ripple', () => {
    expect(deleteOp('c1')).toEqual({ op: 'delete', clip: 'c1', ripple: true });
  });

  it('move carries the final index', () => {
    expect(moveOp('c2', 0)).toEqual({ op: 'move', clip: 'c2', to_index: 0 });
  });

  it('volume is limited to 0–2', () => {
    expect(volumeOp('c1', 0.5)).toEqual({ op: 'set_volume', clip: 'c1', volume: 0.5 });
    expect(volumeOp('c1', 3)).toBeNull();
  });

  it('add_text lasts two seconds by default and refuses empty text', () => {
    expect(addTextOp(30, 30, '  Olá  ', 'title')).toEqual({
      op: 'add_text',
      start_frame: 30,
      frame_count: 60,
      text: 'Olá',
      preset: 'title',
    });
    expect(addTextOp(30, 30, '   ', 'title')).toBeNull();
  });
});

import { describe, expect, it } from 'vitest';

import {
  addTextOp,
  clipAttachments,
  clipTrimReason,
  deleteOp,
  dropIndex,
  editTextOps,
  maxTransitionFrames,
  moveOp,
  moveTextOp,
  splitOp,
  splitReason,
  textTrimReason,
  transitionReason,
  trimOp,
  volumeOp,
} from './ops';
import { parseDoc, type TimelineClip } from './types';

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

const [c1, c2] = doc.clips as [TimelineClip, TimelineClip];

describe('clipTrimReason', () => {
  it('refuses trims that would leave less than one frame', () => {
    expect(clipTrimReason(c1, 'start', 102)).toMatch(/pelo menos 1 quadro/);
    expect(clipTrimReason(c1, 'end', -102)).toMatch(/pelo menos 1 quadro/);
    expect(clipTrimReason(c1, 'end', -101)).toBeNull();
  });

  it('refuses to go before or past the source unless the clip loops', () => {
    const clip = { ...c1, in_frame: 10, source_frames: 120 };
    expect(clipTrimReason(clip, 'start', -11)).toMatch(/antes do início/);
    expect(clipTrimReason(clip, 'end', 9)).toMatch(/depois do fim/);
    expect(clipTrimReason(clip, 'end', 8)).toBeNull();
    expect(clipTrimReason({ ...clip, loop: true }, 'end', 50)).toBeNull();
  });
});

describe('text builders', () => {
  const text = { id: 't1', start_frame: 10, frame_count: 60, text: 'Oi', preset: 'title' as const };

  it('refuses text trims below one frame or before frame 0', () => {
    expect(textTrimReason(text, 'end', -60)).not.toBeNull();
    expect(textTrimReason(text, 'start', -11)).toMatch(/quadro 0/);
    expect(textTrimReason(text, 'start', -10)).toBeNull();
  });

  it('moves a text to a whole frame and never before zero', () => {
    expect(moveTextOp('t1', 40)).toEqual({ op: 'move', clip: 't1', to_frame: 40 });
    expect(moveTextOp('t1', -1)).toBeNull();
  });

  it('edits a text by replacing it in the same place', () => {
    expect(editTextOps(text, { text: ' Novo ', preset: 'lower_third' })).toEqual([
      { op: 'delete', clip: 't1', ripple: true },
      { op: 'add_text', start_frame: 10, frame_count: 60, text: 'Novo', preset: 'lower_third' },
    ]);
    expect(editTextOps(text, { text: ' ', preset: 'title' })).toBeNull();
  });
});

describe('transitions and attachments', () => {
  it('limits a transition to half of the smaller clip, with the reason', () => {
    expect(maxTransitionFrames(c1, c2)).toBe(51);
    expect(transitionReason(c1, c2, 51, 30)).toBeNull();
    expect(transitionReason(c1, c2, 52, 30)).toMatch(/No máximo 51 quadros/);
    expect(transitionReason(c1, c2, 0, 30)).toMatch(/pelo menos 1 quadro/);
  });

  it('counts texts and transitions that go away with a clip', () => {
    const rich = parseDoc({
      fps: 30,
      clips: doc.clips,
      texts: [{ id: 't1', start_frame: 10, frame_count: 20, text: 'a', preset: 'title' }],
      transitions: [{ from_clip: 'c1', to_clip: 'c2', kind: 'fade', frame_count: 15 }],
    });
    expect(clipAttachments(rich, rich.clips[0] as TimelineClip)).toEqual({
      texts: 1,
      transitions: 1,
    });
    expect(clipAttachments(rich, rich.clips[1] as TimelineClip)).toEqual({
      texts: 0,
      transitions: 1,
    });
  });
});

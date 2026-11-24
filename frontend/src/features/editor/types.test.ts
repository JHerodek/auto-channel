import { describe, expect, it } from 'vitest';

import { clipAtFrame, parseDoc, totalFrames } from './types';

describe('parseDoc', () => {
  it('keeps valid fields and replaces broken ones with safe defaults', () => {
    const doc = parseDoc({
      fps: 'x',
      clips: [
        { id: 'c1', asset_id: 'a1', scene_id: 's1', start_frame: 0, frame_count: 30 },
        'lixo',
      ],
      texts: [{ id: 't1', text: 'Oi', preset: 'inexistente', start_frame: 0, frame_count: 10 }],
    });
    expect(doc.fps).toBe(30);
    expect(doc.clips).toEqual([
      {
        id: 'c1',
        asset_id: 'a1',
        scene_id: 's1',
        start_frame: 0,
        frame_count: 30,
        volume: 1,
        in_frame: 0,
        source_frames: null,
        loop: false,
      },
    ]);
    expect(doc.texts[0]?.preset).toBe('title');
    expect(doc.transitions).toEqual([]);
  });

  it('returns an empty document for non-object input', () => {
    expect(parseDoc(null)).toEqual({
      fps: 30,
      clips: [],
      texts: [],
      transitions: [],
      conflicts: [],
      audio: {
        master_asset_id: '',
        music_volume: 0.25,
        duck_threshold: 0.05,
        duck_ratio: 8,
        fade_in_frames: 0,
        fade_out_frames: 0,
      },
    });
  });
});

describe('clipAtFrame and totalFrames', () => {
  const doc = parseDoc({
    fps: 30,
    clips: [
      { id: 'c1', asset_id: 'a', scene_id: 's', start_frame: 0, frame_count: 102 },
      { id: 'c2', asset_id: 'a', scene_id: 's', start_frame: 102, frame_count: 111 },
    ],
  });

  it('finds the clip that contains a frame, end excluded', () => {
    expect(clipAtFrame(doc, 101)?.id).toBe('c1');
    expect(clipAtFrame(doc, 102)?.id).toBe('c2');
    expect(clipAtFrame(doc, 213)).toBeUndefined();
  });

  it('sums the frames of all clips', () => {
    expect(totalFrames(doc)).toBe(213);
  });
});

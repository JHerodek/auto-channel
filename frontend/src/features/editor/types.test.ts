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

describe('parseDoc com entrada inválida', () => {
  it('um documento que não é objeto vira o documento vazio seguro', () => {
    for (const raw of [null, undefined, 'texto', 42, []]) {
      const doc = parseDoc(raw);
      expect(doc.fps).toBe(30);
      expect(doc.clips).toEqual([]);
      expect(doc.texts).toEqual([]);
      expect(doc.transitions).toEqual([]);
      expect(doc.conflicts).toEqual([]);
      expect(doc.audio.music_volume).toBe(0.25);
    }
  });

  it('campos com tipo errado caem nos padrões e itens que não são objeto são ignorados', () => {
    const doc = parseDoc({
      fps: 'rápido',
      clips: [null, 'x', { id: 'c1', start_frame: 'a', volume: Number.NaN, source_frames: 'y' }],
      audio: { music_volume: 'alto', duck_ratio: Number.POSITIVE_INFINITY },
    });

    expect(doc.fps).toBe(30);
    expect(doc.clips).toHaveLength(1);
    expect(doc.clips[0]).toMatchObject({
      id: 'c1',
      start_frame: 0,
      volume: 1,
      source_frames: null,
      loop: false,
    });
    expect(doc.audio.music_volume).toBe(0.25);
    expect(doc.audio.duck_ratio).toBe(8);
  });

  it('conflitos só carregam clip, edge e delta quando são texto', () => {
    const doc = parseDoc({
      conflicts: [
        { code: 'trim_clamped', op: 'trim', clip: 'c2', edge: 'end', delta: '-5' },
        { code: 'scene_removed', op: 'trim', clip: 7, edge: null, delta: 3 },
        'lixo',
      ],
    });

    expect(doc.conflicts).toEqual([
      { code: 'trim_clamped', op: 'trim', clip: 'c2', edge: 'end', delta: '-5' },
      { code: 'scene_removed', op: 'trim' },
    ]);
  });
});

import { describe, expect, it } from 'vitest';

import { parseSprite, thumbTiles } from './thumbnails';

const SPRITE = { interval_s: 1, w: 640, h: 360, count: 4 };

describe('parseSprite', () => {
  it('reads a valid manifest and rejects broken ones', () => {
    expect(parseSprite(SPRITE)).toEqual(SPRITE);
    expect(parseSprite({ ...SPRITE, count: 0 })).toBeNull();
    expect(parseSprite(null)).toBeNull();
    expect(parseSprite({ interval_s: 'x' })).toBeNull();
  });
});

describe('thumbTiles', () => {
  it('picks the frame for each tile from the clip entry point', () => {
    // miniaturas de 160x360 mostradas a 36 px de altura: blocos de 16 px; 1 px/quadro a 10 fps
    const { tiles } = thumbTiles(SPRITE, {
      widthPx: 48,
      heightPx: 36,
      zoom: 1,
      fps: 10,
      inFrame: 10, // a fonte começa em 1 s
    });
    expect(tiles).toHaveLength(3);
    expect(tiles.map((tile) => tile.offsetX)).toEqual([-16, -32, -48]); // 1,0 s; 2,6 s; 4,2 s (limitado)
  });

  it('never goes past the last thumbnail and trims the last tile', () => {
    const { tiles } = thumbTiles(SPRITE, {
      widthPx: 1000,
      heightPx: 36,
      zoom: 1,
      fps: 10,
      inFrame: 0,
    });
    expect(tiles.at(-1)?.offsetX).toBe(-3 * 16);
    expect(tiles.reduce((sum, tile) => sum + tile.width, 0)).toBe(1000);
  });
});

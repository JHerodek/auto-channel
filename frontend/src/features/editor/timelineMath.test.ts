import { describe, expect, it } from 'vitest';

import { clampZoom, clipWidthPx, frameToPx, pxToFrame, rulerTicks } from './timelineMath';

describe('timelineMath', () => {
  it('converte quadro em pixels no zoom dado', () => {
    expect(frameToPx(30, 2)).toBe(60);
    expect(pxToFrame(61, 2)).toBe(31);
  });

  it('limita o zoom entre 0,5 e 20 px por quadro', () => {
    expect(clampZoom(0.1)).toBe(0.5);
    expect(clampZoom(50)).toBe(20);
  });

  it('usa passos de 10 s na régua quando o zoom é baixo', () => {
    const ticks = rulerTicks(30 * 30, 0.5, 30);
    expect(ticks.map((tick) => tick.label)).toEqual(['0:00', '0:10', '0:20', '0:30']);
  });

  it('calcula a largura dos clipes em pixels', () => {
    expect(clipWidthPx(102, 1)).toBe(102);
    expect(clipWidthPx(111, 1)).toBe(111);
  });
});

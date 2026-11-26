import { describe, expect, it } from 'vitest';

import { fadeEnvelope } from './audioEnvelope';

describe('fadeEnvelope', () => {
  it('is full volume with no fades', () => {
    expect(fadeEnvelope(10, 300, 0, 0)).toBe(1);
  });

  it('ramps up over the fade-in and down over the fade-out', () => {
    expect(fadeEnvelope(0, 300, 30, 30)).toBe(0);
    expect(fadeEnvelope(15, 300, 30, 30)).toBe(0.5);
    expect(fadeEnvelope(150, 300, 30, 30)).toBe(1);
    expect(fadeEnvelope(285, 300, 30, 30)).toBe(0.5);
    expect(fadeEnvelope(300, 300, 30, 30)).toBe(0);
  });
});

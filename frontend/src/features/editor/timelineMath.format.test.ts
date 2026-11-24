import { describe, expect, it } from 'vitest';

import { secondsLabel, timecode } from './timelineMath';

describe('timecode and secondsLabel', () => {
  it('formats the playhead as M:SS', () => {
    expect(timecode(102, 30)).toBe('0:03');
    expect(timecode(30 * 75, 30)).toBe('1:15');
  });

  it('uses a decimal comma for durations', () => {
    expect(secondsLabel(102, 30)).toBe('3,4 s');
  });
});

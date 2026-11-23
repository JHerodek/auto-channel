import { describe, expect, it } from 'vitest';

import { formatBytes } from './format';

describe('formatBytes', () => {
  it('usa a unidade certa e vírgula decimal', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(1023)).toBe('1023 B');
    expect(formatBytes(2 * 1024 * 1024)).toBe('2,0 MB');
    expect(formatBytes(1536)).toBe('1,5 KB');
  });
});

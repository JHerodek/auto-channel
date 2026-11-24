import { describe, expect, it } from 'vitest';

import { zonedToUtc } from '@/lib/zoned';

describe('zonedToUtc', () => {
  it('converts Brasília wall time (UTC-3, no DST) to UTC', () => {
    expect(zonedToUtc('2026-11-20T12:00', 'America/Sao_Paulo').toISOString()).toBe(
      '2026-11-20T15:00:00.000Z',
    );
  });

  it('follows daylight saving in Los Angeles (PDT in July, UTC-7)', () => {
    expect(zonedToUtc('2026-07-01T09:30', 'America/Los_Angeles').toISOString()).toBe(
      '2026-07-01T16:30:00.000Z',
    );
  });

  it('uses standard time in Los Angeles in November (UTC-8)', () => {
    expect(zonedToUtc('2026-11-20T12:00', 'America/Los_Angeles').toISOString()).toBe(
      '2026-11-20T20:00:00.000Z',
    );
  });
});

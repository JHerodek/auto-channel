import { describe, expect, it } from 'vitest';

import { parseRange, rangeDates } from './range';

describe('parseRange', () => {
  it('aceita as faixas conhecidas e cai no padrão de 28 dias', () => {
    expect(parseRange('7d')).toBe('7d');
    expect(parseRange('90d')).toBe('90d');
    expect(parseRange('365d')).toBe('28d');
    expect(parseRange(null)).toBe('28d');
  });
});

describe('rangeDates', () => {
  it('termina hoje (UTC) e inclui o próprio dia', () => {
    const now = new Date('2026-11-14T23:30:00Z');

    expect(rangeDates('7d', now)).toEqual({ from: '2026-11-08', to: '2026-11-14' });
  });

  it('atravessa meses e anos', () => {
    const now = new Date('2027-01-05T08:00:00Z');

    expect(rangeDates('28d', now)).toEqual({ from: '2026-12-09', to: '2027-01-05' });
  });
});

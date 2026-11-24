import { describe, expect, it } from 'vitest';

import { addDays, periodFor, todayIn } from './periods';

describe('períodos do painel de receita', () => {
  it('mês corrente começa no dia 1', () => {
    expect(periodFor('month', '2026-11-24')).toEqual({ from: '2026-11-01', to: '2026-11-24' });
  });

  it('90 dias conta hoje no total', () => {
    expect(periodFor('quarter', '2026-11-24')).toEqual({ from: '2026-08-27', to: '2026-11-24' });
  });

  it('12 meses começa no primeiro dia do mês de 11 meses atrás', () => {
    expect(periodFor('year', '2026-11-24')).toEqual({ from: '2025-12-01', to: '2026-11-24' });
  });

  it('soma dias atravessando o mês e o ano', () => {
    expect(addDays('2027-01-01', -1)).toBe('2026-12-31');
  });

  it('hoje no fuso do projeto pode ser outro dia que em UTC', () => {
    // 2026-11-02 02:30 UTC ainda é 2026-11-01 em São Paulo (UTC-3).
    const instant = new Date('2026-11-02T02:30:00Z');
    expect(todayIn('America/Sao_Paulo', instant)).toBe('2026-11-01');
    expect(todayIn('UTC', instant)).toBe('2026-11-02');
  });
});

import { describe, expect, it } from 'vitest';

import { dayKey, monthGrid, monthRange, rescheduleTo, timeLabel } from './calendarMath';

const SP = 'America/Sao_Paulo';

describe('calendarMath', () => {
  it('mostra o horário no fuso do projeto (15:00 UTC é 12:00 em São Paulo)', () => {
    expect(timeLabel('2026-12-01T15:00:00Z', SP)).toBe('12:00');
    expect(dayKey('2026-12-01T15:00:00Z', SP)).toBe('2026-12-01');
  });

  it('cobre o mês inteiro na consulta', () => {
    expect(monthRange(2026, 2)).toEqual({ from: '2026-02-01', to: '2026-02-28' });
  });

  it('monta a grade de 42 dias começando no domingo', () => {
    const grid = monthGrid(2026, 12);
    expect(grid).toHaveLength(42);
    expect(grid[0]).toBe('2026-11-29');
    expect(grid).toContain('2026-12-31');
  });

  it('reagenda mantendo o horário de parede no fuso do projeto', () => {
    expect(rescheduleTo('2026-12-01T15:00:00Z', '2026-12-03', SP)).toBe('2026-12-03T15:00:00.000Z');
  });
});

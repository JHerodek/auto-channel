import { describe, expect, it } from 'vitest';

import { dayKey, inWindow, monthGrid, monthRange, rescheduleTo, timeLabel } from './calendarMath';

const SP = 'America/Sao_Paulo';

describe('calendarMath', () => {
  it('mostra o horário no fuso do projeto (15:00 UTC é 12:00 em São Paulo)', () => {
    expect(timeLabel('2026-12-01T15:00:00Z', SP)).toBe('12:00');
    expect(dayKey('2026-12-01T15:00:00Z', SP)).toBe('2026-12-01');
  });

  it('cobre o mês inteiro na consulta', () => {
    expect(monthRange(2026, 2)).toEqual({ from: '2026-02-01', to: '2026-02-28' });
  });

  it('monta a grade de 42 dias começando na segunda-feira', () => {
    const grid = monthGrid(2026, 12);
    expect(grid).toHaveLength(42);
    expect(grid[0]).toBe('2026-11-30'); // 1º/12/2026 é uma terça-feira
    expect(grid).toContain('2026-12-31');
  });

  it('quando o mês começa no domingo, a grade recua seis dias', () => {
    expect(monthGrid(2026, 2)[0]).toBe('2026-01-26'); // 1º/02/2026 é um domingo
  });

  it('reagenda mantendo o horário de parede no fuso do projeto', () => {
    expect(rescheduleTo('2026-12-01T15:00:00Z', '2026-12-03', SP)).toBe('2026-12-03T15:00:00.000Z');
  });
});

describe('inWindow', () => {
  const windows = [
    { start: '12:00', end: '15:00' },
    { start: '18:00', end: '21:00' },
  ];

  it('includes the start and excludes the end of each window', () => {
    expect(inWindow('12:00', windows)).toBe(true);
    expect(inWindow('14:59', windows)).toBe(true);
    expect(inWindow('15:00', windows)).toBe(false);
    expect(inWindow('19:30', windows)).toBe(true);
    expect(inWindow('09:00', windows)).toBe(false);
  });

  it('is false without windows', () => {
    expect(inWindow('12:00', [])).toBe(false);
  });
});

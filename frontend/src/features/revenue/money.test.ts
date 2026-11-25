import { describe, expect, it } from 'vitest';

import { normalizeAmount, parseAmount, previewUsd, sumDecimals } from '@/features/revenue/money';

describe('money', () => {
  it('soma decimais sem float: 0,1 + 0,2 dá exatamente 0,3', () => {
    expect(sumDecimals(['0.1000', '0.2000'])).toBe('0.3000');
    expect(sumDecimals([])).toBe('0.0000');
  });

  it('lê valores em pt-BR e com ponto', () => {
    expect(normalizeAmount('1.234,56')).toBe('1234.56');
    expect(normalizeAmount('250,00')).toBe('250.00');
    expect(normalizeAmount('250.00')).toBe('250.00');
  });

  it('ponto com exatamente 3 dígitos e sem vírgula é milhar pt-BR; vírgula é decimal', () => {
    expect(normalizeAmount('1.234')).toBe('1234');
    expect(normalizeAmount('1.234.567')).toBe('1234567');
    expect(normalizeAmount('1,234')).toBe('1.234');
    expect(normalizeAmount('1.234,56')).toBe('1234.56');
    expect(normalizeAmount('0.125')).toBe('0.125');
    expect(normalizeAmount('1.5')).toBe('1.5');
  });

  it('mais de 4 casas dá problema específico', () => {
    expect(parseAmount('1,23456')).toEqual({ problem: 'decimals' });
    expect(parseAmount('1.23456')).toEqual({ problem: 'decimals' });
    expect(parseAmount('abc')).toEqual({ problem: 'invalid' });
    expect(parseAmount('5,1234')).toEqual({ value: '5.1234' });
  });

  it('recusa valores que não são decimais positivos válidos', () => {
    expect(normalizeAmount('abc')).toBeNull();
    expect(normalizeAmount('-5')).toBeNull();
    expect(normalizeAmount('1,23456')).toBeNull();
    expect(normalizeAmount('')).toBeNull();
  });

  it('converte pela taxa sem float e arredonda com meio-par', () => {
    expect(previewUsd('50.00', '5.00')).toBe('10.0000');
    expect(previewUsd('250.00', '5')).toBe('50.0000');
    expect(previewUsd('1', '3')).toBe('0.3333');
    expect(previewUsd('2', '3')).toBe('0.6667');
    // meio exato: 0,00015 -> par (0,0002); 0,00025 -> par (0,0002)
    expect(previewUsd('0.0003', '2')).toBe('0.0002');
    expect(previewUsd('0.0005', '2')).toBe('0.0002');
  });

  it('não divide por taxa zero', () => {
    expect(previewUsd('10', '0')).toBeNull();
  });
});

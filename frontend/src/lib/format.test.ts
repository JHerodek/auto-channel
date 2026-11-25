import { describe, expect, it } from 'vitest';

import { fill, formatBytes, formatIsoDate, formatSlot } from './format';

describe('formatBytes', () => {
  it('usa a unidade certa e vírgula decimal', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(1023)).toBe('1023 B');
    expect(formatBytes(2 * 1024 * 1024)).toBe('2,0 MB');
    expect(formatBytes(1536)).toBe('1,5 KB');
  });
});

describe('fill', () => {
  it('substitui os marcadores pelos valores', () => {
    expect(fill('{a} de {b}', { a: 1, b: 'dois' })).toBe('1 de dois');
  });
});

describe('formatSlot', () => {
  it('usa o fuso do projeto', () => {
    expect(formatSlot('2026-11-24T23:30:00Z', 'America/Sao_Paulo')).toMatch(/20:30/);
  });
});

describe('formatIsoDate', () => {
  it('formata datas ISO em pt-BR e preserva texto que não é data', () => {
    expect(formatIsoDate('2026-11-05')).toBe('05/11/2026');
    expect(formatIsoDate('pendente')).toBe('pendente');
  });
});

import { describe, expect, it } from 'vitest';

import { contrastRatio, readableTextOn } from '@/lib/color';

describe('cor', () => {
  it('escolhe texto escuro sobre fundo claro e branco sobre fundo escuro', () => {
    expect(readableTextOn('#f0f0f0')).toBe('#101319');
    expect(readableTextOn('#102030')).toBe('#ffffff');
  });

  it('o texto escolhido tem contraste AA com o fundo escolhido', () => {
    for (const background of ['#6c9bcf', '#ff7782', '#1b9c85', '#7a3ff2', '#ffd400']) {
      const text = readableTextOn(background);
      expect(contrastRatio(text, background), background).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('valor que não é #rrggbb cai no texto escuro', () => {
    expect(readableTextOn('azul')).toBe('#101319');
  });
});

import { describe, expect, it } from 'vitest';

import { formatPct, formatSignedUsd, formatUsd } from './money';

// Intl usa espaço não separável entre o símbolo e o número; normaliza para comparar.
const plain = (text: string) => text.replace(/\s/g, ' ');

describe('formatação de receita', () => {
  it('formata em USD com o padrão pt-BR (soma 10 + 5,50 = US$ 15,50)', () => {
    expect(plain(formatUsd('15.50'))).toBe('US$ 15,50');
  });

  it('sem valor mostra "sem dados" e zero continua US$ 0,00', () => {
    expect(formatUsd(null)).toBe('sem dados');
    expect(formatUsd(undefined)).toBe('sem dados');
    expect(plain(formatUsd('0.00'))).toBe('US$ 0,00');
    expect(formatPct(null)).toBe('—');
  });

  it('formata em BRL quando a moeda de exibição é BRL', () => {
    expect(plain(formatUsd('15.5', 'BRL'))).toBe('R$ 15,50');
    expect(plain(formatSignedUsd('-2', 'BRL'))).toBe('−R$ 2,00');
  });

  it('margem -0.0000 não ganha sinal', () => {
    expect(plain(formatSignedUsd('-0.0000'))).toBe('US$ 0,00');
  });

  it('margem negativa usa sinal de menos e fica com texto', () => {
    expect(plain(formatSignedUsd('-2.00'))).toBe('−US$ 2,00');
    expect(plain(formatSignedUsd('9.30'))).toBe('+US$ 9,30');
  });

  it('porcentagem simples não ganha sinal; com signed, ganha sinal textual', () => {
    expect(formatPct('2.2')).toBe('2,2%');
    expect(formatPct('76.5', true)).toBe('+76,5%');
    expect(formatPct('-200.0', true)).toBe('−200,0%');
  });
});

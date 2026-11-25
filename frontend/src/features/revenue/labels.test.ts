import { describe, expect, it } from 'vitest';

import { chartColor, sourceLabel, streamLabel } from './labels';

describe('revenue labels', () => {
  it('usa o rótulo pt-BR quando a chave existe', () => {
    expect(sourceLabel('manual')).not.toBe('manual');
    expect(streamLabel('ads')).not.toBe('ads');
  });

  it('chave desconhecida volta crua', () => {
    expect(sourceLabel('fonte_nova')).toBe('fonte_nova');
    expect(streamLabel('fluxo_novo')).toBe('fluxo_novo');
  });

  it('as cores dos gráficos são tokens em ciclo de cinco', () => {
    expect(chartColor(0)).toBe('var(--chart-1)');
    expect(chartColor(4)).toBe('var(--chart-5)');
    expect(chartColor(5)).toBe('var(--chart-1)');
  });
});

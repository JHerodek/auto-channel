import { describe, expect, it } from 'vitest';

import { chartColor, seriesColor, seriesSlot, sourceLabel, streamLabel } from './labels';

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

  it('a cor é por chave e não muda quando outra fonte some', () => {
    expect(seriesColor('youtube_api', ['youtube_api', 'studio_csv', 'manual'])).toBe(
      'var(--chart-1)',
    );
    expect(seriesColor('studio_csv', ['studio_csv', 'manual'])).toBe('var(--chart-2)');
    expect(seriesColor('manual', ['manual'])).toBe('var(--chart-3)');
  });

  it('fontes desconhecidas ocupam as posições seguintes, na ordem', () => {
    const keys = ['manual', 'nova_a', 'nova_b'];
    expect(seriesSlot('nova_a', keys)).toBe(3);
    expect(seriesSlot('nova_b', keys)).toBe(4);
  });
});

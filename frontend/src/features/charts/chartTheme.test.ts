import { describe, expect, it } from 'vitest';

import { chartAxisLine, chartTick, chartTooltip } from './chartTheme';

describe('chartTheme', () => {
  it('pinta o texto dos ticks com fill e o token muted, sem stroke', () => {
    expect(chartTick.fill).toBe('var(--muted)');
    expect('stroke' in chartTick).toBe(false);
  });

  it('usa só tokens de tema no balão do tooltip', () => {
    expect(chartTooltip.contentStyle).toEqual({
      backgroundColor: 'var(--surface)',
      border: '1px solid var(--border)',
      color: 'var(--text)',
    });
    expect(chartAxisLine.stroke).toBe('var(--border)');
  });
});

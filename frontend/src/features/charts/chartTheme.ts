// Estilo compartilhado dos gráficos (recharts). Cores só por token CSS, para valer no modo claro
// e no escuro: o texto dos eixos usa `fill` (não `stroke`), e o balão do tooltip segue as
// superfícies do tema.
import type { CSSProperties } from 'react';

/** Texto dos ticks dos eixos. */
export const chartTick = { fill: 'var(--muted)', fontSize: 12 } as const;

/** Linha do eixo. */
export const chartAxisLine = { stroke: 'var(--border)' } as const;

/** Props do `<Tooltip>` do recharts: balão na superfície, borda e texto do tema. */
export const chartTooltip: {
  contentStyle: CSSProperties;
  labelStyle: CSSProperties;
  itemStyle: CSSProperties;
} = {
  contentStyle: {
    backgroundColor: 'var(--surface)',
    border: '1px solid var(--border)',
    color: 'var(--text)',
  },
  labelStyle: { color: 'var(--text)' },
  itemStyle: { color: 'var(--text)' },
};

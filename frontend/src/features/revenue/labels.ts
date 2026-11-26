// Rótulos pt-BR das fontes e dos fluxos de receita (catálogo em locales/pt-BR.json).
import { t } from '@/lib/i18n';

/** Rótulo de uma fonte (`youtube_api`, `studio_csv`, `manual`); chave desconhecida volta crua. */
export function sourceLabel(source: string): string {
  const key = `revenue.source.${source}`;
  const text = t(key);
  return text === key ? source : text;
}

/** Rótulo de um fluxo (`ads`, `affiliate`…); chave desconhecida volta crua. */
export function streamLabel(stream: string): string {
  const key = `revenue.stream.${stream}`;
  const text = t(key);
  return text === key ? stream : text;
}

/** Cor do gráfico para a posição `index`, por token (`--chart-1` a `--chart-5`, em ciclo). */
export function chartColor(index: number): string {
  return `var(--chart-${String((index % 5) + 1)})`;
}

const FIXED_SERIES: Record<string, number> = { youtube_api: 0, studio_csv: 1, manual: 2 };

/**
 * Posição (0 a 4) da série no ciclo de cores. A cor é por chave, não por índice: se uma fonte some
 * do período, as outras não mudam de cor. Fontes conhecidas têm posição fixa; as demais vêm depois,
 * na ordem em que aparecem.
 */
export function seriesSlot(key: string, keys: readonly string[]): number {
  const fixed = FIXED_SERIES[key];
  if (fixed !== undefined) return fixed;
  const others = keys.filter((item) => FIXED_SERIES[item] === undefined);
  return (Object.keys(FIXED_SERIES).length + Math.max(others.indexOf(key), 0)) % 5;
}

/** Cor do gráfico para a série `key` (token `--chart-N`, estável por chave). */
export function seriesColor(key: string, keys: readonly string[]): string {
  return chartColor(seriesSlot(key, keys));
}
